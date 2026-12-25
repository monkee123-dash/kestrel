"""Gather listings from every source, rank them, and report which sources answered."""

from __future__ import annotations

import time

import httpx
from pydantic import BaseModel

from kestrel.bounties.models import Listing, RankedListing, Venue
from kestrel.bounties.rank import rank
from kestrel.bounties.sources import VENUES, GitHubBounties, Superteam
from kestrel.shield.models import CheckStatus
from kestrel.shield.sources import SourceUnavailable


class RadarResult(BaseModel):
    listings: list[RankedListing]
    sources: list[CheckStatus]
    venues: list[Venue]
    fetched_at: float


class BountyRadar:
    TTL = 600  # listings change slowly; don't hammer the sources

    def __init__(self, client: httpx.AsyncClient, superteam_key: str | None = None, github_token: str | None = None) -> None:
        self.superteam = Superteam(client, superteam_key)
        self.github = GitHubBounties(client, github_token)
        self._cache: tuple[float, list[Listing], list[CheckStatus]] | None = None

    def use_keys(self, superteam: str | None, github: str | None) -> None:
        self.superteam.key, self.github.token = superteam, github
        self._cache = None

    async def _fetch(self) -> tuple[list[Listing], list[CheckStatus]]:
        if self._cache and time.time() - self._cache[0] < self.TTL:
            return self._cache[1], self._cache[2]
        listings: list[Listing] = []
        sources: list[CheckStatus] = []
        for name, fetch in (("Superteam Earn", self.superteam.live), ("GitHub bounties", self.github.search)):
            try:
                found = await fetch()
                listings.extend(found)
                sources.append(CheckStatus(name=name, ran=True, note=f"{len(found)} open"))
            except SourceUnavailable as exc:
                sources.append(CheckStatus(name=name, ran=False, note=str(exc)))
        self._cache = (time.time(), listings, sources)
        return listings, sources

    async def run(self, skills: list[str], refresh: bool = False) -> RadarResult:
        if refresh:
            self._cache = None
        listings, sources = await self._fetch()
        wanted = set(skills)
        venues = [v for v in VENUES if not wanted or wanted & set(v.good_for)]
        return RadarResult(listings=rank(listings, skills), sources=sources, venues=venues, fetched_at=time.time())
