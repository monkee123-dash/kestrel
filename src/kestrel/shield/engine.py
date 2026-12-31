"""Shield's entry point: figure out what the user pasted, run every check that fits,
and return one report. Network checks degrade gracefully: if a source is down, the
report says that check didn't run instead of pretending it passed.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

from kestrel.shield import link_model, onchain, signing, source_scan, url_check
from kestrel.shield.models import CheckStatus, Finding, Report, Severity, TargetKind
from kestrel.shield.sources import (
    CHAINS,
    SOLANA,
    DomainAge,
    DomainList,
    Etherscan,
    GoPlus,
    MetaMaskList,
    ScamSniffer,
    SourceUnavailable,
)

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


Outcome = tuple[CheckStatus, Finding | None]


async def _nothing() -> None:
    return None


class InvalidTarget(ValueError):
    """The input isn't a link, an address or contract source."""


BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
PHRASE_LENGTHS = (12, 15, 18, 21, 24)


def is_solana_address(text: str) -> bool:
    """A Solana address is 32 bytes written in base58, which comes out at 32 to 44 characters."""
    if not 32 <= len(text) <= 44 or any(c not in BASE58 for c in text):
        return False
    number = 0
    for c in text:
        number = number * 58 + BASE58.index(c)
    leading = len(text) - len(text.lstrip("1"))
    return leading + (number.bit_length() + 7) // 8 == 32


def reject_secrets(text: str) -> None:
    """Stop before a recovery phrase or private key is checked, sent anywhere or saved."""
    words = text.split()
    if len(words) in PHRASE_LENGTHS and all(re.fullmatch(r"[a-z]{3,8}", w) for w in words):
        raise InvalidTarget(
            "That looks like a recovery phrase. Kestrel hasn't saved or sent it. Never paste it anywhere, and if a website asked you for it, move your funds to a new wallet now."
        )
    if re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", text):
        raise InvalidTarget(
            "That's either a transaction hash or a private key, and Kestrel can't tell which. It hasn't been saved or sent. Never paste a private key anywhere."
        )
    if 86 <= len(text) <= 90 and all(c in BASE58 for c in text):
        raise InvalidTarget(
            "That's either a Solana transaction signature or a private key, and Kestrel can't tell which. It hasn't been saved or sent. Never paste a private key anywhere."
        )


def detect_kind(target: str) -> TargetKind:
    text = target.strip()
    reject_secrets(text)
    if ADDRESS_RE.match(text) or is_solana_address(text):
        return TargetKind.ADDRESS
    if signing.looks_like_request(text):
        return TargetKind.REQUEST
    if source_scan.looks_like_solidity(text):
        return TargetKind.SOURCE
    if "\n" not in text and " " not in text and "." in text and url_check.parse(text):
        return TargetKind.URL
    raise InvalidTarget("Paste a link, a wallet, token or contract address, a signing request, or Solidity source code.")


def flatten_etherscan_source(raw: str) -> str:
    """Etherscan returns multi-file contracts as JSON (sometimes wrapped in extra braces)."""
    text = raw.strip()
    if text.startswith("{{") and text.endswith("}}"):
        text = text[1:-1]
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            return raw
        sources = data.get("sources", data)
        return "\n".join(str(v.get("content", "")) for v in sources.values() if isinstance(v, dict))
    return raw


