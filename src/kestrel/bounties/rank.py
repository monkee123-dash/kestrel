"""Rank listings by what a user can realistically win, and say why.

The score is deliberately simple so every number can be explained:

* Value per competitor: reward divided by (current submissions + 1). A 1,000 USDC
  bounty with 6 entries beats a 3,000 USDC bounty with 258.
* Skill match: listings outside the user's skills sink to the bottom.
* Time: listings closing in under a day are hard to win; very long ones can wait.
* Verified sponsors get a small boost.
* No sponsor gets more than two places near the top.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from kestrel.bounties.models import SKILLS, Listing, RankedListing


def rank(listings: list[Listing], skills: list[str], now: datetime | None = None) -> list[RankedListing]:
    now = now or datetime.now(UTC)
    wanted = set(skills)
    ranked: list[RankedListing] = []
    for item in listings:
        reasons: list[str] = []
        score = 0.0

        days_left = None
        if item.deadline:
            days_left = (item.deadline - now).total_seconds() / 86400
            if days_left < 0:
                continue

        per_comp = None
        if item.reward_usd is not None:
            entrants = (item.submissions or 0) + 1
            per_comp = item.reward_usd / entrants
            score += min(40.0, 12 * math.log10(1 + per_comp))
            if item.submissions is not None:
                reasons.append(f"About ${per_comp:,.0f} per competitor ({item.submissions} entries so far)")
            else:
                reasons.append(f"${item.reward_usd:,.0f} reward, entry count unknown")
        elif item.source == "GitHub bounty":
            score -= 10  # a "bounty" label with no amount is often just a to-do
            reasons.append("The issue doesn't say what it pays")
        else:
            score += 10
            reasons.append("Reward isn't in US dollars or is set by quote")

        matched = sorted(wanted & set(item.skills))
        if wanted:
            if matched:
                score += 30
                reasons.append("Matches your skills: " + ", ".join(SKILLS[m].lower() for m in matched))
            else:
                score -= 25
                reasons.append("Outside the skills you picked")

        if days_left is not None:
            if days_left < 1:
                score -= 15
                reasons.append("Closes in under a day")
            elif days_left <= 21:
                score += 10
                reasons.append(f"Closes in {days_left:.0f} days")
            else:
                score += 5
                reasons.append(f"Plenty of time: {days_left:.0f} days left")
        else:
            score += 5

        if item.sponsor_verified:
            score += 5

        if item.trust_warning:
            score -= 20
            reasons.append("Unverified sponsor: " + item.trust_warning.split(".")[0].lower())

        ranked.append(
            RankedListing(
                **item.model_dump(),
                score=round(score, 1),
                reasons=reasons,
                per_competitor_usd=round(per_comp, 2) if per_comp is not None else None,
                days_left=round(days_left, 1) if days_left is not None else None,
                matched_skills=matched,
            )
        )
    return _spread_sponsors(sorted(ranked, key=lambda r: -r.score))


MAX_PER_SPONSOR = 2


def _spread_sponsors(ranked: list[RankedListing]) -> list[RankedListing]:
    """Keep one sponsor from flooding the list.

    A single repo or org can post dozens of bounty issues at once. The best two from each
    sponsor keep their place; the rest move below everyone else, still in score order.
    """
    seen: dict[str, int] = {}
    top: list[RankedListing] = []
    rest: list[RankedListing] = []
    for item in ranked:
        # GitHub sponsors are "owner/repo"; one org can spread a flood across many repos.
        key = item.sponsor.lower().split("/")[0]
        seen[key] = seen.get(key, 0) + 1
        (top if seen[key] <= MAX_PER_SPONSOR else rest).append(item)
    return top + rest


CHECKLISTS: dict[str, list[str]] = {
    "bounty": [
        "Read the full brief and judging criteria on the listing page",
        "Check the comments for questions the sponsor already answered",
        "Look at past winners from this sponsor to see the bar",
        "Make something specific to the sponsor's product, not a generic piece",
        "Submit before the deadline and keep a copy of what you sent",
    ],
    "project": [
        "Read the scope and the expected timeline",
        "Write a short proposal with two or three relevant past examples",
        "Quote a price you'd be happy with if you win",
        "Say how you'll communicate progress",
    ],
    "hackathon": [
        "Pick one track and read its judging criteria",
        "Scope a demo you can finish in the time",
        "Record a short demo video; judges watch these first",
    ],
    "issue": [
        "Read the issue thread and check nobody has already claimed it",
        "Comment to say you're working on it, if the project asks for that",
        "Open a focused pull request with tests and a clear description",
        "The bounty pays when the maintainer merges your pull request",
    ],
}


def checklist(kind: str) -> list[str]:
    return CHECKLISTS.get(kind, CHECKLISTS["bounty"])
