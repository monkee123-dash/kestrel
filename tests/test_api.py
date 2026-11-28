from __future__ import annotations

from pathlib import Path

import httpx
import respx
from fastapi.testclient import TestClient

from kestrel.api import create_app
from kestrel.shield.sources import GOPLUS_BASE, SCAMSNIFFER_DOMAINS
from tests import scam_set as S


def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(home=tmp_path))


@respx.mock(assert_all_mocked=False)
def test_check_link_and_history(tmp_path: Path, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(SCAMSNIFFER_DOMAINS).mock(return_value=httpx.Response(200, json=[]))
    respx_mock.get(f"{GOPLUS_BASE}/v1/phishing_site").mock(
        return_value=httpx.Response(200, json={"code": 1, "result": {"phishing_site": 0}})
    )
    with client(tmp_path) as c:
        r = c.post("/api/check", json={"target": "uniswap-airdrop-claim.com"})
        assert r.status_code == 200
        body = r.json()
        assert body["verdict"] == "danger"
        assert body["summary"].startswith("Kestrel found strong signs")
        hist = c.get("/api/history").json()
        assert hist[0]["verdict"] == "danger"
        assert c.get(f"/api/history/{body['id']}").json()["target"] == "uniswap-airdrop-claim.com"
        assert c.delete("/api/history").json() == {"ok": True}
        assert c.get("/api/history").json() == []


def test_source_check_needs_no_network(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        r = c.post("/api/check", json={"target": S.DRAINER_CLAIM})
        assert r.json()["verdict"] == "danger"


def test_bad_input_is_a_clear_422(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        r = c.post("/api/check", json={"target": "hello there"})
        assert r.status_code == 422
        assert "Paste a link" in r.json()["error"]


def test_foreign_host_header_is_refused(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        r = c.get("/api/health", headers={"host": "evil.example"})
        assert r.status_code == 400


@respx.mock(assert_all_mocked=False)
def test_approvals_endpoint(tmp_path: Path, respx_mock: respx.MockRouter) -> None:
    owner = "0x1111111111111111111111111111111111111111"
    respx_mock.get(f"{GOPLUS_BASE}/v2/token_approval_security/1").mock(
        return_value=httpx.Response(200, json={"code": 1, "result": []})
    )
    with client(tmp_path) as c:
        r = c.get(f"/api/approvals/1/{owner}")
        assert r.status_code == 200
        assert r.json()["revoke_url"].startswith("https://revoke.cash/address/")
