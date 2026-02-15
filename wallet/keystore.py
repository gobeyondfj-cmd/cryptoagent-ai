"""Fernet + PBKDF2 encrypted key storage.

Private keys are encrypted at rest using Fernet symmetric encryption.
The encryption key is derived from a user password via PBKDF2-HMAC-SHA256
with 600,000 iterations.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from core.exceptions import KeystoreError

_PBKDF2_ITERATIONS = 600_000
_SALT_LENGTH = 32
_KEYSTORE_DIR = Path("data/keystore")


def _derive_key(password: str, salt: bytes) -> bytes:
    """Derive a 32-byte Fernet key from password + salt."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_ITERATIONS,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def encrypt_key(private_key: bytes, password: str) -> dict:
    """Encrypt a private key and return a JSON-serializable keystore dict.

    Returns:
        dict with keys: ciphertext (base64), salt (base64), iterations.
    """
    salt = os.urandom(_SALT_LENGTH)
    fernet_key = _derive_key(password, salt)
    fernet = Fernet(fernet_key)
    ciphertext = fernet.encrypt(private_key)

    return {
        "version": 1,
        "ciphertext": base64.b64encode(ciphertext).decode(),
        "salt": base64.b64encode(salt).decode(),
        "iterations": _PBKDF2_ITERATIONS,
        "kdf": "pbkdf2-hmac-sha256",
    }


def decrypt_key(keystore: dict, password: str) -> bytes:
    """Decrypt a private key from a keystore dict.

    Returns:
        Raw private key bytes.

    Raises:
        KeystoreError: If decryption fails (wrong password or corrupt data).
    """
    try:
        salt = base64.b64decode(keystore["salt"])
        ciphertext = base64.b64decode(keystore["ciphertext"])
        iterations = keystore.get("iterations", _PBKDF2_ITERATIONS)

        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=iterations,
        )
        fernet_key = base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))
        fernet = Fernet(fernet_key)
        return fernet.decrypt(ciphertext)
    except InvalidToken:
        raise KeystoreError("Decryption failed — wrong password or corrupted keystore")
    except Exception as e:
        raise KeystoreError(f"Keystore decryption error: {e}") from e


def save_keystore(keystore: dict, name: str, directory: Path | None = None) -> Path:
    """Persist keystore dict to a JSON file."""
    directory = directory or _KEYSTORE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    with open(path, "w") as f:
        json.dump(keystore, f, indent=2)
    path.chmod(0o600)
    return path


def load_keystore(name: str, directory: Path | None = None) -> dict:
    """Load a keystore dict from a JSON file."""
    directory = directory or _KEYSTORE_DIR
    path = directory / f"{name}.json"
    if not path.exists():
        raise KeystoreError(f"Keystore not found: {path}")
    with open(path) as f:
        return json.load(f)
