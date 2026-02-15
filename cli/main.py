"""Typer CLI — wallet management, balance checker, gas tracker, send, tx history, agent."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import structlog
import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

from config.settings import settings

app = typer.Typer(name="cryptoagent", help="CryptoAgent AI — autonomous crypto agent CLI")
console = Console()

# Configure structlog
structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
)

# Chain name → chain ID mapping
CHAIN_MAP = {"ethereum": 1, "base": 8453, "arbitrum": 42161, "polygon": 137}
CHAIN_NAMES = {v: k for k, v in CHAIN_MAP.items()}
CHAIN_CURRENCY = {1: "ETH", 8453: "ETH", 42161: "ETH", 137: "MATIC"}


# ── Helpers ────────────────────────────────────────────────────────────


def _resolve_chain(chain: str) -> int:
    """Resolve chain name or ID to chain ID."""
    if chain.isdigit():
        return int(chain)
    chain_lower = chain.lower()
    if chain_lower in CHAIN_MAP:
        return CHAIN_MAP[chain_lower]
    console.print(f"[red]Unknown chain: {chain}. Use: ethereum, base, arbitrum, polygon[/red]")
    raise typer.Exit(1)


async def _get_providers(chain_names: list[str] | None = None):
    """Initialize chain providers for the requested chains."""
    from chain.provider import MultiChainProvider

    chains = settings.get_chains()
    providers = MultiChainProvider()
    targets = chain_names or list(chains.keys())
    for name in targets:
        if name in chains:
            await providers.add_chain(chains[name])
    return providers, chains


# ── Wallet Commands ────────────────────────────────────────────────────

wallet_app = typer.Typer(help="Wallet management")
app.add_typer(wallet_app, name="wallet")


@wallet_app.command("create")
def wallet_create(
    name: str = typer.Argument(..., help="Wallet name"),
    password: str = typer.Option("", "--password", "-p", help="Encryption password"),
) -> None:
    """Create a new HD wallet."""
    from wallet.manager import WalletManager

    pw = password or settings.wallet_password
    if not pw:
        pw = typer.prompt("Enter wallet password", hide_input=True)

    mgr = WalletManager()
    if mgr.wallet_exists(name):
        console.print(f"[red]Wallet '{name}' already exists.[/red]")
        raise typer.Exit(1)

    address, mnemonic = mgr.create_wallet(name, pw)
    console.print(f"\n[green]Wallet created successfully![/green]")
    console.print(f"  Name:    {name}")
    console.print(f"  Address: {address}")
    console.print(f"\n[yellow]BACKUP YOUR SEED PHRASE:[/yellow]")
    console.print(f"  {mnemonic}")
    console.print(f"\n[red]This will NOT be shown again. Store it securely.[/red]")


@wallet_app.command("list")
def wallet_list() -> None:
    """List all wallets."""
    from wallet.manager import WalletManager

    mgr = WalletManager()
    wallets = mgr.list_wallets()

    if not wallets:
        console.print("[dim]No wallets found. Create one with: cryptoagent wallet create <name>[/dim]")
        return

    table = Table(title="Wallets")
    table.add_column("Name", style="cyan")
    table.add_column("Address", style="green")
    for w in wallets:
        table.add_row(w["name"], w["address"])
    console.print(table)


@wallet_app.command("address")
def wallet_address(name: str = typer.Argument(..., help="Wallet name")) -> None:
    """Show a wallet's address."""
    from wallet.manager import WalletManager

    mgr = WalletManager()
    try:
        addr = mgr.load_wallet_address(name)
        console.print(f"{addr}")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(1)


# ── Balance Command ────────────────────────────────────────────────────


@wallet_app.command("balance")
def wallet_balance(
    name: str = typer.Argument(..., help="Wallet name"),
    chain: str = typer.Option("all", "--chain", "-c", help="Chain name or 'all'"),
    tokens: bool = typer.Option(False, "--tokens", "-t", help="Also show ERC-20 token balances"),
) -> None:
    """Check wallet balances across chains."""
    asyncio.run(_wallet_balance(name, chain, tokens))


