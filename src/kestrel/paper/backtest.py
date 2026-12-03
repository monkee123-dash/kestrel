"""Backtester: replays candles through the same strategy, risk and account code the paper desk uses.

Order of events in each candle, chosen to avoid look-ahead:

1. An order suggested at the previous candle's close fills at this candle's open,
   with spread, market impact and taker fees.
2. If the low reaches an open position's stop, it sells at the stop (or at the open, if
   the price gapped through the stop), with slippage.
3. Equity is marked at the close.
4. The strategy sees candles up to and including this close, and may suggest an order
   for the next open.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from pydantic import BaseModel, Field

from kestrel.paper.account import Account
from kestrel.paper.fills import CostModel, OrderRejected, fill_from_candle
from kestrel.paper.models import Candle, MarketRules, OrderRequest, Side, Trade
from kestrel.paper.risk import RiskEngine, RiskLimits
from kestrel.paper.strategies import Strategy, next_order

MAX_CURVE_POINTS = 300
DAY_MS = 86_400_000

SIMULATED_NOTE = (
    "Simulated results on past prices. They include fees, spread and estimated market impact, but real trading can "
    "differ, and past results don't predict future ones."
)


class BacktestResult(BaseModel):
    strategy: str
    strategy_title: str
    symbol: str
    timeframe: str
    start: int
    end: int
    candles: int
    starting_cash: float
    ending_equity: float
    return_pct: float
    buy_hold_pct: float
    max_drawdown_pct: float
    round_trips: int
    win_rate_pct: float | None
    fees_paid: float
    avg_slippage_bps: float | None
    time_in_market_pct: float
    open_position: bool
    band_30d: tuple[float, float] | None = Field(
        default=None, description="10th and 90th percentile of rolling 30-day returns, for the paper-to-live gate"
    )
    rejections: dict[str, int] = Field(default_factory=dict)
    equity_curve: list[tuple[int, float]] = Field(default_factory=list)
    trades: list[Trade] = Field(default_factory=list)
    limits: RiskLimits
    note: str = SIMULATED_NOTE


def _reason_key(reason: str) -> str:
    """Group refusals that differ only in their numbers ("down 3.2% today", "down 3.4% today")."""
    head, sep, _ = reason.partition(":")
    return head if sep and head in ("Daily loss stop", "Drawdown stop") else reason


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def rolling_band(curve: list[tuple[int, float]], window_ms: int = 30 * DAY_MS) -> tuple[float, float] | None:
    """10th–90th percentile of returns over every 30-day window in the curve."""
    if len(curve) < 2 or curve[-1][0] - curve[0][0] < window_ms * 1.5:
        return None
    rets: list[float] = []
    j = 0
    for i in range(len(curve)):
        while curve[i][0] - curve[j][0] > window_ms:
            j += 1
        if curve[i][0] - curve[j][0] >= window_ms * 0.97 and curve[j][1] > 0:
            rets.append((curve[i][1] / curve[j][1] - 1) * 100)
    if len(rets) < 5:
        return None
    rets.sort()
    return (round(_percentile(rets, 0.1), 2), round(_percentile(rets, 0.9), 2))


def _downsample(curve: list[tuple[int, float]]) -> list[tuple[int, float]]:
    if len(curve) <= MAX_CURVE_POINTS:
        return [(t, round(v, 2)) for t, v in curve]
    step = len(curve) / MAX_CURVE_POINTS
    picked = [curve[int(i * step)] for i in range(MAX_CURVE_POINTS - 1)] + [curve[-1]]
    return [(t, round(v, 2)) for t, v in picked]


def run_backtest(
    candles: Sequence[Candle],
    strategy: Strategy,
    rules: MarketRules,
    *,
    timeframe: str = "1h",
    limits: RiskLimits | None = None,
    cost: CostModel | None = None,
    starting_cash: float = 10_000.0,
) -> BacktestResult:
    if len(candles) <= strategy.warmup + 1:
        raise ValueError(f"Need more than {strategy.warmup + 1} candles for this strategy; got {len(candles)}.")
    cost = cost or CostModel()
    risk = RiskEngine(limits)
    symbol = rules.symbol
    account = Account.new(starting_cash, quote=rules.quote, now_ms=candles[0].ts)
    trades: list[Trade] = []
    rejections: Counter[str] = Counter()
    curve: list[tuple[int, float]] = []
    bars_in_market = 0
    pending: OrderRequest | None = None
    peak = starting_cash
    max_dd = 0.0

    for i, c in enumerate(candles):
        open_prices = {symbol: c.open}
        account.mark(open_prices, c.ts)
        if pending is not None:
            decision = risk.review(pending, account, open_prices, rules)
            if decision.approved:
                try:
                    fill = fill_from_candle(pending.side, decision.amount, c.open, c, rules, cost)
                    trades.append(account.apply(fill, symbol, c.ts, pending.reason, pending.stop_price))
                except (OrderRejected, ValueError) as exc:
                    rejections[str(exc)] += 1
            else:
                rejections[_reason_key(decision.reason)] += 1
            pending = None

        pos = account.positions.get(symbol)
        if pos is not None and pos.stop_price is not None and c.low <= pos.stop_price:
            level = min(pos.stop_price, c.open)
            try:
                fill = fill_from_candle(Side.SELL, pos.amount, level, c, rules, cost)
                trades.append(account.apply(fill, symbol, c.ts, "Stop hit"))
            except (OrderRejected, ValueError) as exc:
                rejections[str(exc)] += 1

        if symbol in account.positions:
            bars_in_market += 1
        eq = account.mark({symbol: c.close}, c.ts)
        curve.append((c.ts, eq))
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak * 100 if peak else 0.0)

        if i + 1 >= strategy.warmup and i + 1 < len(candles):
            pending = next_order(strategy, symbol, candles[: i + 1], account)

    sells = [t for t in trades if t.side is Side.SELL and t.pnl is not None]
    wins = sum(1 for t in sells if (t.pnl or 0) > 0)
    slips = [t.slippage_bps for t in trades]
    end_eq = curve[-1][1]
    first, last = candles[0], candles[-1]
    return BacktestResult(
        strategy=strategy.id,
        strategy_title=strategy.title,
        symbol=symbol,
        timeframe=timeframe,
        start=first.ts,
        end=last.ts,
        candles=len(candles),
        starting_cash=starting_cash,
        ending_equity=round(end_eq, 2),
        return_pct=round((end_eq / starting_cash - 1) * 100, 2),
        buy_hold_pct=round((last.close / first.open - 1) * 100, 2),
        max_drawdown_pct=round(max_dd, 2),
        round_trips=len(sells),
        win_rate_pct=round(wins / len(sells) * 100, 1) if sells else None,
        fees_paid=round(account.fees_paid, 2),
        avg_slippage_bps=round(sum(slips) / len(slips), 2) if slips else None,
        time_in_market_pct=round(bars_in_market / len(candles) * 100, 1),
        open_position=symbol in account.positions,
        band_30d=rolling_band(curve),
        rejections=dict(rejections),
        equity_curve=_downsample(curve),
        trades=trades,
        limits=risk.limits,
    )
