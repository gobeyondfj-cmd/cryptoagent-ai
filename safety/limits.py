"""Spending limit enforcement — per-tx, hourly, daily USD caps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import structlog

from core.exceptions import SpendingLimitExceededError
from memory.store import AsyncStore

logger = structlog.get_logger(__name__)


@dataclass
class SpendingLimits:
    """Configurable spending limits."""

    max_tx_usd: float = 100.0
    hourly_usd: float = 500.0
    daily_usd: float = 1000.0


class SpendingLimitChecker:
    """Enforces per-transaction, hourly, and daily USD spending limits."""

    def __init__(self, store: AsyncStore, limits: SpendingLimits) -> None:
        self._store = store
        self.limits = limits

    async def check(self, agent_id: str, usd_value: float) -> None:
        """Check all spending limits. Raises if any are exceeded.

        Args:
            agent_id: The agent making the transaction.
            usd_value: USD value of the proposed transaction.

        Raises:
            SpendingLimitExceededError: If any limit would be breached.
        """
        # Per-transaction limit
        if usd_value > self.limits.max_tx_usd:
            raise SpendingLimitExceededError("per_transaction", usd_value, self.limits.max_tx_usd)

        now = datetime.now(timezone.utc)

        # Hourly limit
        hourly_spent = await self._store.get_spending_since(
            agent_id, now - timedelta(hours=1)
        )
        if hourly_spent + usd_value > self.limits.hourly_usd:
            raise SpendingLimitExceededError(
                "hourly", hourly_spent + usd_value, self.limits.hourly_usd
            )

        # Daily limit
        daily_spent = await self._store.get_spending_since(
            agent_id, now - timedelta(days=1)
        )
        if daily_spent + usd_value > self.limits.daily_usd:
            raise SpendingLimitExceededError(
                "daily", daily_spent + usd_value, self.limits.daily_usd
            )

        logger.debug(
            "spending_limits_ok",
            agent_id=agent_id,
            tx_usd=usd_value,
            hourly_spent=hourly_spent,
            daily_spent=daily_spent,
        )
