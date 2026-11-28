"""Airdrop Scout: rank tokenless protocols by public signals and explain every point.

No study proves which protocols will airdrop. What Kestrel can do honestly is show
the protocols that have no token yet, rank them on the same public signals airdrop
researchers use, and say exactly why each one ranks where it does.

Data: DefiLlama's free protocol list (TVL, category, chains, launch date). A protocol
counts as tokenless when DefiLlama lists no symbol and no CoinGecko id for it.
"""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field

from kestrel.shield.sources import SourceUnavailable

DEFILLAMA_PROTOCOLS = "https://api.llama.fi/protocols"

# Categories whose protocols have most often rewarded users with a token.
AIRDROP_CATEGORIES = {
    "Dexs",
    "Derivatives",
    "Lending",
    "Bridge",
    "Cross Chain",
    "Restaking",
    "Liquid Restaking",
    "Liquid Staking",
    "Yield",
    "Yield Aggregator",
    "CDP",
    "Options",
    "Perps",
    "Prediction Market",
    "Basis Trading",
    "Launchpad",
    "Onchain Capital Allocator",
    "Synthetics",
}
# Categories that rarely mean "use it now for a future token".
EXCLUDED_CATEGORIES = {"CEX", "Chain", "Services", "Payments", "Treasury Manager", "Staking Pool", "Wallets"}

MIN_TVL = 1_000_000


class Protocol(BaseModel):
    slug: str
    name: str
    category: str
    chains: list[str]
    tvl: float
    change_7d: float | None
    listed_at: datetime | None
    url: str
    twitter: str | None = None
    score: float = 0
    reasons: list[str] = Field(default_factory=list)


def is_tokenless(raw: dict[str, Any]) -> bool:
    symbol = str(raw.get("symbol") or "-").strip()
    return symbol in ("-", "") and not raw.get("gecko_id") and not raw.get("parentProtocol")


def score_protocol(p: Protocol, now: datetime) -> Protocol:
    reasons: list[str] = []
    score = 0.0

    # Size: users park real money here. Log scale so giants don't swamp everything.
    size = min(35.0, 7 * math.log10(max(p.tvl, 1) / 100_000)) if p.tvl > 100_000 else 0
    score += max(size, 0)
    reasons.append(f"${p.tvl / 1e6:,.1f}M locked")

    if p.change_7d is not None:
        if p.change_7d >= 20:
            score += 20
            reasons.append(f"TVL up {p.change_7d:.0f}% this week")
        elif p.change_7d >= 5:
            score += 10
            reasons.append(f"TVL up {p.change_7d:.0f}% this week")
        elif p.change_7d <= -20:
            score -= 10
            reasons.append(f"TVL down {abs(p.change_7d):.0f}% this week")

    if p.category in AIRDROP_CATEGORIES:
        score += 15
        reasons.append(f"{p.category}: a category that has often launched tokens")

    if p.listed_at:
        months = (now - p.listed_at).days / 30.4
        if months <= 18:
            score += 15
            reasons.append(f"Launched {months:.0f} months ago")
        elif months > 48:
            score -= 10
            reasons.append(f"Running {months / 12:.0f} years without a token, so less likely to launch one")

    if len(p.chains) >= 3:
        score += 5
        reasons.append(f"Live on {len(p.chains)} chains")

    p.score = round(score, 1)
    p.reasons = reasons
    return p


def parse_protocols(raw_list: list[dict[str, Any]], now: datetime | None = None) -> list[Protocol]:
    now = now or datetime.now(UTC)
    out: list[Protocol] = []
    for raw in raw_list:
        if not is_tokenless(raw):
            continue
        category = str(raw.get("category") or "")
        tvl = raw.get("tvl")
        if category in EXCLUDED_CATEGORIES or not isinstance(tvl, int | float) or tvl < MIN_TVL:
            continue
        listed = raw.get("listedAt")
        p = Protocol(
            slug=str(raw.get("slug") or raw.get("name") or ""),
            name=str(raw.get("name") or "Unnamed"),
            category=category or "Other",
            chains=[str(c) for c in raw.get("chains") or []],
            tvl=float(tvl),
            change_7d=float(raw["change_7d"]) if isinstance(raw.get("change_7d"), int | float) else None,
            listed_at=datetime.fromtimestamp(listed, UTC) if isinstance(listed, int | float) else None,
            url=str(raw.get("url") or ""),
            twitter=str(raw["twitter"]) if raw.get("twitter") else None,
        )
        out.append(score_protocol(p, now))
    return sorted(out, key=lambda p: -p.score)


class AirdropScout:
    TTL = 3600

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self._cache: tuple[float, list[Protocol]] | None = None

    async def protocols(self, refresh: bool = False) -> list[Protocol]:
        if not refresh and self._cache and time.time() - self._cache[0] < self.TTL:
            return self._cache[1]
        try:
            resp = await self.client.get(DEFILLAMA_PROTOCOLS)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"DefiLlama unreachable: {exc.__class__.__name__}") from exc
        if not isinstance(data, list):
            raise SourceUnavailable("DefiLlama returned an unexpected format")
        parsed = parse_protocols(data)
        self._cache = (time.time(), parsed)
        return parsed


# What past airdrops actually checked, from the projects' own write-ups. Shown to
# users so they farm the way projects reward and avoid getting filtered.
ELIGIBILITY_LESSONS: list[dict[str, str]] = [
    {
        "title": "Sustained use beats one busy week",
        "detail": "Binance's zkSync drop required at least 50 transactions spread over at least 7 months. Arbitrum cut wallets whose activity all fell within 48 hours.",
    },
    {
        "title": "Real money, not dust",
        "detail": "Arbitrum penalised wallets holding under 0.005 ETH that touched one contract. zkSync gave fewer points to low-funded wallets.",
    },
    {
        "title": "One person, one wallet",
        "detail": "Hop, Arbitrum and LayerZero grouped wallets by shared funding source and destination and removed the clusters. LayerZero flagged about 800,000 addresses.",
    },
    {
        "title": "Farming tools get you flagged",
        "detail": "LayerZero named farming apps and $0.01 bridge loops as sybil signs. Kestrel has no multi-wallet or 'look human' features for this reason.",
    },
    {
        "title": "Claims only on the official site",
        "detail": "Fake claim pages appear within hours of every announcement. Run the link through Shield first.",
    },
]
