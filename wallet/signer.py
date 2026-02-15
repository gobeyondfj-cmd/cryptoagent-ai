"""Transaction signing — decrypts the key, signs, then zeroes the key."""

from __future__ import annotations

from eth_account import Account
from eth_account.signers.local import LocalAccount
import structlog

from core.exceptions import SigningError
from wallet.manager import WalletManager

logger = structlog.get_logger(__name__)


class TransactionSigner:
    """Signs transactions using encrypted wallet keys."""

    def __init__(self, wallet_manager: WalletManager, wallet_name: str, password: str) -> None:
        self._wallet_manager = wallet_manager
        self._wallet_name = wallet_name
        self._password = password
        self._address = wallet_manager.load_wallet_address(wallet_name)

    @property
    def address(self) -> str:
        return self._address

    def sign_transaction(self, tx_dict: dict) -> bytes:
        """Sign a raw transaction dict and return the signed raw bytes.

        The private key is decrypted, used, and immediately zeroed.
        """
        pk_bytes = bytearray(self._wallet_manager.load_private_key(
            self._wallet_name, self._password
        ))
        try:
            acct: LocalAccount = Account.from_key(bytes(pk_bytes))
            signed = acct.sign_transaction(tx_dict)
            logger.info(
                "transaction_signed",
                wallet=self._wallet_name,
                to=tx_dict.get("to"),
                chain_id=tx_dict.get("chainId"),
            )
            return signed.raw_transaction
        except Exception as e:
            raise SigningError(f"Failed to sign transaction: {e}") from e
        finally:
            # Zero private key bytes
            for i in range(len(pk_bytes)):
                pk_bytes[i] = 0

    def sign_message(self, message: bytes) -> bytes:
        """Sign an arbitrary message (EIP-191 personal sign)."""
        pk_bytes = bytearray(self._wallet_manager.load_private_key(
            self._wallet_name, self._password
        ))
        try:
            from eth_account.messages import encode_defunct
            acct = Account.from_key(bytes(pk_bytes))
            msg = encode_defunct(primitive=message)
            signed = acct.sign_message(msg)
            return signed.signature
        except Exception as e:
            raise SigningError(f"Failed to sign message: {e}") from e
        finally:
            for i in range(len(pk_bytes)):
                pk_bytes[i] = 0
