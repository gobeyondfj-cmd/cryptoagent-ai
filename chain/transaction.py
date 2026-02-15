"""EIP-1559 transaction builder and nonce manager."""

from __future__ import annotations

import asyncio
from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.provider import ChainProvider
from core.exceptions import NonceError, TransactionError
from core.types import TransactionRequest

logger = structlog.get_logger(__name__)


class NonceManager:
    """Tracks nonces per address per chain to avoid gaps/collisions."""

    def __init__(self) -> None:
        self._nonces: dict[str, int] = {}  # key: "{chain_id}:{address}"
        self._locks: dict[str, asyncio.Lock] = {}

    def _key(self, chain_id: int, address: str) -> str:
        return f"{chain_id}:{address.lower()}"

    def _get_lock(self, key: str) -> asyncio.Lock:
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    async def get_nonce(self, provider: ChainProvider, address: str) -> int:
        """Get the next nonce, syncing with on-chain if needed."""
        key = self._key(provider.chain_id, address)
        lock = self._get_lock(key)

        async with lock:
            on_chain = await provider.call(
                "eth.get_transaction_count",
                AsyncWeb3.to_checksum_address(address),
                "pending",
            )
            local = self._nonces.get(key, -1)
            nonce = max(on_chain, local + 1) if local >= 0 else on_chain
            self._nonces[key] = nonce
            return nonce

    def confirm_nonce(self, chain_id: int, address: str, nonce: int) -> None:
        """Confirm a nonce was used (transaction sent)."""
        key = self._key(chain_id, address)
        current = self._nonces.get(key, -1)
        if nonce >= current:
            self._nonces[key] = nonce

    def reset(self, chain_id: int, address: str) -> None:
        """Reset cached nonce — forces re-sync on next call."""
        key = self._key(chain_id, address)
        self._nonces.pop(key, None)


class TransactionBuilder:
    """Builds EIP-1559 transactions with gas estimation."""

    def __init__(self, provider: ChainProvider, nonce_manager: NonceManager) -> None:
        self._provider = provider
        self._nonce_manager = nonce_manager

    async def build(
        self,
        request: TransactionRequest,
        from_address: str,
    ) -> dict[str, Any]:
        """Build a complete EIP-1559 transaction dict ready for signing."""
        tx: dict[str, Any] = {
            "chainId": request.chain_id,
            "to": AsyncWeb3.to_checksum_address(request.to),
            "value": request.value,
            "data": request.data,
            "type": 2,  # EIP-1559
        }

        # Nonce
        if request.nonce is not None:
            tx["nonce"] = request.nonce
        else:
            tx["nonce"] = await self._nonce_manager.get_nonce(
                self._provider, from_address
            )

        # Gas fees
        if request.max_fee_per_gas and request.max_priority_fee_per_gas:
            tx["maxFeePerGas"] = request.max_fee_per_gas
            tx["maxPriorityFeePerGas"] = request.max_priority_fee_per_gas
        else:
            fee_data = await self._estimate_fees()
            tx["maxFeePerGas"] = request.max_fee_per_gas or fee_data["max_fee"]
            tx["maxPriorityFeePerGas"] = (
                request.max_priority_fee_per_gas or fee_data["priority_fee"]
            )

        # Gas limit
        if request.gas_limit:
            tx["gas"] = request.gas_limit
        else:
            try:
                estimated = await self._provider.call(
                    "eth.estimate_gas",
                    {
                        "from": AsyncWeb3.to_checksum_address(from_address),
                        "to": tx["to"],
                        "value": tx["value"],
                        "data": tx["data"],
                    },
                )
                tx["gas"] = int(estimated * 1.2)  # 20% buffer
            except Exception as e:
                raise TransactionError(f"Gas estimation failed: {e}") from e

        logger.info(
            "transaction_built",
            chain_id=request.chain_id,
            to=request.to,
            value=request.value,
            gas=tx["gas"],
            nonce=tx["nonce"],
        )
        return tx

    async def _estimate_fees(self) -> dict[str, int]:
        """Estimate EIP-1559 gas fees from latest block."""
        try:
            latest = await self._provider.call("eth.get_block", "latest")
            base_fee = latest.get("baseFeePerGas", 0)

            # Priority fee: use eth_maxPriorityFeePerGas if available
            try:
                priority_fee = await self._provider.call(
                    "eth.max_priority_fee_per_gas"
                )
            except Exception:
                priority_fee = AsyncWeb3.to_wei(1.5, "gwei")

            max_fee = (base_fee * 2) + priority_fee

            return {
                "base_fee": base_fee,
                "priority_fee": priority_fee,
                "max_fee": max_fee,
            }
        except Exception as e:
            logger.warning("fee_estimation_fallback", error=str(e))
            # Fallback to reasonable defaults
            return {
                "base_fee": AsyncWeb3.to_wei(20, "gwei"),
                "priority_fee": AsyncWeb3.to_wei(1.5, "gwei"),
                "max_fee": AsyncWeb3.to_wei(50, "gwei"),
            }
