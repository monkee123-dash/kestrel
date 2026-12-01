"""Australian tax figures from Ledger entries: income at receipt, and capital gains on disposal.

How each entry is treated (for an individual who is not carrying on a business):

* Income (bounties, freelance pay, staking rewards): ordinary income at its AUD value on the
  day received. That value is also the coin's cost base for a later sale.
* Airdrop: under the ATO's draft ruling TR 2026/D1, not income on receipt unless it was
  received for services; the cost base is its market value on receipt.
* Buy: cost base is what was paid plus fees.
* Sell or swap: a CGT event. Parcels are matched first in, first out. A gain on a coin held
  for more than 12 months gets the 50% discount; capital losses reduce gains first.

These are estimates for the user's records, not tax advice.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, Field

from kestrel.ledger.models import INCOME_CATEGORIES, Entry, Kind

DISCOUNT = 0.5
EPS = 1e-12

NOTES = [
    "Estimates for your records, not tax advice. Check your return with a registered tax agent.",
    "Airdrops follow the ATO's draft ruling TR 2026/D1 (August 2026). Drafts can change before they're final.",
    "Wrapping a coin (for example ETH to WETH) is treated as a disposal, per draft determination TD 2026/D2.",
    "The 50% discount applies to individuals and trusts who held the coin for more than 12 months. "
    "If you trade as a business, the discount doesn't apply and the figures differ.",
    "Keep these records for five years after you lodge the return they relate to.",
]


def fy_end_year(d: date) -> int:
    """Australian financial years run 1 July to 30 June; FY2026 ends 30 June 2026."""
    return d.year + 1 if d.month >= 7 else d.year


def fy_label(end_year: int) -> str:
    return f"{end_year - 1}–{str(end_year)[2:]}"


def held_over_12_months(acquired: date, disposed: date) -> bool:
    """At least 12 months, counting neither the day bought nor the day sold."""
    try:
        anniversary = acquired.replace(year=acquired.year + 1)
    except ValueError:  # 29 February
        anniversary = date(acquired.year + 1, 3, 1)
    return disposed > anniversary


@dataclass
class _Parcel:
    entry_id: int
    acquired: date
    amount: float
    cost_per_unit: float


class MatchedParcel(BaseModel):
    entry_id: int
    acquired: date
    amount: float
    cost_base: float
    discount_eligible: bool


class Disposal(BaseModel):
    entry_id: int
    date: date
    asset: str
    amount: float
    proceeds: float
    cost_base: float
    gain: float = Field(description="Proceeds minus cost base; negative is a capital loss")
    discountable_gain: float = 0.0
    other_gain: float = 0.0
    parcels: list[MatchedParcel] = Field(default_factory=list)
    unmatched_amount: float = Field(default=0.0, description="Sold more than the ledger shows was acquired")


class IncomeLine(BaseModel):
    entry_id: int
    date: date
    asset: str
    amount: float
    aud_value: float
    category: str
    reason: str


class YearSummary(BaseModel):
    fy: int
    label: str
    income_total: float = 0.0
    income_by_category: dict[str, float] = Field(default_factory=dict)
    income: list[IncomeLine] = Field(default_factory=list)
    disposals: list[Disposal] = Field(default_factory=list)
    gains_discountable: float = 0.0
    gains_other: float = 0.0
    losses: float = 0.0
    losses_brought_forward: float = 0.0
    net_capital_gain: float = 0.0
    losses_carried_forward: float = 0.0
    warnings: list[str] = Field(default_factory=list)


def _dispose(parcels: deque[_Parcel], e: Entry, asset: str, amount: float, proceeds: float) -> Disposal:
    left = amount
    matched: list[MatchedParcel] = []
    while left > EPS and parcels:
        p = parcels[0]
        take = min(left, p.amount)
        matched.append(
            MatchedParcel(
                entry_id=p.entry_id,
                acquired=p.acquired,
                amount=take,
                cost_base=take * p.cost_per_unit,
                discount_eligible=held_over_12_months(p.acquired, e.date),
            )
        )
        p.amount -= take
        left -= take
        if p.amount <= EPS:
            parcels.popleft()
    cost = sum(m.cost_base for m in matched)
    gain = proceeds - cost
    disc = other = 0.0
    if gain > 0:
        # Split the gain across parcels in proportion to their share of the amount sold.
        for m in matched:
            share = m.amount / amount
            part_gain = proceeds * share - m.cost_base
            if m.discount_eligible:
                disc += part_gain
            else:
                other += part_gain
        unmatched_share = max(left, 0.0) / amount
        other += proceeds * unmatched_share
        # Rounding across parcels can leave one side slightly negative; fold it into the other.
        if disc < 0:
            other += disc
            disc = 0.0
        if other < 0:
            disc += other
            other = 0.0
    return Disposal(
        entry_id=e.id,
        date=e.date,
        asset=asset,
        amount=amount,
        proceeds=proceeds,
        cost_base=cost,
        gain=gain,
        discountable_gain=disc,
        other_gain=other,
        parcels=matched,
        unmatched_amount=max(left, 0.0),
    )


def compute(entries: Iterable[Entry], business: bool = False) -> list[YearSummary]:
    """Every financial year that has entries, oldest first, with losses carried forward."""
    parcels: dict[str, deque[_Parcel]] = defaultdict(deque)
    years: dict[int, YearSummary] = {}

    def year(d: date) -> YearSummary:
        fy = fy_end_year(d)
        if fy not in years:
            years[fy] = YearSummary(fy=fy, label=fy_label(fy))
        return years[fy]

    for e in sorted(entries, key=lambda x: (x.date, x.id)):
        y = year(e.date)
        if e.kind is Kind.INCOME or (e.kind is Kind.AIRDROP and e.for_services):
            cat = e.category or "other"
            y.income.append(
                IncomeLine(
                    entry_id=e.id,
                    date=e.date,
                    asset=e.asset,
                    amount=e.amount,
                    aud_value=e.aud_value,
                    category=cat,
                    reason=e.reason,
                )
            )
            y.income_by_category[cat] = y.income_by_category.get(cat, 0.0) + e.aud_value
            y.income_total += e.aud_value
            parcels[e.asset].append(_Parcel(e.id, e.date, e.amount, e.aud_value / e.amount))
        elif e.kind in (Kind.AIRDROP, Kind.BUY):
            cost = e.aud_value + (e.fee_aud if e.kind is Kind.BUY else 0.0)
            parcels[e.asset].append(_Parcel(e.id, e.date, e.amount, cost / e.amount))
        elif e.kind in (Kind.SELL, Kind.SWAP):
            d = _dispose(parcels[e.asset], e, e.asset, e.amount, max(e.aud_value - e.fee_aud, 0.0))
            y.disposals.append(d)
            if d.unmatched_amount > EPS:
                y.warnings.append(
                    f"{e.date}: sold {d.unmatched_amount:g} {e.asset} more than the ledger shows you had. Its cost base "
                    "is counted as zero until you add the purchase or receipt."
                )
            if e.kind is Kind.SWAP and e.to_asset and e.to_amount:
                parcels[e.to_asset].append(_Parcel(e.id, e.date, e.to_amount, e.aud_value / e.to_amount))

    carried = 0.0
    out = []
    for fy in sorted(years):
        y = years[fy]
        y.gains_discountable = sum(d.discountable_gain for d in y.disposals)
        y.gains_other = sum(d.other_gain for d in y.disposals)
        y.losses = -sum(d.gain for d in y.disposals if d.gain < 0)
        y.losses_brought_forward = carried
        losses = y.losses + carried
        other = y.gains_other
        disc = y.gains_discountable
        if business:
            other += disc
            disc = 0.0
        used = min(losses, other)
        other -= used
        losses -= used
        used = min(losses, disc)
        disc -= used
        losses -= used
        y.net_capital_gain = other + disc * (1 - DISCOUNT)
        y.losses_carried_forward = losses
        carried = losses
        y.income_by_category = {k: y.income_by_category[k] for k in INCOME_CATEGORIES if k in y.income_by_category}
        out.append(y)
    return out
