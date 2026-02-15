"""Agent — the Perceive-Reason-Act-Reflect loop."""

from __future__ import annotations

import asyncio
import contextvars
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import structlog

from chain.client import ChainClient
from chain.provider import MultiChainProvider
from config.settings import Settings
from core.brain import Brain
from core.exceptions import AgentError, SafetyError
from core.types import AgentContext, AgentState, ToolCall, ToolResult
from memory.models import TransactionLog
from memory.portfolio import PortfolioTracker
from memory.store import AsyncStore
from safety.audit import AuditLogger
from safety.guardian import Guardian
from wallet.signer import TransactionSigner

logger = structlog.get_logger(__name__)

# ── Runtime context (accessible from tool functions) ───────────────────

_runtime_var: contextvars.ContextVar["AgentRuntime | None"] = contextvars.ContextVar(
    "_runtime_var", default=None
)


def _get_runtime() -> "AgentRuntime":
    """Get the current agent runtime from context. Used by tool functions."""
    rt = _runtime_var.get()
    if rt is None:
        raise AgentError("No agent runtime in context — tools must be called within an agent loop")
    return rt


@dataclass
class AgentRuntime:
    """All dependencies needed at runtime, injected into tools via contextvar."""

    signer: TransactionSigner
    chain_client: ChainClient
    store: AsyncStore
    guardian: Guardian
    audit: AuditLogger
    portfolio: PortfolioTracker
    settings: Settings


class Agent:
    """Autonomous agent running the perceive-reason-act-reflect loop."""

    def __init__(
        self,
        agent_id: str,
        name: str,
        brain: Brain,
        runtime: AgentRuntime,
        system_prompt: str = "",
        chain_id: int = 8453,
        cycle_interval: float = 30.0,
        max_tool_calls_per_cycle: int = 10,
    ) -> None:
        self._brain = brain
        self._runtime = runtime
        self._system_prompt = system_prompt
        self._cycle_interval = cycle_interval
        self._max_tools = max_tool_calls_per_cycle

        self.context = AgentContext(
            agent_id=agent_id,
            agent_name=name,
            chain_id=chain_id,
            wallet_address=runtime.signer.address,
        )
        self._running = False

    # ── Lifecycle ──────────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the agent loop."""
        self._running = True
        self.context.state = AgentState.IDLE
        logger.info("agent_started", agent=self.context.agent_name, chain=self.context.chain_id)

        try:
            while self._running:
                await self._run_cycle()
                await asyncio.sleep(self._cycle_interval)
        except asyncio.CancelledError:
            logger.info("agent_cancelled", agent=self.context.agent_name)
        finally:
            self.context.state = AgentState.STOPPED
            logger.info("agent_stopped", agent=self.context.agent_name)

    def stop(self) -> None:
        """Signal the agent to stop after the current cycle."""
        self._running = False

    # ── Core Loop ──────────────────────────────────────────────────────

    async def _run_cycle(self) -> None:
        """Execute one perceive-reason-act-reflect cycle."""
        self.context.cycle_count += 1
        cycle = self.context.cycle_count

        try:
            # PERCEIVE
            self.context.state = AgentState.PERCEIVING
            observation = await self._perceive()

            # REASON + ACT
            self.context.state = AgentState.REASONING
            token = _runtime_var.set(self._runtime)
            try:
                response, tool_calls, tool_results = await self._brain.think(
                    context=self.context,
                    user_message=observation,
                    system_prompt=self._system_prompt,
                    tool_executor=self._safe_execute_tool,
                )
            finally:
                _runtime_var.reset(token)

            # REFLECT
            self.context.state = AgentState.REFLECTING
            await self._reflect(response, tool_calls, tool_results)

            self.context.last_cycle_at = datetime.now(timezone.utc)
            self.context.state = AgentState.IDLE

            logger.info(
                "cycle_complete",
                agent=self.context.agent_name,
                cycle=cycle,
                tool_calls=len(tool_calls),
            )

        except Exception as e:
            self.context.state = AgentState.ERROR
            logger.error(
                "cycle_error",
                agent=self.context.agent_name,
                cycle=cycle,
                error=str(e),
            )
            await self._runtime.audit.log(
                agent_id=self.context.agent_id,
                action="cycle_error",
                details={"cycle": cycle, "error": str(e)},
                risk_level="medium",
                outcome="error",
            )

    async def _perceive(self) -> str:
        """Gather current state as an observation string for Claude."""
        parts = [
            f"[Cycle {self.context.cycle_count}] "
            f"Agent '{self.context.agent_name}' on chain {self.context.chain_id}.",
            f"Wallet: {self.context.wallet_address}",
        ]

        # Try to get current balance
        try:
            from web3 import AsyncWeb3
            balance_wei = await self._runtime.chain_client.get_eth_balance(
                self.context.chain_id
            )
            balance = AsyncWeb3.from_wei(balance_wei, "ether")
            parts.append(f"ETH balance: {balance}")
        except Exception as e:
            parts.append(f"(Could not fetch balance: {e})")

        # Recent portfolio
        try:
            portfolio = await self._runtime.portfolio.get_latest(
                self.context.agent_id, self.context.chain_id
            )
            if portfolio:
                parts.append(f"Portfolio: {portfolio}")
        except Exception:
            pass

        return "\n".join(parts)

    async def _safe_execute_tool(self, tool_call: ToolCall) -> ToolResult:
        """Execute a tool with Guardian safety checks."""
        from core.tool_registry import get_tool

        tool_def = get_tool(tool_call.name)
        if tool_def is None:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=None,
                error=f"Unknown tool: {tool_call.name}",
                is_error=True,
            )

        # Safety check
        try:
            if tool_def.read_only:
                await self._runtime.guardian.check_read_only(
                    self.context.agent_id, tool_call.name, tool_call.arguments
                )
            else:
                await self._runtime.guardian.check_tool_call(
                    agent_id=self.context.agent_id,
                    tool_name=tool_call.name,
                    arguments=tool_call.arguments,
                    chain_id=self.context.chain_id,
                )
        except SafetyError as e:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=None,
                error=f"Safety blocked: {e}",
                is_error=True,
            )

        # Execute
        try:
            result = await tool_def.func(**tool_call.arguments)
            await self._runtime.audit.log_tool_call(
                self.context.agent_id, tool_call.name, tool_call.arguments, result
            )
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=result,
            )
        except Exception as e:
            await self._runtime.audit.log_tool_call(
                self.context.agent_id, tool_call.name, tool_call.arguments, error=str(e)
            )
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                result=None,
                error=str(e),
                is_error=True,
            )

    async def _reflect(
        self,
        response: str,
        tool_calls: list[ToolCall],
        tool_results: list[ToolResult],
    ) -> None:
        """Post-cycle reflection — log, update portfolio, etc."""
        # Log cycle summary
        await self._runtime.audit.log(
            agent_id=self.context.agent_id,
            action="cycle_complete",
            details={
                "cycle": self.context.cycle_count,
                "response_preview": response[:200],
                "tool_calls": len(tool_calls),
                "errors": sum(1 for r in tool_results if r.is_error),
            },
        )

    # ── Single prompt (non-looping) ───────────────────────────────────

    async def prompt(self, message: str) -> str:
        """Send a single prompt to the agent and get a response."""
        token = _runtime_var.set(self._runtime)
        try:
            response, _, _ = await self._brain.think(
                context=self.context,
                user_message=message,
                system_prompt=self._system_prompt,
                tool_executor=self._safe_execute_tool,
            )
            return response
        finally:
            _runtime_var.reset(token)
