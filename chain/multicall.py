"""Batched RPC calls via Multicall3 contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.constants import MULTICALL3
from chain.provider import ChainProvider

logger = structlog.get_logger(__name__)

# Multicall3 aggregate3 ABI
MULTICALL3_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {"name": "target", "type": "address"},
                    {"name": "allowFailure", "type": "bool"},
                    {"name": "callData", "type": "bytes"},
                ],
                "name": "calls",
                "type": "tuple[]",
            }
        ],
        "name": "aggregate3",
        "outputs": [
            {
                "components": [
                    {"name": "success", "type": "bool"},
                    {"name": "returnData", "type": "bytes"},
                ],
                "name": "returnData",
                "type": "tuple[]",
            }
        ],
        "stateMutability": "payable",
        "type": "function",
    }
]


@dataclass
class MulticallInput:
    """A single call in a multicall batch."""

    target: str
    call_data: bytes
    allow_failure: bool = True


@dataclass
class MulticallResult:
    """Result of a single call in the batch."""

    success: bool
    return_data: bytes


class Multicall:
    """Batches multiple read calls into a single RPC request via Multicall3."""

    def __init__(self, provider: ChainProvider) -> None:
        self._provider = provider
        self._contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(MULTICALL3),
            abi=MULTICALL3_ABI,
        )

    async def call(self, inputs: list[MulticallInput]) -> list[MulticallResult]:
        """Execute a batch of calls."""
        if not inputs:
            return []

        calls = [
            (
                AsyncWeb3.to_checksum_address(inp.target),
                inp.allow_failure,
                inp.call_data,
            )
            for inp in inputs
        ]

        try:
            results = await self._contract.functions.aggregate3(calls).call()
            return [
                MulticallResult(success=r[0], return_data=r[1])
                for r in results
            ]
        except Exception as e:
            logger.error("multicall_failed", error=str(e), call_count=len(inputs))
            raise

    async def get_balances(
        self,
        token_addresses: list[str],
        holder: str,
    ) -> list[tuple[str, int]]:
        """Batch-fetch ERC-20 balances for multiple tokens."""
        from chain.constants import ERC20_ABI

        inputs = []
        for addr in token_addresses:
            contract = self._provider.w3.eth.contract(
                address=AsyncWeb3.to_checksum_address(addr),
                abi=ERC20_ABI,
            )
            call_data = contract.functions.balanceOf(
                AsyncWeb3.to_checksum_address(holder)
            )._encode_transaction_data()
            if isinstance(call_data, str):
                call_data = bytes.fromhex(call_data[2:])
            inputs.append(MulticallInput(target=addr, call_data=call_data))

        results = await self.call(inputs)
        balances = []
        for addr, result in zip(token_addresses, results):
            if result.success and len(result.return_data) >= 32:
                balance = int.from_bytes(result.return_data[:32], "big")
                balances.append((addr, balance))
            else:
                balances.append((addr, 0))

        return balances
