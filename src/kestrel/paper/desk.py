"""The paper desk: one simulated account, filled against live public order books.

Manual paper orders and strategy bots both go through ``PaperDesk.place``: the risk
engine reviews the order, then the fill simulator prices it against the venue's current
order book. ``tick`` checks stops, resting limit orders and bots; the app calls it once
a minute while it's open, and ``kestrel paper run`` does the same in a terminal.

Live trading is not part of Kestrel. ``live_gate`` reports the conditions it would need
and always returns ``locked``.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from kestrel.paper.account import Account
from kestrel.paper.fills import OrderRejected, fill_from_book, maker_fill
from kestrel.paper.market import DEFAULT_SYMBOL, DEFAULT_VENUE, TIMEFRAMES, VENUES, MarketData
from kestrel.paper.models import MarketRules, OrderRequest, OrderType, Side, Trade
from kestrel.paper.risk import Decision, RiskEngine, RiskLimits
from kestrel.paper.strategies import LOOKBACK, STRATEGIES, next_order

GATE_DAYS = 30
GATE_MIN_ROUND_TRIPS = 10
FREE_BOTS = 1
PRO_BOTS = 5
EQUITY_POINT_EVERY_MS = 15 * 60_000
DAY_MS = 86_400_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_account (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    venue TEXT NOT NULL,
    state_json TEXT NOT NULL,
    limits_json TEXT NOT NULL,
    prices_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, amount REAL NOT NULL, price REAL NOT NULL,
    fee REAL NOT NULL, slippage_bps REAL NOT NULL, liquidity TEXT NOT NULL, reason TEXT NOT NULL, pnl REAL,
    bot_id INTEGER
);
CREATE TABLE IF NOT EXISTS paper_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at INTEGER NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, amount REAL NOT NULL,
    limit_price REAL NOT NULL, stop_price REAL, reason TEXT NOT NULL, bot_id INTEGER
);
CREATE TABLE IF NOT EXISTS paper_bots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    last_candle INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, band_json TEXT, last_note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS paper_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_equity (ts INTEGER PRIMARY KEY, equity REAL NOT NULL);
"""


class ProRequired(Exception):
    """The feature needs a Kestrel Pro licence."""


class PlaceResult(BaseModel):
    decision: Decision
    trade: Trade | None = None
    resting_order_id: int | None = None
    message: str = ""


class BotSpec(BaseModel):
    strategy: str
    symbol: str = DEFAULT_SYMBOL
    timeframe: str = "1h"
    band_30d: tuple[float, float] | None = None


class StartSpec(BaseModel):
    starting_cash: float = Field(default=10_000, ge=100, le=10_000_000)
    venue: str = DEFAULT_VENUE
    quote: str = "AUD"


def now_ms() -> int:
    return int(time.time() * 1000)


class PaperStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db


