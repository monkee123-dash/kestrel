from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from kestrel.shield import link_model, onchain, source_scan, url_check
from kestrel.shield.engine import InvalidTarget, Shield, detect_kind, flatten_etherscan_source
from kestrel.shield.models import CheckStatus, Report, Severity, TargetKind, Verdict
from kestrel.shield.sources import (
    GOPLUS_BASE,
    METAMASK_CONFIG,
    RDAP_BASE,
    SCAMSNIFFER_DOMAINS,
    DomainAge,
    SourceUnavailable,
    make_client,
)
from tests import scam_set as S

OWNER = "0x1111111111111111111111111111111111111111"
TOKEN = "0x2222222222222222222222222222222222222222"


def offline_verdict(link: str) -> Verdict:
    parsed = url_check.parse(link)
    assert parsed is not None
    report = Report(
        target=link,
        kind=TargetKind.URL,
        findings=url_check.offline_findings(parsed),
        checks=[CheckStatus(name="rules", ran=True)],
    )
    return report.verdict


# --- The Phase 1 gate: every known scam is flagged, no legit site gets DANGER ---


@pytest.mark.parametrize("link", S.SCAM_LINKS)
def test_every_scam_link_is_danger(link: str) -> None:
    assert offline_verdict(link) is Verdict.DANGER


@pytest.mark.parametrize("link", S.SUSPICIOUS_LINKS)
def test_suspicious_links_get_a_warning(link: str) -> None:
    assert offline_verdict(link) in (Verdict.CAUTION, Verdict.DANGER)


@pytest.mark.parametrize("link", S.LEGIT_LINKS)
def test_legit_links_are_never_danger(link: str) -> None:
    assert offline_verdict(link) is Verdict.SAFE


@pytest.mark.parametrize("source", [S.DRAINER_CLAIM, S.ETH_TAKER_CLAIM, S.NFT_APPROVAL_CLAIM])
def test_drainer_contracts_are_danger(source: str) -> None:
    findings = source_scan.scan(source)
    assert any(f.severity is Severity.DANGER for f in findings), findings


def test_rug_token_patterns_are_all_caught() -> None:
    codes = {f.code for f in source_scan.scan(S.RUG_TOKEN)}
    assert {"source.blacklist", "source.mutable_fees", "source.owner_mint", "source.pausable"} <= codes


def test_clean_token_has_no_findings() -> None:
    assert source_scan.scan(S.CLEAN_TOKEN) == []


def test_comments_are_ignored() -> None:
    src = "pragma solidity ^0.8.0;\ncontract A {\n// selfdestruct(payable(msg.sender));\n/* delegatecall( */\n}"
    assert source_scan.scan(src) == []


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (S.HONEYPOT_TOKEN, "token.is_honeypot"),
        (S.HIGH_TAX_TOKEN, "token.sell_tax"),
        (S.AIRDROP_SCAM_TOKEN, "token.is_airdrop_scam"),
    ],
)
def test_scam_tokens_are_danger(data: dict[str, str], code: str) -> None:
    findings = onchain.token_findings(data)
    hit = [f for f in findings if f.code == code]
    assert hit and hit[0].severity is Severity.DANGER


def test_closed_source_token_is_caution() -> None:
    findings = onchain.token_findings(S.CLOSED_SOURCE_TOKEN)
    assert [f.severity for f in findings] == [Severity.CAUTION]


def test_clean_token_data_has_no_findings() -> None:
    assert onchain.token_findings(S.CLEAN_GOPLUS_TOKEN) == []


# --- Link rule details ---


def test_punycode_is_decoded_and_shown() -> None:
    parsed = url_check.parse("https://xn--metmask-2fg.io")
    assert parsed is not None
    assert parsed.ascii_host == "xn--metmask-2fg.io"
    assert parsed.host != parsed.ascii_host


def test_registrable_domain_handles_au_suffix() -> None:
    assert url_check.registrable_domain("shop.example.com.au") == "example.com.au"
    assert url_check.registrable_domain("a.b.example.com") == "example.com"


def test_blacklist_matches_parent_domain() -> None:
    parsed = url_check.parse("https://claim.evil-drainer.com/x")
    assert parsed is not None
    assert url_check.blacklist_finding(parsed, {"evil-drainer.com"}) is not None
    assert url_check.blacklist_finding(parsed, {"other.com"}) is None


def test_edit_distance_counts_swaps_as_one() -> None:
    assert url_check.edit_distance("uniswap", "unsiwap") == 1


