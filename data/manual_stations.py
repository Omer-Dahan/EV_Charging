"""Stations added by hand through the bot's admin wizard.

The station database is tracked by git and replaced by `git pull`, so a row
inserted straight into it is lost on the next pull or checkout. Every wizard
insert is therefore also appended to a ledger (data/manual_stations.json, not
tracked by git). `restore()` re-inserts ledger rows that the database lacks; it
runs at bot start and before the WebApp export, so a manual station survives a
pull and reaches webapp/stations.json.
"""
import json
import sqlite3
from pathlib import Path

LEDGER_NAME = "manual_stations.json"

COLUMNS = (
    "cello_id", "name", "address", "city", "lat", "lng",
    "provider_id", "provider_name", "max_per_kwh", "has_tariffs",
    "payment_options", "facilities", "status_summary", "connectors",
    "stations_count", "updated_at", "sources", "is_gov_official",
)

INSERT_SQL = "INSERT INTO locations ({}) VALUES ({})".format(
    ", ".join(COLUMNS), ", ".join(":" + c for c in COLUMNS)
)


def ledger_path(db_path) -> Path:
    return Path(db_path).resolve().parent / LEDGER_NAME


def _read(path: Path) -> list:
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return rows if isinstance(rows, list) else []


def record(db_path, params: dict) -> None:
    """Append one inserted row to the ledger (replacing the same cello_id)."""
    path = ledger_path(db_path)
    rows = [r for r in _read(path) if r.get("cello_id") != params["cello_id"]]
    rows.append({c: params.get(c) for c in COLUMNS})
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def restore(db_path) -> int:
    """Re-insert ledger rows missing from the database. Returns how many."""
    rows = _read(ledger_path(db_path))
    if not rows:
        return 0
    added = 0
    with sqlite3.connect(db_path) as conn:
        have = {r[0] for r in conn.execute("SELECT cello_id FROM locations")}
        for row in rows:
            if row.get("cello_id") in have:
                continue
            conn.execute(INSERT_SQL, {c: row.get(c) for c in COLUMNS})
            added += 1
    return added
