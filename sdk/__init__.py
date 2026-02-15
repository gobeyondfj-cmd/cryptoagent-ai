"""Python SDK — programmatic interface for wallet and chain operations."""

from __future__ import annotations

import asyncio
from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.client import ChainClient
from chain.constants import ERC20_ABI
from chain.provider import MultiChainProvider
from chain.transaction import NonceManager
from config.settings import ChainConfig, Settings, settings
from core.exceptions import (
    AgentError,
    InsufficientFundsError,
    TransactionError,
    WalletNotFoundError,
)
from core.types import TransactionReceipt, TransactionRequest
from wallet.manager import WalletManager
from wallet.signer import TransactionSigner

logger = structlog.get_logger(__name__)

# Chain name → chain ID mapping
CHAIN_MAP: dict[str, int] = {
    "ethereum": 1,
    "base": 8453,
    "arbitrum": 42161,
    "polygon": 137,
}


class CryptoAgent:
    """High-level async SDK for wallet and chain operations.

    Usage::

        async with CryptoAgent("my-wallet", password="pw", chains=["base"]) as agent:
            bal = await agent.get_balance("base")
            receipt = await agent.send_eth("0x...", 0.01, chain="base")
    """

    def __init__(
        self,
        wallet_name: str,
        password: str | None = None,
        chains: list[str] | None = None,
        keystore_dir: str | None = None,
    ) -> None:
        self._wallet_name = wallet_name
        self._password = password or settings.wallet_password
        self._chain_names = chains or ["base"]
        self._keystore_dir = keystore_dir
        self._settings = settings

        # Initialized in __aenter__
        self._wallet_mgr: WalletManager | None = None
        self._signer: TransactionSigner | None = None
        self._providers: MultiChainProvider | None = None
        self._nonce_mgr: NonceManager | None = None
        self._client: ChainClient | None = None
        self._chain_configs: dict[str, ChainConfig] = {}
        self._initialized = False

    async def __aenter__(self) -> CryptoAgent:
        await self._initialize()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    async def _initialize(self) -> None:
        """Wire up wallet, providers, and chain client."""
        from pathlib import Path

        kw = {}
        if self._keystore_dir:
            kw["keystore_dir"] = Path(self._keystore_dir)
        self._wallet_mgr = WalletManager(**kw)

        if not self._password:
            raise AgentError("Wallet password is required (pass password= or set WALLET_PASSWORD)")

        self._signer = TransactionSigner(self._wallet_mgr, self._wallet_name, self._password)

        # Initialize chain providers
        all_chains = self._settings.get_chains()
        self._providers = MultiChainProvider()
        for name in self._chain_names:
            if name in all_chains:
                self._chain_configs[name] = all_chains[name]
                await self._providers.add_chain(all_chains[name])
            elif name.isdigit():
                # Try to find by chain ID
                cid = int(name)
                for cfg_name, cfg in all_chains.items():
                    if cfg.chain_id == cid:
                        self._chain_configs[cfg_name] = cfg
                        await self._providers.add_chain(cfg)
                        break

        self._nonce_mgr = NonceManager()
        self._client = ChainClient(self._providers, self._signer, self._nonce_mgr)
        self._initialized = True
        logger.info("sdk_initialized", wallet=self._wallet_name, chains=self._chain_names)

    def _ensure_init(self) -> None:
        if not self._initialized:
            raise AgentError("CryptoAgent not initialized — use 'async with CryptoAgent(...) as agent:'")

    def _resolve_chain_id(self, chain: str | int) -> int:
        """Resolve chain name or ID to numeric chain ID."""
        if isinstance(chain, int):
            return chain
        chain_lower = chain.lower()
        if chain_lower in CHAIN_MAP:
            return CHAIN_MAP[chain_lower]
        if chain_lower.isdigit():
            return int(chain_lower)
        raise AgentError(f"Unknown chain: {chain}. Use: ethereum, base, arbitrum, polygon")

    def _get_chain_config(self, chain: str | int) -> ChainConfig | None:
        """Get chain config by name or ID."""
        if isinstance(chain, int):
            for cfg in self._chain_configs.values():
                if cfg.chain_id == chain:
                    return cfg
            return None
        return self._chain_configs.get(chain.lower())

    # ── Properties ────────────────────────────────────────────────────

    @property
    def address(self) -> str:
        """The wallet's Ethereum address."""
        self._ensure_init()
        return self._signer.address

    @property
    def wallet_name(self) -> str:
        return self._wallet_name

    # ── Read Operations ───────────────────────────────────────────────

    async def get_balance(self, chain: str | int = "base") -> float:
        """Get native token balance in human-readable units (ETH/MATIC)."""
        self._ensure_init()
        chain_id = self._resolve_chain_id(chain)
        balance_wei = await self._client.get_eth_balance(chain_id)
        return float(AsyncWeb3.from_wei(balance_wei, "ether"))

    async def get_token_balance(self, chain: str | int, token: str) -> float:
        """Get ERC-20 token balance by symbol or address.

        Args:
            chain: Chain name or ID.
            token: Token symbol (e.g. "USDC") or contract address.
        """
        self._ensure_init()
        chain_id = self._resolve_chain_id(chain)
        token_address = self._resolve_token(chain, token)
        raw = await self._client.get_token_balance(chain_id, token_address)
        info = await self._client.get_token_info(chain_id, token_address)
        return raw / (10 ** info.decimals)

    async def get_gas_price(self, chain: str | int = "base") -> float:
        """Get current gas price in gwei."""
        self._ensure_init()
        chain_id = self._resolve_chain_id(chain)
        price_wei = await self._client.get_gas_price(chain_id)
        return float(AsyncWeb3.from_wei(price_wei, "gwei"))

    async def get_all_balances(self) -> dict[str, float]:
        """Get native balances across all configured chains."""
        self._ensure_init()
        result: dict[str, float] = {}
        for name, cfg in self._chain_configs.items():
            try:
                balance_wei = await self._client.get_eth_balance(cfg.chain_id)
                result[name] = float(AsyncWeb3.from_wei(balance_wei, "ether"))
            except Exception as e:
                logger.warning("balance_fetch_failed", chain=name, error=str(e))
                result[name] = -1.0
        return result

    # ── Write Operations ──────────────────────────────────────────────

    async def send_eth(
        self,
        to: str,
        amount: float,
        chain: str | int = "base",
    ) -> TransactionReceipt:
        """Send native ETH/MATIC.

        Args:
            to: Recipient address.
            amount: Amount in ETH (human-readable, e.g. 0.01).
            chain: Chain name or ID.
        """
        self._ensure_init()
        chain_id = self._resolve_chain_id(chain)
        value_wei = AsyncWeb3.to_wei(amount, "ether")
        return await self._client.send_eth(
            chain_id, to, value_wei, f"SDK send {amount} ETH to {to}"
        )

    async def send_token(
        self,
        to: str,
        token: str,
        amount: float,
        chain: str | int = "base",
    ) -> TransactionReceipt:
        """Send ERC-20 tokens.

        Args:
            to: Recipient address.
            token: Token symbol (e.g. "USDC") or contract address.
            amount: Amount in human-readable units (e.g. 10.0 USDC).
            chain: Chain name or ID.
        """
        self._ensure_init()
        chain_id = self._resolve_chain_id(chain)
        token_address = self._resolve_token(chain, token)

        provider = self._providers.get(chain_id)
        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )
        decimals = await contract.functions.decimals().call()
        raw_amount = int(amount * (10 ** decimals))

        data = contract.functions.transfer(
            AsyncWeb3.to_checksum_address(to), raw_amount
        )._encode_transaction_data()
        calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data

        request = TransactionRequest(
            chain_id=chain_id,
            to=token_address,
            data=calldata,
            description=f"SDK send {amount} {token} to {to}",
        )
        return await self._client.send_transaction(request)

    async def send_to_agent(
        self,
        wallet_name: str,
        amount: float,
        chain: str | int = "base",
        token: str | None = None,
    ) -> TransactionReceipt:
        """Send ETH or tokens to another agent/wallet by name.

        Args:
            wallet_name: Target wallet name in the keystore.
            amount: Amount to send.
            chain: Chain name or ID.
            token: Optional token symbol. If None, sends native ETH.
        """
        self._ensure_init()
        to_address = self._wallet_mgr.load_wallet_address(wallet_name)
        if token:
            return await self.send_token(to_address, token, amount, chain)
        return await self.send_eth(to_address, amount, chain)

    async def batch_send_eth(
        self,
        recipients: dict[str, float],
        chain: str | int = "base",
    ) -> list[TransactionReceipt | Exception]:
        """Send ETH to multiple recipients sequentially.

        Args:
            recipients: Mapping of address → amount in ETH.
            chain: Chain name or ID.

        Returns:
            List of receipts or exceptions, one per recipient.
        """
        self._ensure_init()
        from sdk.batch import batch_transfer_eth

        chain_id = self._resolve_chain_id(chain)
        return await batch_transfer_eth(self._client, chain_id, recipients)

    async def batch_send_token(
        self,
        recipients: dict[str, float],
        token: str,
        chain: str | int = "base",
    ) -> list[TransactionReceipt | Exception]:
        """Send tokens to multiple recipients sequentially.

        Args:
            recipients: Mapping of address → amount in human-readable units.
            token: Token symbol or contract address.
            chain: Chain name or ID.

        Returns:
            List of receipts or exceptions, one per recipient.
        """
        self._ensure_init()
        from sdk.batch import batch_transfer_token

        chain_id = self._resolve_chain_id(chain)
        token_address = self._resolve_token(chain, token)

        # Fetch decimals
        provider = self._providers.get(chain_id)
        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )
        decimals = await contract.functions.decimals().call()

        return await batch_transfer_token(
            self._client, chain_id, token_address, decimals, recipients
        )

    async def approve_token(
        self,
        token: str,
        spender: str,
        chain: str | int = "base",
        amount: int | None = None,
    ) -> TransactionReceipt:
        """Approve an ERC-20 token for spending.

        Args:
            token: Token symbol or contract address.
            spender: Spender address.
            chain: Chain name or ID.
            amount: Raw approval amount (defaults to max uint256).
        """
        self._ensure_init()
        chain_id = self._resolve_chain_id(chain)
        token_address = self._resolve_token(chain, token)
        return await self._client.approve_token(chain_id, token_address, spender, amount)

    # ── AI Prompt ─────────────────────────────────────────────────────

    async def prompt(self, message: str) -> str:
        """Send a single-shot prompt to Claude with agent tools.

        Requires ANTHROPIC_API_KEY to be set.
        """
        self._ensure_init()
        api_key = self._settings.anthropic_api_key
        if not api_key:
            raise AgentError("ANTHROPIC_API_KEY not set — required for prompt()")

        # Lazy imports to avoid loading AI deps when not needed
        from core.brain import Brain
        from core.agent import Agent, AgentRuntime, _runtime_var
        from core.types import AgentContext

        # Register tools if not already loaded
        import tools.blockchain_tools  # noqa: F401
        import tools.wallet_tools  # noqa: F401
        import tools.defi_tools  # noqa: F401
        import tools.portfolio_tools  # noqa: F401
        import tools.memory_tools  # noqa: F401
        import tools.transfer_tools  # noqa: F401

        # We need a minimal store + safety stack for runtime
        from memory.store import AsyncStore
        from memory.portfolio import PortfolioTracker
        from safety.audit import AuditLogger
        from safety.approval import ApprovalManager
        from safety.guardian import Guardian
        from safety.limits import SpendingLimitChecker, SpendingLimits
        from safety.rules import RuleEngine, MaxValueRule

        store = AsyncStore(self._settings.database_url)
        await store.init_db()

        rule_engine = RuleEngine()
        rule_engine.add_rule(MaxValueRule(max_usd=self._settings.max_tx_value_usd))
        spending_checker = SpendingLimitChecker(
            store,
            SpendingLimits(
                max_tx_usd=self._settings.max_tx_value_usd,
                hourly_usd=500.0,
                daily_usd=self._settings.daily_spending_limit_usd,
            ),
        )
        approval_mgr = ApprovalManager(
            threshold_usd=self._settings.require_human_approval_above_usd,
        )
        audit = AuditLogger(store)
        guardian = Guardian(rule_engine, spending_checker, approval_mgr, audit)
        portfolio = PortfolioTracker(store)

        runtime = AgentRuntime(
            signer=self._signer,
            chain_client=self._client,
            store=store,
            guardian=guardian,
            audit=audit,
            portfolio=portfolio,
            settings=self._settings,
        )

        brain = Brain(api_key=api_key, model=self._settings.default_model)

        # Determine default chain
        default_chain_id = 8453
        if self._chain_configs:
            first = next(iter(self._chain_configs.values()))
            default_chain_id = first.chain_id

        import uuid
        agent = Agent(
            agent_id=str(uuid.uuid4()),
            name=f"sdk-{self._wallet_name}",
            brain=brain,
            runtime=runtime,
            system_prompt="You are a helpful crypto agent. Answer questions and execute transactions as requested.",
            chain_id=default_chain_id,
        )

        try:
            return await agent.prompt(message)
        finally:
            await store.close()

    # ── Cleanup ───────────────────────────────────────────────────────

    async def close(self) -> None:
        """Shut down providers and release resources."""
        if self._providers:
            await self._providers.close_all()
        self._initialized = False
        logger.info("sdk_closed", wallet=self._wallet_name)

    # ── Internal Helpers ──────────────────────────────────────────────

    def _resolve_token(self, chain: str | int, token: str) -> str:
        """Resolve a token symbol to its contract address on the given chain.

        If `token` looks like an address (starts with 0x), return it as-is.
        Otherwise, look up the symbol in the chain config's token map.
        """
        if token.startswith("0x") and len(token) == 42:
            return token

        cfg = self._get_chain_config(chain)
        if cfg and cfg.tokens:
            token_upper = token.upper()
            if token_upper in cfg.tokens:
                return cfg.tokens[token_upper]

        raise AgentError(
            f"Token '{token}' not found on chain '{chain}'. "
            f"Pass a contract address or configure the token in chains.yaml."
        )