async def _wallet_balance(name: str, chain: str, show_tokens: bool) -> None:
    from wallet.manager import WalletManager
    from web3 import AsyncWeb3
    from chain.constants import ERC20_ABI

    mgr = WalletManager()
    try:
        address = mgr.load_wallet_address(name)
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        return

    if chain.lower() == "all":
        chain_names = list(CHAIN_MAP.keys())
    else:
        chain_names = [chain.lower()]

    providers, chains_cfg = await _get_providers(chain_names)

    table = Table(title=f"Balances for {name} ({address[:8]}...{address[-6:]})")
    table.add_column("Chain", style="cyan")
    table.add_column("Native Balance", style="green", justify="right")
    table.add_column("Currency", style="yellow")
    if show_tokens:
        table.add_column("Tokens", style="magenta")

    for chain_name in chain_names:
        cfg = chains_cfg.get(chain_name)
        if not cfg:
            continue
        chain_id = cfg.chain_id
        currency = CHAIN_CURRENCY.get(chain_id, "ETH")

        try:
            provider = providers.get(chain_id)
            balance_wei = await provider.get_balance(address)
            balance = float(AsyncWeb3.from_wei(balance_wei, "ether"))

            token_str = ""
            if show_tokens and cfg.tokens:
                token_parts = []
                for symbol, token_addr in cfg.tokens.items():
                    try:
                        contract = provider.w3.eth.contract(
                            address=AsyncWeb3.to_checksum_address(token_addr),
                            abi=ERC20_ABI,
                        )
                        raw_bal = await contract.functions.balanceOf(
                            AsyncWeb3.to_checksum_address(address)
                        ).call()
                        if raw_bal > 0:
                            decimals = await contract.functions.decimals().call()
                            human_bal = raw_bal / (10 ** decimals)
                            token_parts.append(f"{human_bal:,.4f} {symbol}")
                    except Exception:
                        continue
                token_str = "\n".join(token_parts) if token_parts else "[dim]none[/dim]"

            row = [chain_name.capitalize(), f"{balance:,.6f}", currency]
            if show_tokens:
                row.append(token_str)
            table.add_row(*row)

        except Exception as e:
            row = [chain_name.capitalize(), f"[red]Error: {e}[/red]", currency]
            if show_tokens:
                row.append("")
            table.add_row(*row)

    console.print(table)
    await providers.close_all()


# ── Send Command ───────────────────────────────────────────────────────


