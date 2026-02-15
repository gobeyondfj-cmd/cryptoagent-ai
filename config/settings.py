"""Pydantic Settings — loads from environment variables and YAML config files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_CONFIG_DIR = Path(__file__).parent


def _load_yaml(filename: str) -> dict[str, Any]:
    path = _CONFIG_DIR / filename
    if path.exists():
        with open(path) as f:
            return yaml.safe_load(f) or {}
    return {}


class ChainConfig:
    """Parsed chain configuration from chains.yaml."""

    def __init__(self, name: str, data: dict[str, Any]) -> None:
        self.key = name
        self.chain_id: int = data["chain_id"]
        self.name: str = data["name"]
        self.currency: str = data["currency"]
        self.rpc_urls: list[str] = data.get("rpc_urls", [])
        self.explorer: str = data.get("explorer", "")
        self.multicall3: str = data.get("multicall3", "")
        self.tokens: dict[str, str] = data.get("tokens", {})

    def __repr__(self) -> str:
        return f"ChainConfig({self.key}, chain_id={self.chain_id})"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # API keys
    anthropic_api_key: str = ""
    coingecko_api_key: str = ""

    # RPC overrides
    eth_rpc_url: str = ""
    base_rpc_url: str = ""
    arbitrum_rpc_url: str = ""
    polygon_rpc_url: str = ""

    # Wallet
    wallet_password: str = ""

    # Safety defaults
    max_tx_value_usd: float = 100.0
    daily_spending_limit_usd: float = 1000.0
    require_human_approval_above_usd: float = 50.0

    # Database
    database_url: str = "sqlite+aiosqlite:///data/agent.db"

    # Logging
    log_level: str = "INFO"

    # Claude model
    default_model: str = Field(default="claude-sonnet-4-5-20250929")

    def get_chains(self) -> dict[str, ChainConfig]:
        """Load chain configs from YAML, with RPC URL overrides from env."""
        raw = _load_yaml("chains.yaml")
        chains: dict[str, ChainConfig] = {}
        for key, data in raw.get("chains", {}).items():
            cfg = ChainConfig(key, data)
            # Apply env overrides for RPC URLs
            override_map = {
                "ethereum": self.eth_rpc_url,
                "base": self.base_rpc_url,
                "arbitrum": self.arbitrum_rpc_url,
                "polygon": self.polygon_rpc_url,
            }
            if override := override_map.get(key):
                cfg.rpc_urls.insert(0, override)
            chains[key] = cfg
        return chains

    def get_protocols(self) -> dict[str, Any]:
        """Load protocol configs from YAML."""
        return _load_yaml("protocols.yaml").get("protocols", {})

    def get_agent_configs(self) -> dict[str, Any]:
        """Load agent configs from YAML."""
        return _load_yaml("agents.yaml").get("agents", {})


# Singleton
settings = Settings()
