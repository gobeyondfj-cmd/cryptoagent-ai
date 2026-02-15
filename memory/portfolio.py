"""Portfolio tracker — aggregates token balances with USD valuation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import structlog

from core.types import TokenBalance
from memory.models import PortfolioSnapshot
from memory.store import AsyncStore

logger = structlog.get_logger(__name__)


@dataclass
class PortfolioSummary:
    """Aggregated portfolio view."""

    agent_id: str
    chain_id: int
    balances: list[TokenBalance] = field(default_factory=list)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def total_usd(self) -> float:
        return sum(b.usd_value for b in self.balances)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "chain_id": self.chain_id,
            "total_usd": round(self.total_usd, 2),
            "tokens": [
                {
                    "symbol": b.token.symbol,
                    "balance": round(b.balance, 8),
                    "usd_value": round(b.usd_value, 2),
                    "address": b.token.address,
                }
                for b in self.balances
            ],
            "timestamp": self.timestamp.isoformat(),
        }


class PortfolioTracker:
    """Tracks and persists portfolio snapshots."""

    def __init__(self, store: AsyncStore) -> None:
        self._store = store

    async def save_snapshot(self, summary: PortfolioSummary) -> None:
        """Persist a portfolio snapshot."""
        snapshot = PortfolioSnapshot(
            agent_id=summary.agent_id,
            chain_id=summary.chain_id,
            total_usd_value=summary.total_usd,
            balances_json=summary.to_dict(),
        )
        await self._store.save_snapshot(snapshot)
        logger.info(
            "portfolio_snapshot_saved",
            agent_id=summary.agent_id,
            chain_id=summary.chain_id,
            total_usd=round(summary.total_usd, 2),
        )

    async def get_latest(self, agent_id: str, chain_id: int | None = None) -> dict[str, Any] | None:
        """Get the most recent portfolio snapshot."""
        snap = await self._store.get_latest_snapshot(agent_id, chain_id)
        if snap is None:
            return None
        return snap.balances_json

    async def get_pnl(self, agent_id: str, chain_id: int | None = None) -> dict[str, float]:
        """Compare latest snapshot to previous for basic PnL."""
        # This is a simplified PnL — production would use more snapshots
        snap = await self._store.get_latest_snapshot(agent_id, chain_id)
        if snap is None:
            return {"current_usd": 0.0, "pnl_usd": 0.0, "pnl_pct": 0.0}
        return {
            "current_usd": snap.total_usd_value,
            "pnl_usd": 0.0,  # Requires historical comparison
            "pnl_pct": 0.0,
        }
