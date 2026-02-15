"""Append-only audit log for all agent actions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog

from memory.models import AuditLog
from memory.store import AsyncStore

logger = structlog.get_logger(__name__)


class AuditLogger:
    """Records every agent action in an append-only audit log."""

    def __init__(self, store: AsyncStore) -> None:
        self._store = store

    async def log(
        self,
        agent_id: str,
        action: str,
        tool_name: str = "",
        details: dict[str, Any] | None = None,
        risk_level: str = "low",
        outcome: str = "success",
    ) -> None:
        """Append an entry to the audit log."""
        entry = AuditLog(
            agent_id=agent_id,
            action=action,
            tool_name=tool_name,
            details_json=details or {},
            risk_level=risk_level,
            outcome=outcome,
        )
        await self._store.append_audit(entry)
        logger.info(
            "audit_logged",
            agent_id=agent_id,
            action=action,
            tool_name=tool_name,
            risk_level=risk_level,
            outcome=outcome,
        )

    async def log_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        result: Any = None,
        error: str | None = None,
    ) -> None:
        """Convenience: log a tool call."""
        await self.log(
            agent_id=agent_id,
            action="tool_call",
            tool_name=tool_name,
            details={"arguments": arguments, "result": str(result), "error": error},
            outcome="error" if error else "success",
        )

    async def log_safety_block(
        self,
        agent_id: str,
        tool_name: str,
        reason: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Convenience: log a safety-blocked action."""
        await self.log(
            agent_id=agent_id,
            action="safety_block",
            tool_name=tool_name,
            details={"reason": reason, **(details or {})},
            risk_level="high",
            outcome="blocked",
        )

    async def log_transaction(
        self,
        agent_id: str,
        tx_hash: str,
        chain_id: int,
        description: str,
        usd_value: float = 0.0,
    ) -> None:
        """Convenience: log a sent transaction."""
        await self.log(
            agent_id=agent_id,
            action="tx_sent",
            details={
                "tx_hash": tx_hash,
                "chain_id": chain_id,
                "description": description,
                "usd_value": usd_value,
            },
            risk_level="medium",
            outcome="success",
        )

    async def get_recent(self, agent_id: str, limit: int = 50) -> list[AuditLog]:
        return await self._store.get_audit_log(agent_id, limit=limit)
