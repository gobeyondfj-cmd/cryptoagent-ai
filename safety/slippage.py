"""Slippage protection for swap operations."""

from __future__ import annotations

import structlog

from core.exceptions import SlippageExceededError

logger = structlog.get_logger(__name__)


def check_slippage(
    expected_amount: int,
    minimum_amount: int,
    max_slippage_bps: int = 100,
) -> int:
    """Validate slippage and compute minimum output.

    Args:
        expected_amount: Expected output amount from the quoter.
        minimum_amount: Proposed minimum output (with slippage applied).
        max_slippage_bps: Maximum allowed slippage in basis points.

    Returns:
        The validated minimum amount.

    Raises:
        SlippageExceededError: If implied slippage exceeds the max.
    """
    if expected_amount <= 0:
        return minimum_amount

    implied_slippage_bps = ((expected_amount - minimum_amount) * 10_000) // expected_amount

    if implied_slippage_bps > max_slippage_bps:
        raise SlippageExceededError(int(implied_slippage_bps), max_slippage_bps)

    logger.debug(
        "slippage_ok",
        expected=expected_amount,
        minimum=minimum_amount,
        slippage_bps=implied_slippage_bps,
        max_bps=max_slippage_bps,
    )
    return minimum_amount


def compute_min_output(expected_amount: int, max_slippage_bps: int = 100) -> int:
    """Compute minimum acceptable output given max slippage.

    Args:
        expected_amount: Expected output from quoter.
        max_slippage_bps: Maximum slippage in basis points (100 = 1%).

    Returns:
        Minimum acceptable output amount.
    """
    return expected_amount - (expected_amount * max_slippage_bps // 10_000)
