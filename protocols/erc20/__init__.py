"""ERC-20 token protocol — reads, approvals, transfers."""

from __future__ import annotations

from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.constants import ERC20_ABI
from chain.provider import ChainProvider
from core.types import TokenInfo
from protocols.base import BaseProtocol

logger = structlog.get_logger(__name__)


class ERC20Protocol(BaseProtocol):
    """ERC-20 token interactions — balance, allowance, approve, transfer."""

    def __init__(self) -> None:
        self._providers: dict[int, ChainProvider] = {}

    @property
    def name(self) -> str:
        return "erc20"

    @property
    def supported_chain_ids(self) -> list[int]:
        return [1, 8453, 42161, 137]

    def supports_chain(self, chain_id: int) -> bool:
        return chain_id in self.supported_chain_ids

    async def initialize(self, provider: ChainProvider, config: dict[str, Any]) -> None:
        self._providers[provider.chain_id] = provider

    def _get_contract(self, chain_id: int, token_address: str):
        provider = self._providers[chain_id]
        return provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )

    async def get_info(self, chain_id: int, token_address: str) -> TokenInfo:
        contract = self._get_contract(chain_id, token_address)
        symbol = await contract.functions.symbol().call()
        decimals = await contract.functions.decimals().call()
        name = await contract.functions.name().call()
        return TokenInfo(
            address=token_address,
            symbol=symbol,
            decimals=decimals,
            chain_id=chain_id,
            name=name,
        )

    async def get_balance(self, chain_id: int, token_address: str, holder: str) -> int:
        contract = self._get_contract(chain_id, token_address)
        return await contract.functions.balanceOf(
            AsyncWeb3.to_checksum_address(holder)
        ).call()

    async def get_allowance(
        self, chain_id: int, token_address: str, owner: str, spender: str
    ) -> int:
        contract = self._get_contract(chain_id, token_address)
        return await contract.functions.allowance(
            AsyncWeb3.to_checksum_address(owner),
            AsyncWeb3.to_checksum_address(spender),
        ).call()

    def encode_approve(self, chain_id: int, token_address: str, spender: str, amount: int) -> bytes:
        """Encode an approve transaction's calldata."""
        contract = self._get_contract(chain_id, token_address)
        data = contract.functions.approve(
            AsyncWeb3.to_checksum_address(spender), amount
        )._encode_transaction_data()
        return bytes.fromhex(data[2:]) if isinstance(data, str) else data

    def encode_transfer(self, chain_id: int, token_address: str, to: str, amount: int) -> bytes:
        """Encode a transfer transaction's calldata."""
        contract = self._get_contract(chain_id, token_address)
        data = contract.functions.transfer(
            AsyncWeb3.to_checksum_address(to), amount
        )._encode_transaction_data()
        return bytes.fromhex(data[2:]) if isinstance(data, str) else data
