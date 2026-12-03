from __future__ import annotations

from pathlib import Path

import pytest

from kestrel.cli import main
from tests import scam_set as S


def test_cli_checks_a_sol_file(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KESTREL_HOME", str(tmp_path))
    f = tmp_path / "claim.sol"
    f.write_text(S.DRAINER_CLAIM)
    code = main(["check", str(f)])
    out = capsys.readouterr().out
    assert code == 2
    assert "DANGER" in out and "claimRewards()" in out


def test_cli_rejects_noise(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "not a thing"]) == 64


async def test_mcp_tools_are_registered() -> None:
    from kestrel.mcp_server import server

    names = {t.name for t in await server.list_tools()}
    assert {"shield_check", "shield_approvals", "shield_supported_chains", "bounties_find", "airdrops_scout"} <= names
    assert {"paper_status", "paper_backtest", "ledger_summary"} <= names


def test_cli_ledger_and_pro(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KESTREL_HOME", str(tmp_path))
    assert main(["ledger", "summary"]) == 0
    assert "empty" in capsys.readouterr().out
    assert main(["pro", "status"]) == 0
    assert "free version" in capsys.readouterr().out
    assert main(["paper", "status"]) == 0
    assert "No paper account" in capsys.readouterr().out


async def test_doctor_reports_each_failure_without_stopping() -> None:
    from kestrel.doctor import Skip, run_checks

    async def ok() -> str:
        return "fine"

    async def boom() -> str:
        raise ConnectionError("blocked")

    async def skip() -> str:
        raise Skip("no key")

    async def slow() -> str:
        import asyncio

        await asyncio.sleep(5)
        return "late"

    results = await run_checks([("a", ok), ("b", boom), ("c", skip), ("d", slow)], time_limit=0.2)
    assert [r.status for r in results] == ["ok", "fail", "skip", "fail"]
    assert "blocked" in results[1].detail and "No answer" in results[3].detail


def test_doctor_lists_every_live_source() -> None:
    from kestrel.doctor import default_checks

    names = [n for n, _ in default_checks()]
    assert "BTC Markets (paper trading)" in names and "GoPlus token checks" in names and len(names) == 12
