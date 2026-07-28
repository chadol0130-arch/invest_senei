"""Daily rotating backups of the journal database.

The journal is the user's personal trading record — the one thing that must
survive a bad write, a crash mid-update, or a mistaken edit. On the first app
start of each day we snapshot ``journal.db`` into ``data/backups/`` using the
SQLite online-backup API (safe even while the DB is open / in WAL mode) and
keep the most recent ``KEEP`` copies. Any failure here is swallowed: a backup
problem must never stop the app itself.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import config

KEEP = 14  # roughly two weeks of daily snapshots
_PREFIX = "journal-"


def backup_dir() -> Path:
    return config.DATA_DIR / "backups"


def backup_db_daily() -> Path | None:
    """Snapshot the journal DB once per day. Returns the path, or None if
    skipped (no DB yet / already done today) or failed (never raises)."""
    try:
        src = Path(config.DB_PATH)
        if not src.exists():
            return None
        dst_dir = backup_dir()
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / f"{_PREFIX}{date.today().isoformat()}.db"
        if dst.exists():
            return None  # today's snapshot already taken

        with sqlite3.connect(src) as source, sqlite3.connect(dst) as target:
            source.backup(target)

        _prune(dst_dir)
        return dst
    except Exception:
        return None


def _prune(dst_dir: Path, keep: int = KEEP) -> None:
    snapshots = sorted(dst_dir.glob(f"{_PREFIX}*.db"))
    for old in snapshots[:-keep]:
        try:
            old.unlink()
        except OSError:
            pass


def list_backups() -> list[Path]:
    d = backup_dir()
    return sorted(d.glob(f"{_PREFIX}*.db")) if d.exists() else []