@dataclass
class Shield:
    client: httpx.AsyncClient
    cache_dir: Path
    goplus_token: str | None = None
    etherscan_key: str | None = None
    _goplus: GoPlus = field(init=False)
    _lists: list[DomainList] = field(init=False)
    _age: DomainAge = field(init=False)

    def __post_init__(self) -> None:
        self._goplus = GoPlus(self.client, self.goplus_token)
        self._lists = [ScamSniffer(self.client, self.cache_dir), MetaMaskList(self.client, self.cache_dir)]
        self._age = DomainAge(self.client)

    def use_keys(self, goplus: str | None, etherscan: str | None) -> None:
        self.goplus_token = self._goplus.token = goplus
        self.etherscan_key = etherscan

    async def check(self, target: str, chain_id: str = "1") -> Report:
        kind = detect_kind(target)
        if kind is TargetKind.URL:
            return await self.check_url(target)
        if kind is TargetKind.REQUEST:
            return await self.check_request(target, chain_id)
        if kind is TargetKind.ADDRESS:
            if is_solana_address(target.strip()):
                return await self.check_solana(target.strip())
            return await self.check_address(target, chain_id)
        return self.check_source(target)

    async def check_url(self, raw: str) -> Report:
        parsed = url_check.parse(raw)
        if parsed is None:
            raise InvalidTarget("That doesn't look like a link.")
        report = Report(target=parsed.raw, kind=TargetKind.URL)
        if parsed.raw.lower().removeprefix("https://").removeprefix("http://").rstrip("/") != parsed.host:
            report.facts["Domain"] = parsed.host
        if parsed.host != parsed.ascii_host:
            report.facts["Real address"] = parsed.ascii_host
        brand = url_check.official_brand(parsed.host)
        if brand:
            report.facts["Official site of"] = url_check.display_name(brand)

        for f in url_check.offline_findings(parsed):
            report.add(f)
        report.checks.append(CheckStatus(name="Lookalike and bait-word rules", ran=True, local=True))
        likeness = link_model.finding(parsed)
        if likeness:
            report.add(likeness)
        report.checks.append(CheckStatus(name=link_model.NAME, ran=True, local=True))

        aged = url_check.has_own_registration(parsed)
        scam_list, metamask, goplus, age = await asyncio.gather(
            self._check_list(parsed, self._lists[0]),
            self._check_list(parsed, self._lists[1]),
            self._check_goplus_site(parsed),
            self._check_age(parsed, report.facts) if aged else _nothing(),
        )
        for status, found in filter(None, (scam_list, metamask, goplus, age)):
            report.checks.append(status)
            if found:
                report.add(found)
        return report

    async def _check_list(self, parsed: url_check.ParsedUrl, source: DomainList) -> Outcome:
        label = f"{source.name} blacklist"
        try:
            domains = await source.domains()
        except SourceUnavailable as exc:
            return CheckStatus(name=label, ran=False, note=str(exc)), None
        hit = url_check.blacklist_finding(parsed, domains, source.name)
        return CheckStatus(name=label, ran=True, note=f"{len(domains):,} known scam domains"), hit

    async def _check_goplus_site(self, parsed: url_check.ParsedUrl) -> Outcome:
        label = "GoPlus phishing sites"
        try:
            result = await self._goplus.phishing_site(parsed.raw)
        except SourceUnavailable as exc:
            return CheckStatus(name=label, ran=False, note=str(exc)), None
        hit = None
        if str(result.get("phishing_site", "")) == "1":
            hit = Finding(
                code="url.goplus_phishing",
                severity=Severity.DANGER,
                title="Reported as a phishing site",
                detail="GoPlus has this site on its phishing list.",
                source=label,
            )
        return CheckStatus(name=label, ran=True), hit

    async def _check_age(self, parsed: url_check.ParsedUrl, facts: dict[str, str]) -> Outcome:
        label = "Domain age"
        try:
            registered = await self._age.registered(url_check.registrable_domain(parsed.ascii_host))
        except SourceUnavailable as exc:
            return CheckStatus(name=label, ran=False, note=str(exc), local=True), None
        facts["Registered"] = signing.day(int(registered.timestamp()))
        # Counted as a local check: an old domain says nothing about whether it's a scam.
        return CheckStatus(name=label, ran=True, local=True), url_check.age_finding(registered, datetime.now(UTC))

    async def check_request(self, raw: str, chain_id: str = "1") -> Report:
        """Explain a signing request, then look up whoever would gain from it."""
        try:
            what = signing.explain(raw)
        except signing.NotASigningRequest as exc:
            raise InvalidTarget(str(exc)) from exc
        chain = what.chain_id or chain_id
        report = Report(target=what.title, kind=TargetKind.REQUEST, chain_id=chain, facts=what.facts)
        for f in what.findings:
            report.add(f)
        report.checks.append(CheckStatus(name="Signing request rules", ran=True, local=True))
        if what.sign_in_domain:
            site = await self.check_url(what.sign_in_domain)
            for f in site.findings:
                report.add(f)
            report.checks.extend(site.checks)
        if not what.counterparties:
            return report
        if chain not in CHAINS:
            report.checks.append(CheckStatus(name="GoPlus address security", ran=False, note=f"Doesn't cover chain {chain}"))
            return report
        try:
            for address in what.counterparties[:5]:
                info = await self._goplus.address_security(chain, address)
                for f in onchain.address_findings(info):
                    report.add(f)
                if what.grants_access and str(info.get("contract_address")) == "0":
                    report.add(
                        Finding(
                            code="sign.to_personal_wallet",
                            severity=Severity.DANGER,
                            title="Access would go to a personal wallet, not an app",
                            detail=f"{signing.short(address)} has no contract code. Real apps ask for access for a contract, never for someone's own wallet.",
                            source=onchain.GP_ADDRESS,
                        )
                    )
            report.checks.append(CheckStatus(name="GoPlus address security", ran=True))
        except SourceUnavailable as exc:
            report.checks.append(CheckStatus(name="GoPlus address security", ran=False, note=str(exc)))
        return report

    async def check_solana(self, address: str) -> Report:
        report = Report(target=address, kind=TargetKind.ADDRESS, chain_id=SOLANA, facts={"Chain": "Solana"})
        label = "GoPlus token security"
        try:
            token = await self._goplus.solana_token_security(address)
        except SourceUnavailable as exc:
            report.checks.append(CheckStatus(name=label, ran=False, note=str(exc)))
            return report
        if not token:
            # No data isn't a clean result, so this stays "Couldn't check".
            report.checks.append(
                CheckStatus(name=label, ran=False, note="No token at this address. Kestrel can't check Solana wallets yet")
            )
            return report
        report.facts.update(onchain.solana_facts(token))
        for f in onchain.solana_findings(token):
            report.add(f)
        report.checks.append(CheckStatus(name=label, ran=True))
        return report

    async def check_address(self, address: str, chain_id: str) -> Report:
        if chain_id not in CHAINS:
            raise InvalidTarget(f"Unsupported chain {chain_id}. Supported: {', '.join(f'{k} ({v})' for k, v in CHAINS.items())}.")
        report = Report(target=address, kind=TargetKind.ADDRESS, chain_id=chain_id)
        report.facts["Chain"] = CHAINS[chain_id]

        try:
            token = await self._goplus.token_security(chain_id, address)
            if token:
                report.facts["Type"] = "Token contract"
                report.facts.update(onchain.token_facts(token))
                for f in onchain.token_findings(token):
                    report.add(f)
            report.checks.append(
                CheckStatus(name="GoPlus token security", ran=True, note="" if token else "Not a token on this chain")
            )
        except SourceUnavailable as exc:
            report.checks.append(CheckStatus(name="GoPlus token security", ran=False, note=str(exc)))

        try:
            info = await self._goplus.address_security(chain_id, address)
            if "Type" not in report.facts and info:
                report.facts["Type"] = "Contract" if str(info.get("contract_address")) == "1" else "Wallet"
            for f in onchain.address_findings(info):
                report.add(f)
            report.checks.append(CheckStatus(name="GoPlus address security", ran=True))
        except SourceUnavailable as exc:
            report.checks.append(CheckStatus(name="GoPlus address security", ran=False, note=str(exc)))

        if self.etherscan_key and report.facts.get("Type") != "Wallet":
            try:
                raw = await Etherscan(self.client, self.etherscan_key).source_code(chain_id, address)
                if raw:
                    for f in source_scan.scan(flatten_etherscan_source(raw)):
                        report.add(f)
                    report.checks.append(CheckStatus(name="Verified source scan", ran=True))
                else:
                    report.checks.append(
                        CheckStatus(name="Verified source scan", ran=False, note="Source not verified on the explorer")
                    )
            except SourceUnavailable as exc:
                report.checks.append(CheckStatus(name="Verified source scan", ran=False, note=str(exc)))
        else:
            report.checks.append(CheckStatus(name="Verified source scan", ran=False, note="Add an Etherscan key to enable"))
        return report

    def check_source(self, source: str) -> Report:
        report = Report(target=_first_contract_name(source), kind=TargetKind.SOURCE)
        for f in source_scan.scan(source):
            report.add(f)
        report.checks.append(CheckStatus(name="Source pattern scan", ran=True, local=True))
        report.facts["Lines"] = str(source.count("\n") + 1)
        return report

    async def approvals(self, owner: str, chain_id: str) -> list[onchain.Approval]:
        if not ADDRESS_RE.match(owner.strip()):
            raise InvalidTarget("Enter a wallet address starting with 0x.")
        if chain_id not in CHAINS:
            raise InvalidTarget(f"Unsupported chain {chain_id}.")
        items = await self._goplus.token_approvals(chain_id, owner.strip())
        return onchain.parse_approvals(items)


def _first_contract_name(source: str) -> str:
    m = re.search(r"\bcontract\s+(\w+)", source)
    return f"{m.group(1)} (pasted source)" if m else "Pasted source"
