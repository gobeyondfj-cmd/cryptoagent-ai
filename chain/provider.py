"""Multi-chain AsyncWeb3 provider pool with failover."""

from __future__ import annotations

import asyncio
import inspect
from typing import Any

import structlog
from web3 import AsyncWeb3
from web3.providers import AsyncHTTPProvider
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from config.settings import ChainConfig
from core.exceptions import RPCError

logger = structlog.get_logger(__name__)


class ChainProvider:
    """Manages AsyncWeb3 instances for a single chain with failover across RPCs."""

    def __init__(self, config: ChainConfig) -> None:
        self.config = config
        self.chain_id = config.chain_id
        self._providers: list[AsyncWeb3] = []
        self._current_idx = 0
        self._initialized = False

    async def initialize(self) -> None:
        """Create AsyncWeb3 instances for each RPC URL."""
        for url in self.config.rpc_urls:
            provider = AsyncHTTPProvider(url)
            w3 = AsyncWeb3(provider)
            self._providers.append(w3)
        self._initialized = True
        logger.info(
            "chain_provider_initialized",
            chain=self.config.key,
            chain_id=self.chain_id,
            rpc_count=len(self._providers),
        )

    @property
    def w3(self) -> AsyncWeb3:
        """Get the current active Web3 instance."""
        if not self._providers:
            raise RPCError(f"No RPC providers for chain {self.config.key}", self.chain_id)
        return self._providers[self._current_idx]

    def _failover(self) -> None:
        """Switch to the next RPC provider."""
        if len(self._providers) <= 1:
            return
        self._current_idx = (self._current_idx + 1) % len(self._providers)
        logger.warning(
            "rpc_failover",
            chain=self.config.key,
            new_idx=self._current_idx,
            rpc_url=self.config.rpc_urls[self._current_idx],
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, max=5),
        retry=retry_if_exception_type((ConnectionError, TimeoutError, Exception)),
        reraise=True,
    )
    async def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Call a Web3 method with automatic retry and failover.

        Example: await provider.call("eth.get_balance", address)
        """
        try:
            # Navigate nested attributes like "eth.get_balance"
            obj = self.w3
            for attr in method.split("."):
                obj = getattr(obj, attr)
            if callable(obj):
                return await obj(*args, **kwargs)
            if inspect.isawaitable(obj):
                return await obj
            return obj
        except Exception as e:
            logger.warning("rpc_call_failed", chain=self.config.key, method=method, error=str(e))
            self._failover()
            raise

    async def get_block_number(self) -> int:
        return await self.call("eth.get_block_number")

    async def get_balance(self, address: str) -> int:
        return await self.call("eth.get_balance", AsyncWeb3.to_checksum_address(address))

    async def get_gas_price(self) -> int:
        return await self.call("eth.gas_price")

    async def is_connected(self) -> bool:
        try:
            return await self.w3.is_connected()
        except Exception:
            return False


class MultiChainProvider:
    """Manages ChainProvider instances for all configured chains."""

    def __init__(self) -> None:
        self._chains: dict[int, ChainProvider] = {}
        self._by_name: dict[str, ChainProvider] = {}

    async def add_chain(self, config: ChainConfig) -> None:
        provider = ChainProvider(config)
        await provider.initialize()
        self._chains[config.chain_id] = provider
        self._by_name[config.key] = provider

    def get(self, chain_id: int) -> ChainProvider:
        if chain_id not in self._chains:
            raise RPCError(f"Chain {chain_id} not configured", chain_id)
        return self._chains[chain_id]

    def get_by_name(self, name: str) -> ChainProvider:
        if name not in self._by_name:
            raise RPCError(f"Chain '{name}' not configured")
        return self._by_name[name]

    @property
    def chain_ids(self) -> list[int]:
        return list(self._chains.keys())

    async def close_all(self) -> None:
        """Cleanup all providers."""
        for provider in self._chains.values():
            for w3 in provider._providers:
                if hasattr(w3.provider, "session") and w3.provider.session:
                    await w3.provider.session.close()
