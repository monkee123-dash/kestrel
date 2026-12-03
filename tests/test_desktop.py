from __future__ import annotations

import socket
from contextlib import closing
from pathlib import Path

import pytest

from kestrel import desktop
from tests.test_api_phase3 import client

ENTRY = {"kind": "income", "date": "2025-08-01", "asset": "USDC", "amount": 100, "aud_value": 152.0, "category": "bounty"}


def test_other_websites_cant_write_to_the_local_api(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        evil = c.post("/api/ledger", json=ENTRY, headers={"Origin": "https://evil.example"})
        assert evil.status_code == 403
        cross = c.post("/api/paper/tick", headers={"Sec-Fetch-Site": "cross-site"})
        assert cross.status_code == 403
        assert c.get("/api/ledger").json()["entries"] == []


def test_the_app_itself_and_the_cli_can_still_write(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        assert c.post("/api/ledger", json=ENTRY, headers={"Origin": "http://testserver"}).status_code == 200
        assert c.post("/api/ledger", json=ENTRY).status_code == 200  # no Origin: curl, scripts
        assert c.get("/api/ledger", headers={"Origin": "https://evil.example"}).status_code == 200  # reads are fine
        assert len(c.get("/api/ledger").json()["entries"]) == 2


def test_pick_port_moves_off_a_busy_port_that_isnt_kestrel() -> None:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        port, already = desktop.pick_port(busy)
    assert port != busy and already is False


def test_packaged_app_self_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("KESTREL_HOME", str(tmp_path))
    assert desktop.main(["--self-check"]) == 0
    assert "self-check passed" in capsys.readouterr().out
