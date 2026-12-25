"""Data types shared by every Shield check.

A check never returns a bare score. It returns findings, each with a plain-English
explanation and the source it came from, and the report's verdict is derived from
those findings by fixed rules (see ``Report.verdict``).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, computed_field


class Severity(StrEnum):
    """How much a single finding matters. Ordered from least to most serious."""

    INFO = "info"
    CAUTION = "caution"
    DANGER = "danger"

    @property
    def rank(self) -> int:
        return {"info": 0, "caution": 1, "danger": 2}[self.value]


class Verdict(StrEnum):
    """The one-word answer shown to the user."""

    SAFE = "safe"  # Nothing concerning found by any check that ran.
    CAUTION = "caution"  # Something worth reading before signing.
    DANGER = "danger"  # Do not sign or send funds.
    UNKNOWN = "unknown"  # Not enough data to say anything.


class TargetKind(StrEnum):
    URL = "url"
    ADDRESS = "address"
    SOURCE = "source"
    REQUEST = "request"


class Finding(BaseModel):
    """One concrete thing a check noticed."""

    code: str = Field(description="Stable machine-readable id, e.g. 'token.honeypot'.")
    severity: Severity
    title: str = Field(description="Short headline, sentence case, no jargon.")
    detail: str = Field(description="One or two sentences on what it means for the user.")
    source: str = Field(description="Where the evidence came from, e.g. 'GoPlus token security'.")


class CheckStatus(BaseModel):
    """Whether one underlying check ran, so the user can see coverage."""

    name: str
    ran: bool
    note: str = ""
    local: bool = Field(default=False, description="Runs from fixed rules on this computer, without asking a database.")


class Report(BaseModel):
    target: str
    kind: TargetKind
    chain_id: str | None = None
    findings: list[Finding] = Field(default_factory=list)
    checks: list[CheckStatus] = Field(default_factory=list)
    facts: dict[str, str] = Field(
        default_factory=dict,
        description="Neutral facts worth showing, such as token name or holder count.",
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> Verdict:
        """Fixed rules, not a model's opinion.

        Any danger finding makes the report DANGER. Otherwise any caution finding makes
        it CAUTION. If no check ran the answer is UNKNOWN, because silence from a check
        that never ran is not evidence of safety. The same goes for a link when only the
        local rules ran: most scam addresses look ordinary, so without at least one scam
        list there's no basis for "no warnings".
        """
        if any(f.severity is Severity.DANGER for f in self.findings):
            return Verdict.DANGER
        if any(f.severity is Severity.CAUTION for f in self.findings):
            return Verdict.CAUTION
        ran = [c for c in self.checks if c.ran]
        if not ran or (self.kind is TargetKind.URL and all(c.local for c in ran)):
            return Verdict.UNKNOWN
        return Verdict.SAFE

    @computed_field  # type: ignore[prop-decorator]
    @property
    def summary(self) -> str:
        from kestrel.shield.explain import summarise

        return summarise(self)

    def add(self, finding: Finding) -> None:
        if not any(f.code == finding.code for f in self.findings):
            self.findings.append(finding)

    def sorted_findings(self) -> list[Finding]:
        return sorted(self.findings, key=lambda f: -f.severity.rank)
