"""Explain what a wallet is being asked to sign, before it's signed.

Reads the request a wallet shows (typed data, a transaction, raw call data or a sign-in
message) and says in plain English what it would do. Runs entirely offline: nothing here
touches the network, and it never needs a key. ``docs/check/signing.js`` is a port of this
file for the website, and ``tests/web/signing.test.mjs`` checks both give the same answer.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from kestrel.shield.models import Finding, Severity

SOURCE = "Kestrel signing rules"

INFO, CAUTION, DANGER = Severity.INFO, Severity.CAUTION, Severity.DANGER

# Contracts that ordinary, honest requests name. Each address was checked against its
# project's own published package (Uniswap, OpenSea, CoW, 1inch, Aave and Safe).
KNOWN_CONTRACTS: dict[str, str] = {
    "0x000000000022d473030f116ddee9f6b43ac78ba3": "Permit2 (Uniswap)",
    "0x66a9893cc07d91d95644aedd05d03f95e1dba8af": "Uniswap Universal Router",
    "0x3fc91a3afd70395cd496c647d5a6cc9d4b2b7fad": "Uniswap Universal Router",
    "0x7a250d5630b4cf539739df2c5dacb4c659f2488d": "Uniswap V2 Router",
    "0x68b3465833fb72a70ecdf485e0e4c7bd8665fc45": "Uniswap Router",
    "0x0000000000000068f116a894984e2db1123eb395": "Seaport (OpenSea)",
    "0x00000000000000adc04c56bf30ac9d3c0aaf14dc": "Seaport (OpenSea)",
    "0x1e0049783f008a0085193e00003d00cd54003c71": "OpenSea",
    "0x111111125421ca6dc452d289314280a0f8842a65": "1inch Router",
    "0xc92e8bdf79f0507f65a392b0ab4667716bfe0110": "CoW Swap",
    "0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2": "Aave",
}

# Safe's own batching contracts, the only ones a Safe should normally delegatecall.
SAFE_BATCHERS = {
    "0x40a2accbd92bca938b02010e17a5b8929b49130d",
    "0x9641d764fc13c8b624c04430c7356c1c7c8102e2",
    "0x38869bf66a61cf6bdb996a6ae40d5853fd43b526",
    "0xa238cbeb142c10ef7ad8442c6d1f9e89e07e7761",
}

# Token address -> symbol and decimals, so common amounts read normally.
TOKENS: dict[str, tuple[str, int]] = {
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": ("USDC", 6),
    "0xdac17f958d2ee523a2206206994597c13d831ec7": ("USDT", 6),
    "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2": ("WETH", 18),
    "0x6b175474e89094c44da98b954eedeac495271d0f": ("DAI", 18),
    "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599": ("WBTC", 8),
    "0xae7ab96520de3a18e5e111b5eaab095312d7fe84": ("stETH", 18),
    "0x514910771af9ca656af840dff83e8264ecf986ca": ("LINK", 18),
    "0x1f9840a85d5af5bf1d1762f925bdaddc4201f984": ("UNI", 18),
    "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913": ("USDC", 6),
}

# Functions with no purpose except to look like something you want. Drainers use them to
# make a plain payment look like a claim.
BAIT_FUNCTIONS: dict[str, str] = {
    "4e71d92d": "claim()",
    "3158952e": "Claim()",
    "b88a802f": "claimReward()",
    "372500ab": "claimRewards()",
    "12798972": "ClaimRewards()",
    "79372f9a": "ClaimReward()",
    "5fba79f5": "SecurityUpdate()",
    "af347b61": "securityUpdate()",
    "a16f15c3": "Connect()",
    "948cb719": "connect()",
    "b9d2d32c": "Execute()",
    "143087ee": "Verify()",
    "fc735e99": "verify()",
    "9c9316c5": "NetworkMerge()",
    "0be041f3": "WalletConnect()",
    "207aba24": "Migrate()",
    "9cad7b18": "Multicall()",
}

HARMLESS_FUNCTIONS: dict[str, str] = {
    "d0e30db0": "deposit()",
    "2e1a7d4d": "withdraw(uint256)",
}

# How many 32-byte words each decoded function needs.
ARGUMENTS = {
    "095ea7b3": 2, "39509351": 2, "d73dd623": 2, "87517c45": 4, "d505accf": 4, "8fcbaf0c": 5, "a22cb465": 2,
    "a9059cbb": 2, "23b872dd": 3, "42842e0e": 3, "b88d4fde": 3, "f242432a": 3, "2eb2c2d6": 3, "f2fde38b": 1,
    "3659cfe6": 1, "4f1ef286": 1,
}  # fmt: skip

# No token has this many units, so an approval this big is unlimited in practice.
UNLIMITED = 2**159
YEAR = 366 * 86400
ZERO = "0x" + "0" * 40
MAX_DEPTH = 4

SIGN_IN = re.compile(r"^\s*(\S+) wants you to sign in with your (?:Ethereum|Solana) account", re.IGNORECASE)
CALLDATA = re.compile(r"^0x[0-9a-fA-F]{8,}$")
ADDRESS = re.compile(r"^0x[0-9a-f]{40}$")


class NotASigningRequest(ValueError):
    """The text isn't a request Kestrel can read."""


