"""Strategy templates — DCA, yield optimization, rebalance."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import structlog

from core.agent import Agent

logger = structlog.get_logger(__name__)


@dataclass
class StrategyConfig:
    """Configuration for a strategy."""

    name: str
    type: str
    interval_seconds: float = 300.0
    params: dict[str, Any] = field(default_factory=dict)


class Strategy(ABC):
    """Base class for automated strategies."""

    def __init__(self, config: StrategyConfig) -> None:
        self.config = config

    @abstractmethod
    async def execute(self, agent: Agent) -> str:
        """Execute one iteration of the strategy. Returns description of action taken."""
        ...


class DCAStrategy(Strategy):
    """Dollar-Cost Averaging — periodically buy a fixed USD amount of a token."""

    async def execute(self, agent: Agent) -> str:
        token = self.config.params.get("token", "WETH")
        amount_usd = self.config.params.get("amount_usd", 10.0)
        chain_id = self.config.params.get("chain_id", 8453)

        prompt = (
            f"Execute a DCA buy: spend approximately ${amount_usd} worth of USDC "
            f"to buy {token} on chain {chain_id}. Check current prices and execute "
            f"the swap if conditions are reasonable."
        )
        response = await agent.prompt(prompt)
        logger.info("dca_executed", token=token, amount_usd=amount_usd, response=response[:200])
        return response


class YieldStrategy(Strategy):
    """Yield optimization — supply idle stablecoins to best lending rate."""

    async def execute(self, agent: Agent) -> str:
        chain_id = self.config.params.get("chain_id", 8453)

        prompt = (
            f"Check Aave V3 supply rates on chain {chain_id} for USDC and DAI. "
            f"If there's idle stablecoin balance in the wallet, consider supplying "
            f"to Aave for yield. Report what you find and any actions taken."
        )
        response = await agent.prompt(prompt)
        logger.info("yield_check", chain_id=chain_id, response=response[:200])
        return response


class RebalanceStrategy(Strategy):
    """Portfolio rebalance — maintain target allocation percentages."""

    async def execute(self, agent: Agent) -> str:
        targets = self.config.params.get("targets", {"ETH": 60, "USDC": 40})
        chain_id = self.config.params.get("chain_id", 8453)

        target_str = ", ".join(f"{k}: {v}%" for k, v in targets.items())
        prompt = (
            f"Check current portfolio on chain {chain_id} and compare to target "
            f"allocation: {target_str}. If any position is more than 5% off target, "
            f"suggest and execute rebalancing trades."
        )
        response = await agent.prompt(prompt)
        logger.info("rebalance_check", targets=targets, response=response[:200])
        return response


def create_strategy(config: StrategyConfig) -> Strategy:
    """Factory: create a strategy from config."""
    strategy_map = {
        "dca": DCAStrategy,
        "yield": YieldStrategy,
        "rebalance": RebalanceStrategy,
    }
    cls = strategy_map.get(config.type)
    if cls is None:
        raise ValueError(f"Unknown strategy type: {config.type}")
    return cls(config)
