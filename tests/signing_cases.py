"""Signing requests with a known right answer. Used by the Python tests and, through
tools/export_web_rules.py, by the website's parity test."""

from __future__ import annotations

import json
from typing import Any

NOW = 1_798_000_000  # 22 Dec 2026, fixed so expiry dates in the answers don't move
STRANGER = "0x9999999999999999999999999999999999999999"
ME = "0x1111111111111111111111111111111111111111"
NFT = "0xbc4ca0eda7647a8ab7c2061c2e118a18a936f13d"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
DAI = "0x6B175474E89094C44Da98b954EedeAC495271d0F"
PERMIT2 = "0x000000000022D473030F116dDEE9F6B43aC78BA3"
UNISWAP_ROUTER = "0x66a9893cc07d91d95644aedd05d03f95e1dba8af"
CONDUIT = "0x1E0049783F008A0085193E00003D00cd54003c71"
MAX = str(2**256 - 1)


def word(value: int | str) -> str:
    return (value.lower().removeprefix("0x") if isinstance(value, str) else f"{value:x}").rjust(64, "0")


def call(selector: str, *args: int | str) -> str:
    return "0x" + selector + "".join(word(a) for a in args)


def typed(kind: str, message: dict[str, Any], name: str = "", contract: str = PERMIT2, chain: Any = 1) -> str:
    domain = {"name": name, "chainId": chain, "verifyingContract": contract}
    return json.dumps({"types": {}, "primaryType": kind, "domain": domain, "message": message})


def tx(**fields: Any) -> str:
    return json.dumps(fields)


def order(offer: list[dict[str, Any]], consideration: list[dict[str, Any]]) -> dict[str, Any]:
    return {"offerer": ME, "offer": offer, "consideration": consideration}


def item(kind: int, amount: int, token: str = "0x" + "0" * 40, to: str | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"itemType": kind, "token": token, "startAmount": str(amount), "endAmount": str(amount)}
    return row | ({"recipient": to} if to else {})


APE = item(2, 1, NFT)
ETHER = 10**18


