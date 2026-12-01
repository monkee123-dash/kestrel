"""Public market data through CCXT: order books, candles and each pair's trading rules.

Only public endpoints are used. Kestrel never asks for exchange API keys, so it can't
place, move or withdraw anything on an exchange even by mistake.
"""

from __future__ import annotations

import time
from typing import Any, Protocol

from kestrel.paper.models import Candle, MarketRules, OrderBook
from kestrel.shield.sources import SourceUnavailable

# name, and whether the venue publishes candles (needed for bots and backtests).
VENUES: dict[str, tuple[str, bool]] = {
    "btcmarkets": ("BTC Markets (Australia)", True),
    "kraken": ("Kraken", True),
    "coinbase": ("Coinbase", True),
    "binance": ("Binance", True),
    "okx": ("OKX", True),
    "independentreserve": ("Independent Reserve (Australia)", False),
    "coinspot": ("CoinSpot (Australia)", False),
}
DEFAULT_VENUE = "btcmarkets"
DEFAULT_SYMBOL = "BTC/AUD"
TIMEFRAMES: dict[str, int] = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
MAX_HISTORY_CANDLES = 5_000


class MarketData(Protocol):
    venue: str

    async def rules(self, symbol: str) -> MarketRules: ...
    async def order_book(self, symbol: str) -> OrderBook: ...
    async def candles(self, symbol: str, timeframe: str, limit: int = 400) -> list[Candle]: ...
    async def history(self, symbol: str, timeframe: str, days: int) -> list[Candle]: ...
    async def close(self) -> None: ...


def closed_only(candles: list[Candle], timeframe: str, now_ms: int) -> list[Candle]:
    """Drop the last candle if it hasn't closed yet, so strategies never act on a half-formed bar."""
    tf = TIMEFRAMES[timeframe]
    return [c for c in candles if c.ts + tf <= now_ms]


class CcxtMarket:
    def __init__(self, venue: str = DEFAULT_VENUE) -> None:
        if venue not in VENUES:
            raise ValueError(f"Unsupported venue {venue!r}. Choose one of: {', '.join(VENUES)}")
        self.venue = venue
        self._ex: Any = None

    @property
    def label(self) -> str:
        return VENUES[self.venue][0]

    async def _exchange(self) -> Any:
        if self._ex is None:
            import ccxt.async_support as ccxt_async

            ex = getattr(ccxt_async, self.venue)({"enableRateLimit": True, "timeout": 15_000, "aiohttp_trust_env": True})
            try:
                await ex.load_markets()
            except Exception as exc:
                await ex.close()
                raise SourceUnavailable(f"{self.label} didn't answer ({type(exc).__name__}).") from exc
            self._ex = ex
        return self._ex

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        ex = await self._exchange()
        try:
            return await getattr(ex, method)(*args, **kwargs)
        except Exception as exc:
            name = type(exc).__name__
            if name in ("BadSymbol", "BadRequest"):
                raise ValueError(f"{self.label} doesn't list {args[0] if args else 'that pair'}.") from exc
            raise SourceUnavailable(f"{self.label} didn't answer ({name}).") from exc

    async def rules(self, symbol: str) -> MarketRules:
        ex = await self._exchange()
        if symbol not in ex.markets:
            raise ValueError(f"{self.label} doesn't list {symbol}.")
        m = ex.markets[symbol]
        import ccxt

        def step(value: Any, default: float) -> float:
            if value is None:
                return default
            if ex.precisionMode == ccxt.TICK_SIZE:
                return float(value)
            return float(10 ** -int(value))

        limits = m.get("limits") or {}
        return MarketRules(
            symbol=symbol,
            base=m["base"],
            quote=m["quote"],
            taker_fee=float(m.get("taker") or 0.002),
            maker_fee=float(m.get("maker") or 0.001),
            amount_step=step((m.get("precision") or {}).get("amount"), 1e-8),
            price_step=step((m.get("precision") or {}).get("price"), 0.01),
            min_amount=float((limits.get("amount") or {}).get("min") or 0.0),
            min_notional=float((limits.get("cost") or {}).get("min") or 0.0),
        )

    async def order_book(self, symbol: str) -> OrderBook:
        raw = await self._call("fetch_order_book", symbol, 50)
        return OrderBook(
            symbol=symbol,
            bids=[(float(p), float(a)) for p, a, *_ in raw.get("bids", [])],
            asks=[(float(p), float(a)) for p, a, *_ in raw.get("asks", [])],
            ts=int(raw.get("timestamp") or time.time() * 1000),
        )

    async def candles(self, symbol: str, timeframe: str, limit: int = 400) -> list[Candle]:
        if not VENUES[self.venue][1]:
            raise ValueError(f"{self.label} doesn't publish price candles, so bots and backtests can't use it.")
        rows = await self._call("fetch_ohlcv", symbol, timeframe, None, limit)
        return closed_only([Candle.from_ccxt(r) for r in rows], timeframe, int(time.time() * 1000))

    async def history(self, symbol: str, timeframe: str, days: int) -> list[Candle]:
        tf = TIMEFRAMES[timeframe]
        now = int(time.time() * 1000)
        since = now - days * 86_400_000
        out: list[Candle] = []
        while since < now and len(out) < MAX_HISTORY_CANDLES:
            rows = await self._call("fetch_ohlcv", symbol, timeframe, since, 500)
            batch = [Candle.from_ccxt(r) for r in rows if not out or r[0] > out[-1].ts]
            if not batch:
                break
            out.extend(batch)
            since = batch[-1].ts + tf
        return closed_only(out, timeframe, now)

    async def close(self) -> None:
        if self._ex is not None:
            await self._ex.close()
            self._ex = None
