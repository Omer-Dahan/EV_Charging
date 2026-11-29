"""Insert the reviewed candidates whose name is a specification, plot, building number or landmark.

Each is added with approx=1 and identity_unconfirmed=1, so the export ships it with the `u` flag.

Usage: python data/insert_unconfirmed.py [verdicts.json] [db]
"""
import json
import sqlite3
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DATA_DIR))

import coordinate_guards  # noqa: E402
import insert_candidates  # noqa: E402

VERDICTS = Path.home() / "hermes-briefs" / "ev-candidates-review-with-provider.json"
NAMES = ("עמדת DC 40KW", "מגרש 23 / מגרש 24", "בניין 401", "Damascus Gate")


def ensure_column(conn) -> None:
    if not any(c[1] == "identity_unconfirmed" for c in conn.execute("PRAGMA table_info(locations)")):
        conn.execute("ALTER TABLE locations ADD COLUMN identity_unconfirmed INTEGER NOT NULL DEFAULT 0")


def main(verdicts: Path = VERDICTS, db: Path = insert_candidates.LIVE_DB) -> list:
    cands = [c for c in json.loads(Path(verdicts).read_text(encoding="utf-8")) if c["name"] in NAMES]
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    held = [dict(r) for r in conn.execute("SELECT id, name, lat, lng, provider_name FROM locations")]
    next_id = max(h["id"] for h in held) + 1
    rows = [insert_candidates.to_row(c, next_id + i) for i, c in enumerate(cands)]
    rows = [r for r in rows if not any(h["name"] == r["name"] and h["lat"] == r["lat"] for h in held)]
    for r in rows:
        r["approx"] = 1
    hard = coordinate_guards.check_rows(rows, coordinate_guards.read_mates(conn))
    if hard:
        raise SystemExit(coordinate_guards.format_findings(hard))
    conn.row_factory = None
    ensure_column(conn)
    insert_candidates.apply(conn, rows)
    conn.execute("UPDATE locations SET identity_unconfirmed = 1 WHERE id >= ?", (next_id,))
    conn.commit()
    conn.close()
    print(f"inserted {len(rows)}: {[r['name'] for r in rows]}")
    return rows


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:3]))
