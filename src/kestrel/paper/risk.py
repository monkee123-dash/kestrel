"""The risk engine: fixed rules that approve, shrink or refuse every paper order.

This is the only thing that can approve an order. A strategy or an AI assistant can
*suggest* one; the rules below decide. They are deterministic: the same account, prices
and order always give the same decision, and every decision says why in plain English.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from kestrel.paper.account import Account
from kestrel.paper.fills import OrderRejected, check_venue_rules
from kestrel.paper.models import MarketRules, OrderRequest, OrderType, Side

MIN_STOP_DISTANCE_PCT = 0.2  # tighter than this, normal price noise stops you out
MAX_STOP_DISTANCE_PCT = 25.0
CASH_BUFFER = 0.98  # leave room for slippage on market buys so a fill never overdraws


class RiskLimits(BaseModel):
    risk_per_trade_pct: float = Field(
        default=0.5, ge=0.1, le=1.0, description="Most of your equity one stopped-out trade may lose"
    )
    max_position_pct: float = Field(default=25.0, ge=1, le=50, description="Largest share of equity in one coin")
    max_total_exposure_pct: float = Field(default=60.0, ge=1, le=100, description="Largest share of equity in coins at all")
    max_open_positions: int = Field(default=3, ge=1, le=10)
    daily_loss_stop_pct: float = Field(
        default=3.0, ge=0.5, le=10, description="Pause new buys after losing this much in a UTC day"
    )
    max_drawdown_pct: float = Field(default=15.0, ge=2, le=50, description="Pause new buys after falling this far from the peak")


class Decision(BaseModel):
    approved: bool
    amount: float = 0.0
    reason: str = ""
    notes: list[str] = Field(default_factory=list)


def _reject(reason: str) -> Decision:
    return Decision(approved=False, reason=reason)


class RiskEngine:
    def __init__(self, limits: RiskLimits | None = None) -> None:
        self.limits = limits or RiskLimits()

    def halt_reason(self, account: Account, equity: float) -> str | None:
        lim = self.limits
        if account.day_start_equity > 0:
            day_loss = (account.day_start_equity - equity) / account.day_start_equity * 100
            if day_loss >= lim.daily_loss_stop_pct:
                return (
                    f"Daily loss stop: the account is down {day_loss:.1f}% today (limit {lim.daily_loss_stop_pct:g}%). "
                    "New buys pause until the next UTC day. Selling is still allowed."
                )
        if account.peak_equity > 0:
            dd = (account.peak_equity - equity) / account.peak_equity * 100
            if dd >= lim.max_drawdown_pct:
                return (
                    f"Drawdown stop: the account is {dd:.1f}% below its peak (limit {lim.max_drawdown_pct:g}%). "
                    "New buys stay paused until you reset the paper account or change the limit."
                )
        return None

    def size_for_risk(self, equity: float, entry: float, stop: float, rules: MarketRules) -> float:
        """Amount whose loss at the stop, including fees both ways, is the allowed risk."""
        risk_cash = equity * self.limits.risk_per_trade_pct / 100
        per_unit = (entry - stop) + entry * rules.taker_fee + stop * rules.taker_fee
        return risk_cash / per_unit if per_unit > 0 else 0.0

    def review(self, req: OrderRequest, account: Account, prices: dict[str, float], rules: MarketRules) -> Decision:
        price = prices.get(req.symbol)
        if price is None or price <= 0:
            return _reject(f"There's no current price for {req.symbol}, so the order can't be checked.")
        if req.side is Side.SELL:
            return self._review_sell(req, account, price, rules)
        return self._review_buy(req, account, prices, price, rules)

    def _review_sell(self, req: OrderRequest, account: Account, price: float, rules: MarketRules) -> Decision:
        pos = account.positions.get(req.symbol)
        if pos is None:
            return _reject(f"The paper account holds no {rules.base}. Paper trading is spot only, so there's no shorting.")
        notes = []
        amount = req.amount or pos.amount
        if amount > pos.amount:
            notes.append(f"Reduced to the {pos.amount:g} {rules.base} the account holds.")
            amount = pos.amount
        ref = req.limit_price if req.type is OrderType.LIMIT and req.limit_price else price
        try:
            amount = check_venue_rules(amount, ref, rules)
        except OrderRejected as exc:
            return _reject(str(exc))
        return Decision(approved=True, amount=amount, notes=notes)

    def _review_buy(
        self, req: OrderRequest, account: Account, prices: dict[str, float], price: float, rules: MarketRules
    ) -> Decision:
        lim = self.limits
        equity = account.equity(prices)
        halted = self.halt_reason(account, equity)
        if halted:
            return _reject(halted)
        if req.stop_price is None:
            return _reject("Every paper buy needs a stop price, so the risk engine knows the most it can lose.")
        ref = req.limit_price if req.type is OrderType.LIMIT and req.limit_price else price
        if req.stop_price >= ref:
            return _reject("The stop price must be below the entry price.")
        dist = (ref - req.stop_price) / ref * 100
        if dist < MIN_STOP_DISTANCE_PCT:
            return _reject(
                f"The stop is only {dist:.2f}% below entry. Under {MIN_STOP_DISTANCE_PCT}% gets hit by normal price noise."
            )
        if dist > MAX_STOP_DISTANCE_PCT:
            return _reject(f"The stop is {dist:.0f}% below entry. Over {MAX_STOP_DISTANCE_PCT:g}% isn't a protective stop.")

        notes: list[str] = []
        by_risk = self.size_for_risk(equity, ref, req.stop_price, rules)
        amount = req.amount if req.amount is not None else by_risk
        if req.amount is None:
            notes.append(f"Sized so a stop-out loses about {lim.risk_per_trade_pct:g}% of equity, fees included.")
        elif amount > by_risk:
            notes.append(
                f"Reduced from {amount:g} to {by_risk:.8g} {rules.base} so a stop-out loses at most {lim.risk_per_trade_pct:g}% of equity."
            )
            amount = by_risk

        held = account.positions.get(req.symbol)
        if held is None and len(account.positions) >= lim.max_open_positions:
            return _reject(f"The account already has {len(account.positions)} open positions, the most your limits allow.")

        caps = [
            (
                (equity * lim.max_position_pct / 100 - (held.amount * price if held else 0.0)) / ref,
                f"{lim.max_position_pct:g}% of equity per coin",
            ),
            (
                (equity * lim.max_total_exposure_pct / 100 - account.exposure(prices)) / ref,
                f"{lim.max_total_exposure_pct:g}% of equity in coins overall",
            ),
            (account.cash * CASH_BUFFER / (ref * (1 + rules.taker_fee)), "the paper cash available (no borrowing)"),
        ]
        for cap, label in caps:
            if amount > cap:
                if cap <= 0:
                    return _reject(f"There's no room left under {label}.")
                notes.append(f"Reduced to {cap:.8g} {rules.base} to stay within {label}.")
                amount = cap
        try:
            amount = check_venue_rules(amount, ref, rules)
        except OrderRejected as exc:
            return _reject(str(exc))
        return Decision(approved=True, amount=amount, notes=notes)
