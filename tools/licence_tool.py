"""Issue Kestrel Pro licence keys. For the seller only; not shipped in the package.

    python tools/licence_tool.py keygen --out ~/secure/kestrel-signing.pem
    python tools/licence_tool.py issue --key ~/secure/kestrel-signing.pem --plan founding --name "Alex"
    python tools/licence_tool.py issue --key ~/secure/kestrel-signing.pem --plan yearly --name "Sam"

``keygen`` prints the public key to paste into ``PUBLIC_KEYS`` in
``src/kestrel/pro/licence.py``. Keep the .pem file private: anyone who has it can
make keys. Never commit it.
"""

from __future__ import annotations

import argparse
import base64
import os
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kestrel.pro.licence import Licence, sign, verify  # noqa: E402

TERMS = {"monthly": timedelta(days=31), "yearly": timedelta(days=366), "founding": None}


def keygen(out: Path) -> None:
    if out.exists():
        sys.exit(f"{out} already exists. Refusing to overwrite a signing key.")
    key = Ed25519PrivateKey.generate()
    out.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    os.chmod(out, 0o600)
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    print(f"Signing key written to {out}. Keep it private.")
    print(f"Public key for PUBLIC_KEYS: {base64.b64encode(pub).decode()}")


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
    i = sub.add_parser("issue")
    i.add_argument("--key", type=Path, required=True)
    i.add_argument("--plan", choices=TERMS, required=True)
    i.add_argument("--name", default="")
    i.add_argument("--start", type=date.fromisoformat, default=date.today())
    args = p.parse_args()
    if args.cmd == "keygen":
        keygen(args.out)
    else:
        issue(args.key, args.plan, args.name, args.start)


if __name__ == "__main__":
    main()
