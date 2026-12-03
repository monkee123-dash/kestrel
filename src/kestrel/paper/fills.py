"""Fill simulator: how a paper order would have filled, priced honestly.

Two models share one set of rules (lot size, minimum order value, fees):

* ``fill_from_book`` walks a live public order book level by level, the way a real
  market order eats liquidity. Slippage is measured against the mid price, and an
  order bigger than the visible book fills only partly.
* ``fill_from_candle`` is for backtests, where only candles exist. It fills at the
  next candle's open, plus half the spread, plus a square-root market-impact term
  based on what share of that candle's volume the order would have been.

Both round amounts *down* to the venue's lot size and reject orders under the venue's
minimum, so a backtest can't make trades the exchange would refuse.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

from kestrel.paper.models import Candle, Fill, Liquidity, MarketRules, OrderBook, Side


class OrderRejected(Exception):
    """The order breaks a venue rule or a risk limit. The message says which, in plain English."""


def round_down(value: float, step: float) -> float:
    """Round down to a multiple of ``step`` without float drift (0.3 / 0.1 is 2.9999…)."""
    if step <= 0:
        return value
    d_step = Decimal(str(step))
    return float((Decimal(str(value)) / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step)


def check_venue_rules(amount: float, price: float, rules: MarketRules) -> float:
    """Return the amount rounded to the lot size, or raise if the venue would refuse it."""
    rounded = round_down(amount, rules.amount_step)
    if rounded <= 0 or rounded < rules.min_amount:
        raise OrderRejected(
            f"The order is smaller than {rules.symbol}'s minimum amount ({rules.min_amount:g} {rules.base}) once rounded to the lot size."
        )
    if rounded * price < rules.min_notional:
        raise OrderRejected(
            f"The order is worth {rounded * price:,.2f} {rules.quote}, under the venue's minimum of {rules.min_notional:,.2f} {rules.quote}."
        )
    return rounded


def fill_from_book(
    side: Side, amount: float, book: OrderBook, rules: MarketRules, limit_price: float | None = None
) -> Fill | None:
    """Fill against the visible book. Returns None when nothing is fillable (an empty book,
    or a limit price that doesn't cross the spread)."""
    mid = book.mid
    if mid is None:
        raise OrderRejected(f"The {book.symbol} order book is empty right now, so there's no price to fill at.")
    levels = book.asks if side is Side.BUY else book.bids
    amount = check_venue_rules(amount, mid, rules)

    remaining = Decimal(str(amount))
    filled = Decimal(0)
    cost = Decimal(0)
    for price, size in levels:
        if limit_price is not None and (
            (side is Side.BUY and price > limit_price) or (side is Side.SELL and price < limit_price)
        ):
            break
        take = min(remaining, Decimal(str(size)))
        if take <= 0:
            continue
        filled += take
        cost += take * Decimal(str(price))
        remaining -= take
        if remaining <= 0:
            break

    filled_f = round_down(float(filled), rules.amount_step)
    if filled_f <= 0:
        return None
    avg = float(cost / filled) if filled else mid
    notional = filled_f * avg
    slip = (avg - mid) / mid * 1e4 if side is Side.BUY else (mid - avg) / mid * 1e4
    return Fill(
        side=side,
        amount=filled_f,
        price=avg,
        notional=notional,
        fee=notional * rules.taker_fee,
        liquidity=Liquidity.TAKER,
        slippage_bps=slip,
        requested=amount,
        partial=filled_f < amount,
    )


@dataclass(frozen=True)
class CostModel:
    """Backtest costs when only candles are available.

    ``half_spread_bps`` is paid on every market fill. ``impact_k`` scales the square-root
    impact: an order that is 1% of a candle's volume pays ``impact_k * sqrt(0.01) * 10,000``
    basis points (10 bps at the default). ``max_participation`` caps the share of a
    candle's volume one order may take; anything above it is left unfilled.
    """

    half_spread_bps: float = 5.0
    impact_k: float = 0.1
    max_participation: float = 0.1


def fill_from_candle(side: Side, amount: float, price: float, candle: Candle, rules: MarketRules, cost: CostModel) -> Fill:
    """Fill at ``price`` (usually the candle's open, or a stop level) with spread and impact added."""
    amount = check_venue_rules(amount, price, rules)
    cap = candle.volume * cost.max_participation
    filled = round_down(min(amount, cap), rules.amount_step) if candle.volume > 0 else 0.0
    if filled <= 0:
        raise OrderRejected("There was no trading volume in that candle to fill against.")
    participation = filled / candle.volume
    slip_bps = cost.half_spread_bps + cost.impact_k * math.sqrt(participation) * 1e4
    adj = 1 + slip_bps / 1e4 if side is Side.BUY else 1 - slip_bps / 1e4
    fill_price = price * adj
    notional = filled * fill_price
    return Fill(
        side=side,
        amount=filled,
        price=fill_price,
        notional=notional,
        fee=notional * rules.taker_fee,
        liquidity=Liquidity.TAKER,
        slippage_bps=slip_bps,
        requested=amount,
        partial=filled < amount,
    )


def limit_touched(side: Side, limit_price: float, low: float, high: float) -> bool:
    """A resting limit counts as filled only if price traded *through* it, not just to it,
    because orders queued at the same price ahead of ours fill first."""
    return low < limit_price if side is Side.BUY else high > limit_price


def maker_fill(side: Side, amount: float, limit_price: float, rules: MarketRules) -> Fill:
    amount = check_venue_rules(amount, limit_price, rules)
    notional = amount * limit_price
    return Fill(
        side=side,
        amount=amount,
        price=limit_price,
        notional=notional,
        fee=notional * rules.maker_fee,
        liquidity=Liquidity.MAKER,
        slippage_bps=0.0,
        requested=amount,
    )
