"""Core type definitions used across the project."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, IntEnum
from typing import Any


class ChainId(IntEnum):
    """Supported EVM chain IDs."""

    ETHEREUM = 1
    BASE = 8453
    ARBITRUM = 42161
    POLYGON = 137


class RiskLevel(str, Enum):
    """Transaction risk classification."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AgentState(str, Enum):
    """Agent lifecycle states."""

    IDLE = "idle"
    PERCEIVING = "perceiving"
    REASONING = "reasoning"
    ACTING = "acting"
    REFLECTING = "reflecting"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass
class ToolCall:
    """A tool call issued by Claude."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """Result returned from executing a tool."""

    tool_call_id: str
    name: str
    result: Any
    error: str | None = None
    is_error: bool = False

    def to_api_format(self) -> dict[str, Any]:
        content = str(self.result) if not self.is_error else str(self.error)
        return {
            "type": "tool_result",
            "tool_use_id": self.tool_call_id,
            "content": content,
            "is_error": self.is_error,
        }


@dataclass
class TokenInfo:
    """On-chain token metadata."""

    address: str
    symbol: str
    decimals: int
    chain_id: int
    name: str = ""

    @property
    def is_native(self) -> bool:
        return self.address.lower() == "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"


@dataclass
class TokenBalance:
    """A token balance with USD valuation."""

    token: TokenInfo
    raw_balance: int
    usd_price: float = 0.0

    @property
    def balance(self) -> float:
        return self.raw_balance / (10 ** self.token.decimals)

    @property
    def usd_value(self) -> float:
        return self.balance * self.usd_price


@dataclass
class TransactionRequest:
    """A pending transaction to be signed and sent."""

    chain_id: int
    to: str
    value: int = 0
    data: bytes = b""
    gas_limit: int | None = None
    max_fee_per_gas: int | None = None
    max_priority_fee_per_gas: int | None = None
    nonce: int | None = None
    description: str = ""
    estimated_usd_value: float = 0.0
    risk_level: RiskLevel = RiskLevel.LOW


@dataclass
class TransactionReceipt:
    """Result of a mined transaction."""

    tx_hash: str
    chain_id: int
    block_number: int
    gas_used: int
    status: int  # 1 = success, 0 = revert
    logs: list[dict[str, Any]] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return self.status == 1


@dataclass
class AgentContext:
    """Runtime context passed through the agent loop."""

    agent_id: str
    agent_name: str
    chain_id: int
    wallet_address: str
    state: AgentState = AgentState.IDLE
    cycle_count: int = 0
    last_cycle_at: datetime | None = None
    conversation_history: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
