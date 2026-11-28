"""Pattern scan of Solidity source for common drainer and rug-pull tricks.

This is a fast first look, not an audit. It catches the patterns that show up again
and again in fake claim contracts and scam tokens, and says where it found each one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from kestrel.shield.models import Finding, Severity

SOURCE = "Kestrel source scan (pattern-based, not an audit)"


@dataclass(frozen=True)
class Rule:
    code: str
    severity: Severity
    pattern: re.Pattern[str]
    title: str
    detail: str
    scope: str = "file"  # "file" or "claim" (only inside claim/airdrop/mint-like functions)


def _r(p: str) -> re.Pattern[str]:
    return re.compile(p, re.IGNORECASE | re.MULTILINE)


RULES: tuple[Rule, ...] = (
    Rule(
        "source.claim_pulls_tokens",
        Severity.DANGER,
        _r(r"transferFrom\s*\(\s*(msg\.sender|_?user|from|account|tx\.origin)\b"),
        "A claim function moves tokens out of the caller's wallet",
        "Calling it takes your tokens instead of giving you any. This is the classic fake-claim drainer.",
        scope="claim",
    ),
    Rule(
        "source.claim_takes_eth",
        Severity.DANGER,
        _r(
            r"(payable\s*\(\s*(owner|_owner|admin|receiver|feeWallet)\s*(\(\s*\))?\s*\)\s*\.\s*(transfer|send)\s*\(\s*(msg\.value|address\(this\)\.balance))|(\.call\s*\{\s*value\s*:\s*(msg\.value|address\(this\)\.balance))"
        ),
        "A claim function forwards your ETH to someone else",
        "Real airdrops don't charge you to claim. This one sends the ETH you pay straight to another wallet.",
        scope="claim",
    ),
    Rule(
        "source.claim_set_approval_all",
        Severity.DANGER,
        _r(r"setApprovalForAll\s*\("),
        "A claim function asks for permission over all your NFTs",
        "setApprovalForAll inside a claim gives the contract control of every NFT in a collection.",
        scope="claim",
    ),
    Rule(
        "source.permit_in_claim",
        Severity.CAUTION,
        _r(r"\bpermit\s*\(|permitTransferFrom|PERMIT2"),
        "A claim function uses signature permits",
        "Permit signatures can hand over token access without a normal approval. Read exactly what you're signing.",
        scope="claim",
    ),
    Rule(
        "source.tx_origin_auth",
        Severity.CAUTION,
        _r(r"require\s*\(\s*tx\.origin\s*=="),
        "Access control uses tx.origin",
        "This is a known-unsafe pattern that phishing contracts can exploit.",
    ),
    Rule(
        "source.delegatecall",
        Severity.CAUTION,
        _r(r"\.delegatecall\s*\("),
        "The contract runs code from another contract",
        "delegatecall lets outside code act with this contract's storage and funds. Fine in audited proxies, risky elsewhere.",
    ),
    Rule(
        "source.selfdestruct",
        Severity.CAUTION,
        _r(r"\bselfdestruct\s*\("),
        "The contract can self-destruct",
        "The code can be deleted, which can strand funds held in it.",
    ),
    Rule(
        "source.upgradeable",
        Severity.CAUTION,
        _r(r"\bupgradeTo(AndCall)?\s*\(|_upgradeTo\s*\("),
        "The contract can be upgraded",
        "The team can replace the code later, so today's rules may not hold.",
    ),
    Rule(
        "source.owner_mint",
        Severity.CAUTION,
        _r(r"function\s+mint\w*\s*\([^)]*\)[^{]*\bonlyOwner\b"),
        "The owner can mint new tokens",
        "Supply can be increased at will, diluting holders.",
    ),
    Rule(
        "source.blacklist",
        Severity.CAUTION,
        _r(r"mapping\s*\(\s*address\s*=>\s*bool\s*\)\s*(public\s+|private\s+|internal\s+)?_?(is)?(black|bot|bl|blocked)\w*"),
        "The contract keeps a blocklist of wallets",
        "The owner can stop chosen wallets from selling or transferring.",
    ),
    Rule(
        "source.mutable_fees",
        Severity.CAUTION,
        _r(r"function\s+set\w*(tax|fee)\w*\s*\([^)]*\)[^{]*\bonlyOwner\b"),
        "The owner can change fees",
        "Buy and sell taxes can be raised after people buy in.",
    ),
    Rule(
        "source.pausable",
        Severity.CAUTION,
        _r(r"function\s+(pause|setTradingEnabled|enableTrading|setTrading)\w*\s*\([^)]*\)[^{]*\bonlyOwner\b"),
        "The owner can switch trading on and off",
        "Trading can be frozen at any time, which can trap holders.",
    ),
)

CLAIM_FN = re.compile(
    r"function\s+(\w*(claim|airdrop|reward|mint|connect|verify|security|redeem|gift|bonus)\w*)\s*\(",
    re.IGNORECASE,
)


def _function_bodies(source: str, header: re.Pattern[str]) -> list[tuple[str, int, str]]:
    """Return (name, line, body) for functions whose header matches, by brace matching."""
    out: list[tuple[str, int, str]] = []
    for match in header.finditer(source):
        start = source.find("{", match.end())
        semi = source.find(";", match.end())
        if start == -1 or (semi != -1 and semi < start):
            continue  # interface declaration, no body
        depth, i = 0, start
        while i < len(source):
            if source[i] == "{":
                depth += 1
            elif source[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        line = source.count("\n", 0, match.start()) + 1
        out.append((match.group(1), line, source[start : i + 1]))
    return out


def _strip_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def looks_like_solidity(text: str) -> bool:
    return bool(re.search(r"pragma\s+solidity|\bcontract\s+\w+\s*(is\s+[\w,\s]+)?\{|\bfunction\s+\w+\s*\(", text))


def scan(source: str) -> list[Finding]:
    clean = _strip_comments(source)
    claim_fns = _function_bodies(clean, CLAIM_FN)
    out: list[Finding] = []
    for rule in RULES:
        if rule.scope == "claim":
            for name, line, body in claim_fns:
                if rule.pattern.search(body):
                    out.append(
                        Finding(
                            code=rule.code,
                            severity=rule.severity,
                            title=rule.title,
                            detail=f"{rule.detail} Found in {name}() at line {line}.",
                            source=SOURCE,
                        )
                    )
                    break
        else:
            m = rule.pattern.search(clean)
            if m:
                line = clean.count("\n", 0, m.start()) + 1
                out.append(
                    Finding(
                        code=rule.code,
                        severity=rule.severity,
                        title=rule.title,
                        detail=f"{rule.detail} First seen at line {line}.",
                        source=SOURCE,
                    )
                )
    return out