@dataclass
class Explanation:
    findings: list[Finding] = field(default_factory=list)
    facts: dict[str, str] = field(default_factory=dict)
    # Addresses that would gain something, for a reputation look-up.
    counterparties: list[str] = field(default_factory=list)
    chain_id: str | None = None
    sign_in_domain: str | None = None
    grants_access: bool = False
    title: str = "Signing request"

    def add(self, code: str, severity: Severity, title: str, detail: str) -> None:
        # A batch can hold several findings of one kind, so later ones get a number.
        taken = {f.code for f in self.findings}
        unique, n = code, 2
        while unique in taken:
            unique, n = f"{code}.{n}", n + 1
        self.findings.append(Finding(code=unique, severity=severity, title=title, detail=detail, source=SOURCE))

    def meet(self, address: str) -> None:
        if ADDRESS.match(address) and address != ZERO and address not in KNOWN_CONTRACTS and address not in self.counterparties:
            self.counterparties.append(address)

    def fact(self, key: str, value: str) -> None:
        self.facts.setdefault(key, value)


# --- Small readers ---


def _int(value: Any) -> int:
    """A whole number from JSON. Missing means zero; anything unreadable stops the check,
    because guessing zero would turn a drain into "sends nothing"."""
    if value is None or value == "":
        return 0
    try:
        if isinstance(value, float):
            number = int(value)
        else:
            text = str(int(value) if isinstance(value, bool) else value).strip()
            number = (
                int(text, 16) if re.fullmatch(r"0[xX][0-9a-fA-F]+", text) else int(text) if re.fullmatch(r"\d+", text) else -1
            )
    except (ValueError, OverflowError):
        number = -1
    if number < 0:
        raise NotASigningRequest(f"Kestrel can't read the number “{str(value)[:40]}” in this request, so don't sign it on trust.")
    return number


def _amount(value: Any) -> int:
    """An approval's amount. Unlike other numbers it must be there."""
    if value is None or value == "":
        raise NotASigningRequest("This request doesn't say how much it can take, so don't sign it on trust.")
    return _int(value)