# --- Detection and verdict rules ---


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("0x" + "a" * 40, TargetKind.ADDRESS),
        ("app.uniswap.org", TargetKind.URL),
        (S.CLEAN_TOKEN, TargetKind.SOURCE),
    ],
)
def test_detect_kind(text: str, kind: TargetKind) -> None:
    assert detect_kind(text) is kind


def test_detect_kind_rejects_noise() -> None:
    with pytest.raises(InvalidTarget):
        detect_kind("hello there")


def test_no_checks_ran_means_unknown_not_safe() -> None:
    assert Report(target="x", kind=TargetKind.URL).verdict is Verdict.UNKNOWN


def test_flatten_multi_file_etherscan_source() -> None:
    raw = (
        "{"
        + json.dumps(
            {"language": "Solidity", "sources": {"A.sol": {"content": "contract A {}"}, "B.sol": {"content": "contract B {}"}}}
        )
        + "}"
    )
    assert flatten_etherscan_source(raw) == "contract A {}\ncontract B {}"


# --- Approvals ---


APPROVALS = [
    {
        "token_address": TOKEN,
        "token_name": "USD Coin",
        "token_symbol": "USDC",
        "approved_list": [
            {
                "approved_contract": "0xbad0000000000000000000000000000000000001",
                "approved_amount": "Unlimited",
                "address_info": {
                    "is_contract": 1,
                    "is_open_source": 0,
                    "malicious_behavior": ["phishing_activities"],
                    "contract_name": "",
                },
            },
            {
                "approved_contract": "0x3333333333333333333333333333333333333333",
                "approved_amount": "250",
                "address_info": {
                    "is_contract": 1,
                    "is_open_source": 1,
                    "malicious_behavior": [],
                    "contract_name": "Uniswap V3: Router",
                },
            },
        ],
    }
]


def test_approvals_rank_malicious_first() -> None:
    parsed = onchain.parse_approvals(APPROVALS)
    assert parsed[0].risk is Severity.DANGER and parsed[0].unlimited
    assert parsed[1].risk is Severity.INFO and parsed[1].spender_name == "Uniswap V3: Router"


# --- Engine with mocked network ---


def ok(result: object) -> httpx.Response:
    return httpx.Response(200, json={"code": 1, "message": "OK", "result": result})


@pytest.fixture
def shield(tmp_path: Path):
    client = httpx.AsyncClient()
    yield Shield(client=client, cache_dir=tmp_path)


def mock_link_sources(
    scamsniffer: object = None, metamask: object = None, registered: str | None = "2019-03-04T00:00:00Z"
) -> None:
    """Every source a link check uses. None means that source is down."""
    down = httpx.ConnectError("down")
    for url, body in ((SCAMSNIFFER_DOMAINS, scamsniffer), (METAMASK_CONFIG, metamask)):
        respx.get(url).mock(**({"side_effect": down} if body is None else {"return_value": httpx.Response(200, json=body)}))
    record = {"events": [{"eventAction": "registration", "eventDate": registered}]}
    respx.get(url__startswith=RDAP_BASE).mock(
        **({"side_effect": down} if registered is None else {"return_value": httpx.Response(200, json=record)})
    )


@respx.mock
async def test_engine_flags_honeypot_address(shield: Shield) -> None:
    respx.get(f"{GOPLUS_BASE}/v1/token_security/1").mock(return_value=ok({TOKEN: S.HONEYPOT_TOKEN}))
    respx.get(f"{GOPLUS_BASE}/v1/address_security/{TOKEN}").mock(return_value=ok({"contract_address": "1"}))
    report = await shield.check(TOKEN, "1")
    assert report.verdict is Verdict.DANGER
    assert report.facts["Symbol"] == "ARB"
    assert report.summary.startswith("Kestrel found strong signs")


@respx.mock
async def test_engine_reports_unknown_when_sources_are_down(shield: Shield) -> None:
    respx.get(url__startswith=GOPLUS_BASE).mock(side_effect=httpx.ConnectError("down"))
    report = await shield.check(TOKEN, "1")
    assert report.verdict is Verdict.UNKNOWN
    assert not any(c.ran for c in report.checks)


@respx.mock
async def test_engine_url_uses_blacklist_and_goplus(shield: Shield) -> None:
    mock_link_sources(["quiet-drainer.net"], {"blacklist": ["other.net"]})
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(return_value=ok({"phishing_site": 0}))
    report = await shield.check("https://quiet-drainer.net/claim", "1")
    assert report.verdict is Verdict.DANGER
    assert any(f.code == "url.blacklisted" for f in report.findings)
    assert all(c.ran for c in report.checks)


