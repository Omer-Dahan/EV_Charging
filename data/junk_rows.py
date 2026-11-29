"""Rows that must not reach the driver: test records, private installations,
placeholder coordinates and rows whose name contradicts their coordinate.

Nothing here moves a row to a guessed coordinate. A row that cannot be trusted is
reported with its reason and left out of the export (the database is untouched).

  name       the row's own name marks it as a test record or a private installation
  placeholder two or more rows share one identical coordinate that is a known
             placeholder (the geographic centre of the country is not a station)
  settlement the name carries a settlement (data/city_centers_cache.json) whose
             centre is more than MAX_KM from the row's coordinate

Usage: python data/junk_rows.py [db]   (prints every flagged row)
"""
import json
import math
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DATA_DIR = Path(__file__).resolve().parent
LIVE_DB = DATA_DIR / "ev_stations.db"
CITY_CENTERS_PATH = DATA_DIR / "city_centers_cache.json"

MAX_KM = 15.0
# Coordinates that are a default, not a place (lat, lng).
PLACEHOLDER_COORDS = {(31.04605, 34.85161)}  # geographic centre of Israel

_NAME_MARKERS = re.compile(
    r"(?<![A-Za-z])(tests?|private)(?![A-Za-z])|בדיקה|בדיקות|פרטי|פרטית|פרטיות",
    re.IGNORECASE,
)
_WORD = r"(?<![\w֐-׿]){}(?![\w֐-׿])"


def _haversine_km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def load_city_centers(path: Path = CITY_CENTERS_PATH) -> Dict[str, Dict[str, float]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {c: v for c, v in raw.items() if v and v.get("lat") is not None}


def junk_name_marker(name: Optional[str]) -> Optional[str]:
    """The test/private marker found in a name, or None."""
    m = _NAME_MARKERS.search(name or "")
    return m.group(0) if m else None


_TAIL_NOISE = {"ישראל", "israel"}


def named_settlement(name: Optional[str], centers: Dict[str, Any]) -> Optional[str]:
    """The settlement a name ends with, as a comma segment ("פז - הרכבת 2, אשקלון, ישראל").

    Only a trailing segment counts: a settlement word elsewhere in a name is
    usually a street, a brand or a junction ("דור אלון", "שמיר 5, ערד").
    """
    parts = [p.strip() for p in re.split(r"[,\u202b\u202c]", name or "") if p.strip()]
    while parts and parts[-1].lower() in _TAIL_NOISE:
        parts.pop()
    if len(parts) >= 2 and parts[-1] in centers:
        return parts[-1]
    return None


def check_rows(rows: Iterable[Dict[str, Any]], centers: Optional[Dict[str, Any]] = None,
               max_km: float = MAX_KM) -> List[Dict[str, Any]]:
    """One finding per untrustworthy row: id, name, coordinate, signal, reason."""
    rows = list(rows)
    centers = load_city_centers() if centers is None else centers
    at_coord = defaultdict(list)
    for r in rows:
        if r.get("lat") is not None and r.get("lng") is not None:
            at_coord[(round(r["lat"], 5), round(r["lng"], 5))].append(r)
    findings = []
    for r in rows:
        base = {"id": r.get("id"), "name": r.get("name"), "lat": r.get("lat"), "lng": r.get("lng")}
        marker = junk_name_marker(r.get("name"))
        if marker:
            findings.append({**base, "signal": "name", "reason": f"name marks a test or private row ({marker!r})"})
            continue
        if r.get("lat") is None or r.get("lng") is None:
            continue
        key = (round(r["lat"], 5), round(r["lng"], 5))
        if key in PLACEHOLDER_COORDS and len(at_coord[key]) >= 2:
            findings.append({**base, "signal": "placeholder",
                             "reason": f"{len(at_coord[key])} rows share the placeholder coordinate {key[0]},{key[1]}"})
            continue
        city = named_settlement(r.get("name"), centers)
        own = (r.get("city") or "").strip()
        # judged only when the row's own city (the coordinate's settlement) is known and differs;
        # a row filed under the same settlement name may be a namesake the gazetteer cannot tell apart
        if city and own and own != city:
            d = _haversine_km(r["lat"], r["lng"], centers[city]["lat"], centers[city]["lng"])
            if d > max_km:
                findings.append({**base, "signal": "settlement", "km": round(d, 1),
                                 "reason": f"name carries {city!r} but the coordinate is {d:.0f} km from it"})
    return findings


def format_findings(findings: List[Dict[str, Any]]) -> str:
    lines = [f"{len(findings)} row(s) left out of the export:"]
    for f in findings:
        lines.append(f"  id {f['id']} {f['name']!r} [{f['signal']}] {f['reason']}")
    return "\n".join(lines)


def main() -> None:
    db = sys.argv[1] if len(sys.argv) > 1 else LIVE_DB
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT id, name, city, lat, lng FROM locations ORDER BY id")]
    conn.close()
    print(format_findings(check_rows(rows)))


if __name__ == "__main__":
    main()
