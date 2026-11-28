"""Shared shape for a paid opportunity, whatever site it came from."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

# Skills a user can tick. Listings are tagged with the same words.
SKILLS: dict[str, str] = {
    "writing": "Writing and content",
    "design": "Design",
    "video": "Video",
    "frontend": "Frontend",
    "backend": "Backend",
    "solidity": "Solidity / EVM",
    "rust": "Rust / Solana",
    "security": "Security and audits",
    "data": "Data and research",
    "community": "Community and growth",
}


class Listing(BaseModel):
    id: str = Field(description="Source-prefixed id, e.g. 'superteam:abc123'.")
    source: str
    title: str
    url: str
    sponsor: str = ""
    sponsor_verified: bool = False
    kind: str = Field(default="bounty", description="bounty, project, hackathon, issue or contest")
    reward_usd: float | None = Field(default=None, description="Best estimate in USD; None when unknown or variable.")
    reward_text: str = ""
    deadline: datetime | None = None
    submissions: int | None = None
    skills: list[str] = Field(default_factory=list)
    agent_allowed: bool = False
    comments: int | None = None
    trust_warning: str = Field(default="", description="Why this listing may not be genuine, if anything.")


class RankedListing(Listing):
    score: float
    reasons: list[str]
    per_competitor_usd: float | None = None
    days_left: float | None = None
    matched_skills: list[str] = Field(default_factory=list)


class Venue(BaseModel):
    """A place that pays for work but has no feed Kestrel can read."""

    name: str
    url: str
    what: str
    pays: str
    good_for: list[str]
    note: str = ""
