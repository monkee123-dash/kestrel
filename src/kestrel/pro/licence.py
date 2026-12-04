"""Kestrel Pro licences: signed keys checked offline.

A licence key is a small JSON record (plan, name, dates) signed with Kestrel's Ed25519
signing key. The app checks the signature against the public key below, on the user's
own computer. Nothing phones home, and the check works with any shop that can email a
key after purchase.

The signing key is never in this repository. ``tools/licence_tool.py`` issues keys.
"""

from __future__ import annotations

import base64
import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

PREFIX = "KESTREL-PRO-"
GRACE_DAYS = 7
LICENCE_FILE = "licence.key"

# Public half of Kestrel's licence signing key (raw Ed25519, base64). The seller makes
# the key pair on their own computer with ``tools/licence_tool.py keygen`` and pastes the
# public half here before release. More than one entry lets old keys keep working after
# the signing key is rotated.
PUBLIC_KEYS: tuple[str, ...] = ("Dz92Er0zWDLJA9i4N6yKAHiiRnT6MzCtF7SQ1S7ThbY=",)

BUY_URL = ""  # set at launch

PRO_FEATURES: list[tuple[str, str, bool]] = [
    ("Every paper strategy", "Breakout and buy-the-dip strategies alongside the free trend follower.", True),
    ("Up to five paper bots", "Run a bot on each of five pairs at once. The free version runs one.", True),
    (
        "ATO-ready tax summary",
        "Each financial year's income, capital gains and losses, with the 12-month discount applied, as a printable report and CSV.",
        True,
    ),
    ("AI research briefs and alerts", "Planned for a later release.", False),
]


class LicenceError(Exception):
    """The key is malformed, forged, or for someone else's build."""


class Licence(BaseModel):
    id: str
    plan: Literal["monthly", "yearly", "founding"]
    name: str = ""
    issued: date
    expires: date | None = None  # None = lifetime (founding licences)

    def active_on(self, day: date) -> bool:
        return self.expires is None or day <= self.expires + timedelta(days=GRACE_DAYS)


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def sign(licence: Licence, private_key: Any) -> str:
    """Make a key. ``private_key`` is an ``Ed25519PrivateKey``; only the seller has it."""
    payload = json.dumps(licence.model_dump(mode="json"), separators=(",", ":"), sort_keys=True).encode()
    return PREFIX + _b64e(payload) + "." + _b64e(private_key.sign(payload))


def verify(key: str, public_keys: tuple[str, ...] | None = None) -> Licence:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = "".join(key.split())
    public_keys = PUBLIC_KEYS if public_keys is None else public_keys
    if not public_keys:
        raise LicenceError("This build of Kestrel can't check Pro keys yet. Pro goes on sale at launch.")
    if not key.startswith(PREFIX) or key.count(".") != 1:
        raise LicenceError("That doesn't look like a Kestrel Pro key. It should start with KESTREL-PRO-.")
    body, _, sig = key[len(PREFIX) :].partition(".")
    try:
        payload, signature = _b64d(body), _b64d(sig)
    except ValueError as exc:
        raise LicenceError("The key is damaged. Copy it again from your purchase email.") from exc
    for pub in public_keys:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(pub)).verify(signature, payload)
            break
        except (InvalidSignature, ValueError):
            continue
    else:
        raise LicenceError("The key's signature doesn't match. Copy it again from your purchase email.")
    try:
        return Licence.model_validate_json(payload)
    except ValidationError as exc:
        raise LicenceError("The key is signed but its contents are unreadable. Contact support.") from exc


def _path(home: Path) -> Path:
    return home / LICENCE_FILE


def activate(home: Path, key: str, today: date | None = None, public_keys: tuple[str, ...] | None = None) -> Licence:
    licence = verify(key, public_keys)
    if not licence.active_on(today or date.today()):
        raise LicenceError(f"This key expired on {licence.expires}. Renewals come with a new key.")
    path = _path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(key.split()) + "\n")
    os.chmod(path, 0o600)
    return licence


def deactivate(home: Path) -> None:
    _path(home).unlink(missing_ok=True)


def status(home: Path, today: date | None = None, public_keys: tuple[str, ...] | None = None) -> dict[str, Any]:
    today = today or date.today()
    base: dict[str, Any] = {
        "pro": False,
        "features": [{"title": t, "detail": d, "available": a} for t, d, a in PRO_FEATURES],
        "buy_url": BUY_URL,
    }
    try:
        key = _path(home).read_text().strip()
    except OSError:
        return {**base, "message": "Kestrel is running the free version."}
    try:
        licence = verify(key, public_keys)
    except LicenceError as exc:
        return {**base, "message": str(exc)}
    info = {
        **base,
        "plan": licence.plan,
        "name": licence.name,
        "expires": licence.expires.isoformat() if licence.expires else None,
    }
    if not licence.active_on(today):
        return {**info, "message": f"Your Pro licence ended on {licence.expires}. The free features keep working."}
    if licence.expires and today > licence.expires:
        grace_end = licence.expires + timedelta(days=GRACE_DAYS)
        return {**info, "pro": True, "message": f"Your licence has ended; Pro stays on until {grace_end} while you renew."}
    plan = {"founding": "Founding licence (lifetime)", "yearly": "Yearly", "monthly": "Monthly"}[licence.plan]
    until = f", renews by {licence.expires}" if licence.expires else ""
    return {**info, "pro": True, "message": f"Kestrel Pro is on. {plan}{until}."}


def is_pro(home: Path) -> bool:
    return bool(status(home)["pro"])
