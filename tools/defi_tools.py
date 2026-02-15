"""DeFi tools — swap tokens, supply/borrow on Aave, get quotes."""

from __future__ import annotations

from core.tool_registry import tool
from core.types import TransactionRequest
from safety.slippage import compute_min_output


@tool(
    name="get_swap_quote",
    description="Get a price quote for swapping tokens on Uniswap V3.",
    read_only=True,
)
async def get_swap_quote(
    chain_id: int,
    token_in: str,
    token_out: str,
    amount_in: str,
    fee_tier: int = 3000,
) -> str:
    """Get a swap quote.

    chain_id: Chain ID
    token_in: Input token address
    token_out: Output token address
    amount_in: Amount to swap (in raw token units, as string)
    fee_tier: Pool fee tier (500=0.05%, 3000=0.3%, 10000=1%)
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    uniswap = rt.settings.get_protocols().get("uniswap_v3")
    # For now, use protocol registry via runtime
    # In production, this would be injected
    from protocols.uniswap import UniswapV3Protocol
    # Use a simplified approach - just return the quote call structure
    return f"Quote request: swap {amount_in} of {token_in} -> {token_out} on chain {chain_id}, fee={fee_tier}bps. Use swap_tokens to execute."


@tool(
    name="swap_tokens",
    description="Swap tokens via Uniswap V3. Requires token approval first.",
    read_only=False,
)
async def swap_tokens(
    chain_id: int,
    token_in: str,
    token_out: str,
    amount_in: str,
    max_slippage_bps: int = 100,
    fee_tier: int = 3000,
) -> str:
    """Swap tokens on Uniswap V3.

    chain_id: Chain ID
    token_in: Input token address
    token_out: Output token address
    amount_in: Amount to swap in raw token units
    max_slippage_bps: Maximum slippage in basis points (100 = 1%)
    fee_tier: Uniswap pool fee tier
    """
    from core.agent import _get_runtime
    rt = _get_runtime()

    amount = int(amount_in)
    # In a full implementation, this would:
    # 1. Get a quote
    # 2. Compute min output with slippage
    # 3. Check/set approval
    # 4. Build and send the swap transaction
    min_out = compute_min_output(amount, max_slippage_bps)

    return (
        f"Swap prepared: {amount} of {token_in} -> {token_out} on chain {chain_id}, "
        f"min output: {min_out}, fee tier: {fee_tier}"
    )


@tool(
    name="aave_supply",
    description="Supply tokens to Aave V3 to earn interest.",
    read_only=False,
)
async def aave_supply(chain_id: int, token_address: str, amount: str) -> str:
    """Supply tokens to Aave V3.

    chain_id: Chain ID
    token_address: Token to supply
    amount: Amount in raw token units
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    return f"Aave supply prepared: {amount} of {token_address} on chain {chain_id}"


@tool(
    name="aave_borrow",
    description="Borrow tokens from Aave V3 against supplied collateral.",
    read_only=False,
)
async def aave_borrow(chain_id: int, token_address: str, amount: str, rate_mode: int = 2) -> str:
    """Borrow from Aave V3.

    chain_id: Chain ID
    token_address: Token to borrow
    amount: Amount in raw token units
    rate_mode: Interest rate mode (1=stable, 2=variable)
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    mode = "variable" if rate_mode == 2 else "stable"
    return f"Aave borrow prepared: {amount} of {token_address} ({mode}) on chain {chain_id}"


@tool(
    name="aave_health_factor",
    description="Get the current Aave V3 health factor for the agent's wallet.",
    read_only=True,
)
async def aave_health_factor(chain_id: int) -> str:
    """Get Aave health factor.

    chain_id: Chain ID
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    return f"Aave health factor query for chain {chain_id}. Health factor > 1.0 means safe from liquidation."
