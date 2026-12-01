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
