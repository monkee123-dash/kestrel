"""Look up a coin's AUD price on a past day from public exchange candles.

The ATO accepts a value from a reputable exchange. This uses the day's closing price on an
Australian venue first. It's a convenience: the user can always type the value instead.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from kestrel.paper.market import CcxtMarket
from kestrel.shield.sources import SourceUnavailable

PRICE_VENUES = ("btcmarkets", "kraken")


async def aud_price(asset: str, day: date) -> dict[str, Any]:
    asset = asset.upper()
    if asset in ("AUD",):
        return {"price": 1.0, "source": "Australian dollar"}
    since = int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)
    errors = []
    for venue in PRICE_VENUES:
        market = CcxtMarket(venue)
        try:
            ex = await market._exchange()
            symbol = f"{asset}/AUD"
            if symbol not in ex.markets:
                errors.append(f"{market.label} doesn't list {symbol}")
                continue
            rows = await market._call("fetch_ohlcv", symbol, "1d", since, 1)
            if rows and abs(int(rows[0][0]) - since) < 86_400_000:
                return {"price": float(rows[0][4]), "source": f"{market.label}, {symbol} daily close (UTC) on {day.isoformat()}"}
            errors.append(f"{market.label} has no {symbol} price for that day")
        except (SourceUnavailable, ValueError) as exc:
            errors.append(str(exc))
        finally:
            await market.close()
    raise SourceUnavailable(
        "Couldn't find an AUD price: " + "; ".join(e.rstrip(".") for e in errors) + ". Enter the value yourself."
    )
