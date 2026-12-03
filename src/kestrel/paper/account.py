"""A simulated spot account: cash, positions, fees and profit, nothing else.

Spot only. There's no borrowing, no shorting, no leverage, and no way to move funds
out: the account has no withdraw or transfer method because Kestrel never does that.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from kestrel.paper.models import Fill, Position, Side, Trade

DUST = 1e-12


def utc_day(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, UTC).strftime("%Y-%m-%d")


class Account(BaseModel):
    quote: str = "AUD"
    starting_cash: float = Field(gt=0)
    cash: float
    positions: dict[str, Position] = Field(default_factory=dict)
    fees_paid: float = 0.0
    realised_pnl: float = 0.0
    peak_equity: float
    day: str = ""
    day_start_equity: float
    created_at: int = 0

    @classmethod
    def new(cls, starting_cash: float, quote: str = "AUD", now_ms: int = 0) -> Account:
        return cls(
            quote=quote,
            starting_cash=starting_cash,
            cash=starting_cash,
            peak_equity=starting_cash,
            day=utc_day(now_ms) if now_ms else "",
            day_start_equity=starting_cash,
            created_at=now_ms,
        )

    def equity(self, prices: dict[str, float]) -> float:
        return self.cash + self.exposure(prices)

    def exposure(self, prices: dict[str, float]) -> float:
        return sum(p.amount * prices.get(s, p.avg_price) for s, p in self.positions.items())

    def mark(self, prices: dict[str, float], now_ms: int) -> float:
        """Update the day's starting equity and the running peak. Call once per price update."""
        eq = self.equity(prices)
        today = utc_day(now_ms)
        if today != self.day:
            self.day = today
            self.day_start_equity = eq
        self.peak_equity = max(self.peak_equity, eq)
        return eq

    def apply(self, fill: Fill, symbol: str, ts: int, reason: str, stop_price: float | None = None) -> Trade:
        pnl: float | None = None
        if fill.side is Side.BUY:
            spend = fill.notional + fill.fee
            if spend > self.cash + 1e-9:
                raise ValueError("Not enough paper cash for this fill.")
            self.cash -= spend
            pos = self.positions.get(symbol)
            if pos is None:
                self.positions[symbol] = Position(
                    symbol=symbol, amount=fill.amount, avg_price=fill.price, stop_price=stop_price, opened_at=ts, cost=spend
                )
            else:
                total = pos.amount + fill.amount
                pos.avg_price = (pos.avg_price * pos.amount + fill.price * fill.amount) / total
                pos.amount = total
                pos.cost += spend
                if stop_price is not None:
                    pos.stop_price = stop_price
        else:
            pos = self.positions.get(symbol)
            if pos is None or fill.amount > pos.amount + DUST:
                raise ValueError("Can't sell more than the account holds. Paper trading is spot only.")
            proceeds = fill.notional - fill.fee
            share_cost = pos.cost * (fill.amount / pos.amount)
            pnl = proceeds - share_cost
            self.cash += proceeds
            self.realised_pnl += pnl
            pos.amount -= fill.amount
            pos.cost -= share_cost
            if pos.amount <= DUST:
                del self.positions[symbol]
        self.fees_paid += fill.fee
        return Trade(
            ts=ts,
            symbol=symbol,
            side=fill.side,
            amount=fill.amount,
            price=fill.price,
            fee=fill.fee,
            slippage_bps=fill.slippage_bps,
            liquidity=fill.liquidity,
            reason=reason,
            pnl=pnl,
        )
