"""The seller's licence tool: key install and buy link edit the source file correctly."""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_tool():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("licence_tool", ROOT / "tools" / "licence_tool.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_keygen_install_then_issue(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tool = load_tool()
    lic_copy = tmp_path / "licence.py"
    shutil.copy(ROOT / "src" / "kestrel" / "pro" / "licence.py", lic_copy)
    # Start from no keys, whatever the real file holds.
    text = re.sub(r"^PUBLIC_KEYS: .*$", "PUBLIC_KEYS: tuple[str, ...] = ()", lic_copy.read_text(), flags=re.M)
    lic_copy.write_text(text)
    tool.LICENCE_PY = lic_copy
    tool.install_public_key("AAAA", lic_copy)
    tool.install_public_key("BBBB", lic_copy)
    assert 'PUBLIC_KEYS: tuple[str, ...] = ("BBBB", "AAAA",)' in lic_copy.read_text()

    pem = tmp_path / "k.pem"
    tool.keygen(pem)
    assert pem.stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit):
        tool.keygen(pem)  # never overwrite a signing key
    from datetime import date

    tool.issue(pem, "founding", "Alex", date(2026, 12, 1))
    key = capsys.readouterr().out.strip().splitlines()[-1]
    assert key.startswith("KESTREL-PRO-")

    tool.set_buy_url("https://kestrel.example/buy", lic_copy)
    assert 'BUY_URL = "https://kestrel.example/buy"' in lic_copy.read_text()
    with pytest.raises(SystemExit):
        tool.set_buy_url("http://insecure.example", lic_copy)
