"""Base protocol interface for DeFi integrations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from chain.provider import ChainProvider


class BaseProtocol(ABC):
    """Abstract base for DeFi protocol integrations."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Protocol name (e.g., 'uniswap_v3', 'aave_v3')."""
        ...

    @property
    @abstractmethod
    def supported_chain_ids(self) -> list[int]:
        """Chain IDs this protocol supports."""
        ...

    @abstractmethod
    def supports_chain(self, chain_id: int) -> bool:
        """Check if this protocol is deployed on the given chain."""
        ...

    @abstractmethod
    async def initialize(self, provider: ChainProvider, config: dict[str, Any]) -> None:
        """Initialize protocol contracts for a specific chain."""
        ...