class PaperDesk:
    def __init__(
        self,
        store: PaperStore,
        market_for: Callable[[str], MarketData],
        *,
        is_pro: Callable[[], bool] = lambda: False,
        clock: Callable[[], int] = now_ms,
    ) -> None:
        self.store = store
        self.market_for = market_for
        self.is_pro = is_pro
        self.clock = clock
        self._markets: dict[str, MarketData] = {}
        self._rules: dict[str, MarketRules] = {}

    # ----- storage -------------------------------------------------------------
    def _load(self) -> tuple[str, Account, RiskLimits, dict[str, float]] | None:
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT venue, state_json, limits_json, prices_json FROM paper_account WHERE id = 1").fetchone()
        if row is None:
            return None
        return (
            row["venue"],
            Account.model_validate_json(row["state_json"]),
            RiskLimits.model_validate_json(row["limits_json"]),
            json.loads(row["prices_json"]),
        )

    def _save(self, account: Account, prices: dict[str, float] | None = None) -> None:
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE paper_account SET state_json = ? WHERE id = 1", (account.model_dump_json(),))
            if prices is not None:
                db.execute("UPDATE paper_account SET prices_json = ? WHERE id = 1", (json.dumps(prices),))

    def _event(self, message: str, level: str = "info") -> None:
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO paper_events (ts, level, message) VALUES (?, ?, ?)", (self.clock(), level, message[:500]))

    def _require(self) -> tuple[str, Account, RiskLimits, dict[str, float]]:
        loaded = self._load()
        if loaded is None:
            raise ValueError("Start a paper account first.")
        return loaded

    def _market(self, venue: str) -> MarketData:
        if venue not in self._markets:
            self._markets[venue] = self.market_for(venue)
        return self._markets[venue]

    async def close(self) -> None:
        for m in self._markets.values():
            await m.close()
        self._markets.clear()

    async def _rules_for(self, venue: str, symbol: str) -> MarketRules:
        key = f"{venue}:{symbol}"
        if key not in self._rules:
            self._rules[key] = await self._market(venue).rules(symbol)
        return self._rules[key]

    # ----- account -------------------------------------------------------------
    def start(self, spec: StartSpec) -> None:
        """Create the paper account, or wipe and recreate it. Trades, orders, bots and history go too."""
        if spec.venue not in VENUES:
            raise ValueError("Unsupported venue.")
        account = Account.new(spec.starting_cash, quote=spec.quote.upper(), now_ms=self.clock())
        with closing(self.store.connect()) as db, db:
            for table in ("paper_account", "paper_trades", "paper_orders", "paper_bots", "paper_events", "paper_equity"):
                db.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names
            db.execute(
                "INSERT INTO paper_account (id, venue, state_json, limits_json) VALUES (1, ?, ?, ?)",
                (spec.venue, account.model_dump_json(), RiskLimits().model_dump_json()),
            )
        self._rules.clear()
        self._event(f"Paper account started with {spec.starting_cash:,.2f} {account.quote} on {VENUES[spec.venue][0]}.")

    def set_limits(self, limits: RiskLimits) -> None:
        self._require()
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE paper_account SET limits_json = ? WHERE id = 1", (limits.model_dump_json(),))
        self._event("Risk limits changed.")

    def trades(self, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self.store.connect()) as db:
            rows = db.execute("SELECT * FROM paper_trades ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def _round_trips(self) -> int:
        with closing(self.store.connect()) as db:
            return int(db.execute("SELECT COUNT(*) FROM paper_trades WHERE side = 'sell'").fetchone()[0])

    # ----- orders --------------------------------------------------------------
    async def _prices(self, venue: str, account: Account, known: dict[str, float], also: str | None = None) -> dict[str, float]:
        prices = dict(known)
        self._fresh: set[str] = set()
        for symbol in {*account.positions, *([also] if also else [])}:
            try:
                book = await self._market(venue).order_book(symbol)
            except Exception:  # noqa: BLE001 - fall back to the last price seen
                continue
            if book.mid:
                prices[symbol] = book.mid
                self._fresh.add(symbol)
        return prices

    def _record_trade(self, trade: Trade, bot_id: int | None) -> None:
        with closing(self.store.connect()) as db, db:
            db.execute(
                "INSERT INTO paper_trades (ts, symbol, side, amount, price, fee, slippage_bps, liquidity, reason, pnl, bot_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    trade.ts, trade.symbol, trade.side.value, trade.amount, trade.price, trade.fee,
                    trade.slippage_bps, trade.liquidity.value, trade.reason, trade.pnl, bot_id,
                ),
            )  # fmt: skip

    async def place(self, req: OrderRequest, bot_id: int | None = None) -> PlaceResult:
        venue, account, limits, known = self._require()
        rules = await self._rules_for(venue, req.symbol)
        if rules.quote != account.quote:
            raise ValueError(f"The paper account is in {account.quote}; {req.symbol} is priced in {rules.quote}.")
        book = await self._market(venue).order_book(req.symbol)
        prices = await self._prices(venue, account, known)
        if book.mid:
            prices[req.symbol] = book.mid
        account.mark(prices, self.clock())
        decision = RiskEngine(limits).review(req, account, prices, rules)
        if not decision.approved:
            self._event(f"Refused {req.side.value} {req.symbol}: {decision.reason}", "warn")
            self._save(account, prices)
            return PlaceResult(decision=decision, message=decision.reason)

        limit = req.limit_price if req.type is OrderType.LIMIT else None
        try:
            fill = fill_from_book(req.side, decision.amount, book, rules, limit_price=limit)
        except OrderRejected as exc:
            self._save(account, prices)
            return PlaceResult(decision=Decision(approved=False, reason=str(exc)), message=str(exc))

        trade = None
        remaining = decision.amount
        if fill is not None:
            trade = account.apply(fill, req.symbol, self.clock(), req.reason, req.stop_price)
            self._record_trade(trade, bot_id)
            remaining = max(decision.amount - fill.amount, 0.0)
        resting_id = None
        message = "Filled." if trade else ""
        if fill is not None and fill.partial and limit is None:
            message = f"Only {fill.amount:g} of {fill.requested:g} {rules.base} was available in the visible order book; the rest was cancelled."
        if limit is not None and remaining * limit >= max(rules.min_notional, 1e-9) and remaining >= rules.min_amount:
            with closing(self.store.connect()) as db, db:
                cur = db.execute(
                    "INSERT INTO paper_orders (created_at, symbol, side, amount, limit_price, stop_price, reason, bot_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.clock(), req.symbol, req.side.value, remaining, limit, req.stop_price, req.reason, bot_id),
                )
                resting_id = int(cur.lastrowid or 0)
            message = (message + " " if message else "") + f"{remaining:g} {rules.base} is resting at {limit:,.2f}."
        self._save(account, prices)
        if trade:
            self._event(f"Paper {trade.side.value} {trade.amount:g} {req.symbol} at {trade.price:,.2f} ({req.reason}).")
        return PlaceResult(decision=decision, trade=trade, resting_order_id=resting_id, message=message.strip())

    def cancel(self, order_id: int) -> bool:
        with closing(self.store.connect()) as db, db:
            return db.execute("DELETE FROM paper_orders WHERE id = ?", (order_id,)).rowcount > 0

    def open_orders(self) -> list[dict[str, Any]]:
        with closing(self.store.connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM paper_orders ORDER BY id").fetchall()]

    # ----- bots ----------------------------------------------------------------
    def bots(self) -> list[dict[str, Any]]:
        with closing(self.store.connect()) as db:
            rows = [dict(r) for r in db.execute("SELECT * FROM paper_bots ORDER BY id").fetchall()]
        for r in rows:
            r["band_30d"] = json.loads(r.pop("band_json") or "null")
            r["enabled"] = bool(r["enabled"])
            r["strategy_title"] = STRATEGIES[r["strategy"]].title if r["strategy"] in STRATEGIES else r["strategy"]
        return rows

    def add_bot(self, spec: BotSpec) -> int:
        self._require()
        strategy = STRATEGIES.get(spec.strategy)
        if strategy is None:
            raise ValueError(f"Unknown strategy {spec.strategy!r}.")
        if spec.timeframe not in TIMEFRAMES:
            raise ValueError(f"Timeframe must be one of {', '.join(TIMEFRAMES)}.")
        pro = self.is_pro()
        if not strategy.free and not pro:
            raise ProRequired(f"{strategy.title} is a Pro strategy. The free version includes {STRATEGIES['sma_cross'].title}.")
        existing = self.bots()
        if len(existing) >= (PRO_BOTS if pro else FREE_BOTS):
            raise ProRequired(
                f"You can run up to {PRO_BOTS} paper bots."
                if pro
                else "The free version runs one paper bot at a time. Pro runs up to five."
            )
        if any(b["symbol"] == spec.symbol for b in existing):
            raise ValueError(f"A bot already trades {spec.symbol}. One bot per pair keeps positions clear.")
        with closing(self.store.connect()) as db, db:
            cur = db.execute(
                "INSERT INTO paper_bots (strategy, symbol, timeframe, created_at, band_json) VALUES (?, ?, ?, ?, ?)",
                (spec.strategy, spec.symbol, spec.timeframe, self.clock(), json.dumps(spec.band_30d)),
            )
            bot_id = int(cur.lastrowid or 0)
        self._event(f"Bot started: {strategy.title} on {spec.symbol}, {spec.timeframe} candles.")
        return bot_id

    def set_bot(self, bot_id: int, enabled: bool) -> bool:
        with closing(self.store.connect()) as db, db:
            return db.execute("UPDATE paper_bots SET enabled = ? WHERE id = ?", (int(enabled), bot_id)).rowcount > 0

    def remove_bot(self, bot_id: int) -> bool:
        with closing(self.store.connect()) as db, db:
            return db.execute("DELETE FROM paper_bots WHERE id = ?", (bot_id,)).rowcount > 0

    # ----- the loop ------------------------------------------------------------
    async def tick(self) -> list[str]:
        """Check stops, resting orders and bots once. Each part fails on its own."""
        loaded = self._load()
        if loaded is None:
            return []
        venue, account, _, known = loaded
        notes: list[str] = []
        market = self._market(venue)

        for symbol, pos in list(account.positions.items()):
            if pos.stop_price is None:
                continue
            try:
                book = await market.order_book(symbol)
            except Exception as exc:  # noqa: BLE001
                notes.append(f"Couldn't check the stop on {symbol}: {exc}")
                continue
            if book.best_bid is not None and book.best_bid <= pos.stop_price:
                res = await self.place(OrderRequest(symbol=symbol, side=Side.SELL, amount=pos.amount, reason="Stop hit"))
                notes.append(res.message or f"Stop hit on {symbol}.")

        for order in self.open_orders():
            notes.extend(await self._check_resting(venue, order))

        for bot in self.bots():
            if not bot["enabled"]:
                continue
            try:
                notes.extend(await self._run_bot(bot))
            except Exception as exc:  # noqa: BLE001 - one bot's data problem mustn't stop the others
                self._set_bot_note(bot["id"], f"Waiting for data: {exc}")
                notes.append(f"Bot {bot['id']}: {exc}")

        venue, account, _, known = self._require()
        prices = await self._prices(venue, account, known)
        eq = account.mark(prices, self.clock())
        self._save(account, prices)
        self._equity_point(eq)
        return notes

    def _set_bot_note(self, bot_id: int, note: str, last_candle: int | None = None) -> None:
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE paper_bots SET last_note = ? WHERE id = ?", (note[:300], bot_id))
            if last_candle is not None:
                db.execute("UPDATE paper_bots SET last_candle = ? WHERE id = ?", (last_candle, bot_id))

    async def _run_bot(self, bot: dict[str, Any]) -> list[str]:
        venue, account, _, _ = self._require()
        strategy = STRATEGIES[bot["strategy"]]
        candles = await self._market(venue).candles(bot["symbol"], bot["timeframe"], limit=LOOKBACK)
        if len(candles) < strategy.warmup:
            self._set_bot_note(bot["id"], f"Waiting for {strategy.warmup} candles of history; have {len(candles)}.")
            return []
        last = candles[-1].ts
        if last <= bot["last_candle"]:
            return []
        order = next_order(strategy, bot["symbol"], candles, account)
        if order is None:
            self._set_bot_note(bot["id"], "No signal on the latest candle.", last)
            return []
        res = await self.place(order, bot_id=bot["id"])
        note = res.message if res.decision.approved else f"Signal refused by the risk engine: {res.decision.reason}"
        self._set_bot_note(bot["id"], note, last)
        return [note]

    async def _check_resting(self, venue: str, order: dict[str, Any]) -> list[str]:
        side = Side(order["side"])
        try:
            book = await self._market(venue).order_book(order["symbol"])
        except Exception:  # noqa: BLE001
            return []
        crossed = (side is Side.BUY and book.best_ask is not None and book.best_ask < order["limit_price"]) or (
            side is Side.SELL and book.best_bid is not None and book.best_bid > order["limit_price"]
        )
        if not crossed:
            return []
        _, account, limits, known = self._require()
        rules = await self._rules_for(venue, order["symbol"])
        prices = await self._prices(venue, account, known, also=order["symbol"])
        req = OrderRequest(
            symbol=order["symbol"], side=side, type=OrderType.LIMIT, amount=order["amount"],
            limit_price=order["limit_price"], stop_price=order["stop_price"], reason=order["reason"],
        )  # fmt: skip
        decision = RiskEngine(limits).review(req, account, prices, rules)
        self.cancel(order["id"])
        if not decision.approved:
            self._event(f"Resting order {order['id']} cancelled at fill time: {decision.reason}", "warn")
            return [decision.reason]
        try:
            fill = maker_fill(side, decision.amount, order["limit_price"], rules)
            trade = account.apply(fill, order["symbol"], self.clock(), order["reason"], order["stop_price"])
        except (OrderRejected, ValueError) as exc:
            return [str(exc)]
        self._record_trade(trade, order["bot_id"])
        self._save(account, prices)
        msg = f"Limit {side.value} filled: {trade.amount:g} {order['symbol']} at {trade.price:,.2f}."
        self._event(msg)
        return [msg]

    def _equity_point(self, equity: float) -> None:
        ts = self.clock()
        with closing(self.store.connect()) as db, db:
            last = db.execute("SELECT MAX(ts) FROM paper_equity").fetchone()[0]
            if last is None or ts - int(last) >= EQUITY_POINT_EVERY_MS:
                db.execute("INSERT OR REPLACE INTO paper_equity (ts, equity) VALUES (?, ?)", (ts, equity))

    def equity_curve(self) -> list[tuple[int, float]]:
        with closing(self.store.connect()) as db:
            return [(int(r[0]), float(r[1])) for r in db.execute("SELECT ts, equity FROM paper_equity ORDER BY ts").fetchall()]

    # ----- status and the live gate --------------------------------------------
    def live_gate(self, account: Account, equity: float) -> dict[str, Any]:
        now = self.clock()
        days = max(0, (now - account.created_at) // DAY_MS) if account.created_at else 0
        trips = self._round_trips()
        band = next((b["band_30d"] for b in self.bots() if b["band_30d"]), None)
        curve = self.equity_curve()
        recent = [v for t, v in curve if t >= now - 30 * DAY_MS]
        ret30 = (equity / recent[0] - 1) * 100 if recent and recent[0] > 0 else None
        if band and ret30 is not None and days >= GATE_DAYS:
            in_band = band[0] <= ret30 <= band[1]
            band_detail = f"Last 30 days {ret30:+.1f}%; the backtest's normal range is {band[0]:+.1f}% to {band[1]:+.1f}%."
        else:
            in_band = False
            band_detail = (
                "Needs 30 days of paper results and a bot started from a backtest."
                if not band
                else "Checked once the account has 30 days of results."
            )
        return {
            "locked": True,
            "checks": [
                {
                    "label": f"{GATE_DAYS} days of paper trading",
                    "done": days >= GATE_DAYS,
                    "detail": f"{min(days, GATE_DAYS)} of {GATE_DAYS} days",
                },
                {
                    "label": f"At least {GATE_MIN_ROUND_TRIPS} completed paper trades",
                    "done": trips >= GATE_MIN_ROUND_TRIPS,
                    "detail": f"{trips} so far",
                },
                {"label": "Paper results inside the backtest's normal range", "done": in_band, "detail": band_detail},
                {
                    "label": "Legal review of Australian licensing",
                    "done": False,
                    "detail": "Live trading isn't in this version of Kestrel. Software that places real orders can need an "
                    "Australian financial services licence (AFSL), so live mode waits on a lawyer's review.",
                },
            ],
        }

    async def status(self) -> dict[str, Any]:
        loaded = self._load()
        if loaded is None:
            return {"started": False, "venues": {k: v[0] for k, v in VENUES.items()}}
        venue, account, limits, known = loaded
        prices = await self._prices(venue, account, known)
        equity = account.equity(prices)
        risk = RiskEngine(limits)
        positions = []
        for s, p in account.positions.items():
            px = prices.get(s, p.avg_price)
            positions.append(
                {
                    **p.model_dump(),
                    "price": px,
                    "value": p.amount * px,
                    "unrealised": p.amount * px - p.cost,
                    "price_is_live": s in self._fresh,
                }
            )
        return {
            "started": True,
            "venue": venue,
            "venue_name": VENUES[venue][0],
            "venues": {k: v[0] for k, v in VENUES.items()},
            "quote": account.quote,
            "started_at": datetime.fromtimestamp(account.created_at / 1000, UTC).isoformat() if account.created_at else None,
            "starting_cash": account.starting_cash,
            "cash": account.cash,
            "equity": equity,
            "return_pct": (equity / account.starting_cash - 1) * 100,
            "realised_pnl": account.realised_pnl,
            "fees_paid": account.fees_paid,
            "exposure": account.exposure(prices),
            "positions": positions,
            "halted": risk.halt_reason(account, equity),
            "limits": limits.model_dump(),
            "open_orders": self.open_orders(),
            "bots": self.bots(),
            "trades": self.trades(50),
            "equity_curve": self.equity_curve()[-500:],
            "gate": self.live_gate(account, equity),
            "pro": self.is_pro(),
        }

    async def quote(self, symbol: str) -> dict[str, Any]:
        venue, *_ = self._require()
        book = await self._market(venue).order_book(symbol)
        return {"symbol": symbol, "bid": book.best_bid, "ask": book.best_ask, "mid": book.mid, "venue": VENUES[venue][0]}

    def events(self, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self.store.connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM paper_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
