"""Command-line entry point: ``kestrel serve``, ``kestrel check``, ``kestrel approvals``,
``kestrel keys set``, ``kestrel mcp``."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
import webbrowser

from kestrel import __version__
from kestrel.config import SECRET_NAMES, data_dir, get_secret, set_secret
from kestrel.shield.engine import InvalidTarget, Shield
from kestrel.shield.models import Report, Severity, Verdict
from kestrel.shield.onchain import revoke_link
from kestrel.shield.sources import SourceUnavailable, make_client

DEFAULT_PORT = 8417

_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
_CODES = {"danger": "31", "caution": "33", "safe": "32", "unknown": "90", "info": "90", "bold": "1", "dim": "2"}


def _c(text: str, style: str) -> str:
    return f"\033[{_CODES[style]}m{text}\033[0m" if _COLOR else text


def _shield() -> Shield:
    return Shield(
        client=make_client(),
        cache_dir=data_dir() / "cache",
        goplus_token=get_secret("goplus"),
        etherscan_key=get_secret("etherscan"),
    )


def print_report(report: Report) -> None:
    label = {Verdict.DANGER: "DANGER", Verdict.CAUTION: "CAUTION", Verdict.SAFE: "NO WARNINGS", Verdict.UNKNOWN: "UNKNOWN"}
    print(_c(label[report.verdict], report.verdict.value) + "  " + _c(report.target, "bold"))
    print(report.summary)
    if report.facts:
        print()
        width = max(len(k) for k in report.facts)
        for k, v in report.facts.items():
            print(f"  {_c(k.ljust(width), 'dim')}  {v}")
    if report.findings:
        print()
        marks = {Severity.DANGER: "✕", Severity.CAUTION: "!", Severity.INFO: "·"}
        for f in report.sorted_findings():
            print(f"  {_c(marks[f.severity], f.severity.value)} {_c(f.title, 'bold')}")
            print(f"    {f.detail}")
            print(f"    {_c('Source: ' + f.source, 'dim')}")
    print()
    for c in report.checks:
        mark = _c("✓", "safe") if c.ran else _c("–", "unknown")
        note = f" {_c('(' + c.note + ')', 'dim')}" if c.note else ""
        print(f"  {mark} {c.name}{note}")


async def _check(target: str, chain: str, as_json: bool) -> int:
    shield = _shield()
    try:
        report = await shield.check(target, chain)
    finally:
        await shield.client.aclose()
    if as_json:
        print(report.model_dump_json(indent=2))
    else:
        print_report(report)
    return {Verdict.DANGER: 2, Verdict.CAUTION: 1}.get(report.verdict, 0)


async def _approvals(owner: str, chain: str) -> int:
    shield = _shield()
    try:
        items = await shield.approvals(owner, chain)
    finally:
        await shield.client.aclose()
    if not items:
        print("No active token approvals found.")
        return 0
    for a in items:
        print(
            f"{_c(a.risk.value.upper().ljust(7), a.risk.value)} {a.token_symbol:<8} → {a.spender_name} ({a.spender[:10]}…)  {a.amount}"
        )
        for r in a.reasons:
            print(f"         {_c(r, 'dim')}")
    print(f"\nReview and revoke at {revoke_link(owner, chain)}")
    return 2 if any(a.risk is Severity.DANGER for a in items) else 0


def _serve(port: int, open_browser: bool) -> int:
    import uvicorn

    from kestrel.api import create_app

    url = f"http://127.0.0.1:{port}"
    print(f"Kestrel {__version__} running at {url}  (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kestrel", description="Local-first crypto safety checks.")
    parser.add_argument("--version", action="version", version=f"kestrel {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Open the Kestrel app in your browser")
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_serve.add_argument("--no-open", action="store_true", help="Don't open a browser tab")

    p_check = sub.add_parser("check", help="Check a link, address or contract source file")
    p_check.add_argument("target", help="A link, a 0x address, or a path to a .sol file")
    p_check.add_argument("--chain", default="1", help="Chain id for addresses (default 1, Ethereum)")
    p_check.add_argument("--json", action="store_true", help="Print the full report as JSON")

    p_appr = sub.add_parser("approvals", help="List a wallet's token approvals and their risk")
    p_appr.add_argument("owner", help="Wallet address (public address only, never a key)")
    p_appr.add_argument("--chain", default="1")

    p_keys = sub.add_parser("keys", help="Store optional API keys in your OS keychain")
    p_keys.add_argument("action", choices=["set", "status"])
    p_keys.add_argument("name", nargs="?", choices=SECRET_NAMES)

    sub.add_parser("mcp", help="Run as an MCP server for Claude Desktop or Claude Code")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "serve":
            return _serve(args.port, not args.no_open)
        if args.cmd == "check":
            target = args.target
            if target.endswith(".sol") and os.path.isfile(target):
                with open(target, encoding="utf-8") as fh:
                    target = fh.read()
            return asyncio.run(_check(target, args.chain, args.json))
        if args.cmd == "approvals":
            return asyncio.run(_approvals(args.owner, args.chain))
        if args.cmd == "keys":
            if args.action == "status":
                for name in SECRET_NAMES:
                    print(f"{name:<10} {'set' if get_secret(name) else 'not set'}")
                return 0
            if not args.name:
                parser.error("keys set needs a name: " + ", ".join(SECRET_NAMES))
            value = getpass.getpass(f"Paste your {args.name} API key (input hidden): ").strip()
            if not value:
                print("Nothing entered; no change.")
                return 1
            set_secret(args.name, value)
            print(f"Saved {args.name} key to your OS keychain.")
            return 0
        if args.cmd == "mcp":
            from kestrel.mcp_server import run

            run()
            return 0
    except InvalidTarget as exc:
        print(f"Can't check that: {exc}", file=sys.stderr)
        return 64
    except SourceUnavailable as exc:
        print(f"A data source is unavailable: {exc}", file=sys.stderr)
        return 69
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
