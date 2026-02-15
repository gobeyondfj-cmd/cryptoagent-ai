"""On-chain event monitoring via polling."""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from chain.provider import ChainProvider
from events.bus import Event, EventBus

logger = structlog.get_logger(__name__)


class ChainMonitor:
    """Polls a chain for new blocks and emits events."""

    def __init__(
        self,
        provider: ChainProvider,
        event_bus: EventBus,
        poll_interval: float = 12.0,
    ) -> None:
        self._provider = provider
        self._bus = event_bus
        self._interval = poll_interval
        self._last_block: int = 0
        self._running = False
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        """Start monitoring."""
        self._last_block = await self._provider.get_block_number()
        self._running = True
        self._task = asyncio.create_task(self._poll_loop())
        logger.info(
            "chain_monitor_started",
            chain_id=self._provider.chain_id,
            from_block=self._last_block,
        )

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _poll_loop(self) -> None:
        while self._running:
            try:
                current = await self._provider.get_block_number()
                if current > self._last_block:
                    for block_num in range(self._last_block + 1, current + 1):
                        await self._bus.publish(Event(
                            topic="chain.new_block",
                            data={
                                "chain_id": self._provider.chain_id,
                                "block_number": block_num,
                            },
                            source=f"monitor:{self._provider.config.key}",
                        ))
                    self._last_block = current
            except Exception as e:
                logger.warning(
                    "monitor_poll_error",
                    chain_id=self._provider.chain_id,
                    error=str(e),
                )
            await asyncio.sleep(self._interval)
