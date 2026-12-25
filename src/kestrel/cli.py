"""Command-line entry point: ``kestrel serve``, ``kestrel check``, ``kestrel approvals``,
``kestrel paper``, ``kestrel ledger``, ``kestrel pro``, ``kestrel keys set``, ``kestrel mcp``."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
import webbrowser
from typing import TYPE_CHECKING

from kestrel import __version__
from kestrel.config import SECRET_NAMES, data_dir, get_secret, set_secret
from kestrel.shield.engine import InvalidTarget, Shield
from kestrel.shield.models import Report, Severity, Verdict
from kestrel.shield.onchain import revoke_link
from kestrel.shield.sources import SourceUnavailable, make_client

if TYPE_CHECKING:
    from kestrel.paper.desk import PaperDesk as PaperDeskT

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


async def _bounties(skills: list[str], limit: int) -> int:
    from kestrel.bounties.service import BountyRadar

    client = make_client()
    try:
        result = await BountyRadar(client, get_secret("superteam"), get_secret("github")).run(skills)
    finally:
        await client.aclose()
    for src in result.sources:
        mark = _c("✓", "safe") if src.ran else _c("–", "unknown")
        print(f"{mark} {src.name} {_c('(' + src.note + ')', 'dim')}")
    print()
    for item in result.listings[:limit]:
        print(f"{_c(item.title, 'bold')}  {_c(item.reward_text, 'safe')}")
        print(f"  {item.source} · {item.sponsor}" if item.sponsor else f"  {item.source}")
        for reason in item.reasons:
            print(f"  {_c(reason, 'dim')}")
        print(f"  {item.url}\n")
    if not result.listings:
        print("No open listings found right now.")
    return 0


async def _airdrops(limit: int) -> int:
    from kestrel.airdrops.scout import AirdropScout

    client = make_client()
    try:
        protocols = await AirdropScout(client).protocols()
    finally:
        await client.aclose()
    print(_c("Tokenless protocols ranked by public signals. No one can predict airdrops; this is a research list.", "dim"))
    print()
    for p in protocols[:limit]:
        print(f"{_c(p.name, 'bold')}  {p.category}  score {p.score:g}")
        print(f"  {_c('; '.join(p.reasons), 'dim')}")
        if p.url:
            print(f"  {p.url}")
    return 0


async def _superteam_connect(name: str) -> int:
    from kestrel.bounties.sources import Superteam

    client = make_client()
    try:
        info = await Superteam(client).register_agent(name)
    finally:
        await client.aclose()
    if not info.get("apiKey"):
        print("Superteam didn't return a key. Try again later.", file=sys.stderr)
        return 69
    set_secret("superteam", info["apiKey"])
    print(f"Registered Superteam Earn agent {info['username']!r}. The key is saved in your OS keychain.")
    print(f"Claim code: {info['claimCode']}")
    print("Keep the claim code private. You'll use it on Superteam Earn to link this agent to your account for payouts.")
    return 0


def _paper_desk() -> PaperDeskT:
    from kestrel.paper.desk import PaperDesk, PaperStore
    from kestrel.paper.market import CcxtMarket
    from kestrel.pro.licence import is_pro

    home = data_dir()
    return PaperDesk(PaperStore(home / "kestrel.db"), CcxtMarket, is_pro=lambda: is_pro(home))


def _paper_ack() -> bool:
    from kestrel.config import Settings
    from kestrel.paper.disclosure import DISCLOSURE, DISCLOSURE_VERSION

    settings = Settings.load()
    if settings.paper_disclosure_ack >= DISCLOSURE_VERSION:
        return True
    print(_c("Before you use the Paper Desk", "bold"))
    for title, detail in DISCLOSURE:
        print(f"\n  {_c(title, 'bold')}\n  {detail}")
    if not sys.stdin.isatty():
        print("\nOpen the app (kestrel serve) or run this in a terminal to accept the notice.", file=sys.stderr)
        return False
    if input("\nType 'I understand' to continue: ").strip().lower() != "i understand":
        print("Not accepted. Nothing changed.")
        return False
    settings.paper_disclosure_ack = DISCLOSURE_VERSION
    settings.save()
    return True


def _money(v: float, quote: str) -> str:
    return f"{v:,.2f} {quote}"


async def _paper(args: argparse.Namespace) -> int:
    from kestrel.paper.desk import StartSpec
    from kestrel.paper.models import OrderRequest, Side

    if args.action == "backtest":
        return await _backtest(args)
    if args.action in ("start", "buy", "sell", "run") and not _paper_ack():
        return 1
    desk = _paper_desk()
    try:
        if args.action == "start":
            desk.start(StartSpec(starting_cash=args.cash, venue=args.venue, quote=args.quote))
            print(f"Paper account started with {_money(args.cash, args.quote)}. Simulated only; no real money.")
            return 0
        if args.action in ("buy", "sell"):
            req = OrderRequest(
                symbol=args.symbol, side=Side(args.action), amount=args.amount, stop_price=args.stop, reason="manual (terminal)"
            )
            res = await desk.place(req)
            if not res.decision.approved:
                print(f"Refused: {res.decision.reason}")
                return 1
            for note in res.decision.notes:
                print(_c(note, "dim"))
            if res.trade:
                t = res.trade
                print(
                    f"Paper {t.side.value} {t.amount:g} {args.symbol} at {t.price:,.2f}, fee {t.fee:,.2f}, slippage {t.slippage_bps:.1f} bps"
                )
            if res.message and res.message != "Filled.":
                print(res.message)
            return 0
        if args.action == "run":
            import time

            print("Paper Desk running. It checks stops, limit orders and bots every minute. Ctrl+C to stop.")
            while True:
                for note in await desk.tick():
                    print(f"{time.strftime('%H:%M')}  {note}")
                await asyncio.sleep(60)
        status = await desk.status()
        if not status["started"]:
            print("No paper account yet. Start one with: kestrel paper start --cash 10000")
            return 0
        q = status["quote"]
        print(f"{_c('Paper account', 'bold')} on {status['venue_name']}  {_c('(simulated)', 'dim')}")
        print(f"  Equity   {_money(status['equity'], q)}  ({status['return_pct']:+.2f}% since start)")
        print(f"  Cash     {_money(status['cash'], q)}")
        print(f"  Fees     {_money(status['fees_paid'], q)}")
        if status["halted"]:
            print(_c(f"  {status['halted']}", "caution"))
        for p in status["positions"]:
            stop = f", stop {p['stop_price']:,.2f}" if p["stop_price"] else ""
            print(f"  {p['symbol']:<10} {p['amount']:g} at {p['avg_price']:,.2f}, now {p['price']:,.2f}{stop}")
        for b in status["bots"]:
            state = "on" if b["enabled"] else "paused"
            print(f"  Bot {b['id']}: {b['strategy_title']} on {b['symbol']} {b['timeframe']} ({state}). {b['last_note']}")
        print(f"\n  Live trading: locked. {status['gate']['checks'][-1]['detail']}")
        return 0
    finally:
        await desk.close()


async def _backtest(args: argparse.Namespace) -> int:
    from kestrel.paper.backtest import run_backtest
    from kestrel.paper.market import CcxtMarket
    from kestrel.paper.strategies import STRATEGIES
    from kestrel.pro.licence import is_pro

    strategy = STRATEGIES[args.strategy]
    if not strategy.free and not is_pro(data_dir()):
        print(
            f"{strategy.title} is part of Kestrel Pro. The free version includes {STRATEGIES['sma_cross'].title}.",
            file=sys.stderr,
        )
        return 1
    market = CcxtMarket(args.venue)
    try:
        rules = await market.rules(args.symbol)
        candles = await market.history(args.symbol, args.timeframe, args.days)
    finally:
        await market.close()
    r = run_backtest(candles, strategy, rules, timeframe=args.timeframe, starting_cash=args.cash)
    q = rules.quote
    print(f"{_c(r.strategy_title, 'bold')}  {args.symbol} on {market.label}, {r.candles} {args.timeframe} candles")
    print(_c(r.note, "dim"))
    print()
    rows = [
        ("Return", f"{r.return_pct:+.2f}%  (holding the coin: {r.buy_hold_pct:+.2f}%)"),
        ("Worst drop", f"{r.max_drawdown_pct:.2f}% from a peak"),
        ("Trades", f"{r.round_trips} completed" + (f", {r.win_rate_pct:.0f}% profitable" if r.win_rate_pct is not None else "")),
        ("Fees paid", _money(r.fees_paid, q)),
        ("Avg slippage", f"{r.avg_slippage_bps:.1f} bps" if r.avg_slippage_bps is not None else "–"),
        ("In the market", f"{r.time_in_market_pct:.0f}% of the time"),
    ]
    if r.band_30d:
        rows.append(("Normal 30 days", f"{r.band_30d[0]:+.1f}% to {r.band_30d[1]:+.1f}% (10th to 90th percentile)"))
    for k, v in rows:
        print(f"  {_c(k.ljust(14), 'dim')} {v}")
    return 0


async def _ledger(args: argparse.Namespace) -> int:
    from kestrel.config import Settings
    from kestrel.ledger.store import Ledger, report_csv
    from kestrel.ledger.tax import NOTES, compute
    from kestrel.pro.licence import is_pro

    home = data_dir()
    led = Ledger(home / "kestrel.db")
    if args.action == "export":
        text = led.entries_csv()
        if args.out:
            with open(args.out, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            print(f"Wrote {len(led.all())} entries to {args.out}")
        else:
            sys.stdout.write(text)
        return 0
    years = compute(led.all(), business=Settings.load(home).business_trader)
    if not years:
        print("The ledger is empty. Add entries in the app's Ledger tab.")
        return 0
    pro = is_pro(home)
    for y in reversed(years):
        print(f"{_c('FY ' + y.label, 'bold')}  income {y.income_total:,.2f} AUD, {len(y.disposals)} disposals")
        if pro:
            print(f"  Net capital gain {y.net_capital_gain:,.2f} AUD; losses carried forward {y.losses_carried_forward:,.2f} AUD")
            if args.action == "report":
                sys.stdout.write(report_csv(y))
        for w in y.warnings:
            print(_c(f"  Check: {w}", "caution"))
    if not pro:
        print(_c("\nCapital gains figures and the tax summary are part of Kestrel Pro. The CSV export is free.", "dim"))
    print(_c("\n" + NOTES[0], "dim"))
    return 0


def _pro(args: argparse.Namespace) -> int:
    from kestrel.pro import licence

    home = data_dir()
    if args.action == "activate":
        key = args.key or getpass.getpass("Paste your Kestrel Pro key: ")
        try:
            licence.activate(home, key)
        except licence.LicenceError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    elif args.action == "deactivate":
        licence.deactivate(home)
    print(licence.status(home)["message"])
    return 0


async def _doctor() -> int:
    from kestrel.doctor import default_checks, run_checks

    print(f"Kestrel {__version__}: checking the live data sources from this computer…\n")
    results = await run_checks(default_checks())
    width = max(len(r.name) for r in results)
    marks = {"ok": _c("✓", "safe"), "fail": _c("✕", "danger"), "skip": _c("–", "unknown")}
    for r in results:
        print(f"  {marks[r.status]} {r.name.ljust(width)}  {_c(r.detail, 'dim') if r.status != 'fail' else r.detail}")
    failed = [r for r in results if r.status == "fail"]
    print()
    if failed:
        print(
            f"{len(failed)} of {len(results)} checks failed. Kestrel keeps working; the features using those sources show what didn't run."
        )
        print("A firewall, VPN or school/work network can block crypto sites. Try another network to compare.")
        return 1
    print("Everything Kestrel uses is reachable.")
    return 0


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
    parser = argparse.ArgumentParser(
        prog="kestrel", description="Local-first crypto safety, research, paper trading and tax records."
    )
    parser.add_argument("--version", action="version", version=f"kestrel {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Open the Kestrel app in your browser")
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_serve.add_argument("--no-open", action="store_true", help="Don't open a browser tab")
    p_app = sub.add_parser("app", help="Open Kestrel in its own window (needs the desktop extra), or the browser")
    p_app.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_app.add_argument("--browser", action="store_true", help="Use the browser instead of a window")

    p_check = sub.add_parser("check", help="Check a link, address, signing request or contract source file")
    p_check.add_argument(
        "target", help="A link, an address, a signing request, a path to a .sol or .json file, or - to read it from a pipe"
    )
    p_check.add_argument("--chain", default="1", help="Chain id for addresses (default 1, Ethereum)")
    p_check.add_argument("--json", action="store_true", help="Print the full report as JSON")

    p_appr = sub.add_parser("approvals", help="List a wallet's token approvals and their risk")
    p_appr.add_argument("owner", help="Wallet address (public address only, never a key)")
    p_appr.add_argument("--chain", default="1")

    p_keys = sub.add_parser("keys", help="Store optional API keys in your OS keychain")
    p_keys.add_argument("action", choices=["set", "status"])
    p_keys.add_argument("name", nargs="?", choices=SECRET_NAMES)

    p_b = sub.add_parser("bounties", help="Find open bounties and gigs ranked for your skills")
    p_b.add_argument("--skills", default="", help="Comma-separated, e.g. writing,frontend (default: your saved profile)")
    p_b.add_argument("--limit", type=int, default=10)

    p_a = sub.add_parser("airdrops", help="Research tokenless protocols ranked by public signals")
    p_a.add_argument("--limit", type=int, default=15)

    p_st = sub.add_parser("superteam", help="Connect a Superteam Earn agent to see agent-eligible listings")
    p_st.add_argument("action", choices=["connect"])
    p_st.add_argument("--name", default="Kestrel Radar")

    p_paper = sub.add_parser("paper", help="Paper trading: simulated orders, bots and backtests. No real money.")
    p_paper.add_argument("action", choices=["status", "start", "buy", "sell", "run", "backtest"])
    p_paper.add_argument("symbol", nargs="?", default="BTC/AUD")
    p_paper.add_argument("--stop", type=float, help="Protective stop price (required for buys)")
    p_paper.add_argument("--amount", type=float, help="Amount in the base coin (default: sized from the stop)")
    p_paper.add_argument("--cash", type=float, default=10_000, help="Starting paper cash (start, backtest)")
    p_paper.add_argument("--venue", default="btcmarkets")
    p_paper.add_argument("--quote", default="AUD")
    p_paper.add_argument("--strategy", default="sma_cross", choices=["sma_cross", "breakout", "rsi_dip"])
    p_paper.add_argument("--timeframe", default="1h", choices=["15m", "1h", "4h", "1d"])
    p_paper.add_argument("--days", type=int, default=90)

    p_led = sub.add_parser("ledger", help="Your AUD crypto tax log")
    p_led.add_argument("action", choices=["summary", "export", "report"])
    p_led.add_argument("--out", help="File to write the CSV export to")

    p_pro = sub.add_parser("pro", help="Show, activate or remove a Kestrel Pro licence")
    p_pro.add_argument("action", choices=["status", "activate", "deactivate"])
    p_pro.add_argument("key", nargs="?")

    sub.add_parser("doctor", help="Check that every live data source answers from this computer")
    sub.add_parser("mcp", help="Run as an MCP server for Claude Desktop or Claude Code")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "serve":
            return _serve(args.port, not args.no_open)
        if args.cmd == "app":
            from kestrel.desktop import run as run_app

            return run_app(args.port, window=not args.browser)
        if args.cmd == "check":
            target = args.target
            if target == "-":
                target = sys.stdin.read()
            elif target.endswith((".sol", ".json")) and os.path.isfile(target):
                with open(target, encoding="utf-8") as fh:
                    target = fh.read()
            return asyncio.run(_check(target, args.chain, args.json))
        if args.cmd == "bounties":
            from kestrel.config import Settings

            skills = [x.strip() for x in args.skills.split(",") if x.strip()] or Settings.load().skills
            return asyncio.run(_bounties(skills, args.limit))
        if args.cmd == "airdrops":
            return asyncio.run(_airdrops(args.limit))
        if args.cmd == "superteam":
            return asyncio.run(_superteam_connect(args.name))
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
        if args.cmd == "paper":
            if args.action == "buy" and args.stop is None:
                parser.error("paper buy needs --stop, the price where the position is sold to cap the loss")
            return asyncio.run(_paper(args))
        if args.cmd == "ledger":
            return asyncio.run(_ledger(args))
        if args.cmd == "pro":
            return _pro(args)
        if args.cmd == "doctor":
            return asyncio.run(_doctor())
        if args.cmd == "mcp":
            from kestrel.mcp_server import run

            run()
            return 0
    except InvalidTarget as exc:
        print(f"Can't check that: {exc}", file=sys.stderr)
        return 64
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 64
    except SourceUnavailable as exc:
        print(f"A data source is unavailable: {exc}", file=sys.stderr)
        return 69
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
