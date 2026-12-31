"""Where Kestrel keeps its files and secrets.

Settings live in a small JSON file in the user's data folder. API keys never go in
that file: they're stored in the operating system's keychain (macOS Keychain,
Windows Credential Manager, or the Secret Service on Linux) via ``keyring``.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

KEYRING_SERVICE = "kestrel"
SECRET_NAMES = ("goplus", "etherscan", "github", "superteam")


def data_dir() -> Path:
    override = os.environ.get("KESTREL_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Kestrel"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Kestrel"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "kestrel"


@dataclass
class Settings:
    default_chain: str = "1"
    wallet: str = ""  # one public address; Kestrel never needs a private key
    skills: list[str] = field(default_factory=list)
    paper_disclosure_ack: int = 0  # version of the Paper Desk risk notice the user agreed to
    business_trader: bool = False  # Ledger: trading as a business (no CGT discount)

    @classmethod
    def load(cls, home: Path | None = None) -> Settings:
        path = (home or data_dir()) / "settings.json"
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            return cls()
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self, home: Path | None = None) -> None:
        path = (home or data_dir()) / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))


def get_secret(name: str) -> str | None:
    """Read an API key: environment variable first, then the OS keychain."""
    env = os.environ.get(f"KESTREL_{name.upper()}_KEY")
    if env:
        return env
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, name)
    except Exception:  # noqa: BLE001 - no keychain backend available is a normal case
        return None


def set_secret(name: str, value: str) -> None:
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown key name {name!r}. Expected one of: {', '.join(SECRET_NAMES)}")
    import keyring

    keyring.set_password(KEYRING_SERVICE, name, value)


def delete_secret(name: str) -> None:
    """Forget a saved key. A key set as an environment variable isn't affected."""
    try:
        import keyring

        keyring.delete_password(KEYRING_SERVICE, name)
    except Exception:  # noqa: BLE001 - nothing saved, or no keychain: either way it's gone
        return
