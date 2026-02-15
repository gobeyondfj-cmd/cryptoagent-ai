"""Async pub/sub event bus for inter-component communication."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable

import structlog

logger = structlog.get_logger(__name__)

EventHandler = Callable[["Event"], Awaitable[None]]


@dataclass
class Event:
    """An event published on the bus."""

    topic: str
    data: dict[str, Any] = field(default_factory=dict)
    source: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class EventBus:
    """Async publish/subscribe event bus."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = {}
        self._queue: asyncio.Queue[Event] = asyncio.Queue()
        self._running = False
        self._task: asyncio.Task | None = None

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        """Subscribe a handler to a topic."""
        self._subscribers.setdefault(topic, []).append(handler)
        logger.debug("event_subscribed", topic=topic, handler=handler.__name__)

    def unsubscribe(self, topic: str, handler: EventHandler) -> None:
        """Remove a handler from a topic."""
        handlers = self._subscribers.get(topic, [])
        if handler in handlers:
            handlers.remove(handler)

    async def publish(self, event: Event) -> None:
        """Publish an event (queued for async dispatch)."""
        await self._queue.put(event)

    def publish_sync(self, event: Event) -> None:
        """Non-async publish (puts on queue without awaiting)."""
        self._queue.put_nowait(event)

    async def start(self) -> None:
        """Start the event dispatch loop."""
        self._running = True
        self._task = asyncio.create_task(self._dispatch_loop())
        logger.info("event_bus_started")

    async def stop(self) -> None:
        """Stop the event dispatch loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("event_bus_stopped")

    async def _dispatch_loop(self) -> None:
        """Main dispatch loop — pulls events from queue and dispatches."""
        while self._running:
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue

            handlers = self._subscribers.get(event.topic, [])
            # Also dispatch to wildcard subscribers
            handlers += self._subscribers.get("*", [])

            for handler in handlers:
                try:
                    await handler(event)
                except Exception as e:
                    logger.error(
                        "event_handler_error",
                        topic=event.topic,
                        handler=handler.__name__,
                        error=str(e),
                    )
