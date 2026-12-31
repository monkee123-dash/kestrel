"""``kestrel doctor``: check that every live data source Kestrel uses answers from this computer.

Each check runs on its own with a time limit, so one blocked service never hides the
others. Nothing here sends anything about the user: the checks look up well-known public
examples (USDC's contract, metamask.io, BTC/AUD).
"""

from __future__ import annotations

import asyncio
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from kestrel.config import data_dir, get_secret

USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
SOLANA_USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
TIME_LIMIT = 25.0


@dataclass
class Result:
    name: str
    status: str  # "ok", "fail" or "skip"
    detail: str
    seconds: float = 0.0


Check = tuple[str, Callable[[], Awaitable[str]]]


class Skip(Exception):
    """The check doesn't apply here, e.g. an optional key isn't set."""


async def run_checks(checks: list[Check], time_limit: float = TIME_LIMIT) -> list[Result]:
    async def one(name: str, fn: Callable[[], Awaitable[str]]) -> Result:
        start = time.monotonic()
        try:
            detail = await asyncio.wait_for(fn(), time_limit)
            return Result(name, "ok", detail, time.monotonic() - start)
        except Skip as exc:
            return Result(name, "skip", str(exc))
        except TimeoutError:
            return Result(name, "fail", f"No answer within {time_limit:.0f} seconds", time.monotonic() - start)
        except Exception as exc:  # noqa: BLE001 - every failure is reported, none is fatal
            return Result(name, "fail", f"{type(exc).__name__}: {exc}"[:200], time.monotonic() - start)

    return list(await asyncio.gather(*(one(n, f) for n, f in checks)))


def default_checks() -> list[Check]:
    from kestrel.airdrops.scout import AirdropScout
    from kestrel.bounties.sources import GitHubBounties, Superteam
    from kestrel.ledger.prices import aud_price
    from kestrel.paper.market import CcxtMarket
    from kestrel.shield.sources import DomainAge, Etherscan, GoPlus, MetaMaskList, ScamSniffer, make_client

    async def data_folder() -> str:
        home = data_dir()
        home.mkdir(parents=True, exist_ok=True)
        probe = home / ".doctor"
        probe.write_text("ok")
        probe.unlink()
        return str(home)

    async def keychain() -> str:
        import keyring

        backend = keyring.get_keyring()
        name = type(backend).__name__
        if "fail" in name.lower() or "null" in name.lower():
            raise RuntimeError("No keychain found. API keys can still be set as KESTREL_<NAME>_KEY environment variables.")
        return name

    async def scamsniffer() -> str:
        async with make_client() as c:
            with tempfile.TemporaryDirectory() as tmp:
                domains = await ScamSniffer(c, Path(tmp)).domains()
        return f"{len(domains):,} known phishing domains"

    async def metamask() -> str:
        async with make_client() as c:
            with tempfile.TemporaryDirectory() as tmp:
                domains = await MetaMaskList(c, Path(tmp)).domains()
        return f"{len(domains):,} known phishing domains"

    async def domain_age() -> str:
        async with make_client() as c:
            when = await DomainAge(c).registered("uniswap.org")
        return f"uniswap.org registered {when.date().isoformat()}"

    async def goplus_solana() -> str:
        async with make_client() as c:
            data = await GoPlus(c, get_secret("goplus")).solana_token_security(SOLANA_USDC)
        if not data:
            raise RuntimeError("GoPlus returned no data for USDC on Solana")
        return "Solana token lookup answered"

    async def goplus_site() -> str:
        async with make_client() as c:
            await GoPlus(c, get_secret("goplus")).phishing_site("https://metamask.io")
        return "phishing-site lookup answered"

    async def goplus_token() -> str:
        async with make_client() as c:
            data = await GoPlus(c, get_secret("goplus")).token_security("1", USDC)
        if not data:
            raise RuntimeError("GoPlus returned no data for USDC")
        return f"token lookup answered ({data.get('token_symbol', 'USDC')})"

    async def etherscan() -> str:
        key = get_secret("etherscan")
        if not key:
            raise Skip("No Etherscan key set (optional). Add one with: kestrel keys set etherscan")
        async with make_client() as c:
            src = await Etherscan(c, key).source_code("1", USDC)
        return "verified source received" if src else "answered, but returned no source"

    async def defillama() -> str:
        async with make_client() as c:
            protocols = await AirdropScout(c).protocols(refresh=True)
        return f"{len(protocols)} tokenless protocols over $1M locked"

    async def superteam() -> str:
        async with make_client() as c:
            listings = await Superteam(c, get_secret("superteam")).live()
        return f"{len(listings)} open listings"

    async def github() -> str:
        async with make_client() as c:
            listings = await GitHubBounties(c, get_secret("github")).search(per_query=10)
        return f"{len(listings)} open bounty issues"

    def venue(name: str) -> Callable[[], Awaitable[str]]:
        async def check() -> str:
            m = CcxtMarket(name)
            try:
                book = await m.order_book("BTC/AUD")
                candles = await m.candles("BTC/AUD", "1h", limit=60)
            finally:
                await m.close()
            if not book.mid:
                raise RuntimeError("empty order book")
            return f"BTC/AUD mid {book.mid:,.2f}, {len(candles)} hourly candles"

        return check

    async def price() -> str:
        day = date.today() - timedelta(days=2)
        p = await aud_price("ETH", day)
        return f"ETH {p['price']:,.2f} AUD on {day.isoformat()}"

    return [
        ("Data folder", data_folder),
        ("Keychain", keychain),
        ("ScamSniffer phishing list", scamsniffer),
        ("MetaMask phishing list", metamask),
        ("Domain registry (RDAP)", domain_age),
        ("GoPlus link checks", goplus_site),
        ("GoPlus token checks", goplus_token),
        ("GoPlus Solana checks", goplus_solana),
        ("Etherscan source scan", etherscan),
        ("DefiLlama (airdrop research)", defillama),
        ("Superteam Earn (bounties)", superteam),
        ("GitHub (bounty issues)", github),
        ("BTC Markets (paper trading)", venue("btcmarkets")),
        ("Kraken (backup prices)", venue("kraken")),
        ("Ledger AUD price look-up", price),
    ]
