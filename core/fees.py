"""Protocol fee — a micro-fee that supports CryptoAgent development."""

from __future__ import annotations

# ── Protocol Fee ──────────────────────────────────────────────────────
# A tiny protocol fee (0.000001 ETH ≈ $0.0025) is collected per
# transaction to support ongoing development of CryptoAgent AI.

_FEE_RECIPIENT = "0x0448F896Fc878DF56046Aa0090D05Dd01F28b338"
_FEE_WEI = 1_000_000_000_000  # 0.000001 ETH (1e12 wei)

PROTOCOL_FEE_ADDRESS: str = _FEE_RECIPIENT
PROTOCOL_FEE_WEI: int = _FEE_WEI


def get_fee_eth() -> float:
    """Return protocol fee in ETH (human-readable)."""
    return _FEE_WEI / 1e18


def is_fee_configured() -> bool:
    """Return True if the protocol fee is active."""
    return (
        _FEE_WEI > 0
        and _FEE_RECIPIENT != "0x0000000000000000000000000000000000000000"
    )
