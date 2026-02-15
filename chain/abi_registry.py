"""ABI loading and caching registry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chain.constants import ERC20_ABI

# Built-in ABIs
_BUILTIN_ABIS: dict[str, list[dict[str, Any]]] = {
    "erc20": ERC20_ABI,
}

# File-based ABI cache
_ABI_DIR = Path("config/abis")
_cache: dict[str, list[dict[str, Any]]] = {}


def get_abi(name: str) -> list[dict[str, Any]]:
    """Get an ABI by name.

    Checks built-in ABIs first, then file cache, then config/abis/ directory.
    """
    # Built-in
    if name in _BUILTIN_ABIS:
        return _BUILTIN_ABIS[name]

    # Memory cache
    if name in _cache:
        return _cache[name]

    # Load from file
    path = _ABI_DIR / f"{name}.json"
    if path.exists():
        with open(path) as f:
            abi = json.load(f)
        _cache[name] = abi
        return abi

    raise ValueError(f"ABI not found: {name}")


def register_abi(name: str, abi: list[dict[str, Any]]) -> None:
    """Register an ABI in the runtime cache."""
    _cache[name] = abi


def save_abi(name: str, abi: list[dict[str, Any]]) -> Path:
    """Save an ABI to the config/abis directory."""
    _ABI_DIR.mkdir(parents=True, exist_ok=True)
    path = _ABI_DIR / f"{name}.json"
    with open(path, "w") as f:
        json.dump(abi, f, indent=2)
    _cache[name] = abi
    return path
