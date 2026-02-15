"""Blockchain read tools — balances, gas prices, block numbers."""

from __future__ import annotations

from typing import Any

from web3 import AsyncWeb3

from core.tool_registry import tool

# These tools receive a chain_client via the agent context.
# The tool functions accept a context object injected at runtime.


@tool(
    name="get_balance",
    description="Get the native token (ETH/MATIC) balance of an address on a specific chain.",
    read_only=True,
)
async def get_balance(chain_id: int, address: str = "") -> str:
    """Get native token balance.

    chain_id: Chain ID (1=Ethereum, 8453=Base, 42161=Arbitrum, 137=Polygon)
    address: Wallet address (defaults to agent's wallet)
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    addr = address or rt.signer.address
    balance_wei = await rt.chain_client.get_eth_balance(chain_id, addr)
    balance_eth = AsyncWeb3.from_wei(balance_wei, "ether")
    return f"Balance: {balance_eth} ETH (chain {chain_id})"


@tool(
    name="get_token_balance",
    description="Get an ERC-20 token balance for an address.",
    read_only=True,
)
async def get_token_balance(chain_id: int, token_address: str, address: str = "") -> str:
    """Get ERC-20 token balance.

    chain_id: Chain ID
    token_address: Token contract address
    address: Wallet address (defaults to agent's wallet)
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    addr = address or rt.signer.address
    balance = await rt.chain_client.get_token_balance(chain_id, token_address, addr)
    try:
        info = await rt.chain_client.get_token_info(chain_id, token_address)
        human = balance / (10 ** info.decimals)
        return f"Balance: {human} {info.symbol} (chain {chain_id})"
    except Exception:
        return f"Balance: {balance} raw units (chain {chain_id})"


@tool(
    name="get_gas_price",
    description="Get the current gas price on a chain in gwei.",
    read_only=True,
)
async def get_gas_price(chain_id: int) -> str:
    """Get current gas price.

    chain_id: Chain ID
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    price_wei = await rt.chain_client.get_gas_price(chain_id)
    price_gwei = AsyncWeb3.from_wei(price_wei, "gwei")
    return f"Gas price: {price_gwei} gwei (chain {chain_id})"


@tool(
    name="get_block_number",
    description="Get the latest block number on a chain.",
    read_only=True,
)
async def get_block_number(chain_id: int) -> str:
    """Get latest block number.

    chain_id: Chain ID
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    block = await rt.chain_client.get_block_number(chain_id)
    return f"Latest block: {block} (chain {chain_id})"
