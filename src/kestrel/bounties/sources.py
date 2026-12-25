"""Where Bounty Radar finds work.

* Superteam Earn: the public live-listings endpoint the Earn website itself uses
  (open, global listings) and, if the user registers one, the official Agent API
  for agent-eligible listings.
* GitHub: open issues carrying bounty labels (Algora's "💎 Bounty" and plain
  "bounty"), through GitHub's search API.
* Audit and grant venues with no readable feed are listed as venues with links.

Every source fails independently: if one is down, the others still return results.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from kestrel.bounties.models import Listing, Venue
from kestrel.shield.sources import SourceUnavailable

SUPERTEAM_BASE = "https://superteam.fun"
GITHUB_API = "https://api.github.com"

STABLECOINS = {"USDC", "USDT", "USDG", "PYUSD", "DAI", "JUPUSD", "USDS", "USD"}

# Title keywords → skill tags. Order matters only for readability.
SKILL_PATTERNS: dict[str, re.Pattern[str]] = {
    "writing": re.compile(
        r"\b(writing|writer|twitter thread|x thread|article|blog post|blog|newsletter|docs|documentation|copywriting|tweet|research report|tutorial|guide)\b",
        re.I,
    ),
    "design": re.compile(r"\b(design|ui|ux|figma|logo|brand|illustrat|graphic|meme|nft art|banner)\w*", re.I),
    "video": re.compile(r"\b(video|youtube|tiktok|reel|clip|animation|motion|edit(ing)?)\b", re.I),
    "frontend": re.compile(
        r"\b(frontend|front-end|react|next\.?js|web app|dashboard|landing page|ui kit|website|mobile app|ios|android)\b", re.I
    ),
    "backend": re.compile(r"\b(backend|back-end|api|indexer|server|bot|sdk|cli|integration|database|full[- ]?stack)\b", re.I),
    "solidity": re.compile(r"\b(solidity|evm|ethereum|smart contract|foundry|hardhat|erc-?\d+|base|arbitrum|optimism)\b", re.I),
    "rust": re.compile(r"\b(rust|anchor|solana program|move|sui|aptos|substrate|cosmwasm)\b", re.I),
    "security": re.compile(r"\b(audit|security|vulnerab|bug bounty|exploit|pentest|fuzz)\w*", re.I),
    "data": re.compile(r"\b(data|analytics|dune|research|dashboard|report|analysis)\b", re.I),
    "community": re.compile(r"\b(community|ambassador|moderat|growth|marketing|event|meetup|social|discord|telegram)\w*", re.I),
}

AMOUNT_RE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?(?!\d|\.\d|e[+\d])", re.I)


def tag_skills(text: str) -> list[str]:
    return [skill for skill, pattern in SKILL_PATTERNS.items() if pattern.search(text)]


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_usd_amount(text: str) -> float | None:
    """Pull the largest dollar amount out of free text like '💎 $1,500' or '$2k bounty'."""
    best: float | None = None
    for number, k in AMOUNT_RE.findall(text):
        value = float(number.replace(",", "")) * (1000 if k else 1)
        best = value if best is None else max(best, value)
    return best


def superteam_listing(raw: dict[str, Any]) -> Listing:
    token = str(raw.get("token") or "").upper()
    comp = str(raw.get("compensationType") or "fixed")
    amount = raw.get("rewardAmount")
    lo, hi = raw.get("minRewardAsk"), raw.get("maxRewardAsk")
    stable = token in STABLECOINS

    reward_usd: float | None = None
    if comp == "fixed" and isinstance(amount, int | float):
        reward_text = f"{amount:,.0f} {token}".strip()
        reward_usd = float(amount) if stable else None
    elif comp == "range" and isinstance(lo, int | float) and isinstance(hi, int | float):
        reward_text = f"{lo:,.0f} to {hi:,.0f} {token}".strip()
        reward_usd = float(lo) if stable else None  # plan on the low end
    else:
        reward_text = "Variable, you quote a price"

    sponsor = raw.get("sponsor") or {}
    counts = raw.get("_count") or {}
    title = str(raw.get("title") or "Untitled listing")
    access = str(raw.get("agentAccess") or "")
    return Listing(
        id=f"superteam:{raw.get('id') or raw.get('slug')}",
        source="Superteam Earn",
        title=title,
        url=f"{SUPERTEAM_BASE}/earn/listing/{raw.get('slug')}",
        sponsor=str(sponsor.get("name") or ""),
        sponsor_verified=bool(sponsor.get("isVerified")),
        kind=str(raw.get("type") or "bounty"),
        reward_usd=reward_usd,
        reward_text=reward_text,
        deadline=_parse_dt(raw.get("deadline")),
        submissions=counts.get("Submission") if isinstance(counts.get("Submission"), int) else None,
        skills=tag_skills(title),
        agent_allowed=access in ("AGENT_ALLOWED", "AGENT_ONLY"),
    )


# "[BOUNTY $50] some/repo#70": a bot reposting another repo's issue. Nobody at the
# reposting repo pays, so these are noise at best.
MIRRORED = re.compile(r"[\w.-]+/[\w.-]+#\d+|\[bounty[^\]]*\]\s*(?=\S*[\d_-])[\w.-]+/[\w.-]+|^\W*radar\b", re.I)
NO_REWARD = re.compile(r"(?<![\d.,])\$\s?0(?![\d.,])")
MAX_PLAUSIBLE_USD = 1_000_000


def is_noise(item: dict[str, Any]) -> bool:
    """Whether a GitHub result only looks like a bounty: a repost, a bot log or a $0 task."""
    title = str(item.get("title") or "")
    labels = {str(lab.get("name", "")).lower() for lab in item.get("labels") or []}
    return bool(MIRRORED.search(title) or NO_REWARD.search(title) or labels & {"zero-bounty", "radar"})


def github_listing(item: dict[str, Any]) -> Listing:
    labels = [str(lab.get("name", "")) for lab in item.get("labels") or []]
    title = str(item.get("title") or "")
    amount = parse_usd_amount(" ".join(labels) + " " + title)
    if amount is not None and not 0 < amount <= MAX_PLAUSIBLE_USD:
        amount = None
    repo = str(item.get("repository_url") or "").removeprefix(f"{GITHUB_API}/repos/")
    return Listing(
        id=f"github:{item.get('id')}",
        source="GitHub bounty",
        title=title,
        url=str(item.get("html_url") or ""),
        sponsor=repo,
        kind="issue",
        reward_usd=amount,
        reward_text=f"${amount:,.0f}" if amount else "Amount on the issue",
        deadline=None,
        submissions=None,
        skills=tag_skills(title + " " + " ".join(labels)) or ["backend"],
        comments=item.get("comments") if isinstance(item.get("comments"), int) else None,
    )


def repo_trust_warning(repo: dict[str, Any], now: datetime | None = None) -> str:
    """Fake bounties on brand-new, unstarred repos are a known lure for malware and free work."""
    now = now or datetime.now(UTC)
    stars = int(repo.get("stargazers_count") or 0)
    created = _parse_dt(repo.get("created_at"))
    age_days = (now - created).days if created else None
    if age_days is not None and age_days < 60 and stars < 10:
        return f"Repository is {age_days} days old with {stars} stars. Confirm the bounty is funded before you start, and never run code you don't understand."
    if stars < 3:
        return f"Repository has {stars} stars. Check the maintainer has paid bounties before."
    return ""


class Superteam:
    def __init__(self, client: httpx.AsyncClient, agent_key: str | None = None, base: str = SUPERTEAM_BASE) -> None:
        self.client = client
        self.key = agent_key
        self.base = base

    async def live(self, take: int = 50) -> list[Listing]:
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        listings: dict[str, Listing] = {}
        try:
            resp = await self.client.get(f"{self.base}/api/listings/live", params={"take": take, "deadline": now})
            resp.raise_for_status()
            for raw in resp.json():
                item = superteam_listing(raw)
                listings[item.id] = item
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            if not self.key:
                raise SourceUnavailable(f"Superteam Earn unreachable: {exc.__class__.__name__}") from exc
        if self.key:
            try:
                resp = await self.client.get(
                    f"{self.base}/api/agents/listings/live",
                    params={"take": take},
                    headers={"Authorization": f"Bearer {self.key}"},
                )
                resp.raise_for_status()
                for raw in resp.json():
                    item = superteam_listing(raw)
                    listings[item.id] = item
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                if not listings:
                    raise SourceUnavailable(f"Superteam Agent API unreachable: {exc.__class__.__name__}") from exc
        return list(listings.values())

    async def register_agent(self, name: str) -> dict[str, str]:
        """Create a Superteam Earn agent. Returns apiKey and claimCode (shown once)."""
        try:
            resp = await self.client.post(f"{self.base}/api/agents", json={"name": name})
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"Superteam registration failed: {exc.__class__.__name__}") from exc
        return {k: str(body.get(k, "")) for k in ("agentId", "username", "apiKey", "claimCode")}


class GitHubBounties:
    QUERIES = ('is:issue is:open label:"💎 Bounty"', "is:issue is:open label:bounty")

    def __init__(self, client: httpx.AsyncClient, token: str | None = None) -> None:
        self.client = client
        self.token = token
        self._repo_cache: dict[str, str] = {}

    async def search(self, per_query: int = 60) -> list[Listing]:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        found: dict[str, Listing] = {}
        errors: list[str] = []
        for q in self.QUERIES:
            try:
                resp = await self.client.get(
                    f"{GITHUB_API}/search/issues",
                    params={"q": q, "sort": "created", "order": "desc", "per_page": per_query},
                    headers=headers,
                )
                resp.raise_for_status()
                for item in resp.json().get("items", []):
                    if is_noise(item):
                        continue
                    listing = github_listing(item)
                    found[listing.id] = listing
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(exc.__class__.__name__)
        if not found and errors:
            raise SourceUnavailable(f"GitHub search unavailable: {errors[0]}")
        await self._annotate_trust(list(found.values()), headers)
        return list(found.values())

    async def _annotate_trust(self, listings: list[Listing], headers: dict[str, str], max_repos: int = 10) -> None:
        """Look up the repos behind the biggest bounties and flag ones that look throwaway."""
        by_value = sorted(listings, key=lambda x: -(x.reward_usd or 0))
        repos: list[str] = []
        for item in by_value:
            if item.sponsor and item.sponsor not in repos:
                repos.append(item.sponsor)
            if len(repos) >= max_repos:
                break
        warnings: dict[str, str] = {}
        for repo in repos:
            if repo in self._repo_cache:
                warnings[repo] = self._repo_cache[repo]
                continue
            try:
                resp = await self.client.get(f"{GITHUB_API}/repos/{repo}", headers=headers)
                resp.raise_for_status()
                warnings[repo] = self._repo_cache[repo] = repo_trust_warning(resp.json())
            except (httpx.HTTPError, ValueError):
                continue
        for item in listings:
            item.trust_warning = warnings.get(item.sponsor, item.trust_warning)


VENUES: list[Venue] = [
    Venue(
        name="Immunefi",
        url="https://immunefi.com/",
        what="Bug bounties for live protocols",
        pays="Fat-tailed: most reports earn nothing, critical bugs can pay six figures",
        good_for=["security", "solidity", "rust"],
        note="Bans AI-generated or scanner reports without a working proof of concept. KYC at payout.",
    ),
    Venue(
        name="Sherlock",
        url="https://www.sherlock.xyz/",
        what="Audit contests and an AI-assisted audit engine",
        pays="Share of a contest pool, weighted by severity and uniqueness",
        good_for=["security", "solidity"],
        note="Spam or AI-generated reports lose their deposit. KYC at payout.",
    ),
    Venue(
        name="Cantina",
        url="https://cantina.xyz/",
        what="Audit competitions and bounties",
        pays="High = 10 points, Medium = 3; duplicates decay by 0.9 per extra finder",
        good_for=["security", "solidity", "rust"],
        note="Unique findings are what pay. KYC at payout.",
    ),
    Venue(
        name="CodeHawks",
        url="https://codehawks.cyfrin.io/",
        what="Cyfrin's competitive audits, including beginner-friendly ones",
        pays="Contest pools from about 12K to 500K USDC",
        good_for=["security", "solidity"],
    ),
    Venue(
        name="Optimism grants",
        url="https://atlas.optimism.io/",
        what="Builder grants and retro funding for the Optimism ecosystem",
        pays="Varies by round; budgets were cut in 2026",
        good_for=["frontend", "backend", "solidity", "data"],
    ),
    Venue(
        name="CryptoJobsList",
        url="https://cryptojobslist.com/",
        what="Paid crypto jobs and freelance gigs",
        pays="Salaried and contract roles",
        good_for=["writing", "design", "frontend", "backend", "community"],
        note="Has an API by application; Kestrel can read it once you add a key in a later version.",
    ),
]
