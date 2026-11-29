"""Give coordinates to government-feed rows that arrive with an address and no lat/lng.

A row is resolved only from a row we already trust (one that has coordinates and is not
approximate and is not itself a bare government-feed row), matched on name plus city:
the names must be equal or one must contain the other, and the city found in the
unlocated row's name/address must equal the trusted row's city. Several candidates must
agree within AGREE_METERS. A street name alone never yields a coordinate. Rows left over
are listed by name and city and are not exported.

Usage: python data/unlocated_stations.py [db]
"""
import math
import re
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional

LIVE_DB = Path(__file__).resolve().parent / "ev_stations.db"
MIN_NAME_LEN = 6
MIN_COVERAGE = 0.6
AGREE_METERS = 150.0


def norm(s: Optional[str]) -> str:
    return re.sub(r"[^0-9a-z֐-׿]", "", (s or "").lower())


def _meters(a, b) -> float:
    dlat = (a[0] - b[0]) * 111_320
    dlng = (a[1] - b[1]) * 111_320 * math.cos(math.radians(a[0]))
    return math.hypot(dlat, dlng)


def _trusted(row) -> bool:
    sources = set((row["sources"] or "").split(","))
    return (row["lat"] is not None and row["lng"] is not None and not row["approx"]
            and sources - {"data_gov", ""} != set())


def _names_match(a: str, b: str) -> bool:
    short, long_ = sorted((a, b), key=len)
    return len(short) >= MIN_NAME_LEN and short in long_ and len(short) / len(long_) >= MIN_COVERAGE


def find_city(row, cities: List[str]) -> Optional[str]:
    """City named in the row's own city, name or address (whole words, longest first)."""
    if row["city"]:
        return row["city"]
    text = f" {row['name'] or ''} {row['address'] or ''} "
    for city in cities:
        if re.search(r"(?<![\w֐-׿])" + re.escape(city) + r"(?![\w֐-׿])", text):
            return city
    return None


def resolve(conn: sqlite3.Connection) -> Dict[str, list]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, name, address, city, lat, lng, sources, approx FROM locations").fetchall()
    trusted = [r for r in rows if _trusted(r)]
    cities = sorted({r["city"] for r in trusted if r["city"] and len(r["city"]) >= 3}, key=len, reverse=True)
    resolved, left = [], []
    for row in rows:
        if row["lat"] is not None and row["lng"] is not None:
            continue
        city = find_city(row, cities)
        name = norm(row["name"])
        cands = [t for t in trusted if city and t["city"] == city and _names_match(name, norm(t["name"]))]
        why = "no city found" if not city else "no trusted row with a matching name in the city"
        if cands:
            pts = [(c["lat"], c["lng"]) for c in cands]
            if all(_meters(pts[0], p) <= AGREE_METERS for p in pts):
                src = sorted({s for c in cands for s in c["sources"].split(",") if s != "data_gov"})
                resolved.append({"id": row["id"], "name": row["name"], "city": city, "lat": pts[0][0],
                                 "lng": pts[0][1], "source": "+".join(src), "from": cands[0]["name"]})
                continue
            why = "trusted candidates disagree on position"
        left.append({"id": row["id"], "name": row["name"], "city": city or row["city"], "why": why})
    return {"resolved": resolved, "left": left}


def apply(conn: sqlite3.Connection, resolved: list) -> None:
    conn.executemany("UPDATE locations SET lat=?, lng=? WHERE id=? AND lat IS NULL",
                     [(r["lat"], r["lng"], r["id"]) for r in resolved])
    conn.commit()


def format_report(rep: Dict[str, list]) -> str:
    r, l = rep["resolved"], rep["left"]
    out = [f"unlocated rows: {len(r) + len(l)}  resolved: {len(r)}  left: {len(l)}"]
    by_src: Dict[str, int] = {}
    for x in r:
        by_src[x["source"]] = by_src.get(x["source"], 0) + 1
    out += [f"  resolved from {s}: {n}" for s, n in sorted(by_src.items())]
    out += [f"  left: {x['name']} | {x['city'] or '-'} ({x['why']})" for x in l]
    return "\n".join(out)


def main(db: Path = LIVE_DB) -> None:
    conn = sqlite3.connect(db)
    rep = resolve(conn)
    apply(conn, rep["resolved"])
    conn.close()
    print(format_report(rep))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else LIVE_DB)
