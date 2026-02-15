"""Protocol discovery and registration by chain."""

from __future__ import annotations

from typing import Any

import structlog

from chain.provider import ChainProvider
from protocols.base import BaseProtocol

logger = structlog.get_logger(__name__)


class ProtocolRegistry:
    """Discovers and manages DeFi protocol instances by chain."""

    def __init__(self) -> None:
        self._protocols: dict[str, BaseProtocol] = {}
        self._by_chain: dict[int, dict[str, BaseProtocol]] = {}

    def register(self, protocol: BaseProtocol) -> None:
        self._protocols[protocol.name] = protocol
        for chain_id in protocol.supported_chain_ids:
            self._by_chain.setdefault(chain_id, {})[protocol.name] = protocol
        logger.info("protocol_registered", name=protocol.name, chains=protocol.supported_chain_ids)

    def get(self, name: str) -> BaseProtocol | None:
        return self._protocols.get(name)

    def get_for_chain(self, chain_id: int) -> dict[str, BaseProtocol]:
        return self._by_chain.get(chain_id, {})

    def list_protocols(self) -> list[str]:
        return list(self._protocols.keys())

    async def initialize_all(
        self,
        providers: dict[int, ChainProvider],
        configs: dict[str, dict[str, Any]],
    ) -> None:
        """Initialize all registered protocols with their chain providers."""
        for name, protocol in self._protocols.items():
            proto_config = configs.get(name, {})
            for chain_id, provider in providers.items():
                if protocol.supports_chain(chain_id):
                    chain_key = {
                        1: "ethereum",
                        8453: "base",
                        42161: "arbitrum",
                        137: "polygon",
                    }.get(chain_id, str(chain_id))
                    chain_config = proto_config.get("chains", {}).get(chain_key, {})
                    if chain_config:
                        await protocol.initialize(provider, chain_config)
                        logger.info(
                            "protocol_initialized",
                            name=name,
                            chain_id=chain_id,
                        )