def _addr(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if ADDRESS.match(text) else ""


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _items(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def short(address: str) -> str:
    return f"{address[:6]}…{address[-4:]}" if address else "an unreadable address"


def name(address: str) -> str:
    return KNOWN_CONTRACTS.get(address) or short(address)


def token_name(address: str, fallback: str = "") -> str:
    if address in TOKENS:
        return TOKENS[address][0]
    return fallback or (f"token {short(address)}" if address else "tokens")


def units(raw: int, decimals: int) -> str:
    whole, part = divmod(raw, 10**decimals)
    tail = str(part).rjust(decimals, "0").rstrip("0")[:6].rstrip("0") if decimals else ""
    return f"{whole:,}" + (f".{tail}" if tail else "")


def amount_text(raw: int, token: str, fallback: str = "") -> str:
    if raw >= UNLIMITED:
        return f"an unlimited amount of {token_name(token, fallback)}"
    if token in TOKENS:
        return f"{units(raw, TOKENS[token][1])} {TOKENS[token][0]}"
    return f"{raw:,} base units of {token_name(token, fallback)}"


def day(ts: int) -> str:
    if ts >= 32503680000:  # past the year 3000
        return "never"
    d = datetime.fromtimestamp(ts, UTC)
    return f"{d.day} {d.strftime('%b %Y')}"


# --- What each kind of request does ---


def _approval(
    out: Explanation,
    spender: str,
    token: str,
    raw: int,
    *,
    fallback: str = "",
    expires: int | None = None,
    signed: bool,
    now: int,
) -> None:
    """Permission for someone to move a token out of the wallet."""
    what = token_name(token, fallback)
    out.fact("Token", what if token in TOKENS or not token else f"{what} ({token})" if fallback else token)
    out.fact("Who gets access", f"{KNOWN_CONTRACTS[spender]} ({spender})" if spender in KNOWN_CONTRACTS else spender)
    if raw == 0:
        out.add("sign.revoke", INFO, f"Removes {name(spender)}'s access to your {what}", "This sets the permission to zero.")
        return
    out.grants_access = True
    out.meet(spender)
    unlimited = raw >= UNLIMITED
    out.fact("Amount", "Unlimited" if unlimited else amount_text(raw, token, fallback))
    if expires is not None:
        out.fact("Access ends", day(expires))
    known = spender in KNOWN_CONTRACTS
    how = (
        "This is a signature, not a transaction, so it costs no gas and won't show in your wallet's history, but it's just as binding."
        if signed
        else "It stays in place until you revoke it."
    )
    if known and not unlimited:
        out.add(
            "sign.approval_known",
            INFO,
            f"Lets {name(spender)} use {amount_text(raw, token, fallback)}",
            f"{name(spender)} is a contract Kestrel recognises, and the amount is limited. {how}",
        )
    elif known:
        out.add(
            "sign.approval_known_unlimited",
            CAUTION,
            f"Gives {name(spender)} unlimited access to your {what}",
            f"{name(spender)} is a contract Kestrel recognises and apps often ask for this, but a set amount is safer. {how}",
        )
    elif unlimited and signed and expires is not None and expires - now > YEAR:
        out.add(
            "sign.permit_drain",
            DANGER,
            f"Signs away all your {what}, with no real end date",
            f"{short(spender)} could take all the {what} you have now or later. Honest apps ask for access that ends within days. This is the pattern wallet drainers use. {how}",
        )
    elif unlimited:
        out.add(
            "sign.approval_unlimited",
            CAUTION,
            f"Lets {short(spender)} take all your {what}",
            f"Kestrel doesn't recognise this address, and the amount is unlimited. Only go on if you know which app it belongs to. {how}",
        )
    else:
        out.add(
            "sign.approval",
            CAUTION,
            f"Lets {short(spender)} take {amount_text(raw, token, fallback)}",
            f"Kestrel doesn't recognise this address. Check the app and the amount match what you meant to do. {how}",
        )


def _collection_approval(out: Explanation, operator: str, collection: str, granted: bool) -> None:
    out.fact("Collection", collection or "Unknown")
    out.fact("Who gets access", f"{KNOWN_CONTRACTS[operator]} ({operator})" if operator in KNOWN_CONTRACTS else operator)
    if not granted:
        out.add("sign.revoke", INFO, f"Removes {name(operator)}'s access to this collection", "This turns the permission off.")
        return
    out.grants_access = True
    out.meet(operator)
    if operator in KNOWN_CONTRACTS:
        out.add(
            "sign.nft_all_known",
            CAUTION,
            f"Lets {name(operator)} move every NFT you own in this collection",
            "Marketplaces need this to sell for you. It covers the whole collection, including NFTs you add later, until you revoke it.",
        )
    else:
        out.add(
            "sign.nft_all",
            DANGER,
            "Hands over every NFT you own in this collection",
            f"{short(operator)} could move all of them, now or later. Kestrel doesn't recognise it as a marketplace. Minting or claiming never needs this.",
        )


def _moves(out: Explanation, title: str, to: str) -> None:
    out.fact("Goes to", f"{KNOWN_CONTRACTS[to]} ({to})" if to in KNOWN_CONTRACTS else to)
    out.meet(to)
    out.add(
        "sign.transfer",
        CAUTION,
        title,
        "This takes assets out of your wallet and can't be undone. If you expected to receive something, it's a scam.",
    )


def _call(out: Explanation, to: str, data: str, value: int, now: int, depth: int = 0) -> None:
    """One contract call: its function, and what that function does with these arguments."""
    body = data.lower().removeprefix("0x")
    selector, args = body[:8], body[8:]

    def word(i: int) -> int:
        chunk = args[64 * i : 64 * (i + 1)]
        return int(chunk, 16) if len(chunk) == 64 else 0

    def address(i: int) -> str:
        chunk = args[64 * i : 64 * (i + 1)]
        return "0x" + chunk[24:] if len(chunk) == 64 else ""

    if value > 0:
        out.fact("Sends", f"{units(value, 18)} of the network's coin")
    if not selector:
        if value > 0:
            _moves(out, f"Sends {units(value, 18)} of the network's coin to {name(to)}", to)
        else:
            out.add("sign.empty", INFO, "Sends nothing", "An empty transaction. It only costs gas.")
        return

    if len(args) < 64 * ARGUMENTS.get(selector, 0):
        _unknown_call(out, to, selector)  # cut short, so its arguments can't be trusted
    elif selector in ("095ea7b3", "39509351", "d73dd623"):
        # approve() doubles as the single-NFT approval, but a token contract is far more common.
        _approval(out, address(0), to, word(1), signed=False, now=now)
    elif selector == "87517c45":
        _approval(out, address(1), address(0), word(2), expires=word(3), signed=False, now=now)
    elif selector == "d505accf":
        _approval(out, address(1), to, word(2), expires=word(3), signed=False, now=now)
    elif selector == "8fcbaf0c":
        _approval(out, address(1), to, UNLIMITED if word(4) else 0, expires=word(3) or 2**63, signed=False, now=now)
    elif selector == "a22cb465":
        _collection_approval(out, address(0), to, bool(word(1)))
    elif selector == "a9059cbb":
        _moves(out, f"Sends {amount_text(word(1), to)} to {name(address(0))}", address(0))
    elif selector in ("23b872dd", "42842e0e", "b88d4fde", "f242432a", "2eb2c2d6"):
        out.fact("Contract", to or "Unknown")
        _moves(out, f"Moves tokens or NFTs from {short(address(0))} to {name(address(1))}", address(1))
    elif selector == "f2fde38b":
        out.meet(address(0))
        out.add(
            "sign.ownership",
            DANGER,
            f"Gives control of a contract to {short(address(0))}",
            "The new owner takes over completely. Only sign this if you run the contract and meant to hand it over.",
        )
    elif selector in ("3659cfe6", "4f1ef286"):
        out.add(
            "sign.upgrade",
            DANGER,
            "Replaces a contract's code",
            f"The contract would run new code from {short(address(0))}. Only its developers should ever see this request.",
        )
    elif selector in ("ac9650d8", "5ae401dc") and depth < MAX_DEPTH:
        calls = _bytes_array(args, 0 if selector == "ac9650d8" else 1)
        out.fact("Steps", str(len(calls)))
        before = len(out.findings)
        for inner in calls:
            _call(out, to, inner, 0, now, depth + 1)
        if len(out.findings) == before:
            _unknown_call(out, to, selector)
    elif selector in BAIT_FUNCTIONS and value > 0:
        out.meet(to)
        out.add(
            "sign.fake_claim",
            DANGER,
            f"Pays {units(value, 18)} of the network's coin to a “{BAIT_FUNCTIONS[selector]}” function",
            "It's named like a claim or a security step, but what it does is take your money. A real claim sends to you.",
        )
    elif selector in HARMLESS_FUNCTIONS:
        out.add(
            "sign.wrap",
            INFO,
            f"Calls {HARMLESS_FUNCTIONS[selector]} on {name(to)}",
            "Usually wraps or unwraps the network's coin. Make sure the contract is the one you expect.",
        )
        out.meet(to)
    else:
        _unknown_call(out, to, selector)


def _unknown_call(out: Explanation, to: str, selector: str) -> None:
    named = BAIT_FUNCTIONS.get(selector)
    label = named or f"0x{selector}"
    out.meet(to)
    if to in KNOWN_CONTRACTS and not named:
        out.add(
            "sign.known_app",
            INFO,
            f"Uses {name(to)}",
            f"Kestrel recognises the contract but can't read the details of this function ({label}). Check the amounts your wallet shows.",
        )
    else:
        out.add(
            "sign.unknown_call",
            CAUTION,
            f"Runs a function Kestrel can't read ({label})",
            "It could do anything the contract allows. Check your wallet's preview shows only the changes you expect.",
        )


def _bytes_array(args: str, index: int) -> list[str]:
    """Decode the ABI ``bytes[]`` argument at ``index``. Bad data gives an empty list."""
    try:
        start = int(args[64 * index : 64 * (index + 1)], 16) * 2
        count = int(args[start : start + 64], 16)
        if count > 100:
            return []
        base = start + 64
        out = []
        for i in range(count):
            at = base + int(args[base + 64 * i : base + 64 * (i + 1)], 16) * 2
            size = int(args[at : at + 64], 16) * 2
            chunk = args[at + 64 : at + 64 + size]
            if len(chunk) != size:
                return []
            out.append(chunk)
        return out
    except ValueError:
        return []


def _typed(out: Explanation, data: dict[str, Any], now: int) -> None:
    domain, msg = _obj(data.get("domain")), _obj(data.get("message"))
    kind = str(data.get("primaryType") or "")
    contract = _addr(domain.get("verifyingContract"))
    app = str(domain.get("name") or "")[:60]
    if domain.get("chainId") is not None:
        out.chain_id = str(_int(domain["chainId"]))
    out.title = f"{kind[:60] or 'Typed data'} signature"
    if app:
        out.fact("Request names itself", app)

    if kind == "Permit":
        spender = _addr(msg.get("spender"))
        if "allowed" in msg:  # DAI's older style: all or nothing, expiry 0 means forever
            allowed = str(msg["allowed"]).lower() in ("true", "1")
            _approval(
                out,
                spender,
                contract,
                UNLIMITED if allowed else 0,
                fallback=app,
                expires=_int(msg.get("expiry")) or 2**63,
                signed=True,
                now=now,
            )
        else:
            _approval(
                out,
                spender,
                contract,
                _amount(msg.get("value")),
                fallback=app,
                expires=_int(msg.get("deadline")),
                signed=True,
                now=now,
            )
    elif kind in ("PermitSingle", "PermitBatch"):
        details = msg.get("details")
        spender = _addr(msg.get("spender"))
        for d in _items(details) or [details]:
            item = _obj(d)
            _approval(
                out,
                spender,
                _addr(item.get("token")),
                _amount(item.get("amount")),
                expires=_int(item.get("expiration")),
                signed=True,
                now=now,
            )
    elif kind.startswith("Permit") and "permitted" in msg:
        spender = _addr(msg.get("spender"))
        for d in _items(msg["permitted"]) or [msg["permitted"]]:
            item = _obj(d)
            _approval(
                out,
                spender,
                _addr(item.get("token")),
                _amount(item.get("amount")),
                expires=_int(msg.get("deadline")),
                signed=True,
                now=now,
            )
    elif kind == "OrderComponents" or (kind == "BulkOrder" and "tree" in msg):
        orders = [msg] if kind == "OrderComponents" else _leaves(msg["tree"])
        for order in orders:
            _seaport(out, order)
    elif kind == "SafeTx":
        _safe(out, msg, now)
    elif kind.startswith("HyperliquidTransaction:"):
        _hyperliquid(out, kind.partition(":")[2], msg)
    elif kind == "Delegation":
        out.grants_access = True
        out.meet(_addr(msg.get("delegate")))
        out.add(
            "sign.delegation",
            DANGER,
            f"Lets {short(_addr(msg.get('delegate')))} act as your wallet",
            "A delegation can allow spending without asking you again. Only sign it if you set up this permission yourself.",
        )
    else:
        out.meet(contract)
        out.add(
            "sign.unknown_typed",
            CAUTION,
            f"Kestrel doesn't know the request type “{kind[:60]}”",
            "It may be harmless, but signatures can move assets. Read every field, and only sign on a site you trust.",
        )


def _leaves(tree: Any) -> list[dict[str, Any]]:
    """The real orders in a Seaport bulk order. Empty slots are filled with zero addresses."""
    if isinstance(tree, list):
        return [leaf for branch in tree[:64] for leaf in _leaves(branch)]
    order = _obj(tree)
    return [order] if _addr(order.get("offerer")) not in ("", ZERO) else []


def _low(item: dict[str, Any]) -> int:
    """The least an order item can be worth: prices may slide between a start and an end."""
    return min(_int(item.get("startAmount")), _int(item.get("endAmount", item.get("startAmount"))))


def _seaport(out: Explanation, order: dict[str, Any]) -> None:
    me = _addr(order.get("offerer"))
    offer = [_obj(x) for x in _items(order.get("offer"))]
    back = [_obj(x) for x in _items(order.get("consideration"))]
    mine = [x for x in back if _addr(x.get("recipient")) == me and _low(x) > 0]
    nfts = [x for x in offer if _int(x.get("itemType")) >= 2]
    giving = f"{len(nfts)} NFT{'s' if len(nfts) != 1 else ''}" if nfts else "tokens"
    out.fact("You give", giving)
    paid = sum(_low(x) for x in mine if _int(x.get("itemType")) == 0 or _addr(x.get("token")) in _ETHER)
    others = [x for x in mine if not (_int(x.get("itemType")) == 0 or _addr(x.get("token")) in _ETHER)]
    if offer and not mine:
        out.fact("You get", "Nothing")
        out.add(
            "sign.order_free",
            DANGER,
            f"Gives away {giving} for nothing",
            "This marketplace order pays you nothing back. Whoever holds your signature can take the items at once. It's a common way NFTs are stolen.",
        )
    elif nfts and not others and paid < 10**15:
        out.fact("You get", f"{units(paid, 18)} ETH")
        out.add(
            "sign.order_cheap",
            DANGER,
            f"Sells {giving} for almost nothing",
            f"You'd receive {units(paid, 18)} ETH. Whoever holds your signature can complete the sale at once.",
        )
    else:
        gets = f"{units(paid, 18)} ETH" if paid else ""
        extra = f"{len(others)} other item{'s' if len(others) != 1 else ''}" if others else ""
        total = " and ".join(x for x in (gets, extra) if x) or "nothing"
        out.fact("You get", total)
        out.add(
            "sign.order",
            CAUTION,
            f"Offers {giving} for {total}",
            "Anyone can complete this order while it's open. Check the price is what you meant.",
        )


_ETHER = {"0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", "0x4200000000000000000000000000000000000006"}  # WETH


def _safe(out: Explanation, msg: dict[str, Any], now: int) -> None:
    to = _addr(msg.get("to"))
    out.fact("Safe calls", f"{KNOWN_CONTRACTS[to]} ({to})" if to in KNOWN_CONTRACTS else to)
    if _int(msg.get("operation")) == 1 and to not in SAFE_BATCHERS:
        out.meet(to)
        out.add(
            "sign.safe_delegatecall",
            DANGER,
            "Lets another contract take over your Safe",
            f"This runs {short(to)}'s code as if it were your Safe (a delegatecall), so it can change the owners or empty it. The 2025 Bybit theft used this.",
        )
        return
    if to in SAFE_BATCHERS:
        out.add(
            "sign.safe_batch",
            CAUTION,
            "Runs a batch of actions from your Safe",
            "Kestrel can't list each step inside the batch. Check every one in the Safe app before you sign.",
        )
        return
    _call(out, to, str(msg.get("data") or "0x"), _int(msg.get("value")), now)


def _hyperliquid(out: Explanation, action: str, msg: dict[str, Any]) -> None:
    dest = _addr(msg.get("destination")) or _addr(msg.get("agentAddress"))
    out.meet(dest)
    if action == "ApproveAgent":
        out.grants_access = True
        out.add(
            "sign.hl_agent",
            CAUTION,
            f"Lets {short(dest)} trade on your Hyperliquid account",
            "The Hyperliquid app asks for this when you turn on trading. Anywhere else, it hands your positions to a stranger.",
        )
    elif dest:
        out.add(
            "sign.transfer",
            CAUTION,
            f"Sends {str(msg.get('amount') or 'funds')[:40]} from your Hyperliquid account to {short(dest)}",
            "This takes assets out of your account and can't be undone. If you expected to receive something, it's a scam.",
        )
    else:
        out.add(
            "sign.unknown_typed",
            CAUTION,
            f"Kestrel doesn't know the request type “{action[:60]}”",
            "It may be harmless, but signatures can move assets. Read every field, and only sign on a site you trust.",
        )


def _message(out: Explanation, text: str) -> None:
    """A plain message, as sent by personal_sign."""
    if CALLDATA.match(text) and len(text) % 2 == 0:
        raw = bytes.fromhex(text[2:])
        if len(raw) == 32:
            _blind(out)
            return
        text = raw.decode("utf-8", errors="replace")
    out.title = "Message signature"
    m = SIGN_IN.match(text)
    if m:
        out.sign_in_domain = m.group(1)
        out.fact("Signs in to", m.group(1))
        out.add(
            "sign.login",
            INFO,
            f"Signs you in to {m.group(1)}",
            "A sign-in message proves the wallet is yours. It can't move assets. Make sure that's the site you're on.",
        )
    else:
        out.add(
            "sign.message",
            INFO,
            "Signs a plain text message",
            "Plain text can't move tokens by itself. Read it, and don't sign if it agrees to something you didn't intend.",
        )


def _blind(out: Explanation) -> None:
    out.add(
        "sign.blind",
        DANGER,
        "Asks you to sign something you can't read",
        "This is a bare hash, which could be a payment or an approval in disguise. Honest apps show what you're signing.",
    )


def _transaction(out: Explanation, tx: dict[str, Any], now: int) -> None:
    out.title = "Transaction"
    if tx.get("chainId") is not None:
        out.chain_id = str(_int(tx["chainId"]))
    if _items(tx.get("authorizationList")) or _int(tx.get("type")) == 4:
        target = _addr(_obj((_items(tx.get("authorizationList")) or [{}])[0]).get("address"))
        out.meet(target)
        out.add(
            "sign.delegate_wallet",
            DANGER,
            "Hands control of your whole wallet to a contract",
            f"It makes your wallet run {short(target)}'s code (EIP-7702), which can move everything you own. Only your wallet's own settings should ever ask for this, never a website.",
        )
    to = _addr(tx.get("to"))
    data = str(tx.get("data") or tx.get("input") or "0x")
    if not to and len(data) > 10:
        out.add("sign.deploy", CAUTION, "Creates a new contract", "Only developers need this. A claim or a mint never does.")
        return
    out.fact("Calls", f"{KNOWN_CONTRACTS[to]} ({to})" if to in KNOWN_CONTRACTS else to or "Unknown")
    _call(out, to, data, _int(tx.get("value")), now)


# --- Reading whatever was pasted ---


def _load(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _is_typed(x: Any) -> bool:
    return isinstance(x, dict) and "primaryType" in x and isinstance(x.get("message"), dict)


def _is_tx(x: Any) -> bool:
    return isinstance(x, dict) and any(k in x for k in ("to", "data", "input")) and "primaryType" not in x


def looks_like_request(text: str) -> bool:
    t = text.strip()
    if SIGN_IN.match(t):
        return True
    if CALLDATA.match(t):
        return len(t) % 2 == 0 and len(t) not in (42, 66)
    return t[:1] in ("{", "[") and isinstance(_load(t), dict | list)


def explain(text: str, now: int | None = None) -> Explanation:
    """Say what a signing request would do. Raises NotASigningRequest if it can't be read."""
    clock = int(time.time()) if now is None else now
    out = Explanation()
    t = text.strip()
    if SIGN_IN.match(t):
        _message(out, t)
        return out
    if CALLDATA.match(t):
        out.title = "Call data"
        _call(out, "", t, 0, clock)
        return out
    try:
        _explain_json(out, _load(t), clock)
    except RecursionError as exc:
        raise NotASigningRequest("That request is nested too deeply to read.") from exc
    if not out.findings:
        raise NotASigningRequest(
            "That JSON isn't a signing request Kestrel can read. Paste the typed data, transaction or call data your wallet shows."
        )
    return out


def _explain_json(out: Explanation, data: Any, now: int) -> None:
    if isinstance(data, dict) and "method" in data and "params" in data:
        method, params = str(data["method"]), _items(data["params"]) or [data["params"]]
        if method == "eth_sign":
            _blind(out)
            return
        if method == "personal_sign":
            text = next((p for p in params if isinstance(p, str) and not ADDRESS.match(p.lower())), "")
            _message(out, text)
            return
        if method == "wallet_sendCalls":
            batch = _obj(params[0])
            if batch.get("chainId") is not None:
                out.chain_id = str(_int(batch["chainId"]))
            out.title = "Batch of transactions"
            calls = [c for c in _items(batch.get("calls")) if isinstance(c, dict)]
            out.fact("Steps", str(len(calls)))
            for c in calls[:100]:
                _call(out, _addr(c.get("to")), str(c.get("data") or "0x"), _int(c.get("value")), now)
            return
        data = params
    options = data if isinstance(data, list) else [data]
    options = [_load(x) if isinstance(x, str) and x.lstrip()[:1] == "{" else x for x in options]
    for x in options:
        if _is_typed(x):
            _typed(out, x, now)
            return
    for x in options:
        if _is_tx(x):
            _transaction(out, x, now)
            return
