"""Price aggregator — Chainlink on-chain oracles + HTTP API fallback."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
import structlog

from events.bus import Event, EventBus

logger = structlog.get_logger(__name__)

# Simple price cache
_price_cache: dict[str, tuple[float, float]] = {}  # symbol -> (price, timestamp)
_CACHE_TTL = 60.0  # seconds


class PriceFeed:
    """Aggregated price feed with caching."""

    def __init__(
        self,
        event_bus: EventBus | None = None,
        coingecko_api_key: str = "",
    ) -> None:
        self._bus = event_bus
        self._api_key = coingecko_api_key
        self._http = httpx.AsyncClient(timeout=10.0)

    async def get_price(self, symbol: str) -> float:
        """Get USD price for a token symbol (e.g., 'ETH', 'USDC')."""
        symbol_upper = symbol.upper()

        # Check cache
        if symbol_upper in _price_cache:
            price, ts = _price_cache[symbol_upper]
            if time.time() - ts < _CACHE_TTL:
                return price

        # Stablecoins
        if symbol_upper in ("USDC", "USDT", "DAI", "USDC.E", "USDBC"):
            _price_cache[symbol_upper] = (1.0, time.time())
            return 1.0

        # Try CoinGecko API
        try:
            price = await self._fetch_coingecko(symbol_upper)
            if price > 0:
                _price_cache[symbol_upper] = (price, time.time())
                if self._bus:
                    await self._bus.publish(Event(
                        topic="price.update",
                        data={"symbol": symbol_upper, "price_usd": price},
                        source="price_feed",
                    ))
                return price
        except Exception as e:
            logger.warning("price_fetch_failed", symbol=symbol_upper, error=str(e))

        # Fallback: return cached even if stale
        if symbol_upper in _price_cache:
            return _price_cache[symbol_upper][0]

        return 0.0

    async def _fetch_coingecko(self, symbol: str) -> float:
        """Fetch price from CoinGecko API."""
        # Map common symbols to CoinGecko IDs
        symbol_map = {
            "ETH": "ethereum",
            "WETH": "ethereum",
            "BTC": "bitcoin",
            "WBTC": "wrapped-bitcoin",
            "MATIC": "matic-network",
            "WMATIC": "matic-network",
            "ARB": "arbitrum",
            "LINK": "chainlink",
            "UNI": "uniswap",
            "AAVE": "aave",
        }
        cg_id = symbol_map.get(symbol)
        if not cg_id:
            return 0.0

        url = f"https://api.coingecko.com/api/v3/simple/price?ids={cg_id}&vs_currencies=usd"
        headers = {}
        if self._api_key:
            headers["x-cg-demo-api-key"] = self._api_key

        resp = await self._http.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return float(data.get(cg_id, {}).get("usd", 0.0))

    async def get_prices(self, symbols: list[str]) -> dict[str, float]:
        """Get prices for multiple symbols."""
        tasks = {s: self.get_price(s) for s in symbols}
        results = {}
        for symbol, coro in tasks.items():
            try:
                results[symbol] = await coro
            except Exception:
                results[symbol] = 0.0
        return results

    async def close(self) -> None:
        await self._http.aclose()
