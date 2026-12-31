from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from kestrel.airdrops.scout import DEFILLAMA_PROTOCOLS, is_tokenless, parse_protocols
from kestrel.api import create_app
from kestrel.bounties.models import Listing
from kestrel.bounties.rank import checklist, rank
from kestrel.bounties.sources import (
    GITHUB_API,
    SUPERTEAM_BASE,
    github_listing,
    is_noise,
    parse_usd_amount,
    repo_trust_warning,
    superteam_listing,
    tag_skills,
)

NOW = datetime(2026, 11, 28, tzinfo=UTC)
TOMORROW_WEEK = datetime.now(UTC) + timedelta(days=8)  # for tests that go through the real clock


def st_raw(**over: object) -> dict[str, object]:
    """A Superteam listing shaped like the Earn API's listingSelect."""
    base: dict[str, object] = {
        "id": "abc",
        "slug": "build-a-dashboard",
        "title": "Build a React dashboard for our API",
        "rewardAmount": 1000,
        "token": "USDC",
        "type": "bounty",
        "compensationType": "fixed",
        "minRewardAsk": None,
        "maxRewardAsk": None,
        "deadline": (NOW + timedelta(days=10)).isoformat().replace("+00:00", "Z"),
        "agentAccess": "HUMAN_ONLY",
        "status": "OPEN",
        "_count": {"Comments": 3, "Submission": 6},
        "sponsor": {"name": "Acme", "slug": "acme", "isVerified": True},
    }
    base.update(over)
    return base


# --- Parsing ---


def test_superteam_fixed_stablecoin() -> None:
    item = superteam_listing(st_raw())
    assert item.reward_usd == 1000
    assert item.submissions == 6
    assert item.url == f"{SUPERTEAM_BASE}/earn/listing/build-a-dashboard"
    assert "frontend" in item.skills and item.sponsor_verified


def test_superteam_non_stable_token_has_no_usd_guess() -> None:
    item = superteam_listing(st_raw(token="JUP", rewardAmount=5000))
    assert item.reward_usd is None
    assert item.reward_text == "5,000 JUP"


def test_superteam_range_plans_on_low_end() -> None:
    item = superteam_listing(st_raw(compensationType="range", rewardAmount=None, minRewardAsk=2000, maxRewardAsk=5000))
    assert item.reward_usd == 2000
    assert item.reward_text == "2,000 to 5,000 USDC"


def test_superteam_variable() -> None:
    item = superteam_listing(st_raw(compensationType="variable", rewardAmount=None))
    assert item.reward_usd is None and "quote" in item.reward_text


@pytest.mark.parametrize(
    ("text", "amount"), [("💎 Bounty $1,500", 1500), ("$2k for this", 2000), ("no money", None), ("$50 and $200", 200)]
)
def test_parse_usd_amount(text: str, amount: float | None) -> None:
    assert parse_usd_amount(text) == amount


def test_github_listing() -> None:
    item = github_listing(
        {
            "id": 7,
            "title": "Add CLI flag for export",
            "html_url": "https://github.com/org/repo/issues/7",
            "repository_url": f"{GITHUB_API}/repos/org/repo",
            "labels": [{"name": "💎 Bounty"}, {"name": "$300"}],
        }
    )
    assert item.reward_usd == 300 and item.sponsor == "org/repo" and item.kind == "issue"


@pytest.mark.parametrize(
    ("title", "labels", "noise"),
    [
        ("[BOUNTY $50] some-dev/bounty-bot#142 — [Web3] fix", ["bounty"], True),
        ("[BOUNTY $50] SomeDev1/agent-kit: add retries", ["bounty"], True),
        ("[BOUNTY $200] CI/CD pipeline for releases", ["bounty"], False),
        ("[radar] SN open bounty 2026-12-25T06:23", ["radar", "bounty"], True),
        ("[Standing][$0] Check the docs", ["zero-bounty"], True),
        ("Task pays $0", ["bounty"], True),
        ("Add CLI flag for export ($300)", ["bounty"], False),
        ("Fix #142: crash on start $0.5k", ["bounty"], False),
    ],
)
def test_reposts_and_empty_bounties_are_noise(title: str, labels: list[str], noise: bool) -> None:
    assert is_noise({"title": title, "labels": [{"name": x} for x in labels]}) is noise


