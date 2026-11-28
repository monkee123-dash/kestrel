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
    "Kestrel Shield checks crypto links, token and contract addresses, and Solidity source for scam patterns, "
    "and lists a wallet's token approvals. Results come from fixed rules and public security databases. "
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
    """Check a crypto link, a 0x token/contract/wallet address, or pasted Solidity source.

    Args:
        target: The URL, 0x address, or Solidity source code to check.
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


@server.tool(name="shield_supported_chains", title="List supported chains")
def shield_supported_chains() -> dict[str, str]:
    """Return the chain ids Kestrel Shield supports and their names."""
    return CHAINS


def run() -> None:
    server.run("stdio")
