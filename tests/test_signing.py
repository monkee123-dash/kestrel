from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from kestrel.api import create_app
from kestrel.shield import signing
from kestrel.shield.engine import InvalidTarget, Shield, detect_kind
from kestrel.shield.models import CheckStatus, Report, TargetKind, Verdict
from kestrel.shield.sources import GOPLUS_BASE
from tests import signing_cases as C


@pytest.mark.parametrize(("name", "request_text", "verdict", "codes"), C.CASES, ids=[c[0] for c in C.CASES])
def test_requests_are_explained(name: str, request_text: str, verdict: str, codes: list[str]) -> None:
    assert detect_kind(request_text) is TargetKind.REQUEST
    out = signing.explain(request_text, now=C.NOW)
    report = Report(target=name, kind=TargetKind.REQUEST, findings=out.findings, checks=[CheckStatus(name="r", ran=True)])
    assert [f.code for f in out.findings] == codes
    assert report.verdict.value == verdict


@pytest.mark.parametrize("text", C.UNREADABLE)
def test_unreadable_requests_are_refused_not_guessed(text: str) -> None:
    with pytest.raises(signing.NotASigningRequest):
        signing.explain(text, now=C.NOW)


def test_wording_names_the_token_the_amount_and_the_end_date() -> None:
    limited = signing.explain(C.CASES[1][1], now=C.NOW)
    assert limited.findings[0].title == "Lets Uniswap Universal Router use 25 USDC"
    drain = signing.explain(C.CASES[0][1], now=C.NOW)
    assert drain.facts["Amount"] == "Unlimited" and drain.facts["Access ends"] == "never"
    assert drain.counterparties == [C.STRANGER]


def test_deep_nesting_does_not_crash() -> None:
    for text in ('{"a":' * 5000 + "1" + "}" * 5000, C.typed("BulkOrder", {"tree": json.loads("[" * 500 + "]" * 500)})):
        with pytest.raises((signing.NotASigningRequest, InvalidTarget)):
            detect_kind(text)
            signing.explain(text)


def goplus(info: dict[str, str]) -> None:
    respx.get(url__startswith=f"{GOPLUS_BASE}/v1/address_security/").mock(
        return_value=httpx.Response(200, json={"code": 1, "result": info})
    )


@respx.mock
async def test_access_for_a_personal_wallet_is_danger(tmp_path: Path) -> None:
    shield = Shield(client=httpx.AsyncClient(), cache_dir=tmp_path)
    request = C.tx(to=C.USDC, data=C.call("095ea7b3", C.STRANGER, 5_000_000))
    goplus({"contract_address": "1"})
    assert (await shield.check(request)).verdict is Verdict.CAUTION
    shield = Shield(client=httpx.AsyncClient(), cache_dir=tmp_path)
    goplus({"contract_address": "0"})
    report = await shield.check(request)
    assert report.verdict is Verdict.DANGER
    assert any(f.code == "sign.to_personal_wallet" for f in report.findings)


@respx.mock
async def test_sending_to_a_normal_wallet_is_not_called_a_scam(tmp_path: Path) -> None:
    goplus({"contract_address": "0"})
    report = await Shield(client=httpx.AsyncClient(), cache_dir=tmp_path).check(C.tx(to=C.STRANGER, value="1"))
    assert report.verdict is Verdict.CAUTION


@respx.mock(assert_all_mocked=False)
def test_refused_secret_never_reaches_history(tmp_path: Path, respx_mock: respx.MockRouter) -> None:
    with TestClient(create_app(home=tmp_path, run_ticker=False)) as c:
        r = c.post("/api/check", json={"target": "legal winner thank year wave sausage worth useful legal winner thank yellow"})
        assert r.status_code == 422 and "recovery phrase" in r.json()["error"]
        assert c.get("/api/history").json() == []
    assert not respx_mock.calls


def test_keys_can_be_saved_but_not_read_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring

    vault: dict[str, str] = {}
    monkeypatch.delenv("KESTREL_ETHERSCAN_KEY", raising=False)
    monkeypatch.setattr(keyring, "get_password", lambda _s, name: vault.get(name))
    monkeypatch.setattr(keyring, "set_password", lambda _s, name, value: vault.__setitem__(name, value))
    monkeypatch.setattr(keyring, "delete_password", lambda _s, name: vault.pop(name))
    app = create_app(home=tmp_path, run_ticker=False)
    with TestClient(app) as c:
        r = c.put("/api/keys/etherscan", json={"value": " ABCDEF123456 "})
        assert r.json()["etherscan"] is True and "ABCDEF" not in r.text
        assert app.state.shield.etherscan_key == "ABCDEF123456"  # works without a restart
        assert "ABCDEF" not in c.get("/api/health").text
        assert c.put("/api/keys/etherscan", json={"value": "one two three four"}).status_code == 422
        assert c.put("/api/keys/nonsense", json={"value": "ABCDEF123456"}).status_code == 404
        assert (
            c.put("/api/keys/github", json={"value": "ABCDEF123456"}, headers={"Origin": "https://evil.example"}).status_code
            == 403
        )
        assert c.delete("/api/keys/etherscan").json()["etherscan"] is False
        assert app.state.shield.etherscan_key is None
