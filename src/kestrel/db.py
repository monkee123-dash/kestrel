"""Local history of checks, in one SQLite file the user owns."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from kestrel.shield.models import Report

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    target TEXT NOT NULL,
    kind TEXT NOT NULL,
    chain_id TEXT,
    verdict TEXT NOT NULL,
    report_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS checks_created ON checks(created_at DESC);
CREATE TABLE IF NOT EXISTS watchlist (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    last_used TEXT
);
"""

MAX_TARGET_CHARS = 200  # pasted source can be long; keep the list readable


class History:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def add(self, report: Report) -> int:
        with closing(self._connect()) as db, db:
            cur = db.execute(
                "INSERT INTO checks (created_at, target, kind, chain_id, verdict, report_json) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    report.target[:MAX_TARGET_CHARS],
                    report.kind.value,
                    report.chain_id,
                    report.verdict.value,
                    report.model_dump_json(),
                ),
            )
            return int(cur.lastrowid or 0)

    def recent(self, limit: int = 25) -> list[dict[str, str | int | None]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id, created_at, target, kind, chain_id, verdict FROM checks ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get(self, check_id: int) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT report_json FROM checks WHERE id = ?", (check_id,)).fetchone()
        return str(row["report_json"]) if row else None

    def clear(self) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM checks")


class Watchlist:
    """Protocols the user is researching or using, with their own notes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def all(self) -> list[dict[str, str | None]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT slug, name, url, added_at, notes, last_used FROM watchlist ORDER BY added_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def add(self, slug: str, name: str, url: str = "") -> None:
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO watchlist (slug, name, url, added_at) VALUES (?, ?, ?, ?)",
                (slug, name, url, datetime.now(UTC).isoformat(timespec="seconds")),
            )

    def update(self, slug: str, notes: str | None = None, last_used: str | None = None) -> bool:
        with closing(self._connect()) as db, db:
            if notes is not None:
                db.execute("UPDATE watchlist SET notes = ? WHERE slug = ?", (notes, slug))
            if last_used is not None:
                db.execute("UPDATE watchlist SET last_used = ? WHERE slug = ?", (last_used or None, slug))
            return db.total_changes > 0

    def remove(self, slug: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM watchlist WHERE slug = ?", (slug,))
