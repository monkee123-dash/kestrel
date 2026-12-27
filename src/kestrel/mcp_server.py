"""MCP server so Claude Desktop or Claude Code can run Shield checks.

Read-only by design: these tools look things up and explain them. None of them can
sign, send or approve anything.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from kestrel import __version__
from kestrel.config import data_dir, get_secret
from kestrel.shield.engine import InvalidTarget, Shield
from kestrel.shield.onchain import revoke_link
from kestrel.shield.sources import CHAINS, SourceUnavailable, make_client

INSTRUCTIONS = (
    "Kestrel also shows a simulated paper trading account, runs backtests, and summarises the user's AUD tax log; "
    "paper results are simulated and none of these tools can trade, move funds or give tax advice. "
    "Kestrel Shield checks crypto links, token and contract addresses, and Solidity source for scam patterns, "
    "explains what a wallet signing request would do, "
    "and lists a wallet's token approvals. Results come from fixed rules, a small local model for links, and public security databases. "
    "Always show the user the verdict, the findings and which checks didn't run. Never ask for a seed phrase "
    "or private key: these tools only need public addresses."
)

server: MCPServer = MCPServer(name="kestrel", title="Kestrel Shield", version=__version__, instructions=INSTRUCTIONS)


def _shield() -> Shield:
    return Shield(
        client=make_client(),
        cache_dir=data_dir() / "cache",
        goplus_token=get_secret("goplus"),
        etherscan_key=get_secret("etherscan"),
    )


@server.tool(name="shield_check", title="Check a link, address or contract")
async def shield_check(target: str, chain_id: str = "1") -> dict[str, Any]:
    """Check a crypto link, a token/contract/wallet address, a wallet signing request, or pasted Solidity source.

    Args:
        target: The URL, 0x address, Solana token address, Solidity source, or signing request (EIP-712 typed
            data JSON, a transaction as JSON, or 0x call data) to check. Never pass a seed phrase or private key.
        chain_id: EVM chain id for addresses, e.g. "1" Ethereum, "8453" Base, "42161" Arbitrum.
    """
    shield = _shield()
    try:
        report = await shield.check(target, chain_id)
    except InvalidTarget as exc:
        return {"error": str(exc)}
    finally:
        await shield.client.aclose()
    return report.model_dump(mode="json")


@server.tool(name="shield_approvals", title="List a wallet's token approvals")
async def shield_approvals(owner: str, chain_id: str = "1") -> dict[str, Any]:
    """List the token approvals a wallet has granted, riskiest first, with a revoke link.

    Args:
        owner: The wallet's public 0x address.
        chain_id: EVM chain id, e.g. "1" for Ethereum.
    """
    shield = _shield()
    try:
        items = await shield.approvals(owner, chain_id)
    except (InvalidTarget, SourceUnavailable) as exc:
        return {"error": str(exc)}
    finally:
        await shield.client.aclose()
    return {
        "owner": owner,
        "chain": CHAINS.get(chain_id, chain_id),
        "revoke_url": revoke_link(owner, chain_id),
        "approvals": [a.model_dump(mode="json") for a in items],
    }


@server.tool(name="bounties_find", title="Find bounties and gigs")
async def bounties_find(skills: list[str] | None = None, limit: int = 10) -> dict[str, Any]:
    """Find open crypto bounties and gigs, ranked by value per competitor and skill match.

    Args:
        skills: Any of writing, design, video, frontend, backend, solidity, rust, security, data, community.
            Defaults to the user's saved profile.
        limit: How many listings to return (max 30).
    """
    from kestrel.bounties.service import BountyRadar
    from kestrel.config import Settings

    client = make_client()
    try:
        result = await BountyRadar(client, get_secret("superteam"), get_secret("github")).run(skills or Settings.load().skills)
    finally:
        await client.aclose()
    data = result.model_dump(mode="json")
    data["listings"] = data["listings"][: max(1, min(limit, 30))]
    data["note"] = "Help the user choose and prepare. They review and submit their own work; never submit for them."
    return data


@server.tool(name="airdrops_scout", title="Research tokenless protocols")
async def airdrops_scout(limit: int = 15) -> dict[str, Any]:
    """List DeFi protocols with no token yet, ranked by public signals, with the reasons for each rank.

    Args:
        limit: How many protocols to return (max 50).
    """
    from kestrel.airdrops.scout import ELIGIBILITY_LESSONS, AirdropScout

    client = make_client()
    try:
        protocols = await AirdropScout(client).protocols()
    except SourceUnavailable as exc:
        return {"error": str(exc)}
    finally:
        await client.aclose()
    return {
        "protocols": [p.model_dump(mode="json") for p in protocols[: max(1, min(limit, 50))]],
        "lessons_from_past_airdrops": ELIGIBILITY_LESSONS,
        "note": "Nobody can predict airdrops. Present this as a research list, recommend single-wallet genuine use, and never suggest multi-wallet farming.",
    }


@server.tool(name="paper_status", title="Show the paper trading account")
async def paper_status() -> dict[str, Any]:
    """Show the simulated Paper Desk account: equity, positions, bots, recent trades and risk limits.

    Read-only. Paper results are simulated; always say so. This tool can't place orders, and live trading
    doesn't exist in Kestrel.
    """
    from kestrel.paper.desk import PaperDesk, PaperStore
    from kestrel.paper.market import CcxtMarket
    from kestrel.pro.licence import is_pro

    home = data_dir()
    desk = PaperDesk(PaperStore(home / "kestrel.db"), CcxtMarket, is_pro=lambda: is_pro(home))
    try:
        status = await desk.status()
    finally:
        await desk.close()
    status.pop("equity_curve", None)
    status["note"] = "Simulated paper trading. Never present these as real or expected returns."
    return status


@server.tool(name="paper_backtest", title="Backtest a paper strategy")
async def paper_backtest(
    strategy: str = "sma_cross", symbol: str = "BTC/AUD", venue: str = "btcmarkets", timeframe: str = "1h", days: int = 90
) -> dict[str, Any]:
    """Replay a built-in strategy on past public prices with fees, spread and market impact.

    Args:
        strategy: sma_cross (free), breakout or rsi_dip (Pro).
        symbol: Pair in CCXT form, e.g. "BTC/AUD".
        venue: btcmarkets, kraken, coinbase, binance or okx.
        timeframe: 15m, 1h, 4h or 1d.
        days: How far back to test, 7 to 365.
    """
    from kestrel.paper.backtest import run_backtest
    from kestrel.paper.market import CcxtMarket
    from kestrel.paper.strategies import STRATEGIES
    from kestrel.pro.licence import is_pro

    strat = STRATEGIES.get(strategy)
    if strat is None:
        return {"error": f"Unknown strategy. Choose one of {', '.join(STRATEGIES)}."}
    if not strat.free and not is_pro(data_dir()):
        return {"error": f"{strat.title} is part of Kestrel Pro."}
    market = CcxtMarket(venue)
    try:
        rules = await market.rules(symbol)
        candles = await market.history(symbol, timeframe, max(7, min(days, 365)))
        result = run_backtest(candles, strat, rules, timeframe=timeframe)
    except (SourceUnavailable, ValueError) as exc:
        return {"error": str(exc)}
    finally:
        await market.close()
    data = result.model_dump(mode="json")
    data.pop("equity_curve")
    data["trades"] = data["trades"][-20:]
    return data


@server.tool(name="ledger_summary", title="Summarise the crypto tax log")
def ledger_summary() -> dict[str, Any]:
    """Summarise the user's Ledger by Australian financial year: crypto income and, with Pro, capital gains.

    Read-only. These are estimates for the user's records, not tax advice; suggest a registered tax agent.
    """
    from kestrel.config import Settings
    from kestrel.ledger.store import Ledger
    from kestrel.ledger.tax import NOTES, compute
    from kestrel.pro.licence import is_pro

    home = data_dir()
    years = compute(Ledger(home / "kestrel.db").all(), business=Settings.load(home).business_trader)
    pro = is_pro(home)
    out = []
    for y in reversed(years):
        row: dict[str, Any] = {"financial_year": y.label, "income_aud": round(y.income_total, 2), "disposals": len(y.disposals)}
        if pro:
            row |= {
                "net_capital_gain_aud": round(y.net_capital_gain, 2),
                "losses_carried_forward_aud": round(y.losses_carried_forward, 2),
            }
        row["warnings"] = y.warnings
        out.append(row)
    return {"years": out, "pro": pro, "notes": NOTES}


@server.tool(name="shield_supported_chains", title="List supported chains")
def shield_supported_chains() -> dict[str, str]:
    """Return the chain ids Kestrel Shield supports and their names."""
    return CHAINS


def run() -> None:
    server.run("stdio")
