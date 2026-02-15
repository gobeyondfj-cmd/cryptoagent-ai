"""Configurable alert triggers that react to events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Awaitable

import structlog

from events.bus import Event, EventBus

logger = structlog.get_logger(__name__)


@dataclass
class TriggerCondition:
    """A condition that activates a trigger."""

    field: str  # dot-path into event.data (e.g., "price_usd")
    operator: str  # "gt", "lt", "eq", "gte", "lte"
    threshold: float

    def evaluate(self, data: dict[str, Any]) -> bool:
        value = data
        for key in self.field.split("."):
            if isinstance(value, dict):
                value = value.get(key)
            else:
                return False

        if not isinstance(value, (int, float)):
            return False

        ops = {
            "gt": lambda v, t: v > t,
            "lt": lambda v, t: v < t,
            "eq": lambda v, t: v == t,
            "gte": lambda v, t: v >= t,
            "lte": lambda v, t: v <= t,
        }
        op_fn = ops.get(self.operator)
        if op_fn is None:
            return False
        return op_fn(value, self.threshold)


class AlertTrigger:
    """Watches events and fires an action when conditions are met."""

    def __init__(
        self,
        name: str,
        topic: str,
        conditions: list[TriggerCondition],
        action: Callable[[Event], Awaitable[None]],
        cooldown_seconds: float = 60.0,
    ) -> None:
        self.name = name
        self.topic = topic
        self.conditions = conditions
        self.action = action
        self.cooldown = cooldown_seconds
        self._last_fired: float = 0

    async def handle_event(self, event: Event) -> None:
        """Evaluate conditions and fire action if all pass."""
        import time

        if event.topic != self.topic:
            return

        if time.time() - self._last_fired < self.cooldown:
            return

        if all(c.evaluate(event.data) for c in self.conditions):
            logger.info("trigger_fired", trigger=self.name, topic=event.topic)
            self._last_fired = time.time()
            await self.action(event)

    def register(self, bus: EventBus) -> None:
        """Register this trigger with an event bus."""
        bus.subscribe(self.topic, self.handle_event)
