"""Shapes shared by the fill simulator, the risk engine, the backtester and the paper desk.

Everything here is simulated. No type in this package can describe a withdrawal, a
transfer or a live order: those actions don't exist in Kestrel.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class Liquidity(StrEnum):
    MAKER = "maker"
    TAKER = "taker"


class MarketRules(BaseModel):
    """What the venue allows for one pair, as CCXT reports it."""

    symbol: str
    base: str
    quote: str
    taker_fee: float = Field(default=0.002, ge=0, le=0.05, description="Fraction of notional, e.g. 0.002 = 0.2%")
    maker_fee: float = Field(default=0.001, ge=0, le=0.05)
    amount_step: float = Field(default=1e-8, gt=0, description="Smallest amount increment (lot size)")
    price_step: float = Field(default=0.01, gt=0)
    min_amount: float = Field(default=0.0, ge=0)
    min_notional: float = Field(default=0.0, ge=0, description="Smallest order value in the quote currency")


class Candle(BaseModel):
    ts: int = Field(description="Open time, milliseconds since the epoch (UTC)")
    open: float
    high: float
    low: float
    close: float
    volume: float = Field(ge=0, description="Base-currency volume")

    @classmethod
    def from_ccxt(cls, row: list[float]) -> Candle:
        return cls(ts=int(row[0]), open=row[1], high=row[2], low=row[3], close=row[4], volume=row[5] or 0.0)


class OrderBook(BaseModel):
    symbol: str
    bids: list[tuple[float, float]] = Field(description="(price, amount), best first")
    asks: list[tuple[float, float]]
    ts: int = 0

    @property
    def best_bid(self) -> float | None:
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> float | None:
        return self.asks[0][0] if self.asks else None

    @property
    def mid(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return (self.best_bid + self.best_ask) / 2


class OrderRequest(BaseModel):
    """A paper order. ``amount`` is in the base currency; leave it out on a buy and the
    risk engine sizes the order from the stop distance."""

    symbol: str
    side: Side
    type: OrderType = OrderType.MARKET
    amount: float | None = Field(default=None, gt=0)
    limit_price: float | None = Field(default=None, gt=0)
    stop_price: float | None = Field(default=None, gt=0, description="Protective stop for a buy. Required for buys.")
    reason: str = Field(default="manual", max_length=200)

    @model_validator(mode="after")
    def _limit_needs_price(self) -> OrderRequest:
        if self.type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("A limit order needs a limit price.")
        return self


class Fill(BaseModel):
    side: Side
    amount: float
    price: float = Field(description="Average fill price after slippage")
    notional: float
    fee: float
    liquidity: Liquidity
    slippage_bps: float = Field(description="How much worse than the mid price, in basis points (1 bp = 0.01%)")
    requested: float
    partial: bool = False


class Position(BaseModel):
    symbol: str
    amount: float
    avg_price: float
    stop_price: float | None = None
    opened_at: int = 0
    cost: float = Field(default=0.0, description="What was paid including fees, in quote currency")


class Trade(BaseModel):
    ts: int
    symbol: str
    side: Side
    amount: float
    price: float
    fee: float
    slippage_bps: float
    liquidity: Liquidity
    reason: str
    pnl: float | None = Field(default=None, description="Realised profit or loss after fees, on sells")
