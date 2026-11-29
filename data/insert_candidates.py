"""Insert the ACCEPTed candidates of the reviewed verdict file into `locations` as new stations.

  operator   provider_name comes from provider_names.display_name (the canonical map), never
             from the raw feed string; provider_id stays empty
  sources    the candidate's source names, comma separated
  approx     1 when only one source reports the candidate (the coordinate is not corroborated)
  duplicate  skipped when a held row (or an earlier candidate) has the same operator, an equal
             normalised name and lies within DUP_KM
  guards     only a coordinate in water or contradicted by another feed (data/coordinate_guards.py
             check_rows) rejects a candidate; the same-site, marker, not-station and settlement name
             patterns are reported next to the insert and never block it

Usage: python data/insert_candidates.py [verdict.json] [db]   (inserts, prints the counts)
"""
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DATA_DIR))

import coordinate_guards  # noqa: E402
import provider_names  # noqa: E402
from bad_duplicates import km  # noqa: E402

LIVE_DB = DATA_DIR / "ev_stations.db"
VERDICTS = Path.home() / "hermes-briefs" / "ev-candidates-review-with-provider.json"
DUP_KM = 3.0


def norm(s: Optional[str]) -> str:
    s = re.sub(r"[,\s]*(ישראל|israel)\s*$", "", (s or "").strip(), flags=re.IGNORECASE)
    return re.sub(r"[^0-9a-z֐-׿]", "", s.lower())


def names_of(c: Dict[str, Any]) -> List[str]:
    return [n for n in (c.get("all_names") or [c.get("name")]) if n]


def city_of(name: str) -> Optional[str]:
    """The settlement of an address-shaped name ("street 2, city, ישראל"); None for any other shape."""
    parts = [p.strip() for p in name.split(",")]
    if parts and parts[-1] in ("ישראל", "Israel"):
        parts = parts[:-1]
    return parts[-1] if len(parts) >= 2 and parts[-1] else None


def to_row(c: Dict[str, Any], row_id: int) -> Dict[str, Any]:
    name = names_of(c)[0]
    sources = list(dict.fromkeys(c["sources"]))
    return {"id": row_id, "name": name, "address": name, "city": city_of(name),
            "lat": c["lat"], "lng": c["lng"], "provider_id": None,
            "provider_name": provider_names.display_name(None, c.get("provider")),
            "sources": ",".join(sources), "approx": 1 if len(sources) == 1 else 0,
            "norm_names": {norm(n) for n in names_of(c)}}


def is_duplicate(row: Dict[str, Any], held: List[Dict[str, Any]]) -> bool:
    op = coordinate_guards.norm_provider(row)
    for h in held:
        if (h["lat"] is None or h["lng"] is None or coordinate_guards.norm_provider(h) != op
                or norm(h["name"]) not in row["norm_names"]):
            continue
        if km(row["lat"], row["lng"], h["lat"], h["lng"]) <= DUP_KM:
            return True
    return False


def plan(conn: sqlite3.Connection, candidates: List[Dict[str, Any]]) -> Dict[str, list]:
    """Sort the ACCEPTed candidates into insert / duplicate / rejected (by the coordinate guards)."""
    conn.row_factory = sqlite3.Row
    held = [dict(r) for r in conn.execute(
        "SELECT id, name, address, city, lat, lng, sources, provider_name FROM locations")]
    mates = coordinate_guards.read_mates(conn)
    next_id = max([h["id"] for h in held] + [0]) + 1
    keep, dups = [], []
    pool = list(held)
    for c in candidates:
        if c.get("verdict") != "ACCEPT":
            continue
        row = to_row(c, next_id + len(keep))
        if is_duplicate(row, pool):
            dups.append(row)
            continue
        keep.append(row)
        pool.append(row)
    ids = {r["id"]: r for r in keep}
    flagged = {f["id"]: f for f in coordinate_guards.check_rows(keep, mates)}
    reported = [(ids[f["id"]], f) for f in coordinate_guards.check_patterns(held + keep) if f["id"] in ids]
    insert = [r for r in keep if r["id"] not in flagged]
    rejected = [(ids[i], f) for i, f in flagged.items()]
    return {"insert": insert, "duplicates": dups, "rejected": rejected, "reported": reported}


def apply(conn: sqlite3.Connection, rows: List[Dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    conn.executemany(
        "INSERT INTO locations (name, address, city, lat, lng, provider_id, provider_name, connectors, "
        "stations_count, updated_at, sources, is_gov_official, approx) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["name"], r["address"], r["city"], r["lat"], r["lng"], None, r["provider_name"], "[]", 1,
          now, r["sources"], 0, r["approx"]) for r in rows])
    conn.commit()


def main(verdicts: Path = VERDICTS, db: Path = LIVE_DB) -> Dict[str, list]:
    candidates = json.loads(Path(verdicts).read_text(encoding="utf-8"))
    conn = sqlite3.connect(db)
    result = plan(conn, candidates)
    conn.row_factory = None
    apply(conn, result["insert"])
    conn.close()
    print(f"inserted {len(result['insert'])}, skipped as duplicates {len(result['duplicates'])}, "
          f"rejected by coordinate guards {len(result['rejected'])}, "
          f"reported by name patterns {len(result['reported'])}")
    for r in result["duplicates"]:
        print(f"  duplicate: {r['name']!r} [{r['provider_name']}]")
    for r, f in result["rejected"]:
        print(f"  rejected: {r['name']!r} [{f['signal']}] {f['reason']}")
    for r, f in result["reported"]:
        print(f"  reported: {r['name']!r} [{f['signal']}] {f['reason']}")
    return result


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:3]))
