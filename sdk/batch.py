"""Batch transfer helpers — send to multiple recipients sequentially."""

from __future__ import annotations

import structlog
from web3 import AsyncWeb3

from chain.client import ChainClient
from chain.constants import ERC20_ABI
from core.types import TransactionReceipt, TransactionRequest

logger = structlog.get_logger(__name__)


async def batch_transfer_eth(
    client: ChainClient,
    chain_id: int,
    recipients: dict[str, float],
) -> list[TransactionReceipt | Exception]:
    """Send native ETH to multiple recipients sequentially.

    Returns a list with one entry per recipient — either a TransactionReceipt
    on success or an Exception on failure.  Failures do not abort the batch.
    """
    results: list[TransactionReceipt | Exception] = []
    for addr, amount in recipients.items():
        try:
            value_wei = AsyncWeb3.to_wei(amount, "ether")
            receipt = await client.send_eth(
                chain_id, addr, value_wei, f"Batch send {amount} ETH to {addr}"
            )
            results.append(receipt)
            logger.info("batch_eth_sent", to=addr, amount=amount)
        except Exception as e:
            logger.warning("batch_eth_failed", to=addr, amount=amount, error=str(e))
            results.append(e)
    return results


async def batch_transfer_token(
    client: ChainClient,
    chain_id: int,
    token_address: str,
    decimals: int,
    recipients: dict[str, float],
) -> list[TransactionReceipt | Exception]:
    """Send ERC-20 tokens to multiple recipients sequentially.

    Returns a list with one entry per recipient — either a TransactionReceipt
    on success or an Exception on failure.  Failures do not abort the batch.
    """
    provider = client._get_provider(chain_id)
    contract = provider.w3.eth.contract(
        address=AsyncWeb3.to_checksum_address(token_address),
        abi=ERC20_ABI,
    )

    results: list[TransactionReceipt | Exception] = []
    for addr, amount in recipients.items():
        try:
            raw_amount = int(amount * (10 ** decimals))
            data = contract.functions.transfer(
                AsyncWeb3.to_checksum_address(addr), raw_amount
            )._encode_transaction_data()
            calldata = bytes.fromhex(data[2:]) if isinstance(data, str) else data

            request = TransactionRequest(
                chain_id=chain_id,
                to=token_address,
                data=calldata,
                description=f"Batch send {amount} tokens to {addr}",
            )
            receipt = await client.send_transaction(request)
            results.append(receipt)
            logger.info("batch_token_sent", to=addr, amount=amount)
        except Exception as e:
            logger.warning("batch_token_failed", to=addr, amount=amount, error=str(e))
            results.append(e)
    return results