def multicall(*calls: str) -> str:
    raw = [c.removeprefix("0x") for c in calls]
    offsets, tail, at = "", "", 32 * len(raw)
    for c in raw:
        padded = c.ljust(-(-len(c) // 64) * 64, "0")
        offsets += word(at)
        tail += word(len(c) // 2) + padded
        at += 32 + len(padded) // 2
    return "0xac9650d8" + word(32) + word(len(raw)) + offsets + tail


# name, request, verdict, finding codes in order
CASES: list[tuple[str, str, str, list[str]]] = [
    (
        "unlimited USDC permit that never ends",
        typed("Permit", {"owner": ME, "spender": STRANGER, "value": MAX, "nonce": 0, "deadline": MAX}, "USD Coin", USDC),
        "danger",
        ["sign.permit_drain"],
    ),
    (
        "limited USDC permit for a known router",
        typed("Permit", {"owner": ME, "spender": UNISWAP_ROUTER, "value": "25000000", "deadline": NOW + 1800}, "USD Coin", USDC),
        "safe",
        ["sign.approval_known"],
    ),
    (
        "old DAI permit with no expiry",
        typed("Permit", {"holder": ME, "spender": STRANGER, "nonce": 0, "expiry": 0, "allowed": True}, "Dai Stablecoin", DAI),
        "danger",
        ["sign.permit_drain"],
    ),
    (
        "Permit2 for a normal Uniswap swap",
        typed(
            "PermitSingle",
            {
                "details": {"token": USDC, "amount": str(2**160 - 1), "expiration": str(NOW + 30 * 86400), "nonce": "0"},
                "spender": UNISWAP_ROUTER,
                "sigDeadline": str(NOW + 1800),
            },
            "Permit2",
        ),
        "caution",
        ["sign.approval_known_unlimited"],
    ),
    (
        "Permit2 batch to a stranger",
        typed(
            "PermitBatch",
            {
                "details": [
                    {"token": USDC, "amount": str(2**160 - 1), "expiration": str(2**48 - 1)},
                    {"token": DAI, "amount": str(2**160 - 1), "expiration": str(2**48 - 1)},
                ],
                "spender": STRANGER,
            },
            "Permit2",
        ),
        "danger",
        ["sign.permit_drain", "sign.permit_drain.2"],
    ),
    (
        "one-time Permit2 transfer",
        typed("PermitTransferFrom", {"permitted": {"token": USDC, "amount": "5000000"}, "spender": STRANGER, "deadline": NOW + 600}),
        "caution",
        ["sign.approval"],
    ),
    (
        "NFT listed for nothing",
        typed("OrderComponents", order([APE], [item(0, ETHER, to=STRANGER)]), "Seaport"),
        "danger",
        ["sign.order_free"],
    ),
    (
        "NFT listed for one wei",
        typed("OrderComponents", order([APE], [item(0, 1, to=ME)]), "Seaport"),
        "danger",
        ["sign.order_cheap"],
    ),
    (
        "NFT listed for a real price",
        typed("OrderComponents", order([APE], [item(0, 12 * ETHER // 10, to=ME), item(0, ETHER // 50, to=STRANGER)]), "Seaport"),
        "caution",
        ["sign.order"],
    ),
    (
        "bulk order hiding a free listing",
        typed(
            "BulkOrder",
            {"tree": [[order([APE], [item(0, ETHER, to=ME)]), order([APE], [])], [{"offerer": "0x" + "0" * 40, "offer": []}]]},
            "Seaport",
        ),
        "danger",
        ["sign.order", "sign.order_free"],
    ),
    (
        "Safe delegatecall to an unknown contract",
        typed("SafeTx", {"to": STRANGER, "value": "0", "data": call("a9059cbb", ME, 0), "operation": 1}, contract=ME),
        "danger",
        ["sign.safe_delegatecall"],
    ),
    (
        "Safe sending USDC",
        typed("SafeTx", {"to": USDC, "value": "0", "data": call("a9059cbb", STRANGER, 1_500_000), "operation": 0}, contract=ME),
        "caution",
        ["sign.transfer"],
    ),
    (
        "Hyperliquid agent",
        typed("HyperliquidTransaction:ApproveAgent", {"agentAddress": STRANGER, "agentName": "app"}, chain="0xa4b1"),
        "caution",
        ["sign.hl_agent"],
    ),
    ("unknown typed data", typed("Vote", {"proposal": 3}, "Some DAO", ME), "caution", ["sign.unknown_typed"]),
    ("wallet delegation", typed("Delegation", {"delegate": STRANGER}, "DelegationManager", ME), "danger", ["sign.delegation"]),
    ("bare approve call data", call("095ea7b3", STRANGER, 2**256 - 1), "caution", ["sign.approval_unlimited"]),
    ("approve Permit2 in a transaction", tx(to=USDC, data=call("095ea7b3", PERMIT2, 2**256 - 1), chainId="0x1"), "caution", ["sign.approval_known_unlimited"]),
    ("revoke", tx(to=USDC, data=call("095ea7b3", STRANGER, 0)), "safe", ["sign.revoke"]),
    ("cut-short approve isn't read as a revoke", tx(to=USDC, data="0x095ea7b3" + word(STRANGER)), "caution", ["sign.unknown_call"]),
    ("collection approval to a stranger", tx(to=NFT, data=call("a22cb465", STRANGER, 1)), "danger", ["sign.nft_all"]),
    ("collection approval to OpenSea", tx(to=NFT, data=call("a22cb465", CONDUIT, 1)), "caution", ["sign.nft_all_known"]),
    ("paid fake claim", tx(to=STRANGER, data="0x3158952e", value=hex(2 * ETHER)), "danger", ["sign.fake_claim"]),
    ("free claim", tx(to=STRANGER, data="0x4e71d92d"), "caution", ["sign.unknown_call"]),
    ("plain payment", tx(to=STRANGER, value="1500000000000000000"), "caution", ["sign.transfer"]),
    (
        "multicall hiding an approval",
        tx(to=STRANGER, data=multicall(call("a9059cbb", STRANGER, 5), call("a22cb465", STRANGER, 1))),
        "danger",
        ["sign.transfer", "sign.nft_all"],
    ),
    (
        "account handed to a contract",
        tx(to=ME, type="0x4", authorizationList=[{"address": STRANGER, "chainId": 1, "nonce": 0}]),
        "danger",
        ["sign.delegate_wallet", "sign.empty"],
    ),
    ("blind eth_sign", json.dumps({"method": "eth_sign", "params": [ME, "0x" + "ab" * 32]}), "danger", ["sign.blind"]),
    (
        "personal_sign sign-in",
        json.dumps({"method": "personal_sign", "params": ["app.uniswap.org wants you to sign in with your Ethereum account:\n" + ME, ME]}),
        "safe",
        ["sign.login"],
    ),
    (
        "typed data as a wallet request",
        json.dumps(
            {
                "method": "eth_signTypedData_v4",
                "params": [ME, typed("Permit", {"spender": STRANGER, "value": MAX, "deadline": MAX}, "USD Coin", USDC)],
            }
        ),
        "danger",
        ["sign.permit_drain"],
    ),
    (
        "batch of calls",
        json.dumps(
            {
                "method": "wallet_sendCalls",
                "params": [
                    {
                        "chainId": "0x2105",
                        "calls": [{"to": USDC, "data": call("095ea7b3", STRANGER, 7)}, {"to": NFT, "data": call("a22cb465", STRANGER, 1)}],
                    }
                ],
            }
        ),
        "danger",
        ["sign.approval", "sign.nft_all"],
    ),
]  # fmt: skip

# Requests Kestrel must refuse to explain rather than guess about.
UNREADABLE = [
    '{"hello": "world"}',
    "[1, 2, 3]",
    typed("Permit", {"spender": STRANGER, "value": "lots", "deadline": 1}, "USD Coin", USDC),
    typed("Permit", {"spender": STRANGER, "deadline": 1}, "USD Coin", USDC),
    tx(to=STRANGER, value="-5"),
]
