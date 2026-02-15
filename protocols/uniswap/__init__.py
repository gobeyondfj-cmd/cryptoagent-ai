"""Uniswap V3 protocol — swap router, quoter, LP management."""

from __future__ import annotations

import time
from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.provider import ChainProvider
from core.types import ChainId
from protocols.base import BaseProtocol

logger = structlog.get_logger(__name__)

# Minimal Uniswap V3 ABIs
SWAP_ROUTER_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "fee", "type": "uint24"},
                    {"name": "recipient", "type": "address"},
                    {"name": "deadline", "type": "uint256"},
                    {"name": "amountIn", "type": "uint256"},
                    {"name": "amountOutMinimum", "type": "uint256"},
                    {"name": "sqrtPriceLimitX96", "type": "uint160"},
                ],
                "name": "params",
                "type": "tuple",
            }
        ],
        "name": "exactInputSingle",
        "outputs": [{"name": "amountOut", "type": "uint256"}],
        "stateMutability": "payable",
        "type": "function",
    }
]

QUOTER_V2_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "amountIn", "type": "uint256"},
                    {"name": "fee", "type": "uint24"},
                    {"name": "sqrtPriceLimitX96", "type": "uint160"},
                ],
                "name": "params",
                "type": "tuple",
            }
        ],
        "name": "quoteExactInputSingle",
        "outputs": [
            {"name": "amountOut", "type": "uint256"},
            {"name": "sqrtPriceX96After", "type": "uint160"},
            {"name": "initializedTicksCrossed", "type": "uint32"},
            {"name": "gasEstimate", "type": "uint256"},
        ],
        "stateMutability": "nonpayable",
        "type": "function",
    }
]


class UniswapV3Protocol(BaseProtocol):
    """Uniswap V3 integration — quoting and swapping."""

    def __init__(self) -> None:
        self._providers: dict[int, ChainProvider] = {}
        self._routers: dict[int, str] = {}
        self._quoters: dict[int, str] = {}

    @property
    def name(self) -> str:
        return "uniswap_v3"

    @property
    def supported_chain_ids(self) -> list[int]:
        return [ChainId.ETHEREUM, ChainId.BASE, ChainId.ARBITRUM, ChainId.POLYGON]

    def supports_chain(self, chain_id: int) -> bool:
        return chain_id in self.supported_chain_ids

    async def initialize(self, provider: ChainProvider, config: dict[str, Any]) -> None:
        chain_id = provider.chain_id
        self._providers[chain_id] = provider
        self._routers[chain_id] = config.get("router", "")
        self._quoters[chain_id] = config.get("quoter_v2", "")
        logger.info(
            "uniswap_initialized",
            chain_id=chain_id,
            router=self._routers[chain_id],
        )

    async def get_quote(
        self,
        chain_id: int,
        token_in: str,
        token_out: str,
        amount_in: int,
        fee: int = 3000,
    ) -> dict[str, Any]:
        """Get a swap quote from the Quoter V2 contract.

        Args:
            chain_id: Chain to quote on.
            token_in: Input token address.
            token_out: Output token address.
            amount_in: Input amount in raw token units.
            fee: Pool fee tier in hundredths of a bip (500, 3000, 10000).

        Returns:
            Dict with amount_out, price_impact estimate, gas_estimate.
        """
        provider = self._providers[chain_id]
        quoter_address = self._quoters[chain_id]

        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(quoter_address),
            abi=QUOTER_V2_ABI,
        )

        try:
            result = await contract.functions.quoteExactInputSingle(
                (
                    AsyncWeb3.to_checksum_address(token_in),
                    AsyncWeb3.to_checksum_address(token_out),
                    amount_in,
                    fee,
                    0,  # sqrtPriceLimitX96 = 0 means no limit
                )
            ).call()

            amount_out = result[0]
            gas_estimate = result[3]

            return {
                "amount_out": amount_out,
                "amount_in": amount_in,
                "fee_tier": fee,
                "gas_estimate": gas_estimate,
                "token_in": token_in,
                "token_out": token_out,
            }
        except Exception as e:
            logger.error("quote_failed", error=str(e), chain_id=chain_id)
            raise

    def encode_swap(
        self,
        chain_id: int,
        token_in: str,
        token_out: str,
        amount_in: int,
        amount_out_min: int,
        recipient: str,
        fee: int = 3000,
        deadline_seconds: int = 300,
    ) -> tuple[str, bytes]:
        """Encode a swap transaction's calldata.

        Returns:
            Tuple of (router_address, calldata).
        """
        provider = self._providers[chain_id]
        router_address = self._routers[chain_id]

        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(router_address),
            abi=SWAP_ROUTER_ABI,
        )

        deadline = int(time.time()) + deadline_seconds

        data = contract.functions.exactInputSingle(
            (
                AsyncWeb3.to_checksum_address(token_in),
                AsyncWeb3.to_checksum_address(token_out),
                fee,
                AsyncWeb3.to_checksum_address(recipient),
                deadline,
                amount_in,
                amount_out_min,
                0,  # sqrtPriceLimitX96
            )
        )._encode_transaction_data()

        calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data
        return router_address, calldata