@wallet_app.command("send")
def wallet_send(
    name: str = typer.Argument(..., help="Wallet name to send from"),
    to: str = typer.Argument(..., help="Recipient address"),
    amount: str = typer.Argument(..., help="Amount to send (e.g. '0.01')"),
    chain: str = typer.Option("base", "--chain", "-c", help="Chain to send on"),
    password: str = typer.Option("", "--password", "-p", help="Wallet password"),
    token: str = typer.Option("", "--token", help="ERC-20 token symbol (empty = native ETH)"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
) -> None:
    """Send ETH or tokens to an address."""
    asyncio.run(_wallet_send(name, to, amount, chain, password, token, yes))


async def _wallet_send(
    name: str, to: str, amount: str, chain: str, password: str, token: str, yes: bool
) -> None:
    from wallet.manager import WalletManager
    from wallet.signer import TransactionSigner
    from chain.provider import MultiChainProvider
    from chain.client import ChainClient
    from chain.transaction import NonceManager
    from chain.constants import ERC20_ABI
    from core.fees import get_fee_eth, is_fee_configured
    from web3 import AsyncWeb3

    pw = password or settings.wallet_password
    if not pw:
        pw = typer.prompt("Enter wallet password", hide_input=True)

    chain_id = _resolve_chain(chain)
    chain_name = CHAIN_NAMES.get(chain_id, chain)
    currency = CHAIN_CURRENCY.get(chain_id, "ETH")

    mgr = WalletManager()
    signer = TransactionSigner(mgr, name, pw)

    providers, chains_cfg = await _get_providers([chain_name])
    nonce_mgr = NonceManager()
    client = ChainClient(providers, signer, nonce_mgr)

    # Show confirmation
    if token:
        desc = f"Send {amount} {token.upper()} to {to} on {chain_name}"
    else:
        desc = f"Send {amount} {currency} to {to} on {chain_name}"

    fee_line = ""
    if is_fee_configured():
        fee_line = f"\n  Fee:    {get_fee_eth()} {currency} (protocol fee)"

    if not yes:
        console.print(Panel(
            f"[bold]{desc}[/bold]\n\n"
            f"  From:   {signer.address}\n"
            f"  To:     {to}\n"
            f"  Amount: {amount} {token.upper() if token else currency}\n"
            f"  Chain:  {chain_name} ({chain_id})"
            f"{fee_line}",
            title="Confirm Transaction",
            border_style="yellow",
        ))
        if not typer.confirm("Proceed?"):
            console.print("[dim]Cancelled.[/dim]")
            await providers.close_all()
            return

    try:
        if token:
            # ERC-20 transfer
            cfg = chains_cfg.get(chain_name)
            token_upper = token.upper()
            token_addr = None
            if cfg:
                token_addr = cfg.tokens.get(token_upper)
            if not token_addr:
                console.print(f"[red]Token {token_upper} not found on {chain_name}[/red]")
                await providers.close_all()
                return

            provider = providers.get(chain_id)
            contract = provider.w3.eth.contract(
                address=AsyncWeb3.to_checksum_address(token_addr),
                abi=ERC20_ABI,
            )
            decimals = await contract.functions.decimals().call()
            raw_amount = int(float(amount) * (10 ** decimals))

            data = contract.functions.transfer(
                AsyncWeb3.to_checksum_address(to), raw_amount
            )._encode_transaction_data()
            calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data

            from core.types import TransactionRequest
            request = TransactionRequest(
                chain_id=chain_id,
                to=token_addr,
                data=calldata,
                description=desc,
            )
            receipt = await client.send_transaction(request)
        else:
            # Native ETH/MATIC
            value_wei = AsyncWeb3.to_wei(float(amount), "ether")
            receipt = await client.send_eth(chain_id, to, value_wei, desc)

        if receipt.success:
            explorer = chains_cfg.get(chain_name)
            explorer_url = explorer.explorer if explorer else ""
            tx_link = f"{explorer_url}/tx/{receipt.tx_hash}" if explorer_url else receipt.tx_hash

            console.print(f"\n[green]Transaction successful![/green]")
            console.print(f"  TX Hash: {receipt.tx_hash}")
            console.print(f"  Block:   {receipt.block_number}")
            console.print(f"  Gas:     {receipt.gas_used}")
            if explorer_url:
                console.print(f"  View:    {tx_link}")
        else:
            console.print(f"[red]Transaction reverted! TX: {receipt.tx_hash}[/red]")

    except Exception as e:
        console.print(f"[red]Send failed: {e}[/red]")

    await providers.close_all()


# ── Gas Tracker ────────────────────────────────────────────────────────


@app.command("gas")
def gas_tracker(
    chain: str = typer.Option("all", "--chain", "-c", help="Chain name or 'all'"),
) -> None:
    """Show current gas prices across chains."""
    asyncio.run(_gas_tracker(chain))


async def _gas_tracker(chain: str) -> None:
    from web3 import AsyncWeb3

    if chain.lower() == "all":
        chain_names = list(CHAIN_MAP.keys())
    else:
        chain_names = [chain.lower()]

    providers, _ = await _get_providers(chain_names)

    table = Table(title="Gas Prices")
    table.add_column("Chain", style="cyan")
    table.add_column("Gas Price (gwei)", style="green", justify="right")
    table.add_column("Est. Transfer Cost", style="yellow", justify="right")
    table.add_column("Block", style="dim", justify="right")

    for chain_name in chain_names:
        chain_id = CHAIN_MAP.get(chain_name)
        if not chain_id:
            continue
        try:
            provider = providers.get(chain_id)
            gas_price_wei = await provider.get_gas_price()
            gas_gwei = float(AsyncWeb3.from_wei(gas_price_wei, "gwei"))
            block = await provider.get_block_number()

            # Estimate simple ETH transfer cost (21000 gas)
            transfer_cost_wei = gas_price_wei * 21000
            transfer_cost_eth = float(AsyncWeb3.from_wei(transfer_cost_wei, "ether"))

            # Color code gas price
            if gas_gwei < 10:
                price_str = f"[green]{gas_gwei:,.2f}[/green]"
            elif gas_gwei < 50:
                price_str = f"[yellow]{gas_gwei:,.2f}[/yellow]"
            else:
                price_str = f"[red]{gas_gwei:,.2f}[/red]"

            table.add_row(
                chain_name.capitalize(),
                price_str,
                f"{transfer_cost_eth:.6f} ETH",
                f"{block:,}",
            )
        except Exception as e:
            table.add_row(chain_name.capitalize(), f"[red]Error[/red]", str(e), "")

    console.print(table)
    await providers.close_all()


# ── Transaction History ────────────────────────────────────────────────

tx_app = typer.Typer(help="Transaction history")
app.add_typer(tx_app, name="tx")


@tx_app.command("history")
def tx_history(
    wallet_name: str = typer.Argument(..., help="Wallet name"),
    limit: int = typer.Option(20, "--limit", "-n", help="Number of transactions"),
) -> None:
    """Show transaction history from the local audit log."""
    asyncio.run(_tx_history(wallet_name, limit))


async def _tx_history(wallet_name: str, limit: int) -> None:
    from wallet.manager import WalletManager
    from memory.store import AsyncStore

    mgr = WalletManager()
    try:
        address = mgr.load_wallet_address(wallet_name)
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        return

    store = AsyncStore(settings.database_url)
    await store.init_db()

    # Check transaction log
    txns = await store.get_transactions(address, limit=limit)

    if not txns:
        # Fallback: check audit log
        audit_entries = await store.get_audit_log(address, limit=limit, action="tx_sent")
        if not audit_entries:
            console.print(f"[dim]No transactions found for wallet '{wallet_name}'.[/dim]")
            console.print(
                "[dim]Transaction history is recorded when you use the agent or send commands.[/dim]"
            )
            await store.close()
            return

        table = Table(title=f"Transaction History — {wallet_name}")
        table.add_column("Time", style="dim")
        table.add_column("Action", style="cyan")
        table.add_column("Details", style="green")
        table.add_column("Outcome", style="yellow")
        for entry in audit_entries:
            details = entry.details_json
            table.add_row(
                entry.created_at.strftime("%Y-%m-%d %H:%M"),
                entry.action,
                details.get("description", str(details)[:60]),
                entry.outcome,
            )
        console.print(table)
        await store.close()
        return

    table = Table(title=f"Transaction History — {wallet_name} ({address[:8]}...{address[-6:]})")
    table.add_column("Time", style="dim")
    table.add_column("Chain", style="cyan")
    table.add_column("To", style="white")
    table.add_column("Value", style="green", justify="right")
    table.add_column("Status", justify="center")
    table.add_column("TX Hash", style="dim")

    for tx in txns:
        chain_name = CHAIN_NAMES.get(tx.chain_id, str(tx.chain_id))
        status = "[green]OK[/green]" if tx.status == 1 else "[red]FAIL[/red]"
        to_short = f"{tx.to_address[:8]}...{tx.to_address[-6:]}" if tx.to_address else ""
        tx_short = f"{tx.tx_hash[:10]}..." if tx.tx_hash else ""

        value_str = tx.description or f"{tx.value_wei} wei"
        if tx.usd_value > 0:
            value_str = f"${tx.usd_value:.2f}"

        table.add_row(
            tx.created_at.strftime("%Y-%m-%d %H:%M"),
            chain_name.capitalize(),
            to_short,
            value_str,
            status,
            tx_short,
        )

    console.print(table)
    await store.close()


@tx_app.command("lookup")
def tx_lookup(
    tx_hash: str = typer.Argument(..., help="Transaction hash to look up"),
    chain: str = typer.Option("ethereum", "--chain", "-c", help="Chain to search"),
) -> None:
    """Look up a transaction on-chain by hash."""
    asyncio.run(_tx_lookup(tx_hash, chain))


async def _tx_lookup(tx_hash: str, chain: str) -> None:
    from web3 import AsyncWeb3

    chain_id = _resolve_chain(chain)
    chain_name = CHAIN_NAMES.get(chain_id, chain)

    providers, chains_cfg = await _get_providers([chain_name])
    provider = providers.get(chain_id)

    try:
        receipt = await provider.call("eth.get_transaction_receipt", tx_hash)
        tx = await provider.call("eth.get_transaction", tx_hash)

        status = "[green]Success[/green]" if receipt["status"] == 1 else "[red]Reverted[/red]"
        value_eth = float(AsyncWeb3.from_wei(tx["value"], "ether"))

        explorer = chains_cfg.get(chain_name)
        explorer_url = f"{explorer.explorer}/tx/{tx_hash}" if explorer else ""

        table = Table(title=f"Transaction Details")
        table.add_column("Field", style="cyan")
        table.add_column("Value", style="green")
        table.add_row("TX Hash", tx_hash)
        table.add_row("Status", status)
        table.add_row("Chain", f"{chain_name.capitalize()} ({chain_id})")
        table.add_row("Block", f"{receipt['blockNumber']:,}")
        table.add_row("From", str(tx.get("from", "")))
        table.add_row("To", str(tx.get("to", "")))
        table.add_row("Value", f"{value_eth:.6f} ETH")
        table.add_row("Gas Used", f"{receipt['gasUsed']:,}")
        gas_price = tx.get("gasPrice") or tx.get("maxFeePerGas", 0)
        if gas_price:
            gas_gwei = float(AsyncWeb3.from_wei(gas_price, "gwei"))
            table.add_row("Gas Price", f"{gas_gwei:.2f} gwei")
            fee_eth = float(AsyncWeb3.from_wei(receipt["gasUsed"] * gas_price, "ether"))
            table.add_row("TX Fee", f"{fee_eth:.6f} ETH")
        if explorer_url:
            table.add_row("Explorer", explorer_url)

        console.print(table)

    except Exception as e:
        console.print(f"[red]Transaction not found or error: {e}[/red]")

    await providers.close_all()


# ── Agent Commands ─────────────────────────────────────────────────────

agent_app = typer.Typer(help="Agent management")
app.add_typer(agent_app, name="agent")


@agent_app.command("start")
def agent_start(
    config_name: str = typer.Option("default", "--config", "-c", help="Agent config name"),
    wallet_name: str = typer.Option("default", "--wallet", "-w", help="Wallet to use"),
    password: str = typer.Option("", "--password", "-p", help="Wallet password"),
    once: bool = typer.Option(False, "--once", help="Run a single cycle then exit"),
) -> None:
    """Start an agent."""
    asyncio.run(_start_agent(config_name, wallet_name, password, once))


async def _start_agent(config_name: str, wallet_name: str, password: str, once: bool) -> None:
    """Async agent startup."""
    from chain.provider import MultiChainProvider
    from chain.client import ChainClient
    from chain.transaction import NonceManager
    from core.agent import Agent, AgentRuntime
    from core.brain import Brain
    from memory.store import AsyncStore
    from memory.portfolio import PortfolioTracker
    from safety.audit import AuditLogger
    from safety.approval import ApprovalManager
    from safety.guardian import Guardian
    from safety.limits import SpendingLimitChecker, SpendingLimits
    from safety.rules import RuleEngine, MaxValueRule
    from wallet.manager import WalletManager
    from wallet.signer import TransactionSigner

    # Import tools to register them
    import tools.blockchain_tools  # noqa: F401
    import tools.wallet_tools  # noqa: F401
    import tools.defi_tools  # noqa: F401
    import tools.portfolio_tools  # noqa: F401
    import tools.memory_tools  # noqa: F401
    import tools.transfer_tools  # noqa: F401

    pw = password or settings.wallet_password
    if not pw:
        pw = typer.prompt("Enter wallet password", hide_input=True)

    # Load agent config
    agent_configs = settings.get_agent_configs()
    agent_cfg = agent_configs.get(config_name)
    if not agent_cfg:
        console.print(f"[red]Agent config '{config_name}' not found.[/red]")
        return

    # Initialize store
    store = AsyncStore(settings.database_url)
    await store.init_db()

    # Initialize chain providers
    chains = settings.get_chains()
    providers = MultiChainProvider()
    for chain_name in agent_cfg.get("chains", ["base"]):
        if chain_name in chains:
            await providers.add_chain(chains[chain_name])

    # Wallet + Signer
    wallet_mgr = WalletManager()
    signer = TransactionSigner(wallet_mgr, wallet_name, pw)

    # Chain client
    nonce_mgr = NonceManager()
    chain_client = ChainClient(providers, signer, nonce_mgr)

    # Safety
    safety_cfg = agent_cfg.get("safety", {})
    rule_engine = RuleEngine()
    rule_engine.add_rule(MaxValueRule(max_usd=safety_cfg.get("max_tx_value_usd", 100.0)))

    spending_checker = SpendingLimitChecker(
        store,
        SpendingLimits(
            max_tx_usd=safety_cfg.get("max_tx_value_usd", 100.0),
            hourly_usd=safety_cfg.get("hourly_limit_usd", 500.0),
            daily_usd=safety_cfg.get("daily_limit_usd", 1000.0),
        ),
    )
    approval_mgr = ApprovalManager(
        threshold_usd=safety_cfg.get("require_approval_above_usd", 50.0),
        approval_callback=ApprovalManager.cli_approval_callback,
    )
    audit = AuditLogger(store)
    guardian = Guardian(rule_engine, spending_checker, approval_mgr, audit)

    # Portfolio
    portfolio = PortfolioTracker(store)

    # Brain
    brain = Brain(
        api_key=settings.anthropic_api_key,
        model=agent_cfg.get("model", settings.default_model),
    )

    # Runtime
    runtime = AgentRuntime(
        signer=signer,
        chain_client=chain_client,
        store=store,
        guardian=guardian,
        audit=audit,
        portfolio=portfolio,
        settings=settings,
    )

    # Agent
    default_chain = chains.get(agent_cfg.get("default_chain", "base"))
    agent = Agent(
        agent_id=str(uuid.uuid4()),
        name=agent_cfg.get("name", "CryptoAgent"),
        brain=brain,
        runtime=runtime,
        system_prompt=agent_cfg.get("system_prompt", ""),
        chain_id=default_chain.chain_id if default_chain else 8453,
        cycle_interval=agent_cfg.get("cycle_interval_seconds", 30),
        max_tool_calls_per_cycle=agent_cfg.get("max_tool_calls_per_cycle", 10),
    )

    console.print(f"\n[green]Agent '{agent.context.agent_name}' starting...[/green]")
    console.print(f"  Wallet:  {signer.address}")
    console.print(f"  Chain:   {agent_cfg.get('default_chain', 'base')}")
    console.print(f"  Model:   {agent_cfg.get('model', settings.default_model)}")
    console.print()

    if once:
        response = await agent.prompt(
            "Check your current portfolio status and report any observations."
        )
        console.print(f"[cyan]Agent response:[/cyan] {response}")
    else:
        try:
            await agent.start()
        except KeyboardInterrupt:
            agent.stop()
            console.print("\n[yellow]Agent stopped.[/yellow]")

    await store.close()


@agent_app.command("status")
def agent_status() -> None:
    """Show agent status."""
    console.print("[dim]No agents currently tracked. Start an agent first.[/dim]")


# ── Top-Level Commands ─────────────────────────────────────────────────


@app.command("info")
def info() -> None:
    """Show project info and configuration."""
    table = Table(title="CryptoAgent AI")
    table.add_column("Setting", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Database", settings.database_url)
    table.add_row("Log Level", settings.log_level)
    table.add_row("Default Model", settings.default_model)
    table.add_row("Max TX Value", f"${settings.max_tx_value_usd:.2f}")
    table.add_row("Daily Limit", f"${settings.daily_spending_limit_usd:.2f}")
    table.add_row("API Key Set", "Yes" if settings.anthropic_api_key else "No")

    chains = settings.get_chains()
    table.add_row("Chains", ", ".join(chains.keys()))
    console.print(table)


if __name__ == "__main__":
    app()
