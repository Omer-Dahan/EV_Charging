"""Insert owner-accepted candidates that the name patterns flagged, and record a waiver for each.

The name patterns (data/coordinate_guards.py) report and never block (`locations` keeps 1000+ rows a
settlement-name rule would flag, and a same-operator second charge point in one campus or car park is
not a duplicate). The owner reviewed these rows, so each one is inserted (approx=1 when a single source
reports it) and written to data/coordinate_waivers.json, keyed by id and the rounded coordinate with a
one-line reason. A coordinate in water or contradicted by another feed is still a hard stop.

Usage: python data/insert_waived.py [waiver-candidates.json] [db]
"""
import json
import sqlite3
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DATA_DIR))

import coordinate_guards  # noqa: E402
import insert_candidates  # noqa: E402

CANDIDATES = Path.home() / "hermes-briefs" / "ev-candidates-waiver6.json"
WAIVER_REASON = ("owner-reviewed: a settlement-like name or a second charge point at the same site "
                 "is a real station, and the table already keeps rows the same rule would flag")


def main(candidates: Path = CANDIDATES, db: Path = insert_candidates.LIVE_DB) -> list:
    cands = json.loads(Path(candidates).read_text(encoding="utf-8"))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    held = [dict(r) for r in conn.execute("SELECT id, name, lat, lng, provider_name FROM locations")]
    next_id = max([h["id"] for h in held] + [0]) + 1
    rows = [insert_candidates.to_row(c, next_id + i) for i, c in enumerate(cands) if c.get("verdict") == "ACCEPT"]
    for r in rows:
        if insert_candidates.is_duplicate(r, held):
            raise SystemExit(f"identical operator and name already held: {r['name']!r}")
    hard = coordinate_guards.check_rows(rows, coordinate_guards.read_mates(conn))
    if hard:
        raise SystemExit(coordinate_guards.format_findings(hard))
    found = {}
    for f in coordinate_guards.check_patterns(held + rows):
        found.setdefault(f["id"], f)
    conn.row_factory = None
    insert_candidates.apply(conn, rows)
    ids = [r[0] for r in conn.execute("SELECT id FROM locations WHERE id >= ? ORDER BY id", (next_id,))]
    conn.close()
    waivers = coordinate_guards.load_waivers()
    for i, r in zip(ids, rows):
        f = found.get(r["id"])
        reason = f"owner-reviewed ordinary public station, name pattern [{f['signal']}] is report-only" if f else WAIVER_REASON
        waivers.append({"id": i, "name": r["name"], "lat": round(r["lat"], 4), "lng": round(r["lng"], 4),
                        "reason": reason})
    coordinate_guards.WAIVERS_PATH.write_text(
        json.dumps(waivers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"inserted {len(rows)} with ids {ids}, waivers now {len(waivers)}")
    return ids


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:3]))
