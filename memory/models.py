"""SQLModel ORM models for persistent agent state."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlmodel import Field, SQLModel, JSON, Column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentRecord(SQLModel, table=True):
    """Persisted agent identity and config."""

    __tablename__ = "agents"

    id: str = Field(primary_key=True)
    name: str
    wallet_address: str
    default_chain: str = "base"
    config_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class TransactionLog(SQLModel, table=True):
    """Record of every on-chain transaction."""

    __tablename__ = "transactions"

    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: str = Field(index=True)
    tx_hash: str = Field(index=True)
    chain_id: int
    from_address: str
    to_address: str
    value_wei: str = "0"  # stored as string to avoid int overflow
    gas_used: int = 0
    status: int = 0  # 1=success, 0=revert
    description: str = ""
    usd_value: float = 0.0
    created_at: datetime = Field(default_factory=_utcnow)


class PortfolioSnapshot(SQLModel, table=True):
    """Point-in-time portfolio valuation."""

    __tablename__ = "portfolio_snapshots"

    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: str = Field(index=True)
    chain_id: int
    total_usd_value: float = 0.0
    balances_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_utcnow)


class AuditLog(SQLModel, table=True):
    """Append-only audit log of every agent action."""

    __tablename__ = "audit_log"

    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: str = Field(index=True)
    action: str  # e.g. "tool_call", "tx_sent", "safety_block"
    tool_name: str = ""
    details_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    risk_level: str = "low"
    outcome: str = ""  # "success", "blocked", "error"
    created_at: datetime = Field(default_factory=_utcnow)


class AgentMemory(SQLModel, table=True):
    """Key-value notes the agent stores for itself."""

    __tablename__ = "agent_memory"

    id: Optional[int] = Field(default=None, primary_key=True)
    agent_id: str = Field(index=True)
    key: str = Field(index=True)
    value: str
    category: str = "general"
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
