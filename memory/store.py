"""Async SQLite persistence layer using SQLModel + aiosqlite."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine

from memory.models import (
    AgentMemory,
    AgentRecord,
    AuditLog,
    PortfolioSnapshot,
    TransactionLog,
)

logger = structlog.get_logger(__name__)


class AsyncStore:
    """Async database store backed by SQLite."""

    def __init__(self, database_url: str = "sqlite+aiosqlite:///data/agent.db") -> None:
        self._engine: AsyncEngine = create_async_engine(database_url, echo=False)

    async def init_db(self) -> None:
        """Create all tables."""
        async with self._engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        logger.info("database_initialized")

    async def close(self) -> None:
        await self._engine.dispose()

    # ── Agent CRUD ─────────────────────────────────────────────────────

    async def save_agent(self, agent: AgentRecord) -> None:
        async with AsyncSession(self._engine) as session:
            session.add(agent)
            await session.commit()

    async def get_agent(self, agent_id: str) -> AgentRecord | None:
        async with AsyncSession(self._engine) as session:
            return await session.get(AgentRecord, agent_id)

    async def list_agents(self) -> list[AgentRecord]:
        async with AsyncSession(self._engine) as session:
            result = await session.exec(select(AgentRecord))
            return list(result.all())

    # ── Transaction Log ────────────────────────────────────────────────

    async def log_transaction(self, tx: TransactionLog) -> None:
        async with AsyncSession(self._engine) as session:
            session.add(tx)
            await session.commit()

    async def get_transactions(
        self,
        agent_id: str,
        limit: int = 50,
        since: datetime | None = None,
    ) -> list[TransactionLog]:
        async with AsyncSession(self._engine) as session:
            stmt = (
                select(TransactionLog)
                .where(TransactionLog.agent_id == agent_id)
                .order_by(TransactionLog.created_at.desc())
                .limit(limit)
            )
            if since:
                stmt = stmt.where(TransactionLog.created_at >= since)
            result = await session.exec(stmt)
            return list(result.all())

    # ── Portfolio Snapshots ────────────────────────────────────────────

    async def save_snapshot(self, snapshot: PortfolioSnapshot) -> None:
        async with AsyncSession(self._engine) as session:
            session.add(snapshot)
            await session.commit()

    async def get_latest_snapshot(
        self, agent_id: str, chain_id: int | None = None
    ) -> PortfolioSnapshot | None:
        async with AsyncSession(self._engine) as session:
            stmt = (
                select(PortfolioSnapshot)
                .where(PortfolioSnapshot.agent_id == agent_id)
                .order_by(PortfolioSnapshot.created_at.desc())
                .limit(1)
            )
            if chain_id is not None:
                stmt = stmt.where(PortfolioSnapshot.chain_id == chain_id)
            result = await session.exec(stmt)
            return result.first()

    # ── Audit Log ──────────────────────────────────────────────────────

    async def append_audit(self, entry: AuditLog) -> None:
        async with AsyncSession(self._engine) as session:
            session.add(entry)
            await session.commit()

    async def get_audit_log(
        self,
        agent_id: str,
        limit: int = 100,
        action: str | None = None,
    ) -> list[AuditLog]:
        async with AsyncSession(self._engine) as session:
            stmt = (
                select(AuditLog)
                .where(AuditLog.agent_id == agent_id)
                .order_by(AuditLog.created_at.desc())
                .limit(limit)
            )
            if action:
                stmt = stmt.where(AuditLog.action == action)
            result = await session.exec(stmt)
            return list(result.all())

    # ── Agent Memory ───────────────────────────────────────────────────

    async def store_memory(self, agent_id: str, key: str, value: str, category: str = "general") -> None:
        async with AsyncSession(self._engine) as session:
            # Upsert: check if exists
            stmt = (
                select(AgentMemory)
                .where(AgentMemory.agent_id == agent_id, AgentMemory.key == key)
            )
            result = await session.exec(stmt)
            existing = result.first()
            if existing:
                existing.value = value
                existing.category = category
                existing.updated_at = datetime.now(timezone.utc)
                session.add(existing)
            else:
                session.add(AgentMemory(
                    agent_id=agent_id,
                    key=key,
                    value=value,
                    category=category,
                ))
            await session.commit()

    async def recall_memory(self, agent_id: str, key: str) -> str | None:
        async with AsyncSession(self._engine) as session:
            stmt = (
                select(AgentMemory)
                .where(AgentMemory.agent_id == agent_id, AgentMemory.key == key)
            )
            result = await session.exec(stmt)
            mem = result.first()
            return mem.value if mem else None

    async def list_memories(self, agent_id: str, category: str | None = None) -> list[AgentMemory]:
        async with AsyncSession(self._engine) as session:
            stmt = select(AgentMemory).where(AgentMemory.agent_id == agent_id)
            if category:
                stmt = stmt.where(AgentMemory.category == category)
            result = await session.exec(stmt)
            return list(result.all())

    # ── Spending Queries (for safety limits) ───────────────────────────

    async def get_spending_since(self, agent_id: str, since: datetime) -> float:
        """Sum USD value of all successful transactions since a given time."""
        async with AsyncSession(self._engine) as session:
            stmt = (
                select(TransactionLog)
                .where(
                    TransactionLog.agent_id == agent_id,
                    TransactionLog.status == 1,
                    TransactionLog.created_at >= since,
                )
            )
            result = await session.exec(stmt)
            txns = result.all()
            return sum(tx.usd_value for tx in txns)