@respx.mock
async def test_engine_goplus_error_code_is_not_a_pass(shield: Shield) -> None:
    mock_link_sources(["other.net"], {"blacklist": ["other.net"]})
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(
        return_value=httpx.Response(200, json={"code": 4029, "message": "rate limited", "result": None})
    )
    report = await shield.check("app.uniswap.org", "1")
    goplus = next(c for c in report.checks if c.name == "GoPlus phishing sites")
    assert not goplus.ran and "4029" in goplus.note


@respx.mock
async def test_metamask_list_catches_what_scamsniffer_misses(shield: Shield) -> None:
    mock_link_sources(["other.net"], {"blacklist": ["quiet-drainer.net"]})
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(return_value=ok({"phishing_site": 0}))
    report = await shield.check("https://app.quiet-drainer.net", "1")
    assert report.verdict is Verdict.DANGER
    assert next(f for f in report.findings if f.code == "url.blacklisted").source == "MetaMask blacklist"


@respx.mock
async def test_link_is_unknown_when_no_scam_list_answers(shield: Shield) -> None:
    """Most scam addresses look ordinary, so the local rules alone can't clear a link."""
    mock_link_sources(None, None)
    respx.get(url__startswith=GOPLUS_BASE).mock(side_effect=httpx.ConnectError("down"))
    assert (await shield.check("ordinary-looking.com")).verdict is Verdict.UNKNOWN
    assert (await shield.check("uniswap-airdrop-claim.com")).verdict is Verdict.DANGER


@respx.mock
async def test_new_domain_is_a_caution_and_old_one_is_not(shield: Shield) -> None:
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(return_value=ok({"phishing_site": 0}))
    recent = (datetime.now(UTC) - timedelta(days=5, hours=1)).isoformat()
    mock_link_sources(["other.net"], {"blacklist": ["other.net"]}, registered=recent)
    fresh = await shield.check("www.ordinary-looking.com")
    assert fresh.verdict is Verdict.CAUTION
    assert next(f for f in fresh.findings if f.code == "url.new_domain").title == "This domain was registered 5 days ago"
    mock_link_sources(["other.net"], {"blacklist": ["other.net"]})
    old = await shield.check("another-ordinary-one.com")
    assert old.verdict is Verdict.SAFE and old.facts["Registered"] == "4 Mar 2019"


@pytest.mark.parametrize(
    ("link", "verdict"),
    [
        ("fantom.foundation", Verdict.SAFE),  # a real chain, one letter from Phantom
        ("behance.net", Verdict.SAFE),
        ("optimism.blockscout.com", Verdict.SAFE),
        ("chainlist.org", Verdict.SAFE),
        ("ledger.swiss", Verdict.CAUTION),  # a real company that shares the name
        ("ledger-support.com", Verdict.DANGER),
        ("coinbosa.com", Verdict.CAUTION),
        ("trustwallet-connect.com", Verdict.DANGER),
        ("kraken-login.net", Verdict.DANGER),
        ("vote-defi.com", Verdict.CAUTION),
        ("some-app.pages.dev", Verdict.CAUTION),
        ("someone.github.io", Verdict.SAFE),
        ("swap-someone.github.io", Verdict.CAUTION),
        ("1inchz.io", Verdict.DANGER),
        ("merlinchain.io", Verdict.SAFE),
    ],
)
def test_link_rule_boundaries(link: str, verdict: Verdict) -> None:
    parsed = url_check.parse(link)
    assert parsed is not None
    findings = url_check.offline_findings(parsed)
    report = Report(target=link, kind=TargetKind.URL, findings=findings, checks=[CheckStatus(name="list", ran=True)])
    assert report.verdict is verdict, findings


def test_a_shortener_on_a_list_is_not_itself_a_known_scam() -> None:
    parsed = url_check.parse("https://is.gd/abc")
    assert parsed is not None and url_check.blacklist_finding(parsed, {"is.gd"}) is None


# --- Solana ---

SOLANA_TOKENS = json.loads((Path(__file__).parent / "data" / "goplus_solana.json").read_text())
USDC_SOL = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
TRUMP_SOL = "6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN"


