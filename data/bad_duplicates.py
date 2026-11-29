"""Find single-source rows that duplicate a well-sourced site but sit kilometres away.

One feed sometimes carries a wrong coordinate for a site that other feeds already
hold correctly. Repairing such a row is guesswork, so the row is removed instead.

A row is a *bad duplicate* when all of these hold:
  * its only source is one feed (no comma in `sources`),
  * a row with two or more sources exists in the same city,
  * the two coordinates are more than MIN_KM apart,
  * they are the same site by address text: the normalised addresses are equal
    (and carry a number or the same operator), or they share the house number,
    the operator and a street name that matches after folding Hebrew and Latin
    spelling into one consonant skeleton (names and addresses are often in
    different languages).

Rows that share only a house number or an operator are still listed, with
action `keep`, and left alone.

Usage: python data/bad_duplicates.py [--apply]   (default is a dry run)
"""
import argparse
import difflib
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

DATA_DIR = Path(__file__).resolve().parent
LIVE_DB = DATA_DIR / "ev_stations.db"
REMOVED_PATH = DATA_DIR / "removed_stations.json"
MIN_KM = 2.0


def km(lat1, lng1, lat2, lng2) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lng2 - lng1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def n_sources(row: Dict[str, Any]) -> int:
    return len([s for s in (row.get("sources") or "").split(",") if s.strip()])


def norm_address(row: Dict[str, Any]) -> str:
    text = (row.get("address") or "").lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def house_number(row: Dict[str, Any]) -> str:
    m = re.search(r"\d+", row.get("address") or "")
    return m.group(0) if m else ""


def norm_provider(row: Dict[str, Any]) -> str:
    return re.sub(r"[^\w]", "", (row.get("provider_name") or "").lower())


_HE = {"ב": "b", "ג": "g", "ד": "d", "ה": "h", "ז": "s", "ח": "h", "ט": "t", "י": "", "כ": "k",
       "ך": "k", "ל": "l", "מ": "m", "ם": "m", "נ": "n", "ן": "n", "ס": "s", "ש": "s", "פ": "p",
       "ף": "p", "צ": "s", "ק": "k", "ר": "r", "ת": "t", "א": "", "ע": "", "ו": "b"}
_LAT = {"v": "b", "c": "k", "q": "k", "f": "p", "z": "s", "j": "g", "w": "b", "x": "ks"}
_STOP = {"street", "st", "ave", "avenue", "rd", "road", "derech", "sderot", "rehov", "blvd",
         "רחוב", "שדרות", "דרך", "שד", "israel", "ישראל"}


def street_skeleton(row: Dict[str, Any]) -> str:
    """Consonant skeleton of the street words, comparable across Hebrew and Latin."""
    text = re.sub(r"\d+", " ", (row.get("address") or "").lower())
    text = text.split(",")[0] if re.search(r"[\u0590-\u05ff]", text) and "," in text else text
    words = [w for w in re.sub(r"[^\w\s]", " ", text).split() if w not in _STOP]
    out = []
    for ch in "".join(words):
        ch = _HE.get(ch, _LAT.get(ch, ch))
        if ch and ch not in "aeiouy" and not ch.isspace():
            out.append(ch)
    return re.sub(r"(.)\1+", r"\1", "".join(out))


def same_street(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    sa, sb = street_skeleton(a), street_skeleton(b)
    return bool(sa and sb) and difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.75


def same_site_strength(a: Dict[str, Any], b: Dict[str, Any]) -> str:
    """'strong' (safe to remove), 'weak' (report only) or '' (unrelated)."""
    if (a.get("city") or "") != (b.get("city") or ""):
        return ""
    addr = norm_address(a)
    prov = norm_provider(a)
    same_prov = bool(prov) and prov == norm_provider(b)
    if addr and addr == norm_address(b) and (house_number(a) or same_prov):
        return "strong"
    num = house_number(a)
    if num and num == house_number(b):
        return "strong" if same_prov and same_street(a, b) else "weak"
    return ""


def find_bad_duplicates(rows: List[Dict[str, Any]], min_km: float = MIN_KM) -> List[Dict[str, Any]]:
    """Every single-source row with a same-site, well-sourced row more than min_km away.

    Each result has `action`: 'remove' when the match is strong and no
    well-sourced row of the same site sits within min_km (the row is then not a
    separate charge point), else 'keep'.
    """
    held = [r for r in rows if n_sources(r) >= 2 and r.get("lat") is not None]
    out = []
    for row in rows:
        if n_sources(row) != 1 or row.get("lat") is None:
            continue
        matches = []
        near = False
        for h in held:
            strength = same_site_strength(row, h)
            if not strength:
                continue
            d = km(row["lat"], row["lng"], h["lat"], h["lng"])
            if d <= min_km:
                near = near or strength == "strong"
            else:
                matches.append((strength, d, h))
        if not matches or near:
            continue
        matches.sort(key=lambda m: (m[0] != "strong", m[1]))
        strength, d, h = matches[0]
        out.append({
            "id": row["id"], "name": row["name"], "address": row["address"],
            "source": row["sources"], "lat": row["lat"], "lng": row["lng"],
            "held_id": h["id"], "held_name": h["name"], "held_sources": h["sources"],
            "held_lat": h["lat"], "held_lng": h["lng"], "km": round(d, 2),
            "match": strength,
            "action": "remove" if strength == "strong" else "keep",
            "reason": ("duplicate of a well-sourced site, coordinate disagrees by km"
                       if strength == "strong"
                       else "same house number only, street or operator differs: not proven the same site"),
        })
    return out


def read_rows(conn) -> List[Dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute("SELECT * FROM locations ORDER BY id")]


def apply_removals(db_path: str, removed_path: str, found: List[Dict[str, Any]]) -> List[int]:
    """Delete the 'remove' rows from locations and record them for rebuilds."""
    ids = [f["id"] for f in found if f["action"] == "remove"]
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    path = Path(removed_path)
    removed = json.loads(path.read_text(encoding="utf-8"))
    by_id = {f["id"]: f for f in found}
    for i in ids:
        row = dict(conn.execute("SELECT * FROM locations WHERE id=?", (i,)).fetchone())
        row.pop("approx", None)
        row["_removal_reason"] = "bad_duplicate"
        row["_kept_id"] = by_id[i]["held_id"]
        removed.append(row)
        conn.execute("DELETE FROM locations WHERE id=?", (i,))
    conn.commit()
    conn.close()
    path.write_text(json.dumps(removed, ensure_ascii=False, indent=2), encoding="utf-8")
    return ids


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    conn = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True)
    found = find_bad_duplicates(read_rows(conn))
    conn.close()
    for f in found:
        print(f"{f['action'].upper():6} id {f['id']} {f['name']!r} ({f['lat']:.5f},{f['lng']:.5f}) "
              f"vs id {f['held_id']} {f['held_name']!r} ({f['held_lat']:.5f},{f['held_lng']:.5f}) "
              f"{f['km']} km [{f['match']}] {f['reason']}")
    if args.apply:
        print("removed:", apply_removals(str(LIVE_DB), str(REMOVED_PATH), found))


if __name__ == "__main__":
    main()
