"""Paper Desk: fills, risk rules, strategies, the backtester and the desk loop.

Market data is recorded: ``tests/data/btcusdt_1h_2025_11.json`` holds Binance's public
BTCUSDT hourly candles for November 2025. Order books are built per test so each case
controls the depth it needs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kestrel.paper.account import Account
from kestrel.paper.backtest import rolling_band, run_backtest
from kestrel.paper.desk import BotSpec, PaperDesk, PaperStore, ProRequired, StartSpec
from kestrel.paper.fills import CostModel, OrderRejected, fill_from_book, fill_from_candle, limit_touched, round_down
from kestrel.paper.models import Candle, MarketRules, OrderBook, OrderRequest, OrderType, Position, Side
from kestrel.paper.risk import RiskEngine, RiskLimits
from kestrel.paper.strategies import STRATEGIES, SmaCross, atr, next_order, rsi, sma

DATA = Path(__file__).parent / "data" / "btcusdt_1h_2025_11.json"
RULES = MarketRules(
    symbol="BTC/USDT", base="BTC", quote="USDT", taker_fee=0.001, maker_fee=0.001, amount_step=1e-5, min_notional=5
)
AUD = MarketRules(symbol="BTC/AUD", base="BTC", quote="AUD", taker_fee=0.002, maker_fee=0.001, amount_step=1e-6, min_notional=10)


@pytest.fixture(scope="module")
def candles() -> list[Candle]:
    return [Candle.from_ccxt(r) for r in json.loads(DATA.read_text())["candles"]]


def book(mid: float, depth: float = 0.5, levels: int = 20, spread_bps: float = 4.0, symbol: str = "BTC/AUD") -> OrderBook:
    half = mid * spread_bps / 2 / 1e4
    tick = mid * 0.0002
    return OrderBook(
        symbol=symbol,
        bids=[(mid - half - i * tick, depth) for i in range(levels)],
        asks=[(mid + half + i * tick, depth) for i in range(levels)],
    )


# ----- fills -------------------------------------------------------------------


def test_round_down_has_no_float_drift() -> None:
    assert round_down(0.3, 0.1) == 0.3
    assert round_down(0.12345678, 1e-5) == 0.12345
    assert round_down(1.0, 1e-8) == 1.0


def test_market_buy_walks_the_book_and_pays_taker_fee() -> None:
    b = book(100_000, depth=0.1)
    fill = fill_from_book(Side.BUY, 0.25, b, AUD)
    assert fill is not None
    assert fill.amount == pytest.approx(0.25)
    # 0.1 at level 0, 0.1 at level 1, 0.05 at level 2: average sits above the best ask
    expected = (b.asks[0][0] * 0.1 + b.asks[1][0] * 0.1 + b.asks[2][0] * 0.05) / 0.25
    assert fill.price == pytest.approx(expected)
    assert fill.slippage_bps > 2.0  # worse than half the spread
    assert fill.fee == pytest.approx(fill.notional * AUD.taker_fee)
    assert not fill.partial


def test_order_bigger_than_the_book_fills_partly() -> None:
    fill = fill_from_book(Side.SELL, 5.0, book(100_000, depth=0.1, levels=10), AUD)
    assert fill is not None and fill.partial
    assert fill.amount == pytest.approx(1.0)


def test_limit_that_does_not_cross_fills_nothing() -> None:
    b = book(100_000)
    assert fill_from_book(Side.BUY, 0.1, b, AUD, limit_price=99_000) is None


def test_venue_minimums_are_enforced() -> None:
    with pytest.raises(OrderRejected, match="minimum"):
        fill_from_book(Side.BUY, 0.00005, book(100_000), AUD)  # worth A$5, minimum A$10


def test_candle_fill_impact_grows_with_size(candles: list[Candle]) -> None:
    c = candles[100]
    small = fill_from_candle(Side.BUY, 0.01, c.open, c, RULES, CostModel())
    big = fill_from_candle(Side.BUY, 5.0, c.open, c, RULES, CostModel())
    assert small.price > c.open
    assert big.slippage_bps > small.slippage_bps
    huge = fill_from_candle(Side.BUY, c.volume, c.open, c, RULES, CostModel())
    assert huge.partial and huge.amount == pytest.approx(round_down(c.volume * 0.1, RULES.amount_step))


def test_resting_limit_needs_price_to_trade_through() -> None:
    assert not limit_touched(Side.BUY, 100.0, low=100.0, high=105.0)
    assert limit_touched(Side.BUY, 100.0, low=99.9, high=105.0)
    assert limit_touched(Side.SELL, 100.0, low=95.0, high=100.1)


# ----- account and risk --------------------------------------------------------


def test_round_trip_profit_includes_both_fees() -> None:
    acct = Account.new(10_000, quote="AUD")
    buy = fill_from_book(Side.BUY, 0.05, book(100_000, depth=1), AUD)
    assert buy is not None
    acct.apply(buy, "BTC/AUD", 1, "test", stop_price=95_000)
    sell = fill_from_book(Side.SELL, 0.05, book(110_000, depth=1), AUD)
    assert sell is not None
    trade = acct.apply(sell, "BTC/AUD", 2, "test")
    expected = (sell.notional - sell.fee) - (buy.notional + buy.fee)
    assert trade.pnl == pytest.approx(expected)
    assert acct.cash == pytest.approx(10_000 + expected)
    assert acct.positions == {}


def test_cannot_sell_more_than_held() -> None:
    acct = Account.new(10_000)
    sell = fill_from_book(Side.SELL, 0.01, book(100_000), AUD)
    assert sell is not None
    with pytest.raises(ValueError, match="spot only"):
        acct.apply(sell, "BTC/AUD", 1, "test")


def _review(req: OrderRequest, acct: Account | None = None, price: float = 100_000, limits: RiskLimits | None = None):  # type: ignore[no-untyped-def]
    return RiskEngine(limits).review(req, acct or Account.new(10_000), {"BTC/AUD": price}, AUD)


def test_buy_without_stop_is_refused() -> None:
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, amount=0.01))
    assert not d.approved and "stop price" in d.reason


def test_stop_must_be_below_entry_and_sensible() -> None:
    assert "below the entry" in _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=101_000)).reason
    assert "noise" in _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=99_950)).reason
    assert "isn't a protective stop" in _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=50_000)).reason


def test_size_from_stop_risks_half_a_percent() -> None:
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=98_000))
    assert d.approved
    loss_at_stop = d.amount * (100_000 - 98_000) + d.amount * (100_000 + 98_000) * AUD.taker_fee
    assert loss_at_stop == pytest.approx(50.0, rel=0.01)  # 0.5% of A$10,000


def test_oversized_buy_is_shrunk_with_a_reason() -> None:
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, amount=1.0, stop_price=98_000))
    assert d.approved and d.amount < 0.03
    assert any("Reduced" in n for n in d.notes)


def test_position_cap_applies_with_a_wide_stop() -> None:
    # A 1% stop with 1% risk would put about 70% of equity in one coin; the 25%-per-coin cap wins.
    limits = RiskLimits(risk_per_trade_pct=1.0)
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=99_000), limits=limits)
    assert d.approved
    assert d.amount * 100_000 <= 2_500 + 1e-6
    assert any("per coin" in n for n in d.notes)


def test_max_open_positions() -> None:
    acct = Account.new(10_000)
    for i, sym in enumerate(["ETH/AUD", "SOL/AUD", "XRP/AUD"]):
        acct.positions[sym] = Position(symbol=sym, amount=1, avg_price=10, opened_at=i, cost=10)
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=98_000), acct)
    assert not d.approved and "open positions" in d.reason


def test_daily_loss_stop_pauses_buys_but_not_sells() -> None:
    acct = Account.new(10_000)
    buy = fill_from_book(Side.BUY, 0.02, book(100_000, depth=1), AUD)
    assert buy is not None
    acct.apply(buy, "BTC/AUD", 1, "t", stop_price=50_000)
    acct.cash -= 400  # simulate a bad day elsewhere
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=98_000), acct)
    assert not d.approved and d.reason.startswith("Daily loss stop")
    assert _review(OrderRequest(symbol="BTC/AUD", side=Side.SELL), acct).approved


def test_sell_without_position_is_refused_no_shorting() -> None:
    d = _review(OrderRequest(symbol="BTC/AUD", side=Side.SELL, amount=0.1))
    assert not d.approved and "no shorting" in d.reason


def test_risk_limits_cannot_be_set_outside_safe_ranges() -> None:
    with pytest.raises(ValueError):
        RiskLimits(risk_per_trade_pct=5)
    with pytest.raises(ValueError):
        RiskLimits(max_total_exposure_pct=150)


def test_orders_have_no_way_to_move_funds() -> None:
    fields = set(OrderRequest.model_fields)
    assert not fields & {"withdraw", "transfer", "address", "destination", "to"}
    assert not any(hasattr(Account, name) for name in ("withdraw", "transfer", "send"))


# ----- indicators and strategies -----------------------------------------------


def test_indicators_on_known_series() -> None:
    assert sma([1, 2, 3, 4], 2) == 3.5
    assert sma([1, 2], 3) is None
    assert rsi([float(i) for i in range(30)]) == 100.0
    flat = [Candle(ts=i, open=10, high=11, low=9, close=10, volume=1) for i in range(20)]
    assert atr(flat) == pytest.approx(2.0)


def test_sma_cross_enters_on_the_cross_only() -> None:
    s = SmaCross(fast=2, slow=4)
    down = [Candle(ts=i, open=p, high=p + 1, low=p - 1, close=p, volume=1) for i, p in enumerate(range(40, 20, -1))]
    up = [*down, Candle(ts=20, open=21, high=29, low=21, close=28, volume=1)]
    assert s.signal(down, False) is None
    sig = s.signal(up, False)
    assert sig is not None and sig.action == "enter" and sig.stop is not None and sig.stop < 28


def test_next_order_never_buys_while_holding() -> None:
    s = SmaCross(fast=2, slow=4)
    closes = [*range(40, 20, -1), 28]
    cs = [Candle(ts=i, open=p, high=p + 1, low=p - 1, close=p, volume=1) for i, p in enumerate(closes)]
    acct = Account.new(1000)
    order = next_order(s, "BTC/AUD", cs, acct)
    assert order is not None and order.side is Side.BUY and order.stop_price is not None
    acct.positions["BTC/AUD"] = Position(symbol="BTC/AUD", amount=1, avg_price=8, cost=8)
    assert next_order(s, "BTC/AUD", cs, acct) is None


# ----- backtester --------------------------------------------------------------


def test_backtest_is_deterministic(candles: list[Candle]) -> None:
    a = run_backtest(candles, STRATEGIES["sma_cross"], RULES)
    b = run_backtest(candles, STRATEGIES["sma_cross"], RULES)
    assert a.model_dump() == b.model_dump()


def test_backtest_on_recorded_data(candles: list[Candle]) -> None:
    r = run_backtest(candles, STRATEGIES["sma_cross"], RULES)
    assert r.buy_hold_pct == pytest.approx((candles[-1].close / candles[0].open - 1) * 100, abs=0.01)
    assert r.round_trips >= 1 and r.fees_paid > 0
    assert r.avg_slippage_bps is not None and r.avg_slippage_bps >= 5.0
    assert "Simulated" in r.note
    # No stop-out may lose much more than the 0.5% risk budget (A$50 on A$10,000).
    for t in r.trades:
        if t.reason == "Stop hit":
            assert t.pnl is not None and t.pnl > -80


def test_backtest_fills_at_the_next_open_not_the_signal_close(candles: list[Candle]) -> None:
    r = run_backtest(candles, STRATEGIES["breakout"], RULES)
    by_ts = {c.ts: c for c in candles}
    entries = [t for t in r.trades if t.side is Side.BUY]
    assert entries
    for t in entries:
        c = by_ts[t.ts]
        assert t.price == pytest.approx(c.open * (1 + t.slippage_bps / 1e4))


def test_backtest_needs_enough_history(candles: list[Candle]) -> None:
    with pytest.raises(ValueError, match="candles"):
        run_backtest(candles[:100], STRATEGIES["rsi_dip"], RULES)


def test_rolling_band_needs_more_than_30_days() -> None:
    day = 86_400_000
    assert rolling_band([(i * day, 100.0 + i) for i in range(30)]) is None
    band = rolling_band([(i * day, 100.0 * (1.001**i)) for i in range(120)])
    assert band is not None and band[0] <= band[1]
    assert band[0] == pytest.approx(3.04, abs=0.1)


# ----- the desk ----------------------------------------------------------------


class FakeMarket:
    venue = "btcmarkets"

    def __init__(self, mid: float = 100_000.0, history: list[Candle] | None = None) -> None:
        self.mid = mid
        self.depth = 1.0
        self.history_candles = history or []
        self.closed = False

    async def rules(self, symbol: str) -> MarketRules:
        base, quote = symbol.split("/")
        return AUD.model_copy(update={"symbol": symbol, "base": base, "quote": quote})

    async def order_book(self, symbol: str) -> OrderBook:
        return book(self.mid, depth=self.depth, symbol=symbol)

    async def candles(self, symbol: str, timeframe: str, limit: int = 400) -> list[Candle]:
        return self.history_candles[-limit:]

    async def history(self, symbol: str, timeframe: str, days: int) -> list[Candle]:
        return self.history_candles

    async def close(self) -> None:
        self.closed = True


class Clock:
    def __init__(self) -> None:
        self.t = 1_764_000_000_000

    def __call__(self) -> int:
        return self.t


def make_desk(tmp_path: Path, market: FakeMarket, pro: bool = False) -> tuple[PaperDesk, Clock]:
    clock = Clock()
    desk = PaperDesk(PaperStore(tmp_path / "k.db"), lambda venue: market, is_pro=lambda: pro, clock=clock)
    desk.start(StartSpec(starting_cash=10_000))
    return desk, clock


async def test_desk_market_buy_then_stop_out(tmp_path: Path) -> None:
    market = FakeMarket()
    desk, clock = make_desk(tmp_path, market)
    res = await desk.place(OrderRequest(symbol="BTC/AUD", side=Side.BUY, stop_price=98_000))
    assert res.decision.approved and res.trade is not None
    status = await desk.status()
    assert status["cash"] < 10_000 and len(status["positions"]) == 1
    assert status["positions"][0]["price_is_live"]

    market.mid = 97_000
    clock.t += 60_000
    notes = await desk.tick()
    assert notes
    status = await desk.status()
    assert status["positions"] == []
    sells = [t for t in status["trades"] if t["side"] == "sell"]
    assert sells and sells[0]["reason"] == "Stop hit"
    assert sells[0]["pnl"] < 0 and sells[0]["pnl"] > -90  # about 0.5% plus the gap below the stop


async def test_desk_refusal_is_explained_and_logged(tmp_path: Path) -> None:
    desk, _ = make_desk(tmp_path, FakeMarket())
    res = await desk.place(OrderRequest(symbol="BTC/AUD", side=Side.BUY, amount=0.01))
    assert not res.decision.approved and "stop price" in res.message
    assert any("Refused" in e["message"] for e in desk.events())


async def test_desk_limit_order_rests_then_fills_as_maker(tmp_path: Path) -> None:
    market = FakeMarket()
    desk, clock = make_desk(tmp_path, market)
    res = await desk.place(
        OrderRequest(symbol="BTC/AUD", side=Side.BUY, type=OrderType.LIMIT, limit_price=99_000, stop_price=97_000)
    )
    assert res.trade is None and res.resting_order_id
    assert len(desk.open_orders()) == 1
    market.mid = 98_900
    clock.t += 60_000
    await desk.tick()
    assert desk.open_orders() == []
    trade = desk.trades()[0]
    assert trade["liquidity"] == "maker" and trade["price"] == 99_000


async def test_quote_currency_must_match_account(tmp_path: Path) -> None:
    desk, _ = make_desk(tmp_path, FakeMarket())
    with pytest.raises(ValueError, match="AUD"):
        await desk.place(OrderRequest(symbol="BTC/USDT", side=Side.BUY, stop_price=98_000))


async def test_free_version_runs_one_bot_with_the_free_strategy(tmp_path: Path) -> None:
    desk, _ = make_desk(tmp_path, FakeMarket())
    with pytest.raises(ProRequired):
        desk.add_bot(BotSpec(strategy="breakout"))
    desk.add_bot(BotSpec(strategy="sma_cross"))
    with pytest.raises(ProRequired, match="one paper bot"):
        desk.add_bot(BotSpec(strategy="sma_cross", symbol="ETH/AUD"))


async def test_pro_runs_more_bots_and_strategies(tmp_path: Path) -> None:
    desk, _ = make_desk(tmp_path, FakeMarket(), pro=True)
    desk.add_bot(BotSpec(strategy="breakout"))
    desk.add_bot(BotSpec(strategy="rsi_dip", symbol="ETH/AUD"))
    with pytest.raises(ValueError, match="already trades"):
        desk.add_bot(BotSpec(strategy="sma_cross"))
    assert len(desk.bots()) == 2


async def test_bot_acts_once_per_closed_candle(tmp_path: Path, candles: list[Candle]) -> None:
    # Find the first candle where the trend strategy signals an entry, and stop the history there.
    strat = STRATEGIES["sma_cross"]
    acct = Account.new(10_000)
    cut = next(i for i in range(strat.warmup, len(candles)) if next_order(strat, "BTC/AUD", candles[: i + 1], acct))
    history = candles[: cut + 1]
    market = FakeMarket(mid=history[-1].close, history=history)
    desk, clock = make_desk(tmp_path, market)
    desk.add_bot(BotSpec(strategy="sma_cross"))
    await desk.tick()
    trades = desk.trades()
    assert len(trades) == 1 and trades[0]["side"] == "buy" and trades[0]["bot_id"] == 1
    clock.t += 60_000
    await desk.tick()  # same candle: no second order
    assert len(desk.trades()) == 1
    assert "Filled" in desk.bots()[0]["last_note"]


async def test_live_mode_is_always_locked(tmp_path: Path) -> None:
    desk, clock = make_desk(tmp_path, FakeMarket())
    clock.t += 45 * 86_400_000
    gate = (await desk.status())["gate"]
    assert gate["locked"] is True
    legal = gate["checks"][-1]
    assert legal["done"] is False and "AFSL" in legal["detail"]
    assert gate["checks"][0]["done"] is True


async def test_status_before_start(tmp_path: Path) -> None:
    desk = PaperDesk(PaperStore(tmp_path / "k.db"), lambda v: FakeMarket())
    status = await desk.status()
    assert status["started"] is False and "btcmarkets" in status["venues"]
