"""Deterministic plain-English summaries. No language model involved."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kestrel.shield.models import Report

_LEAD = {
    "danger": "Kestrel found strong signs of a scam.",
    "caution": "Kestrel found things worth reading before you sign.",
    "safe": "None of the checks raised a flag.",
    "unknown": "None of the checks could run, so treat this as unverified.",
}


def summarise(report: Report) -> str:
    verdict = report.verdict.value
    lead = _LEAD[verdict]
    findings = report.sorted_findings()
    if not findings:
        if verdict == "safe":
            ran = sum(1 for c in report.checks if c.ran)
            return f"{lead} {ran} check{'s' if ran != 1 else ''} ran. That isn't a guarantee: new scams appear daily."
        return lead
    top = findings[0].title.rstrip(".")
    top = top[:1].lower() + top[1:]
    more = len(findings) - 1
    tail = f", plus {more} more point{'s' if more != 1 else ''}" if more else ""
    return f"{lead} Main issue: {top}{tail}."
