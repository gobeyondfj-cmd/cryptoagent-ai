"""Aave V3 protocol — supply, borrow, repay, health factor."""

from __future__ import annotations

from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.provider import ChainProvider
from core.types import ChainId
from protocols.base import BaseProtocol

logger = structlog.get_logger(__name__)

# Minimal Aave V3 Pool ABI
AAVE_POOL_ABI = [
    {
        "inputs": [
            {"name": "asset", "type": "address"},
            {"name": "amount", "type": "uint256"},
            {"name": "onBehalfOf", "type": "address"},
            {"name": "referralCode", "type": "uint16"},
        ],
        "name": "supply",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [
            {"name": "asset", "type": "address"},
            {"name": "amount", "type": "uint256"},
            {"name": "to", "type": "address"},
        ],
        "name": "withdraw",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [
            {"name": "asset", "type": "address"},
            {"name": "amount", "type": "uint256"},
            {"name": "interestRateMode", "type": "uint256"},
            {"name": "referralCode", "type": "uint16"},
            {"name": "onBehalfOf", "type": "address"},
        ],
        "name": "borrow",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [
            {"name": "asset", "type": "address"},
            {"name": "amount", "type": "uint256"},
            {"name": "interestRateMode", "type": "uint256"},
            {"name": "onBehalfOf", "type": "address"},
        ],
        "name": "repay",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [{"name": "user", "type": "address"}],
        "name": "getUserAccountData",
        "outputs": [
            {"name": "totalCollateralBase", "type": "uint256"},
            {"name": "totalDebtBase", "type": "uint256"},
            {"name": "availableBorrowsBase", "type": "uint256"},
            {"name": "currentLiquidationThreshold", "type": "uint256"},
            {"name": "ltv", "type": "uint256"},
            {"name": "healthFactor", "type": "uint256"},
        ],
        "stateMutability": "view",
        "type": "function",
    },
]


class AaveV3Protocol(BaseProtocol):
    """Aave V3 lending integration — supply, borrow, repay, health checks."""

    def __init__(self) -> None:
        self._providers: dict[int, ChainProvider] = {}
        self._pools: dict[int, str] = {}
        self._data_providers: dict[int, str] = {}

    @property
    def name(self) -> str:
        return "aave_v3"

    @property
    def supported_chain_ids(self) -> list[int]:
        return [ChainId.ETHEREUM, ChainId.BASE, ChainId.ARBITRUM, ChainId.POLYGON]

    def supports_chain(self, chain_id: int) -> bool:
        return chain_id in self.supported_chain_ids

    async def initialize(self, provider: ChainProvider, config: dict[str, Any]) -> None:
        chain_id = provider.chain_id
        self._providers[chain_id] = provider
        self._pools[chain_id] = config.get("pool", "")
        self._data_providers[chain_id] = config.get("pool_data_provider", "")
        logger.info("aave_initialized", chain_id=chain_id, pool=self._pools[chain_id])

    async def get_user_account_data(self, chain_id: int, user: str) -> dict[str, Any]:
        """Get user's Aave position summary including health factor."""
        provider = self._providers[chain_id]
        pool = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(self._pools[chain_id]),
            abi=AAVE_POOL_ABI,
        )
        result = await pool.functions.getUserAccountData(
            AsyncWeb3.to_checksum_address(user)
        ).call()

        health_factor = result[5] / 1e18 if result[5] < 2**255 else float("inf")

        return {
            "total_collateral_base": result[0],
            "total_debt_base": result[1],
            "available_borrows_base": result[2],
            "liquidation_threshold": result[3],
            "ltv": result[4],
            "health_factor": health_factor,
        }

    def encode_supply(
        self, chain_id: int, asset: str, amount: int, on_behalf_of: str
    ) -> tuple[str, bytes]:
        """Encode a supply transaction."""
        provider = self._providers[chain_id]
        pool_address = self._pools[chain_id]
        pool = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(pool_address),
            abi=AAVE_POOL_ABI,
        )
        data = pool.functions.supply(
            AsyncWeb3.to_checksum_address(asset),
            amount,
            AsyncWeb3.to_checksum_address(on_behalf_of),
            0,  # referralCode
        )._encode_transaction_data()
        calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data
        return pool_address, calldata

    def encode_withdraw(
        self, chain_id: int, asset: str, amount: int, to: str
    ) -> tuple[str, bytes]:
        """Encode a withdraw transaction."""
        provider = self._providers[chain_id]
        pool_address = self._pools[chain_id]
        pool = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(pool_address),
            abi=AAVE_POOL_ABI,
        )
        data = pool.functions.withdraw(
            AsyncWeb3.to_checksum_address(asset),
            amount,
            AsyncWeb3.to_checksum_address(to),
        )._encode_transaction_data()
        calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data
        return pool_address, calldata

    def encode_borrow(
        self, chain_id: int, asset: str, amount: int, on_behalf_of: str, rate_mode: int = 2
    ) -> tuple[str, bytes]:
        """Encode a borrow transaction. rate_mode: 1=stable, 2=variable."""
        provider = self._providers[chain_id]
        pool_address = self._pools[chain_id]
        pool = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(pool_address),
            abi=AAVE_POOL_ABI,
        )
        data = pool.functions.borrow(
            AsyncWeb3.to_checksum_address(asset),
            amount,
            rate_mode,
            0,  # referralCode
            AsyncWeb3.to_checksum_address(on_behalf_of),
        )._encode_transaction_data()
        calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data
        return pool_address, calldata

    def encode_repay(
        self, chain_id: int, asset: str, amount: int, on_behalf_of: str, rate_mode: int = 2
    ) -> tuple[str, bytes]:
        """Encode a repay transaction."""
        provider = self._providers[chain_id]
        pool_address = self._pools[chain_id]
        pool = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(pool_address),
            abi=AAVE_POOL_ABI,
        )
        data = pool.functions.repay(
            AsyncWeb3.to_checksum_address(asset),
            amount,
            rate_mode,
            AsyncWeb3.to_checksum_address(on_behalf_of),
        )._encode_transaction_data()
        calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data
        return pool_address, calldata
