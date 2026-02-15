"""Cron-like periodic action scheduler."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class ScheduledJob:
    """A periodic job definition."""

    name: str
    interval_seconds: float
    action: Callable[[], Awaitable[Any]]
    enabled: bool = True
    last_run: datetime | None = None
    run_count: int = 0


class Scheduler:
    """Simple periodic job scheduler."""

    def __init__(self) -> None:
        self._jobs: dict[str, ScheduledJob] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._running = False

    def add_job(self, job: ScheduledJob) -> None:
        self._jobs[job.name] = job
        logger.info("job_added", name=job.name, interval=job.interval_seconds)

    def remove_job(self, name: str) -> None:
        self._jobs.pop(name, None)
        task = self._tasks.pop(name, None)
        if task:
            task.cancel()

    async def start(self) -> None:
        """Start all scheduled jobs."""
        self._running = True
        for name, job in self._jobs.items():
            if job.enabled:
                self._tasks[name] = asyncio.create_task(self._run_job(job))
        logger.info("scheduler_started", jobs=len(self._tasks))

    async def stop(self) -> None:
        """Stop all scheduled jobs."""
        self._running = False
        for task in self._tasks.values():
            task.cancel()
        for task in self._tasks.values():
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()
        logger.info("scheduler_stopped")

    async def _run_job(self, job: ScheduledJob) -> None:
        """Run a job on its schedule."""
        while self._running and job.enabled:
            try:
                await job.action()
                job.last_run = datetime.now(timezone.utc)
                job.run_count += 1
                logger.debug("job_executed", name=job.name, count=job.run_count)
            except Exception as e:
                logger.error("job_failed", name=job.name, error=str(e))
            await asyncio.sleep(job.interval_seconds)

    def get_status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": job.name,
                "interval": job.interval_seconds,
                "enabled": job.enabled,
                "run_count": job.run_count,
                "last_run": job.last_run.isoformat() if job.last_run else None,
            }
            for job in self._jobs.values()
        ]
