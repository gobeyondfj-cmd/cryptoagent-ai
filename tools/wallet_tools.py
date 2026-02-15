"""Wallet tools — address info, send ETH."""

from __future__ import annotations

from web3 import AsyncWeb3

from core.tool_registry import tool


@tool(
    name="get_address",
    description="Get the agent's wallet address.",
    read_only=True,
)
async def get_address() -> str:
    """Get the current wallet address."""
    from core.agent import _get_runtime
    rt = _get_runtime()
    return f"Wallet address: {rt.signer.address}"


@tool(
    name="send_eth",
    description="Send native ETH/MATIC to an address. Requires safety approval for large amounts.",
    read_only=False,
)
async def send_eth(chain_id: int, to: str, amount_eth: str) -> str:
    """Send native token to an address.

    chain_id: Chain ID to send on
    to: Recipient address
    amount_eth: Amount to send in ETH (e.g. "0.01")
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    value_wei = AsyncWeb3.to_wei(float(amount_eth), "ether")
    receipt = await rt.chain_client.send_eth(
        chain_id=chain_id,
        to=to,
        value_wei=value_wei,
        description=f"Send {amount_eth} ETH to {to}",
    )
    if receipt.success:
        return f"Sent {amount_eth} ETH to {to}. TX: {receipt.tx_hash}"
    return f"Transaction failed. TX: {receipt.tx_hash}"
