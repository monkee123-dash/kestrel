from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from kestrel.api import create_app
from kestrel.paper.models import Candle
from tests.test_paper import DATA, FakeMarket


def client(tmp_path: Path) -> TestClient:
    history = [Candle.from_ccxt(r) for r in json.loads(DATA.read_text())["candles"]]
    market = FakeMarket(mid=100_000, history=history)
    return TestClient(create_app(home=tmp_path, market_for=lambda venue: market, run_ticker=False))


def test_paper_needs_the_risk_notice_first(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        d = c.get("/api/paper/disclosure").json()
        assert d["accepted"] is False and any("simulated" in i["title"].lower() for i in d["items"])
        assert c.post("/api/paper/start", json={}).status_code == 428
        assert c.post("/api/paper/disclosure").json() == {"ok": True}
        assert c.post("/api/paper/start", json={"starting_cash": 5000}).status_code == 200
        status = c.get("/api/paper").json()
        assert status["started"] and status["cash"] == 5000 and status["accepted"]
        assert status["gate"]["locked"] is True


def test_paper_order_flow(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        c.post("/api/paper/disclosure")
        c.post("/api/paper/start", json={})
        refused = c.post("/api/paper/orders", json={"symbol": "BTC/AUD", "side": "buy", "amount": 0.01}).json()
        assert refused["decision"]["approved"] is False
        ok = c.post("/api/paper/orders", json={"symbol": "BTC/AUD", "side": "buy", "stop_price": 98000}).json()
        assert ok["decision"]["approved"] and ok["trade"]["side"] == "buy"
        status = c.get("/api/paper").json()
        assert len(status["positions"]) == 1 and len(status["trades"]) == 1
        assert c.post("/api/paper/tick").status_code == 200
        bad = c.post("/api/paper/orders", json={"symbol": "BTC/AUD", "side": "buy", "type": "limit", "stop_price": 1})
        assert bad.status_code == 422


def test_backtest_and_pro_gates(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        r = c.post("/api/paper/backtest", json={"strategy": "sma_cross", "days": 30})
        assert r.status_code == 200
        body = r.json()
        assert body["round_trips"] >= 1 and "Simulated" in body["note"]
        assert c.post("/api/paper/backtest", json={"strategy": "breakout"}).status_code == 402
        c.post("/api/paper/disclosure")
        c.post("/api/paper/start", json={})
        assert c.post("/api/paper/bots", json={"strategy": "breakout"}).status_code == 402
        assert c.post("/api/paper/bots", json={"strategy": "sma_cross"}).json() == {"id": 1}
        assert c.patch("/api/paper/bots/1", json={"enabled": False}).json() == {"ok": True}
        assert c.get("/api/paper").json()["bots"][0]["enabled"] is False


def test_ledger_flow_and_report_gate(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        entry = {
            "kind": "income", "date": "2025-08-01", "asset": "usdc", "amount": 500, "aud_value": 760,
            "category": "bounty", "reason": "Superteam docs bounty", "link": "https://superteam.fun/earn/listing/x",
        }  # fmt: skip
        created = c.post("/api/ledger", json=entry).json()
        assert created["asset"] == "USDC"
        data = c.get("/api/ledger").json()
        assert data["years"][0]["label"] == "2025–26" and data["years"][0]["income_total"] == 760
        csv_text = c.get("/api/ledger-export.csv").text
        assert "Superteam docs bounty" in csv_text
        assert c.get("/api/ledger/report/2026").status_code == 402
        bad = c.post("/api/ledger", json={**entry, "wallet": " ".join(["abandon"] * 12)})
        assert bad.status_code == 422
        assert c.delete(f"/api/ledger/{created['id']}").json() == {"ok": True}


def test_pro_status_and_bad_key(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        s = c.get("/api/pro").json()
        assert s["pro"] is False and s["features"]
        assert c.post("/api/pro", json={"key": "KESTREL-PRO-nonsense.key"}).status_code == 422
        assert c.get("/api/health").json()["pro"] is False
