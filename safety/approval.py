"""Human-in-the-loop approval for high-value transactions."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Awaitable

import structlog

from core.exceptions import HumanApprovalRequiredError

logger = structlog.get_logger(__name__)


class ApprovalManager:
    """Manages human approval flow for transactions above threshold.

    In CLI mode, prompts via stdin. Can be extended with webhook/Telegram/etc.
    """

    def __init__(
        self,
        threshold_usd: float = 50.0,
        auto_approve: bool = False,
        approval_callback: Callable[[str, float, dict[str, Any]], Awaitable[bool]] | None = None,
    ) -> None:
        self._threshold = threshold_usd
        self._auto_approve = auto_approve
        self._callback = approval_callback
        self._pending: dict[str, asyncio.Future[bool]] = {}

    def needs_approval(self, usd_value: float) -> bool:
        """Check if a transaction value requires human approval."""
        if self._auto_approve:
            return False
        return usd_value >= self._threshold

    async def request_approval(
        self,
        description: str,
        usd_value: float,
        details: dict[str, Any] | None = None,
    ) -> bool:
        """Request human approval for a transaction.

        Returns True if approved, False if rejected.
        If no callback is set, raises HumanApprovalRequiredError.
        """
        details = details or {}

        logger.warning(
            "approval_requested",
            description=description,
            usd_value=usd_value,
            details=details,
        )

        if self._callback:
            try:
                return await self._callback(description, usd_value, details)
            except Exception as e:
                logger.error("approval_callback_failed", error=str(e))
                return False

        # Default: raise and let the agent loop handle it
        raise HumanApprovalRequiredError(description, usd_value)

    async def cli_approval_callback(
        self, description: str, usd_value: float, details: dict[str, Any]
    ) -> bool:
        """Interactive CLI approval prompt."""
        print(f"\n{'='*60}")
        print("APPROVAL REQUIRED")
        print(f"{'='*60}")
        print(f"Action: {description}")
        print(f"Value:  ${usd_value:.2f}")
        if details:
            for k, v in details.items():
                print(f"  {k}: {v}")
        print(f"{'='*60}")

        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None, lambda: input("Approve? [y/N]: ").strip().lower()
        )
        approved = response in ("y", "yes")

        logger.info("approval_response", approved=approved, description=description)
        return approved
