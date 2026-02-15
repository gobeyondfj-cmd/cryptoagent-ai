"""Composable rule engine for pre-execution safety checks."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import structlog

from core.types import RiskLevel, TransactionRequest

logger = structlog.get_logger(__name__)


@dataclass
class RuleContext:
    """Context passed to safety rules for evaluation."""

    agent_id: str
    tool_name: str
    arguments: dict[str, Any]
    chain_id: int = 0
    tx_request: TransactionRequest | None = None
    estimated_usd_value: float = 0.0
    wallet_balance_usd: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleResult:
    """Outcome of a rule evaluation."""

    allowed: bool
    rule_name: str
    reason: str = ""
    risk_level: RiskLevel = RiskLevel.LOW


class SafetyRule(ABC):
    """Base class for composable safety rules."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def evaluate(self, ctx: RuleContext) -> RuleResult: ...


class WhitelistRule(SafetyRule):
    """Only allow interactions with whitelisted token/contract addresses."""

    def __init__(self, whitelisted_addresses: set[str]) -> None:
        self._whitelist = {addr.lower() for addr in whitelisted_addresses}

    @property
    def name(self) -> str:
        return "whitelist"

    async def evaluate(self, ctx: RuleContext) -> RuleResult:
        # Check the 'to' address in tx request
        if ctx.tx_request and ctx.tx_request.to:
            if ctx.tx_request.to.lower() not in self._whitelist:
                return RuleResult(
                    allowed=False,
                    rule_name=self.name,
                    reason=f"Address {ctx.tx_request.to} not whitelisted",
                    risk_level=RiskLevel.HIGH,
                )
        # Check token addresses in tool arguments
        for key in ("token_address", "token_in", "token_out", "to"):
            if addr := ctx.arguments.get(key):
                if isinstance(addr, str) and addr.lower() not in self._whitelist:
                    return RuleResult(
                        allowed=False,
                        rule_name=self.name,
                        reason=f"Address {addr} not whitelisted (arg: {key})",
                        risk_level=RiskLevel.HIGH,
                    )
        return RuleResult(allowed=True, rule_name=self.name)


class BalanceReserveRule(SafetyRule):
    """Ensure wallet maintains a minimum balance reserve."""

    def __init__(self, min_reserve_usd: float = 10.0) -> None:
        self._min_reserve = min_reserve_usd

    @property
    def name(self) -> str:
        return "balance_reserve"

    async def evaluate(self, ctx: RuleContext) -> RuleResult:
        remaining = ctx.wallet_balance_usd - ctx.estimated_usd_value
        if remaining < self._min_reserve:
            return RuleResult(
                allowed=False,
                rule_name=self.name,
                reason=f"Would leave ${remaining:.2f} < reserve ${self._min_reserve:.2f}",
                risk_level=RiskLevel.HIGH,
            )
        return RuleResult(allowed=True, rule_name=self.name)


class MaxValueRule(SafetyRule):
    """Block transactions above a maximum USD value."""

    def __init__(self, max_usd: float = 100.0) -> None:
        self._max_usd = max_usd

    @property
    def name(self) -> str:
        return "max_value"

    async def evaluate(self, ctx: RuleContext) -> RuleResult:
        if ctx.estimated_usd_value > self._max_usd:
            return RuleResult(
                allowed=False,
                rule_name=self.name,
                reason=f"${ctx.estimated_usd_value:.2f} exceeds max ${self._max_usd:.2f}",
                risk_level=RiskLevel.HIGH,
            )
        return RuleResult(allowed=True, rule_name=self.name)


class RuleEngine:
    """Evaluates a chain of safety rules."""

    def __init__(self) -> None:
        self._rules: list[SafetyRule] = []

    def add_rule(self, rule: SafetyRule) -> None:
        self._rules.append(rule)
        logger.debug("rule_added", rule=rule.name)

    async def evaluate(self, ctx: RuleContext) -> list[RuleResult]:
        """Evaluate all rules and return results. First failure blocks."""
        results = []
        for rule in self._rules:
            result = await rule.evaluate(ctx)
            results.append(result)
            if not result.allowed:
                logger.warning(
                    "rule_blocked",
                    rule=result.rule_name,
                    reason=result.reason,
                    agent_id=ctx.agent_id,
                )
                break
        return results

    async def is_allowed(self, ctx: RuleContext) -> tuple[bool, str]:
        """Convenience: check if all rules pass."""
        results = await self.evaluate(ctx)
        for r in results:
            if not r.allowed:
                return False, f"[{r.rule_name}] {r.reason}"
        return True, ""
