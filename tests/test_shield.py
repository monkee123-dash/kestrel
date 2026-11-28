from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

from kestrel.shield import onchain, source_scan, url_check
from kestrel.shield.engine import InvalidTarget, Shield, detect_kind, flatten_etherscan_source
from kestrel.shield.models import CheckStatus, Report, Severity, TargetKind, Verdict
from kestrel.shield.sources import GOPLUS_BASE, SCAMSNIFFER_DOMAINS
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
    respx.get(SCAMSNIFFER_DOMAINS).mock(return_value=httpx.Response(200, json=["quiet-drainer.net"]))
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(return_value=ok({"phishing_site": 0}))
    report = await shield.check("https://quiet-drainer.net/claim", "1")
    assert report.verdict is Verdict.DANGER
    assert any(f.code == "url.blacklisted" for f in report.findings)
    assert all(c.ran for c in report.checks)


@respx.mock
async def test_engine_goplus_error_code_is_not_a_pass(shield: Shield) -> None:
    respx.get(SCAMSNIFFER_DOMAINS).mock(return_value=httpx.Response(200, json=[]))
    respx.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(
        return_value=httpx.Response(200, json={"code": 4029, "message": "rate limited", "result": None})
    )
    report = await shield.check("app.uniswap.org", "1")
    goplus = next(c for c in report.checks if c.name == "GoPlus phishing sites")
    assert not goplus.ran and "4029" in goplus.note


async def test_unsupported_chain_is_rejected(shield: Shield) -> None:
    with pytest.raises(InvalidTarget):
        await shield.check(TOKEN, "999")
