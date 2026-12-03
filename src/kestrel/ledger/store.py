"""Ledger entries in the user's own SQLite file, plus CSV exports."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from kestrel.ledger.models import INCOME_CATEGORIES, KIND_LABELS, Entry, EntryIn
from kestrel.ledger.tax import YearSummary

FIELDS = list(EntryIn.model_fields)

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL, date TEXT NOT NULL, asset TEXT NOT NULL, amount REAL NOT NULL,
    aud_value REAL NOT NULL, fee_aud REAL NOT NULL DEFAULT 0, category TEXT NOT NULL DEFAULT '',
    to_asset TEXT NOT NULL DEFAULT '', to_amount REAL, for_services INTEGER NOT NULL DEFAULT 0,
    wallet TEXT NOT NULL DEFAULT '', tx_hash TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
    counterparty TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ledger_date ON ledger_entries(date);
"""


class Ledger:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _values(e: EntryIn) -> list[object]:
        data = e.model_dump(mode="json")
        data["for_services"] = int(e.for_services)
        return [data[f] for f in FIELDS]

    def add(self, e: EntryIn) -> Entry:
        cols = ", ".join(FIELDS)
        marks = ", ".join("?" for _ in FIELDS)
        created = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(self._connect()) as db, db:
            cur = db.execute(
                f"INSERT INTO ledger_entries (created_at, {cols}) VALUES (?, {marks})",  # noqa: S608 - column names are fixed
                [created, *self._values(e)],
            )
            new_id = int(cur.lastrowid or 0)
        return Entry(id=new_id, created_at=created, **e.model_dump())

    def update(self, entry_id: int, e: EntryIn) -> bool:
        sets = ", ".join(f"{f} = ?" for f in FIELDS)
        with closing(self._connect()) as db, db:
            return db.execute(f"UPDATE ledger_entries SET {sets} WHERE id = ?", [*self._values(e), entry_id]).rowcount > 0  # noqa: S608

    def delete(self, entry_id: int) -> bool:
        with closing(self._connect()) as db, db:
            return db.execute("DELETE FROM ledger_entries WHERE id = ?", (entry_id,)).rowcount > 0

    def all(self) -> list[Entry]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM ledger_entries ORDER BY date DESC, id DESC").fetchall()
        return [Entry(**{**dict(r), "for_services": bool(r["for_services"])}) for r in rows]

    def entries_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(
            ["Date", "Type", "Category", "Asset", "Amount", "AUD value", "Fee (AUD)", "Received asset", "Received amount",
             "For services", "Wallet", "Transaction", "Reason", "From", "Link", "Notes", "Entry id"]
        )  # fmt: skip
        for e in sorted(self.all(), key=lambda x: (x.date, x.id)):
            w.writerow(
                [e.date.isoformat(), KIND_LABELS[e.kind.value], INCOME_CATEGORIES.get(e.category, ""), e.asset, f"{e.amount:.10g}",
                 f"{e.aud_value:.2f}", f"{e.fee_aud:.2f}", e.to_asset, f"{e.to_amount:.10g}" if e.to_amount else "",
                 "yes" if e.for_services else "", e.wallet, e.tx_hash, e.reason, e.counterparty, e.link, e.notes, e.id]
            )  # fmt: skip
        return buf.getvalue()


def report_csv(y: YearSummary) -> str:
    """One financial year's summary and schedules, laid out for a tax agent."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"Kestrel crypto tax summary, financial year {y.label} (1 July {y.fy - 1} to 30 June {y.fy})"])
    w.writerow(["Estimates for your records, not tax advice."])
    w.writerow([])
    w.writerow(["Summary", "AUD"])
    for cat, total in y.income_by_category.items():
        w.writerow([f"Income: {INCOME_CATEGORIES.get(cat, cat)}", f"{total:.2f}"])
    w.writerow(["Total crypto income", f"{y.income_total:.2f}"])
    w.writerow(["Capital gains held over 12 months (before discount)", f"{y.gains_discountable:.2f}"])
    w.writerow(["Other capital gains", f"{y.gains_other:.2f}"])
    w.writerow(["Capital losses this year", f"{y.losses:.2f}"])
    w.writerow(["Capital losses brought forward", f"{y.losses_brought_forward:.2f}"])
    w.writerow(["Net capital gain", f"{y.net_capital_gain:.2f}"])
    w.writerow(["Capital losses carried forward", f"{y.losses_carried_forward:.2f}"])
    w.writerow([])
    w.writerow(["Income received", "", "", "", "", ""])
    w.writerow(["Date", "Category", "Asset", "Amount", "AUD value", "Reason"])
    for i in y.income:
        w.writerow(
            [
                i.date.isoformat(),
                INCOME_CATEGORIES.get(i.category, i.category),
                i.asset,
                f"{i.amount:.10g}",
                f"{i.aud_value:.2f}",
                i.reason,
            ]
        )
    w.writerow([])
    w.writerow(["Disposals"])
    w.writerow(["Date", "Asset", "Amount", "Proceeds", "Cost base", "Gain or loss", "Held over 12 months", "Acquired"])
    for d in y.disposals:
        held = (
            "yes"
            if d.parcels and all(p.discount_eligible for p in d.parcels)
            else ("part" if any(p.discount_eligible for p in d.parcels) else "no")
        )
        acquired = "; ".join(sorted({p.acquired.isoformat() for p in d.parcels}))
        w.writerow(
            [
                d.date.isoformat(),
                d.asset,
                f"{d.amount:.10g}",
                f"{d.proceeds:.2f}",
                f"{d.cost_base:.2f}",
                f"{d.gain:.2f}",
                held,
                acquired,
            ]
        )
    for warn in y.warnings:
        w.writerow([f"Check: {warn}"])
    return buf.getvalue()