@respx.mock
async def test_solana_tokens_from_recorded_answers(shield: Shield) -> None:
    for address, data in SOLANA_TOKENS.items():
        respx.get(f"{GOPLUS_BASE}/v1/solana/token_security", params={"contract_addresses": address}).mock(
            return_value=ok({address: data})
        )
    usdc = await shield.check(USDC_SOL)
    assert usdc.verdict is Verdict.SAFE and usdc.chain_id == "solana"
    assert usdc.facts["Token"] == "USD Coin (USDC)"
    assert {f.code for f in usdc.findings} == {"token.freezable", "token.mintable"}  # noted, not warned about
    trump = await shield.check(TRUMP_SOL)
    assert trump.verdict is Verdict.CAUTION
    assert [f.title for f in trump.findings] == ["One wallet holds 68% of the supply"]


@respx.mock
async def test_solana_wallet_is_unknown_not_safe(shield: Shield) -> None:
    respx.get(url__startswith=f"{GOPLUS_BASE}/v1/solana").mock(return_value=ok({}))
    assert (await shield.check(USDC_SOL)).verdict is Verdict.UNKNOWN


def test_untrusted_solana_powers_are_flagged() -> None:
    codes = {
        f.code: f.severity
        for f in onchain.solana_findings(
            {
                "freezable": {"status": "1"},
                "balance_mutable_authority": {"status": "1"},
                "non_transferable": "1",
                "creators": [{"address": "x", "malicious_address": 1}],
            }
        )
    }
    assert codes["token.freezable"] is Severity.CAUTION
    assert codes["token.balance_mutable_authority"] is codes["token.bad_creator"] is Severity.DANGER
    assert codes["token.non_transferable"] is Severity.DANGER


# --- Secrets are refused before anything is looked up or saved ---


@pytest.mark.parametrize(
    "secret",
    [
        "legal winner thank year wave sausage worth useful legal winner thank yellow",
        "0x" + "ab" * 32,
        "ab" * 32,
        "5" * 88,
    ],
)
def test_secrets_are_refused(secret: str) -> None:
    with pytest.raises(InvalidTarget, match="[Nn]ever paste"):
        detect_kind(secret)


async def test_unsupported_chain_is_rejected(shield: Shield) -> None:
    with pytest.raises(InvalidTarget):
        await shield.check(TOKEN, "999")


@respx.mock
async def test_domain_age_tells_an_unregistered_domain_from_an_unknown_registry() -> None:
    registry = "https://rdap.registry.example/domain/gone.com"
    respx.get(f"{RDAP_BASE}/gone.com").mock(return_value=httpx.Response(302, headers={"location": registry}))
    respx.get(registry).mock(return_value=httpx.Response(404))
    respx.get(f"{RDAP_BASE}/site.zz").mock(return_value=httpx.Response(404))
    ages = DomainAge(make_client())
    with pytest.raises(SourceUnavailable, match="may not be registered"):
        await ages.registered("gone.com")
    with pytest.raises(SourceUnavailable, match="doesn't publish"):
        await ages.registered("site.zz")


# --- The trained link model ---


@pytest.mark.parametrize("link", ["season-hyperfoundation.xyz", "login-fo.icu", "stakings-kinetiq.xyz"])
def test_model_warns_about_scams_the_rules_miss(link: str) -> None:
    parsed = url_check.parse(link)
    assert parsed is not None
    assert not any(f.severity in (Severity.CAUTION, Severity.DANGER) for f in url_check.offline_findings(parsed))
    found = link_model.finding(parsed)
    assert found is not None and found.severity is Severity.CAUTION


@pytest.mark.parametrize("link", [*S.LEGIT_LINKS, "wikipedia.org", "nytimes.com", "mantle.xyz", "l2beat.com"])
def test_model_leaves_real_sites_alone(link: str) -> None:
    parsed = url_check.parse(link)
    assert parsed is not None and link_model.finding(parsed) is None


@pytest.mark.parametrize("link", ["claim.uniswap.org", "bit.ly/x", "http://10.0.0.1/claim", "http://[::1]/", "localhost:3000"])
def test_model_skips_addresses_that_say_nothing_about_the_owner(link: str) -> None:
    parsed = url_check.parse(link)
    assert parsed is not None and link_model.score(parsed) is None


@respx.mock
async def test_model_alone_is_a_caution_never_dont_sign(shield: Shield) -> None:
    mock_link_sources(["other.net"], {"blacklist": ["other.net"]})
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(return_value=ok({"phishing_site": 0}))
    report = await shield.check("season-hyperfoundation.xyz")
    assert report.verdict is Verdict.CAUTION
    assert [f.code for f in report.findings] == ["url.model"]
    assert any(c.name == link_model.NAME and c.ran and c.local for c in report.checks)