def test_absurd_amounts_are_not_rewards() -> None:
    assert parse_usd_amount("[BOUNTY $7.47274e+51] something") is None
    assert parse_usd_amount("Pays $50.") == 50
    item = github_listing({"id": 1, "title": "Get $99,000,000", "labels": []})
    assert item.reward_usd is None


def test_tag_skills() -> None:
    assert set(tag_skills("Write a Twitter thread about our Solana program in Rust")) >= {"writing", "rust"}


# --- Ranking ---


def listing(**over: object) -> Listing:
    base: dict[str, object] = {
        "id": "x",
        "source": "t",
        "title": "t",
        "url": "u",
        "reward_usd": 1000.0,
        "submissions": 6,
        "deadline": NOW + timedelta(days=10),
        "skills": ["frontend"],
    }
    base.update(over)
    return Listing(**base)  # type: ignore[arg-type]


def test_fewer_competitors_beats_bigger_crowded_prize() -> None:
    quiet = listing(id="quiet", reward_usd=1000.0, submissions=6)
    crowded = listing(id="crowded", reward_usd=3000.0, submissions=258)
    ranked = rank([crowded, quiet], ["frontend"], now=NOW)
    assert [r.id for r in ranked] == ["quiet", "crowded"]
    assert ranked[0].per_competitor_usd == pytest.approx(142.86, rel=1e-3)


def test_skill_mismatch_sinks() -> None:
    match = listing(id="match", reward_usd=200.0, skills=["writing"])
    miss = listing(id="miss", reward_usd=2000.0, skills=["solidity"])
    ranked = rank([miss, match], ["writing"], now=NOW)
    assert ranked[0].id == "match"
    assert "Outside the skills you picked" in ranked[1].reasons


def test_expired_listings_are_dropped() -> None:
    assert rank([listing(deadline=NOW - timedelta(days=1))], [], now=NOW) == []


def test_every_rank_has_reasons() -> None:
    for r in rank([listing(), listing(id="y", reward_usd=None, deadline=None)], ["frontend"], now=NOW):
        assert r.reasons


def test_checklist_falls_back() -> None:
    assert checklist("issue")[-1].startswith("The bounty pays")
    assert checklist("unknown-kind") == checklist("bounty")


# --- Airdrop Scout ---


def proto(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "NewPerps",
        "slug": "newperps",
        "symbol": "-",
        "gecko_id": None,
        "category": "Derivatives",
        "chains": ["Arbitrum", "Base", "Ethereum"],
        "tvl": 80_000_000,
        "change_7d": 25.0,
        "listedAt": int((NOW - timedelta(days=200)).timestamp()),
        "url": "https://newperps.example",
    }
    base.update(over)
    return base


def test_tokenless_detection() -> None:
    assert is_tokenless(proto())
    assert not is_tokenless(proto(symbol="UNI"))
    assert not is_tokenless(proto(gecko_id="uniswap"))
    assert not is_tokenless(proto(parentProtocol="parent#aave"))


def test_scout_filters_and_explains() -> None:
    raw = [
        proto(),
        proto(name="Old", slug="old", listedAt=int((NOW - timedelta(days=2000)).timestamp()), change_7d=0, category="Dexs"),
        proto(name="Tiny", slug="tiny", tvl=50_000),
        proto(name="Exchange", slug="cex", category="CEX"),
        proto(name="HasToken", slug="tok", symbol="TOK"),
    ]
    out = parse_protocols(raw, now=NOW)
    assert [p.slug for p in out] == ["newperps", "old"]
    top = out[0]
    assert any("up 25%" in r for r in top.reasons)
    assert any("Launched 7 months ago" in r for r in top.reasons)
    assert any("less likely" in r for r in out[1].reasons)


# --- API ---


def superteam_ok(listings: list[dict[str, object]]) -> httpx.Response:
    return httpx.Response(200, json=listings)


