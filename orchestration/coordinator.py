"""Multi-agent lifecycle management."""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from core.agent import Agent
from events.bus import EventBus

logger = structlog.get_logger(__name__)


class AgentCoordinator:
    """Manages multiple agent lifecycles — start, stop, monitor."""

    def __init__(self, event_bus: EventBus | None = None) -> None:
        self._agents: dict[str, Agent] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._bus = event_bus

    def register_agent(self, agent: Agent) -> None:
        """Register an agent for lifecycle management."""
        agent_id = agent.context.agent_id
        self._agents[agent_id] = agent
        logger.info("agent_registered", agent_id=agent_id, name=agent.context.agent_name)

    async def start_agent(self, agent_id: str) -> None:
        """Start a registered agent."""
        agent = self._agents.get(agent_id)
        if not agent:
            raise ValueError(f"Agent not found: {agent_id}")

        if agent_id in self._tasks and not self._tasks[agent_id].done():
            logger.warning("agent_already_running", agent_id=agent_id)
            return

        task = asyncio.create_task(agent.start())
        self._tasks[agent_id] = task
        logger.info("agent_started", agent_id=agent_id)

    async def stop_agent(self, agent_id: str) -> None:
        """Stop a running agent."""
        agent = self._agents.get(agent_id)
        if agent:
            agent.stop()
        task = self._tasks.get(agent_id)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        logger.info("agent_stopped", agent_id=agent_id)

    async def start_all(self) -> None:
        """Start all registered agents."""
        for agent_id in self._agents:
            await self.start_agent(agent_id)

    async def stop_all(self) -> None:
        """Stop all running agents."""
        for agent_id in list(self._tasks.keys()):
            await self.stop_agent(agent_id)

    def get_status(self) -> dict[str, Any]:
        """Get status of all agents."""
        status = {}
        for agent_id, agent in self._agents.items():
            task = self._tasks.get(agent_id)
            status[agent_id] = {
                "name": agent.context.agent_name,
                "state": agent.context.state.value,
                "cycle_count": agent.context.cycle_count,
                "running": task is not None and not task.done() if task else False,
            }
        return status

    async def wait(self) -> None:
        """Wait for all agent tasks to complete."""
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
