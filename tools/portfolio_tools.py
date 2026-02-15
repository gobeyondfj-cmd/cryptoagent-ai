"""Portfolio tools — view portfolio, check PnL."""

from __future__ import annotations

from core.tool_registry import tool


@tool(
    name="get_portfolio",
    description="Get the agent's current portfolio summary with USD valuations.",
    read_only=True,
)
async def get_portfolio(chain_id: int = 0) -> str:
    """Get current portfolio.

    chain_id: Chain ID (0 for all chains)
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    portfolio = await rt.portfolio.get_latest(
        rt.signer.address,
        chain_id if chain_id > 0 else None,
    )
    if portfolio:
        return f"Portfolio: {portfolio}"
    return "No portfolio data available yet. Run a balance check first."


@tool(
    name="get_pnl",
    description="Get profit/loss summary for the agent's portfolio.",
    read_only=True,
)
async def get_pnl(chain_id: int = 0) -> str:
    """Get portfolio PnL.

    chain_id: Chain ID (0 for all chains)
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    pnl = await rt.portfolio.get_pnl(
        rt.signer.address,
        chain_id if chain_id > 0 else None,
    )
    return f"PnL: current=${pnl['current_usd']:.2f}, pnl=${pnl['pnl_usd']:.2f} ({pnl['pnl_pct']:.1f}%)"