@respx.mock(assert_all_mocked=False)
def test_bounties_today_and_profile_api(tmp_path: Path, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(f"{SUPERTEAM_BASE}/api/listings/live").mock(
        return_value=superteam_ok([st_raw(deadline=TOMORROW_WEEK.isoformat())])
    )
    respx_mock.get(f"{GITHUB_API}/search/issues").mock(return_value=httpx.Response(403, json={"message": "rate limited"}))
    respx_mock.get(DEFILLAMA_PROTOCOLS).mock(return_value=httpx.Response(200, json=[proto()]))
    with TestClient(create_app(home=tmp_path)) as c:
        assert c.put("/api/profile", json={"wallet": "", "skills": ["frontend", "bogus"], "default_chain": "1"}).json()[
            "skills"
        ] == ["frontend"]
        bad = c.put("/api/profile", json={"wallet": "my seed phrase words", "skills": [], "default_chain": "1"})
        assert bad.status_code == 422 and "private key" in bad.json()["error"]

        body = c.get("/api/bounties").json()
        assert body["listings"][0]["title"].startswith("Build a React")
        sources = {s["name"]: s for s in body["sources"]}
        assert sources["Superteam Earn"]["ran"] and not sources["GitHub bounties"]["ran"]

        drops = c.get("/api/airdrops").json()
        assert drops["protocols"][0]["slug"] == "newperps" and drops["lessons"]

        assert c.post("/api/watchlist", json={"slug": "newperps", "name": "NewPerps"}).json() == {"ok": True}
        assert c.patch("/api/watchlist/newperps", json={"notes": "bridged 0.1 ETH", "last_used": "2026-11-27"}).status_code == 200
        assert c.get("/api/airdrops").json()["protocols"][0]["watched"] is True

        today = c.get("/api/today").json()
        assert today["bounties"] and today["watchlist"][0]["notes"] == "bridged 0.1 ETH"
        assert today["protocols"] == []  # the only protocol is already watched
        assert c.delete("/api/watchlist/newperps").json() == {"ok": True}


def test_throwaway_repo_is_flagged_and_sinks() -> None:
    warn = repo_trust_warning({"stargazers_count": 0, "created_at": (NOW - timedelta(days=5)).isoformat()}, now=NOW)
    assert "5 days old" in warn
    assert repo_trust_warning({"stargazers_count": 900, "created_at": "2019-01-01T00:00:00Z"}, now=NOW) == ""
    ranked = rank(
        [listing(id="sus", reward_usd=5000.0, trust_warning=warn), listing(id="ok", reward_usd=500.0)], ["frontend"], now=NOW
    )
    assert ranked[0].id == "ok"


def test_one_sponsor_cannot_flood_the_top() -> None:
    from datetime import UTC, datetime

    from kestrel.bounties.models import Listing
    from kestrel.bounties.rank import rank

    def item(i: int, sponsor: str, usd: float) -> Listing:
        return Listing(
            id=f"x{i}",
            source="GitHub bounty",
            title=f"Task {i}",
            url="https://example.com",
            sponsor=sponsor,
            kind="issue",
            reward_usd=usd,
            reward_text=f"${usd:.0f}",
        )

    flood = [item(i, f"spam/repo{i % 3}", 500) for i in range(6)]
    other = [item(10, "real/repo", 100), item(11, "other/repo", 80)]
    out = rank(flood + other, [], now=datetime(2026, 1, 1, tzinfo=UTC))
    top_four = [r.sponsor for r in out[:4]]
    assert sum(s.startswith("spam/") for s in top_four) == 2
    assert {"real/repo", "other/repo"} <= set(top_four)
    assert len(out) == 8


def test_code_issues_are_not_tagged_as_writing() -> None:
    from kestrel.bounties.sources import tag_skills

    assert "writing" not in tag_skills("Let a transfer plan carry both the write partition")
    assert "writing" not in tag_skills("Fix thread pool deadlock")
    assert "writing" in tag_skills("Write a Twitter thread about our launch")
    assert "writing" in tag_skills("Improve the documentation for the SDK")
