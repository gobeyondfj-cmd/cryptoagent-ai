"""Pre-execution safety gateway — the final checkpoint before any action."""

from __future__ import annotations

from typing import Any

import structlog

from core.exceptions import SafetyError
from core.types import RiskLevel, TransactionRequest
from safety.approval import ApprovalManager
from safety.audit import AuditLogger
from safety.limits import SpendingLimitChecker
from safety.rules import RuleContext, RuleEngine

logger = structlog.get_logger(__name__)


class Guardian:
    """Central safety gateway that checks all rules before execution.

    Flow:
    1. Rule engine evaluates composable rules (whitelist, balance reserve, etc.)
    2. Spending limit checker validates per-tx, hourly, daily caps
    3. Approval manager prompts human if above threshold
    4. Audit logger records the decision
    """

    def __init__(
        self,
        rule_engine: RuleEngine,
        spending_checker: SpendingLimitChecker,
        approval_manager: ApprovalManager,
        audit_logger: AuditLogger,
    ) -> None:
        self._rules = rule_engine
        self._spending = spending_checker
        self._approval = approval_manager
        self._audit = audit_logger

    async def check_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        chain_id: int = 0,
        estimated_usd_value: float = 0.0,
        wallet_balance_usd: float = 0.0,
        tx_request: TransactionRequest | None = None,
    ) -> bool:
        """Run all safety checks before a tool executes.

        Returns True if the action is allowed. Raises SafetyError if blocked.
        """
        ctx = RuleContext(
            agent_id=agent_id,
            tool_name=tool_name,
            arguments=arguments,
            chain_id=chain_id,
            estimated_usd_value=estimated_usd_value,
            wallet_balance_usd=wallet_balance_usd,
            tx_request=tx_request,
        )

        # 1. Rule engine
        allowed, reason = await self._rules.is_allowed(ctx)
        if not allowed:
            await self._audit.log_safety_block(agent_id, tool_name, reason)
            raise SafetyError(f"Blocked by safety rule: {reason}")

        # 2. Spending limits (only for transactions with USD value)
        if estimated_usd_value > 0:
            try:
                await self._spending.check(agent_id, estimated_usd_value)
            except SafetyError as e:
                await self._audit.log_safety_block(
                    agent_id, tool_name, str(e),
                    details={"usd_value": estimated_usd_value},
                )
                raise

        # 3. Human approval
        if self._approval.needs_approval(estimated_usd_value):
            approved = await self._approval.request_approval(
                description=f"{tool_name}({arguments})",
                usd_value=estimated_usd_value,
                details={"tool": tool_name, "chain_id": chain_id, **arguments},
            )
            if not approved:
                await self._audit.log_safety_block(
                    agent_id, tool_name, "Human rejected",
                    details={"usd_value": estimated_usd_value},
                )
                raise SafetyError("Transaction rejected by human")

        logger.info(
            "guardian_approved",
            agent_id=agent_id,
            tool_name=tool_name,
            usd_value=estimated_usd_value,
        )
        return True

    async def check_read_only(
        self,
        agent_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        """Lighter check for read-only tools — just audit, no spending/approval."""
        await self._audit.log(
            agent_id=agent_id,
            action="tool_call",
            tool_name=tool_name,
            details={"arguments": arguments},
            risk_level="low",
            outcome="allowed",
        )
        return True
