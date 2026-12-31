"""Turn GoPlus token, address and approval data into plain-English findings."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from kestrel.shield.models import Finding, Severity

GP_TOKEN = "GoPlus token security"
GP_ADDRESS = "GoPlus address security"
GP_APPROVALS = "GoPlus approval security"


def _flag(data: dict[str, Any], key: str) -> bool:
    return str(data.get(key, "")).strip() == "1"


def _ratio(data: dict[str, Any], key: str) -> float | None:
    raw = data.get(key)
    if raw in (None, ""):
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


# (field, severity, title, detail). Ordered roughly by how often they matter.
TOKEN_FLAGS: tuple[tuple[str, Severity, str, str], ...] = (
    (
        "is_honeypot",
        Severity.DANGER,
        "This token is a honeypot",
        "Simulated sells fail. People can buy it but can't sell it again.",
    ),
    (
        "is_airdrop_scam",
        Severity.DANGER,
        "Flagged as an airdrop scam token",
        "Tokens like this are sent to wallets unasked to lure people to a fake claim site. Don't interact with it.",
    ),
    (
        "owner_change_balance",
        Severity.DANGER,
        "The owner can change anyone's balance",
        "The contract lets its owner edit balances directly, including taking tokens out of your wallet.",
    ),
    (
        "cannot_sell_all",
        Severity.CAUTION,
        "You can't sell your whole balance",
        "The contract stops holders selling 100% of their tokens in one go.",
    ),
    (
        "hidden_owner",
        Severity.CAUTION,
        "The contract has a hidden owner",
        "Someone keeps control even if ownership looks renounced.",
    ),
    ("can_take_back_ownership", Severity.CAUTION, "Ownership can be taken back", "A renounced owner can reclaim control later."),
    ("transfer_pausable", Severity.CAUTION, "Transfers can be paused", "The owner can freeze all trading at any time."),
    (
        "is_blacklisted",
        Severity.CAUTION,
        "The owner can blacklist wallets",
        "Specific wallets can be blocked from selling or transferring.",
    ),
    (
        "slippage_modifiable",
        Severity.CAUTION,
        "Taxes can be changed by the owner",
        "Buy and sell fees aren't fixed. They could be raised after you buy.",
    ),
    (
        "personal_slippage_modifiable",
        Severity.CAUTION,
        "Fees can be set per wallet",
        "The owner can charge your wallet a different fee from everyone else.",
    ),
    (
        "trading_cooldown",
        Severity.CAUTION,
        "Trading has a cooldown",
        "You may have to wait between trades, which can trap you during a price drop.",
    ),
    (
        "selfdestruct",
        Severity.CAUTION,
        "The contract can self-destruct",
        "The code can be deleted, which can leave tokens stranded.",
    ),
    (
        "is_proxy",
        Severity.CAUTION,
        "The contract can be upgraded",
        "It's a proxy, so the team can swap in new code later. Common in legitimate projects, but it means the rules can change.",
    ),
    (
        "is_mintable",
        Severity.CAUTION,
        "New tokens can be minted",
        "Supply isn't fixed. If the owner mints more, existing holders get diluted.",
    ),
    (
        "honeypot_with_same_creator",
        Severity.CAUTION,
        "The creator has made honeypots before",
        "Another token from the same deployer was a honeypot.",
    ),
    (
        "external_call",
        Severity.INFO,
        "The contract calls other contracts",
        "Its behaviour depends partly on code outside this contract.",
    ),
)


def token_findings(data: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    for key, severity, title, detail in TOKEN_FLAGS:
        if _flag(data, key):
            out.append(Finding(code=f"token.{key}", severity=severity, title=title, detail=detail, source=GP_TOKEN))

    if str(data.get("is_open_source", "")).strip() == "0":
        out.append(
            Finding(
                code="token.closed_source",
                severity=Severity.CAUTION,
                title="The code isn't published",
                detail="Nobody can read what this contract does. Most legitimate tokens publish verified source code.",
                source=GP_TOKEN,
            )
        )

    if str(data.get("is_true_token", "")).strip() == "0":
        out.append(
            Finding(
                code="token.fake",
                severity=Severity.DANGER,
                title="This is a fake copy of a known token",
                detail="It uses a real token's name or symbol but a different contract address.",
                source=GP_TOKEN,
            )
        )

    for side in ("buy", "sell"):
        tax = _ratio(data, f"{side}_tax")
        if tax is None:
            continue
        pct = round(tax * 100, 1)
        if tax >= 0.5:
            out.append(
                Finding(
                    code=f"token.{side}_tax",
                    severity=Severity.DANGER,
                    title=f"{side.title()} tax is {pct:g}%",
                    detail=f"Half or more of every {side} goes to the contract. That's a trap, not a fee.",
                    source=GP_TOKEN,
                )
            )
        elif tax > 0.1:
            out.append(
                Finding(
                    code=f"token.{side}_tax",
                    severity=Severity.CAUTION,
                    title=f"{side.title()} tax is {pct:g}%",
                    detail=f"You lose {pct:g}% on every {side}, well above normal.",
                    source=GP_TOKEN,
                )
            )
    return out


def token_facts(data: dict[str, Any]) -> dict[str, str]:
    facts: dict[str, str] = {}
    for key, label in (
        ("token_name", "Name"),
        ("token_symbol", "Symbol"),
        ("holder_count", "Holders"),
        ("creator_address", "Creator"),
        ("owner_address", "Owner"),
    ):
        value = str(data.get(key, "")).strip()
        if value:
            facts[label] = value
    return facts


ADDRESS_DANGER = {
    "phishing_activities": "Linked to phishing",
    "stealing_attack": "Linked to wallet-draining attacks",
    "cybercrime": "Linked to cybercrime",
    "money_laundering": "Linked to money laundering",
    "sanctioned": "On a sanctions list",
    "financial_crime": "Linked to financial crime",
    "darkweb_transactions": "Linked to dark-web transactions",
    "blackmail_activities": "Linked to blackmail",
    "fake_kyc": "Linked to fake identity checks",
    "malicious_mining_activities": "Linked to malicious mining",
    "honeypot_related_address": "Linked to honeypot tokens",
}
ADDRESS_CAUTION = {
    "blacklist_doubt": "Reported as suspicious",
    "mixer": "Has used a coin mixer",
    "number_of_malicious_contracts_created": "Has created malicious contracts",
}


def address_findings(data: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    for key, title in ADDRESS_DANGER.items():
        if _flag(data, key):
            out.append(
                Finding(
                    code=f"address.{key}",
                    severity=Severity.DANGER,
                    title=title,
                    detail="Security databases tie this address to theft or crime. Don't send to it or approve it.",
                    source=GP_ADDRESS,
                )
            )
    for key, title in ADDRESS_CAUTION.items():
        value = str(data.get(key, "")).strip()
        if value not in ("", "0"):
            out.append(
                Finding(
                    code=f"address.{key}",
                    severity=Severity.CAUTION,
                    title=title,
                    detail="Not proof of wrongdoing, but worth knowing before you interact.",
                    source=GP_ADDRESS,
                )
            )
    return out


def _status(data: dict[str, Any], key: str) -> bool:
    part = data.get(key)
    return isinstance(part, dict) and str(part.get("status")) == "1"


def _bad_authority(data: Any) -> bool:
    """Whether GoPlus ties any creator or authority on the token to past scams."""
    if isinstance(data, dict):
        return str(data.get("malicious_address", "0")) == "1" or any(_bad_authority(v) for v in data.values())
    return isinstance(data, list) and any(_bad_authority(v) for v in data)


# (field, severity, title, detail) for powers someone still holds over a Solana token.
SOLANA_POWERS: tuple[tuple[str, Severity, str, str], ...] = (
    (
        "balance_mutable_authority",
        Severity.DANGER,
        "Someone can change anyone's balance",
        "An authority on this token can take tokens straight out of your wallet.",
    ),
    (
        "freezable",
        Severity.CAUTION,
        "Your tokens can be frozen",
        "Someone can stop your wallet from selling or sending this token. Scam tokens use this to let people buy but never sell.",
    ),
    (
        "mintable",
        Severity.CAUTION,
        "More tokens can be created at any time",
        "Someone can mint new tokens and sell them, which pushes the price down.",
    ),
    (
        "closable",
        Severity.CAUTION,
        "The token can be shut down",
        "An authority can close the token's program account, which would leave you holding nothing.",
    ),
    (
        "transfer_fee_upgradable",
        Severity.CAUTION,
        "The transfer fee can be changed",
        "Someone can raise the fee taken on every transfer, including when you sell.",
    ),
)


def solana_findings(data: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    trusted = str(data.get("trusted_token", "0")) == "1"

    def add(code: str, severity: Severity, title: str, detail: str) -> None:
        out.append(Finding(code=f"token.{code}", severity=severity, title=title, detail=detail, source=GP_TOKEN))

    if _bad_authority({k: v for k, v in data.items() if k not in ("holders", "lp_holders")}):
        add(
            "bad_creator",
            Severity.DANGER,
            "Made or controlled by a known scammer",
            "GoPlus ties an address behind this token to past scams.",
        )
    if str(data.get("non_transferable", "0")) == "1":
        add(
            "non_transferable",
            Severity.DANGER,
            "This token can't be sold or sent",
            "It's locked to whichever wallet holds it, so any price shown is meaningless.",
        )
    if str(data.get("default_account_state", "")) == "2":
        add(
            "starts_frozen",
            Severity.DANGER,
            "New holders start frozen",
            "You could buy this token and be unable to sell it until its authority unfreezes you.",
        )
    for key, severity, title, detail in SOLANA_POWERS:
        if _status(data, key):
            # Issuers of big stablecoins keep these powers by law, so for a token GoPlus
            # recognises they're worth knowing but aren't a warning sign.
            if trusted:
                add(key, Severity.INFO, title, detail + " This is a recognised token, and regulated issuers keep this power.")
            else:
                add(key, severity, title, detail)
    if data.get("transfer_hook") and not trusted:
        add(
            "transfer_hook",
            Severity.CAUTION,
            "Extra code runs on every transfer",
            "The token calls another program whenever it moves, which can block a sale.",
        )
    holders = [h for h in data.get("holders") or [] if isinstance(h, dict)]
    top = max((_ratio(h, "percent") or 0.0 for h in holders if str(h.get("is_locked", 0)) != "1"), default=0.0)
    if top >= 0.3 and not trusted:
        add(
            "concentrated",
            Severity.CAUTION,
            f"One wallet holds {top:.0%} of the supply",
            "If it sells, the price can collapse. Sometimes this is an exchange or a locked account, so check who it is.",
        )
    return out


def solana_facts(data: dict[str, Any]) -> dict[str, str]:
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    assert isinstance(meta, dict)
    facts = {"Chain": "Solana", "Type": "Token"}
    if meta.get("name") or meta.get("symbol"):
        facts["Token"] = f"{str(meta.get('name') or '?')[:80]} ({str(meta.get('symbol') or '?')[:20]})"
    if str(data.get("holder_count") or "").isdigit():
        facts["Holders"] = f"{int(data['holder_count']):,}"
    if str(data.get("trusted_token", "0")) == "1":
        facts["Recognised by"] = "GoPlus trusted list"
    return facts


class Approval(BaseModel):
    """One live permission a wallet has given a contract to move a token."""

    token: str
    token_symbol: str
    token_address: str
    spender: str
    spender_name: str
    amount: str
    unlimited: bool
    risk: Severity
    reasons: list[str]


def _is_unlimited(amount: str) -> bool:
    text = amount.strip().lower()
    if text in ("unlimited", "infinite"):
        return True
    try:
        return float(text.replace(",", "")) >= 1e30
    except ValueError:
        return False


def parse_approvals(items: list[dict[str, Any]]) -> list[Approval]:
    approvals: list[Approval] = []
    for token in items:
        for entry in token.get("approved_list") or []:
            info = entry.get("address_info") or {}
            amount = str(entry.get("approved_amount", "")).strip()
            unlimited = _is_unlimited(amount)
            reasons: list[str] = []
            risk = Severity.INFO
            malicious = info.get("malicious_behavior") or []
            if malicious or _flag(info, "doubt_list"):
                risk = Severity.DANGER
                reasons.append(
                    "The approved contract is flagged as malicious"
                    + (f" ({', '.join(map(str, malicious))})" if malicious else "")
                )
            if str(info.get("is_contract", "1")) == "0":
                risk = max(risk, Severity.CAUTION, key=lambda s: s.rank)
                reasons.append("The approval is to a personal wallet, not an app contract")
            if str(info.get("is_open_source", "1")) == "0":
                risk = max(risk, Severity.CAUTION, key=lambda s: s.rank)
                reasons.append("The approved contract's code isn't published")
            if unlimited:
                risk = max(risk, Severity.CAUTION, key=lambda s: s.rank)
                reasons.append("It can move an unlimited amount of this token")
            approvals.append(
                Approval(
                    token=str(token.get("token_name") or "Unknown token"),
                    token_symbol=str(token.get("token_symbol") or "?"),
                    token_address=str(token.get("token_address") or ""),
                    spender=str(entry.get("approved_contract") or ""),
                    spender_name=str(info.get("contract_name") or info.get("tag") or "Unnamed contract"),
                    amount="Unlimited" if unlimited else (amount or "Unknown"),
                    unlimited=unlimited,
                    risk=risk,
                    reasons=reasons,
                )
            )
    return sorted(approvals, key=lambda a: -a.risk.rank)


def revoke_link(owner: str, chain_id: str) -> str:
    return f"https://revoke.cash/address/{owner}?chainId={chain_id}"
