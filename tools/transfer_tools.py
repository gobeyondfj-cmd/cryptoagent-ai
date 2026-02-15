"""Agent-to-agent transfer and batch send tools for the AI agent."""

from __future__ import annotations

import json

from web3 import AsyncWeb3

from core.tool_registry import tool


@tool(
    name="transfer_to_agent",
    description="Transfer ETH to another agent/wallet by name. Resolves the wallet name to its address and sends native ETH.",
    read_only=False,
)
async def transfer_to_agent(agent_name: str, amount_eth: float, chain_id: int) -> str:
    """Transfer ETH to another agent by wallet name.

    agent_name: Name of the target wallet in the keystore
    amount_eth: Amount to send in ETH (human-readable, e.g. 0.01)
    chain_id: Chain ID (1=Ethereum, 8453=Base, 42161=Arbitrum, 137=Polygon)
    """
    from core.agent import _get_runtime
    from wallet.manager import WalletManager

    rt = _get_runtime()
    mgr = WalletManager()
    to_address = mgr.load_wallet_address(agent_name)
    value_wei = AsyncWeb3.to_wei(amount_eth, "ether")
    receipt = await rt.chain_client.send_eth(
        chain_id, to_address, value_wei, f"Transfer {amount_eth} ETH to agent '{agent_name}'"
    )
    return (
        f"Sent {amount_eth} ETH to agent '{agent_name}' ({to_address}) "
        f"on chain {chain_id}. TX: {receipt.tx_hash}"
    )


@tool(
    name="batch_send",
    description="Send ETH to multiple recipients in one call. Provide a JSON object mapping addresses to ETH amounts.",
    read_only=False,
)
async def batch_send(recipients_json: str, chain_id: int) -> str:
    """Batch-send ETH to multiple addresses.

    recipients_json: JSON string like {"0xAddr1": 0.01, "0xAddr2": 0.02}
    chain_id: Chain ID (1=Ethereum, 8453=Base, 42161=Arbitrum, 137=Polygon)
    """
    from core.agent import _get_runtime

    rt = _get_runtime()
    recipients: dict[str, float] = json.loads(recipients_json)

    successes = 0
    failures = 0
    details: list[str] = []

    for addr, amount in recipients.items():
        try:
            value_wei = AsyncWeb3.to_wei(amount, "ether")
            receipt = await rt.chain_client.send_eth(
                chain_id, addr, value_wei, f"Batch send {amount} ETH to {addr}"
            )
            successes += 1
            details.append(f"  {addr}: {amount} ETH OK (tx {receipt.tx_hash[:12]}...)")
        except Exception as e:
            failures += 1
            details.append(f"  {addr}: {amount} ETH FAILED ({e})")

    summary = f"Batch send on chain {chain_id}: {successes} succeeded, {failures} failed."
    return summary + "\n" + "\n".join(details)


@tool(
    name="check_agent_balance",
    description="Check the native ETH balance of another agent/wallet by name.",
    read_only=True,
)
async def check_agent_balance(agent_name: str, chain_id: int) -> str:
    """Check another agent/wallet's balance.

    agent_name: Name of the wallet in the keystore
    chain_id: Chain ID (1=Ethereum, 8453=Base, 42161=Arbitrum, 137=Polygon)
    """
    from core.agent import _get_runtime
    from wallet.manager import WalletManager

    rt = _get_runtime()
    mgr = WalletManager()
    address = mgr.load_wallet_address(agent_name)
    balance_wei = await rt.chain_client.get_eth_balance(chain_id, address)
    balance_eth = AsyncWeb3.from_wei(balance_wei, "ether")
    return f"Agent '{agent_name}' ({address}) balance: {balance_eth} ETH on chain {chain_id}"
