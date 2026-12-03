"""Issue Kestrel Pro licence keys. For the seller only; not shipped in the package.

    python tools/licence_tool.py keygen --out ~/secure/kestrel-signing.pem --install
    python tools/licence_tool.py issue --key ~/secure/kestrel-signing.pem --plan founding --name "Alex"
    python tools/licence_tool.py issue --key ~/secure/kestrel-signing.pem --plan yearly --name "Sam"

``keygen --install`` writes the public key into ``PUBLIC_KEYS`` in
``src/kestrel/pro/licence.py`` (without ``--install`` it only prints it).
``set-buy-url`` sets the checkout link shown in the app. Keep the .pem file private: anyone who has it can
make keys. Never commit it.
"""

from __future__ import annotations

import argparse
import base64
import os
import re
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kestrel.pro.licence import Licence, sign, verify  # noqa: E402

LICENCE_PY = Path(__file__).resolve().parents[1] / "src" / "kestrel" / "pro" / "licence.py"
TERMS = {"monthly": timedelta(days=31), "yearly": timedelta(days=366), "founding": None}


def install_public_key(pub: str, path: Path = LICENCE_PY) -> None:
    """Put ``pub`` first in PUBLIC_KEYS, keeping older keys so licences already sold keep working."""
    text = path.read_text()
    m = re.search(r"^PUBLIC_KEYS: tuple\[str, \.\.\.\] = \((.*?)\)$", text, re.M)
    if not m:
        sys.exit(f"Couldn't find PUBLIC_KEYS in {path}.")
    old = [k for k in re.findall(r'"([A-Za-z0-9+/=]+)"', m.group(1)) if k != pub]
    keys = ", ".join(f'"{k}"' for k in [pub, *old])
    text = text[: m.start()] + f"PUBLIC_KEYS: tuple[str, ...] = ({keys},)" + text[m.end() :]
    path.write_text(text)


def set_buy_url(url: str, path: Path = LICENCE_PY) -> None:
    if not url.startswith("https://"):
        sys.exit("The buy link must start with https://")
    text = path.read_text()
    text, n = re.subn(r'^BUY_URL = ".*?"(.*)$', f'BUY_URL = "{url}"\\1', text, flags=re.M)
    if not n:
        sys.exit(f"Couldn't find BUY_URL in {path}.")
    path.write_text(text)
    print(f"Buy link set to {url}")


def keygen(out: Path, install: bool = False) -> None:
    if out.exists():
        sys.exit(f"{out} already exists. Refusing to overwrite a signing key.")
    key = Ed25519PrivateKey.generate()
    out.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    os.chmod(out, 0o600)
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    pub_b64 = base64.b64encode(pub).decode()
    print(f"Signing key written to {out}. Keep it private, back it up, and never commit it.")
    if install:
        install_public_key(pub_b64)
        print(f"Public key added to {LICENCE_PY.relative_to(LICENCE_PY.parents[3])}. Commit that change and release.")
    else:
        print(f"Public key for PUBLIC_KEYS: {pub_b64}")


def issue(key_file: Path, plan: str, name: str, start: date) -> None:
    key = serialization.load_pem_private_key(key_file.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        sys.exit("That file isn't an Ed25519 signing key.")
    term = TERMS[plan]
    licence = Licence(id=secrets.token_hex(6), plan=plan, name=name, issued=start, expires=start + term if term else None)  # type: ignore[arg-type]
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    text = sign(licence, key)
    verify(text, (base64.b64encode(pub).decode(),))
    print(text)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--out", type=Path, required=True)
    k.add_argument("--install", action="store_true", help="Write the public key into src/kestrel/pro/licence.py")
    u = sub.add_parser("set-buy-url")
    u.add_argument("url")
    i = sub.add_parser("issue")
    i.add_argument("--key", type=Path, required=True)
    i.add_argument("--plan", choices=TERMS, required=True)
    i.add_argument("--name", default="")
    i.add_argument("--start", type=date.fromisoformat, default=date.today())
    args = p.parse_args()
    if args.cmd == "keygen":
        keygen(args.out, args.install)
    elif args.cmd == "set-buy-url":
        set_buy_url(args.url)
    else:
        issue(args.key, args.plan, args.name, args.start)


if __name__ == "__main__":
    main()
