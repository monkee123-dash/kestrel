"""Built-in paper strategies, and the one function that turns a strategy's signal into an order.

Strategies only *suggest*. ``next_order`` turns a signal into an ``OrderRequest``, and the
risk engine decides whether it goes ahead and how big it is. The backtester and the live
paper desk both call ``next_order``, so a strategy behaves the same in both.

Each strategy is a long-only, rules-based classic, written out plainly so the user can
read what it does. None of them is a recommendation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from kestrel.paper.account import Account
from kestrel.paper.models import Candle, OrderRequest, Side


@dataclass(frozen=True)
class Signal:
    action: Literal["enter", "exit"]
    reason: str
    stop: float | None = None


def sma(values: Sequence[float], n: int) -> float | None:
    if n <= 0 or len(values) < n:
        return None
    return sum(values[-n:]) / n


def atr(candles: Sequence[Candle], n: int = 14) -> float | None:
    """Average true range with Wilder's smoothing."""
    if len(candles) < n + 1:
        return None
    trs = [
        max(c.high - c.low, abs(c.high - prev.close), abs(c.low - prev.close))
        for prev, c in zip(candles[:-1], candles[1:], strict=False)
    ]
    value = sum(trs[:n]) / n
    for tr in trs[n:]:
        value = (value * (n - 1) + tr) / n
    return value


def rsi(closes: Sequence[float], n: int = 14) -> float | None:
    """Relative strength index with Wilder's smoothing."""
    if len(closes) < n + 1:
        return None
    diffs = [b - a for a, b in zip(closes[:-1], closes[1:], strict=False)]
    gain = sum(max(d, 0) for d in diffs[:n]) / n
    loss = sum(max(-d, 0) for d in diffs[:n]) / n
    for d in diffs[n:]:
        gain = (gain * (n - 1) + max(d, 0)) / n
        loss = (loss * (n - 1) + max(-d, 0)) / n
    if loss == 0:
        return 100.0
    return 100 - 100 / (1 + gain / loss)


class Strategy(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def title(self) -> str: ...
    @property
    def summary(self) -> str: ...
    @property
    def warmup(self) -> int: ...
    @property
    def free(self) -> bool: ...

    def signal(self, candles: Sequence[Candle], in_position: bool) -> Signal | None: ...


@dataclass(frozen=True)
class SmaCross:
    fast: int = 20
    slow: int = 50
    atr_mult: float = 2.0
    id: str = "sma_cross"
    title: str = "Trend follow (moving-average cross)"
    summary: str = (
        "Buys when the 20-candle average price crosses above the 50-candle average, with a stop two average ranges "
        "below. Sells when it crosses back under. Catches long trends; loses small amounts often in sideways markets."
    )
    free: bool = True

    @property
    def warmup(self) -> int:
        return self.slow + 1

    def signal(self, candles: Sequence[Candle], in_position: bool) -> Signal | None:
        closes = [c.close for c in candles]
        f_now, s_now = sma(closes, self.fast), sma(closes, self.slow)
        f_prev, s_prev = sma(closes[:-1], self.fast), sma(closes[:-1], self.slow)
        if None in (f_now, s_now, f_prev, s_prev):
            return None
        assert f_now is not None and s_now is not None and f_prev is not None and s_prev is not None
        if not in_position and f_prev <= s_prev and f_now > s_now:
            a = atr(candles[-max(self.slow * 2, 30) :])
            if a is None:
                return None
            return Signal(
                "enter", f"{self.fast}-candle average crossed above the {self.slow}", stop=closes[-1] - self.atr_mult * a
            )
        if in_position and f_prev >= s_prev and f_now < s_now:
            return Signal("exit", f"{self.fast}-candle average crossed below the {self.slow}")
        return None


@dataclass(frozen=True)
class Breakout:
    entry: int = 20
    exit: int = 10
    atr_mult: float = 2.0
    id: str = "breakout"
    title: str = "Breakout (20-candle high)"
    summary: str = (
        "Buys when the price closes above the highest high of the last 20 candles, with a stop two average ranges below. "
        "Sells when it closes below the lowest low of the last 10. A classic channel breakout."
    )
    free: bool = False

    @property
    def warmup(self) -> int:
        return self.entry + 15

    def signal(self, candles: Sequence[Candle], in_position: bool) -> Signal | None:
        if len(candles) < self.warmup:
            return None
        last = candles[-1]
        prior = candles[:-1]
        if not in_position:
            high = max(c.high for c in prior[-self.entry :])
            if last.close > high:
                a = atr(candles[-40:])
                if a is None:
                    return None
                return Signal(
                    "enter", f"closed above the {self.entry}-candle high of {high:,.2f}", stop=last.close - self.atr_mult * a
                )
            return None
        low = min(c.low for c in prior[-self.exit :])
        if last.close < low:
            return Signal("exit", f"closed below the {self.exit}-candle low of {low:,.2f}")
        return None


@dataclass(frozen=True)
class RsiDip:
    period: int = 14
    buy_below: float = 30.0
    sell_above: float = 55.0
    trend: int = 200
    atr_mult: float = 2.5
    id: str = "rsi_dip"
    title: str = "Buy the dip in an uptrend (RSI)"
    summary: str = (
        "Buys when the 14-candle RSI drops under 30 while the price is above its 200-candle average, with a stop two and a "
        "half average ranges below. Sells when RSI recovers above 55. Mean reversion; it suffers in steady downtrends."
    )
    free: bool = False

    @property
    def warmup(self) -> int:
        return self.trend + 1

    def signal(self, candles: Sequence[Candle], in_position: bool) -> Signal | None:
        closes = [c.close for c in candles]
        value = rsi(closes[-(self.period * 6) :], self.period)
        trend = sma(closes, self.trend)
        if value is None or trend is None:
            return None
        if not in_position and value < self.buy_below and closes[-1] > trend:
            a = atr(candles[-40:])
            if a is None:
                return None
            return Signal("enter", f"RSI {value:.0f} in an uptrend", stop=closes[-1] - self.atr_mult * a)
        if in_position and value > self.sell_above:
            return Signal("exit", f"RSI recovered to {value:.0f}")
        return None


STRATEGIES: dict[str, Strategy] = {s.id: s for s in (SmaCross(), Breakout(), RsiDip())}
LOOKBACK = 400  # candles a strategy sees each step; enough for every built-in


def next_order(strategy: Strategy, symbol: str, candles: Sequence[Candle], account: Account) -> OrderRequest | None:
    """The single path from a strategy's view of closed candles to a suggested order."""
    pos = account.positions.get(symbol)
    sig = strategy.signal(candles[-LOOKBACK:], pos is not None)
    if sig is None:
        return None
    if sig.action == "enter" and pos is None and sig.stop is not None and sig.stop > 0:
        return OrderRequest(symbol=symbol, side=Side.BUY, stop_price=sig.stop, reason=f"{strategy.title}: {sig.reason}")
    if sig.action == "exit" and pos is not None:
        return OrderRequest(symbol=symbol, side=Side.SELL, amount=pos.amount, reason=f"{strategy.title}: {sig.reason}")
    return None
