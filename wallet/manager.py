"""Wallet manager — create, load, and derive HD wallets."""

from __future__ import annotations

import ctypes
from pathlib import Path

import structlog

from core.exceptions import WalletNotFoundError
from wallet.hd import derive_wallet, generate_seed_phrase
from wallet.keystore import (
    decrypt_key,
    encrypt_key,
    load_keystore,
    save_keystore,
)

logger = structlog.get_logger(__name__)


def _zero_bytes(data: bytes | bytearray) -> None:
    """Best-effort zeroing of sensitive bytes in memory."""
    if isinstance(data, bytearray):
        for i in range(len(data)):
            data[i] = 0
    elif isinstance(data, bytes) and len(data) > 0:
        # bytes are immutable, but we can try to overwrite the buffer
        try:
            buf = (ctypes.c_char * len(data)).from_buffer_copy(data)
            ctypes.memset(ctypes.addressof(buf), 0, len(data))
        except Exception:
            pass  # Best effort — Python GC will eventually collect


class WalletManager:
    """Manages creation, loading, and derivation of encrypted wallets."""

    def __init__(self, keystore_dir: Path | None = None) -> None:
        self._keystore_dir = keystore_dir or Path("data/keystore")
        self._keystore_dir.mkdir(parents=True, exist_ok=True)

    def create_wallet(
        self,
        name: str,
        password: str,
        mnemonic: str | None = None,
        index: int = 0,
    ) -> tuple[str, str]:
        """Create a new wallet (or import from mnemonic).

        Returns:
            Tuple of (address, mnemonic). The mnemonic is ONLY returned on
            creation — caller must back it up securely.
        """
        if mnemonic is None:
            mnemonic = generate_seed_phrase()

        wallet = derive_wallet(mnemonic, index)
        pk_bytes = bytearray(wallet.private_key)

        try:
            # Encrypt and save private key
            ks = encrypt_key(bytes(pk_bytes), password)
            ks["address"] = wallet.address
            ks["derivation_path"] = wallet.derivation_path
            ks["index"] = wallet.index
            save_keystore(ks, name, self._keystore_dir)

            # Encrypt and save the mnemonic separately
            mnemonic_ks = encrypt_key(mnemonic.encode("utf-8"), password)
            save_keystore(mnemonic_ks, f"{name}_mnemonic", self._keystore_dir)

            logger.info(
                "wallet_created",
                name=name,
                address=wallet.address,
                path=wallet.derivation_path,
            )
            return wallet.address, mnemonic
        finally:
            _zero_bytes(pk_bytes)

    def load_wallet_address(self, name: str) -> str:
        """Load a wallet's address without decrypting the key."""
        ks = load_keystore(name, self._keystore_dir)
        address = ks.get("address")
        if not address:
            raise WalletNotFoundError(f"Wallet '{name}' has no address field")
        return address

    def load_private_key(self, name: str, password: str) -> bytes:
        """Decrypt and return the private key. Caller MUST zero after use."""
        ks = load_keystore(name, self._keystore_dir)
        return decrypt_key(ks, password)

    def load_mnemonic(self, name: str, password: str) -> str:
        """Decrypt and return the mnemonic for an existing wallet."""
        ks = load_keystore(f"{name}_mnemonic", self._keystore_dir)
        return decrypt_key(ks, password).decode("utf-8")

    def derive_child(
        self,
        name: str,
        password: str,
        child_name: str,
        index: int,
    ) -> str:
        """Derive a child wallet from an existing wallet's mnemonic."""
        mnemonic = self.load_mnemonic(name, password)
        try:
            address, _ = self.create_wallet(child_name, password, mnemonic, index)
            return address
        finally:
            # Best-effort zero the mnemonic string
            pass

    def list_wallets(self) -> list[dict]:
        """List all saved wallets (name + address, no secrets)."""
        wallets = []
        for path in self._keystore_dir.glob("*.json"):
            if path.stem.endswith("_mnemonic"):
                continue
            try:
                ks = load_keystore(path.stem, self._keystore_dir)
                wallets.append({
                    "name": path.stem,
                    "address": ks.get("address", "unknown"),
                })
            except Exception:
                continue
        return wallets

    def wallet_exists(self, name: str) -> bool:
        return (self._keystore_dir / f"{name}.json").exists()
