"""Shield's entry point: figure out what the user pasted, run every check that fits,
and return one report. Network checks degrade gracefully: if a source is down, the
report says that check didn't run instead of pretending it passed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from kestrel.shield import onchain, source_scan, url_check
from kestrel.shield.models import CheckStatus, Finding, Report, Severity, TargetKind
from kestrel.shield.sources import CHAINS, Etherscan, GoPlus, ScamSniffer, SourceUnavailable

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


class InvalidTarget(ValueError):
    """The input isn't a link, an address or contract source."""


def detect_kind(target: str) -> TargetKind:
    text = target.strip()
    if ADDRESS_RE.match(text):
        return TargetKind.ADDRESS
    if source_scan.looks_like_solidity(text):
        return TargetKind.SOURCE
    if "\n" not in text and " " not in text and "." in text and url_check.parse(text):
        return TargetKind.URL
    raise InvalidTarget("Paste a link, a 0x address, or Solidity source code.")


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
    _scamsniffer: ScamSniffer = field(init=False)

    def __post_init__(self) -> None:
        self._goplus = GoPlus(self.client, self.goplus_token)
        self._scamsniffer = ScamSniffer(self.client, self.cache_dir)

    async def check(self, target: str, chain_id: str = "1") -> Report:
        kind = detect_kind(target)
        if kind is TargetKind.URL:
            return await self.check_url(target)
        if kind is TargetKind.ADDRESS:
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
        report.checks.append(CheckStatus(name="Lookalike and bait-word rules", ran=True))

        try:
            domains = await self._scamsniffer.domains()
            hit = url_check.blacklist_finding(parsed, domains)
            if hit:
                report.add(hit)
            report.checks.append(CheckStatus(name="ScamSniffer blacklist", ran=True, note=f"{len(domains):,} known scam domains"))
        except SourceUnavailable as exc:
            report.checks.append(CheckStatus(name="ScamSniffer blacklist", ran=False, note=str(exc)))

        try:
            result = await self._goplus.phishing_site(parsed.raw)
            if str(result.get("phishing_site", "")) == "1":
                report.add(
                    Finding(
                        code="url.goplus_phishing",
                        severity=Severity.DANGER,
                        title="Reported as a phishing site",
                        detail="GoPlus has this site on its phishing list.",
                        source="GoPlus phishing sites",
                    )
                )
            report.checks.append(CheckStatus(name="GoPlus phishing sites", ran=True))
        except SourceUnavailable as exc:
            report.checks.append(CheckStatus(name="GoPlus phishing sites", ran=False, note=str(exc)))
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
        report.checks.append(CheckStatus(name="Source pattern scan", ran=True))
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
