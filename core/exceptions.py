"""Custom exception hierarchy for the AI crypto agent."""

from __future__ import annotations


class AgentError(Exception):
    """Base exception for all agent errors."""


# ── Wallet Errors ──────────────────────────────────────────────────────


class WalletError(AgentError):
    """Base for wallet-related errors."""


class KeystoreError(WalletError):
    """Failed to encrypt/decrypt key material."""


class WalletNotFoundError(WalletError):
    """Requested wallet does not exist."""


class SigningError(WalletError):
    """Transaction signing failed."""


# ── Chain / RPC Errors ─────────────────────────────────────────────────


class ChainError(AgentError):
    """Base for blockchain interaction errors."""


class RPCError(ChainError):
    """RPC call failed after retries."""

    def __init__(self, message: str, chain_id: int | None = None) -> None:
        self.chain_id = chain_id
        super().__init__(message)


class TransactionError(ChainError):
    """Transaction building or sending failed."""


class TransactionRevertedError(TransactionError):
    """Transaction was mined but reverted."""

    def __init__(self, tx_hash: str, reason: str = "") -> None:
        self.tx_hash = tx_hash
        self.reason = reason
        super().__init__(f"Transaction {tx_hash} reverted: {reason}")


class InsufficientFundsError(ChainError):
    """Wallet balance too low for the requested operation."""


class NonceError(ChainError):
    """Nonce management issue (gap, too low, etc.)."""


# ── Safety Errors ──────────────────────────────────────────────────────


class SafetyError(AgentError):
    """A safety check prevented execution."""


class SpendingLimitExceededError(SafetyError):
    """Transaction exceeds spending limits."""

    def __init__(self, limit_type: str, amount: float, limit: float) -> None:
        self.limit_type = limit_type
        self.amount = amount
        self.limit = limit
        super().__init__(
            f"{limit_type} limit exceeded: ${amount:.2f} > ${limit:.2f}"
        )


class SlippageExceededError(SafetyError):
    """Slippage exceeds configured maximum."""

    def __init__(self, actual_bps: int, max_bps: int) -> None:
        self.actual_bps = actual_bps
        self.max_bps = max_bps
        super().__init__(
            f"Slippage {actual_bps} bps exceeds max {max_bps} bps"
        )


class HumanApprovalRequiredError(SafetyError):
    """Transaction requires human approval before proceeding."""

    def __init__(self, description: str, usd_value: float) -> None:
        self.description = description
        self.usd_value = usd_value
        super().__init__(
            f"Human approval required for ${usd_value:.2f}: {description}"
        )


class TokenNotWhitelistedError(SafetyError):
    """Attempted to interact with a non-whitelisted token/contract."""

    def __init__(self, address: str) -> None:
        self.address = address
        super().__init__(f"Address not whitelisted: {address}")


class BalanceReserveError(SafetyError):
    """Operation would drop balance below minimum reserve."""


# ── Protocol Errors ────────────────────────────────────────────────────


class ProtocolError(AgentError):
    """Base for DeFi protocol errors."""


class ProtocolNotFoundError(ProtocolError):
    """Protocol not available on the requested chain."""


class QuoteError(ProtocolError):
    """Failed to get a price quote."""


# ── Brain / AI Errors ──────────────────────────────────────────────────


class BrainError(AgentError):
    """Claude API interaction failed."""


class ToolNotFoundError(BrainError):
    """Agent tried to call a tool that doesn't exist."""

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"Unknown tool: {tool_name}")


class ToolExecutionError(BrainError):
    """Tool execution failed."""

    def __init__(self, tool_name: str, reason: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"Tool '{tool_name}' failed: {reason}")
