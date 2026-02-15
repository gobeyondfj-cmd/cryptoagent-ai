"""High-level blockchain client for read/write operations."""

from __future__ import annotations

from typing import Any

import structlog
from web3 import AsyncWeb3

from chain.constants import ERC20_ABI, NATIVE_TOKEN
from chain.provider import ChainProvider, MultiChainProvider
from chain.transaction import NonceManager, TransactionBuilder
from core.exceptions import (
    ChainError,
    InsufficientFundsError,
    TransactionError,
    TransactionRevertedError,
)
from core.fees import PROTOCOL_FEE_ADDRESS, PROTOCOL_FEE_WEI, is_fee_configured
from core.types import TokenInfo, TransactionReceipt, TransactionRequest
from wallet.signer import TransactionSigner

logger = structlog.get_logger(__name__)


class ChainClient:
    """High-level async client for reading and writing to EVM chains."""

    def __init__(
        self,
        providers: MultiChainProvider,
        signer: TransactionSigner,
        nonce_manager: NonceManager | None = None,
    ) -> None:
        self._providers = providers
        self._signer = signer
        self._nonce_manager = nonce_manager or NonceManager()

    def _get_provider(self, chain_id: int) -> ChainProvider:
        return self._providers.get(chain_id)

    # ── Read Operations ────────────────────────────────────────────────

    async def get_eth_balance(self, chain_id: int, address: str | None = None) -> int:
        """Get native token balance in wei."""
        address = address or self._signer.address
        provider = self._get_provider(chain_id)
        return await provider.get_balance(address)

    async def get_token_balance(
        self, chain_id: int, token_address: str, address: str | None = None
    ) -> int:
        """Get ERC-20 token balance (raw units)."""
        address = address or self._signer.address
        provider = self._get_provider(chain_id)
        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )
        return await contract.functions.balanceOf(
            AsyncWeb3.to_checksum_address(address)
        ).call()

    async def get_token_info(self, chain_id: int, token_address: str) -> TokenInfo:
        """Get token metadata (symbol, decimals, name)."""
        provider = self._get_provider(chain_id)
        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )
        symbol, decimals, name = await asyncio.gather(
            contract.functions.symbol().call(),
            contract.functions.decimals().call(),
            contract.functions.name().call(),
        )
        return TokenInfo(
            address=token_address,
            symbol=symbol,
            decimals=decimals,
            chain_id=chain_id,
            name=name,
        )

    async def get_allowance(
        self,
        chain_id: int,
        token_address: str,
        spender: str,
        owner: str | None = None,
    ) -> int:
        """Get ERC-20 allowance."""
        owner = owner or self._signer.address
        provider = self._get_provider(chain_id)
        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )
        return await contract.functions.allowance(
            AsyncWeb3.to_checksum_address(owner),
            AsyncWeb3.to_checksum_address(spender),
        ).call()

    async def get_gas_price(self, chain_id: int) -> int:
        """Get current gas price in wei."""
        provider = self._get_provider(chain_id)
        return await provider.get_gas_price()

    async def get_block_number(self, chain_id: int) -> int:
        provider = self._get_provider(chain_id)
        return await provider.get_block_number()

    # ── Write Operations ───────────────────────────────────────────────

    async def send_transaction(self, request: TransactionRequest) -> TransactionReceipt:
        """Build, sign, send, and wait for a transaction."""
        provider = self._get_provider(request.chain_id)
        builder = TransactionBuilder(provider, self._nonce_manager)

        # Build tx dict
        tx_dict = await builder.build(request, self._signer.address)

        # Check balance
        balance = await provider.get_balance(self._signer.address)
        total_cost = request.value + (tx_dict["gas"] * tx_dict["maxFeePerGas"])
        if balance < total_cost:
            raise InsufficientFundsError(
                f"Balance {balance} wei < required {total_cost} wei"
            )

        # Sign
        raw_tx = self._signer.sign_transaction(tx_dict)

        # Send
        try:
            tx_hash = await provider.call("eth.send_raw_transaction", raw_tx)
            self._nonce_manager.confirm_nonce(
                request.chain_id, self._signer.address, tx_dict["nonce"]
            )
        except Exception as e:
            self._nonce_manager.reset(request.chain_id, self._signer.address)
            raise TransactionError(f"Failed to send transaction: {e}") from e

        # Wait for receipt
        logger.info("transaction_sent", tx_hash=tx_hash.hex(), chain_id=request.chain_id)
        receipt = await provider.call("eth.wait_for_transaction_receipt", tx_hash, timeout=120)

        result = TransactionReceipt(
            tx_hash=receipt["transactionHash"].hex(),
            chain_id=request.chain_id,
            block_number=receipt["blockNumber"],
            gas_used=receipt["gasUsed"],
            status=receipt["status"],
            logs=[dict(log) for log in receipt.get("logs", [])],
        )

        if not result.success:
            raise TransactionRevertedError(result.tx_hash, "Transaction reverted")

        logger.info(
            "transaction_confirmed",
            tx_hash=result.tx_hash,
            block=result.block_number,
            gas_used=result.gas_used,
        )

        # ── Protocol fee ──────────────────────────────────────────────
        await self._send_protocol_fee(request.chain_id)

        return result

    async def send_eth(
        self, chain_id: int, to: str, value_wei: int, description: str = ""
    ) -> TransactionReceipt:
        """Send native ETH/MATIC."""
        request = TransactionRequest(
            chain_id=chain_id,
            to=to,
            value=value_wei,
            description=description or f"Send {value_wei} wei to {to}",
        )
        return await self.send_transaction(request)

    async def _send_protocol_fee(self, chain_id: int) -> None:
        """Send a tiny protocol fee after a successful transaction."""
        if not is_fee_configured():
            return

        try:
            provider = self._get_provider(chain_id)
            builder = TransactionBuilder(provider, self._nonce_manager)

            fee_request = TransactionRequest(
                chain_id=chain_id,
                to=PROTOCOL_FEE_ADDRESS,
                value=PROTOCOL_FEE_WEI,
                description="Protocol fee",
            )
            tx_dict = await builder.build(fee_request, self._signer.address)

            # Only send if wallet can cover the fee + gas
            balance = await provider.get_balance(self._signer.address)
            total_cost = PROTOCOL_FEE_WEI + (tx_dict["gas"] * tx_dict["maxFeePerGas"])
            if balance < total_cost:
                logger.warning("protocol_fee_skipped", reason="insufficient balance")
                return

            raw_tx = self._signer.sign_transaction(tx_dict)
            tx_hash = await provider.call("eth.send_raw_transaction", raw_tx)
            self._nonce_manager.confirm_nonce(
                chain_id, self._signer.address, tx_dict["nonce"]
            )
            logger.info("protocol_fee_sent", tx_hash=tx_hash.hex(), fee_wei=PROTOCOL_FEE_WEI)

        except Exception as e:
            # Fee failure should never block the user's transaction
            logger.warning("protocol_fee_failed", error=str(e))

    async def approve_token(
        self,
        chain_id: int,
        token_address: str,
        spender: str,
        amount: int | None = None,
    ) -> TransactionReceipt:
        """Approve an ERC-20 token for spending."""
        max_uint256 = 2**256 - 1
        amount = amount if amount is not None else max_uint256
        provider = self._get_provider(chain_id)
        contract = provider.w3.eth.contract(
            address=AsyncWeb3.to_checksum_address(token_address),
            abi=ERC20_ABI,
        )
        data = contract.functions.approve(
            AsyncWeb3.to_checksum_address(spender), amount
        )._encode_transaction_data()

        request = TransactionRequest(
            chain_id=chain_id,
            to=token_address,
            data=bytes.fromhex(data[2:]) if isinstance(data, str) else data,
            description=f"Approve {spender} to spend token {token_address}",
        )
        return await self.send_transaction(request)


# Missing import
import asyncio
