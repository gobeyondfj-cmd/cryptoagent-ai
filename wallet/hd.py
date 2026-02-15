"""BIP-44 HD wallet derivation for EVM chains.

Derivation path: m/44'/60'/0'/0/N
Uses eth-account for key derivation from mnemonic seed phrases.
"""

from __future__ import annotations

from dataclasses import dataclass

from eth_account import Account
from eth_account.hdaccount import generate_mnemonic

# BIP-44 path for Ethereum: m/44'/60'/0'/0/{index}
_BIP44_BASE_PATH = "m/44'/60'/0'/0"


@dataclass
class DerivedWallet:
    """A wallet derived from an HD seed."""

    address: str
    private_key: bytes
    derivation_path: str
    index: int


def generate_seed_phrase(strength: int = 128) -> str:
    """Generate a new BIP-39 mnemonic seed phrase.

    Args:
        strength: Entropy bits — 128 for 12 words, 256 for 24 words.
    """
    return generate_mnemonic(num_words=12 if strength <= 128 else 24, lang="english")


def derive_wallet(mnemonic: str, index: int = 0) -> DerivedWallet:
    """Derive an EVM wallet from a mnemonic at the given BIP-44 index.

    Args:
        mnemonic: BIP-39 mnemonic phrase.
        index: Child index in the derivation path.

    Returns:
        DerivedWallet with address, private key bytes, and path.
    """
    Account.enable_unaudited_hdwallet_features()
    path = f"{_BIP44_BASE_PATH}/{index}"
    acct = Account.from_mnemonic(mnemonic, account_path=path)
    return DerivedWallet(
        address=acct.address,
        private_key=acct.key,
        derivation_path=path,
        index=index,
    )


def derive_wallets(mnemonic: str, count: int = 5) -> list[DerivedWallet]:
    """Derive multiple wallets from a single mnemonic."""
    return [derive_wallet(mnemonic, i) for i in range(count)]
