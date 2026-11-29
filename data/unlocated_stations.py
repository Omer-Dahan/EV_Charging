"""Give coordinates to government-feed rows that arrive with an address and no lat/lng.

A row is resolved only from a row we already trust (one that has coordinates and is not
approximate and is not itself a bare government-feed row), matched on name plus city:
the names must be equal or one must contain the other, and the city found in the
unlocated row's name/address must equal the trusted row's city. Several candidates must
agree within AGREE_METERS. A street name alone never yields a coordinate. Rows left over
are listed by name and city and are not exported.

Rows still unlocated can be placed approximately from a geocode of their address. The
geocoding itself is a separate one-off step (`geocode`, network, one request at a time, at
least a second apart) that only fills data/unlocated_geocode_cache.json; `resolve` reads
that cache and never touches the network. A geocode is accepted only when the locality it
returns equals the settlement named by the row's name/address, and the point lies within
MAX_FROM_CENTER_KM of that settlement's centre. Accepted rows get approx=1; the others stay
without a coordinate and are reported with the reason.

Usage: python data/unlocated_stations.py [db]            place rows, print the report
       python data/unlocated_stations.py geocode [db]    fill the geocode cache (network)
"""
import json
import math
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

LIVE_DB = Path(__file__).resolve().parent / "ev_stations.db"
MIN_NAME_LEN = 6
MIN_COVERAGE = 0.6
AGREE_METERS = 150.0
MAX_FROM_CENTER_KM = 3.0
DATA_DIR = Path(__file__).resolve().parent
GEOCODE_CACHE = DATA_DIR / "unlocated_geocode_cache.json"
CENTERS = DATA_DIR / "city_centers_cache.json"
UA = "ev-charging-unlocated-geocode/1.0 (one-off offline address lookup; github.com/Omer-Dahan/EV_Charging)"
MIN_DELAY_S = 1.2
LOCALITY_KEYS = ("city", "town", "village", "municipality", "hamlet", "suburb", "city_district")
# Settlements the geocoder returns under their longer official name.
OFFICIAL_NAMES = {"תל אביב": "תל אביב יפו", "מודיעין": "מודיעין מכבים רעות", "יפו": "תל אביב יפו"}
# English spellings found in the feed's address text -> the settlement's Hebrew name.
ENGLISH_CITIES = {"sderot": "שדרות", "negba": "נגבה", "giv'atayim": "גבעתיים", "herzliya": "הרצליה",
                  "kefar sava": "כפר סבא", "safed": "צפת", "hod hasharon": "הוד השרון",
                  "qatsrin": "קצרין", "mevaseret zion": "מבשרת ציון", "ramot": "רמות",
                  "giv'at shmuel": "גבעת שמואל", "yehud-monosson": "יהוד-מונוסון",
                  "kfar yona": "כפר יונה", "kafr qara": "כפר קרע", "had nes": "חד נס"}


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


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def settlement_of(row, names: List[str]) -> Optional[str]:
    """Settlement named by the row's name or address: Hebrew whole word (longest first) or a known English form."""
    text = f" {row['name'] or ''} {row['address'] or ''} "
    for city in names:
        if re.search(r"(?<![\w֐-׿])" + re.escape(city) + r"(?![\w֐-׿])", text):
            return city
    low = text.lower()
    for eng, heb in ENGLISH_CITIES.items():
        tail = r"(?![a-z'])(?!\s+[a-z])" if eng == "sderot" else r"(?![a-z'])"  # "Sderot X" is a boulevard
        if re.search(r"(?<![a-z'])" + re.escape(eng) + tail, low):
            return heb
    return None


def queries_for(row, city: str) -> List[str]:
    """Address-based lookup first, then the row name (some feeds carry the street only there)."""
    out = []
    for base in ((row["address"] or "").strip(), (row["name"] or "").strip()):
        if base:
            q = f"{base}, ישראל" if city in base else f"{base}, {city}, ישראל"
            if q not in out:
                out.append(q)
    return out


def same_locality(found: str, city: str) -> bool:
    flat = lambda t: norm(re.sub(r"[-־–]", " ", t))
    return flat(found) == flat(city) or flat(found) == flat(OFFICIAL_NAMES.get(city, city))


def locality_of(result: dict) -> Optional[str]:
    addr = result.get("address") or {}
    for key in LOCALITY_KEYS:
        if addr.get(key):
            return addr[key]
    return None


def judge_geocode(city: str, center: Optional[dict], results) -> tuple:
    """(lat, lng, None) when the geocode is acceptable, else (None, None, reason)."""
    results = results or []
    if not results:
        return None, None, "geocoder found nothing"
    top = results[0]
    loc = locality_of(top)
    if not loc:
        return None, None, "geocoder returned no locality"
    if not same_locality(loc, city):
        return None, None, f"locality mismatch: geocoder says {loc}, row names {city}"
    lat, lng = float(top["lat"]), float(top["lon"])
    if center:
        d = _meters((lat, lng), (center["lat"], center["lng"])) / 1000
        if d > MAX_FROM_CENTER_KM:
            return None, None, f"{d:.1f} km from the centre of {city} (limit {MAX_FROM_CENTER_KM:g})"
    else:
        return None, None, f"no known centre for {city}"
    return lat, lng, None


def resolve(conn: sqlite3.Connection, cache: Optional[dict] = None, centers: Optional[dict] = None) -> Dict[str, list]:
    cache = load_json(GEOCODE_CACHE) if cache is None else cache
    centers = load_json(CENTERS) if centers is None else centers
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
        left.append({"id": row["id"], "name": row["name"], "city": city or row["city"], "why": why,
                     "row": row})
    names = sorted({c for c in list(centers) + cities if len(c) >= 3 and re.search("[א-ת]", c)},
                   key=len, reverse=True)
    placed, still = [], []
    for item in left:
        row = item.pop("row")
        town = settlement_of(row, names)
        if not town:
            item["why"] = "no settlement named in the name or address"
            still.append(item)
            continue
        item["city"] = town
        lat = lng = key = None
        why = "not geocoded yet"
        for key in queries_for(row, town):
            if key not in cache:
                continue
            lat, lng, why = judge_geocode(town, centers.get(town), cache[key])
            if not why:
                break
            if cache[key]:
                break  # a non-empty answer that failed the check is the reason; do not shop for another
        if why:
            item["why"] = why
            still.append(item)
        else:
            placed.append({"id": row["id"], "name": row["name"], "city": town, "lat": lat, "lng": lng,
                           "source": "geocode", "from": key, "approx": 1})
    return {"resolved": resolved + placed, "left": still}


def geocode(conn: sqlite3.Connection, cache_path: Path = GEOCODE_CACHE) -> int:
    """Network step: look up each still-unplaced row's address once. Sequential, rate-limited."""
    cache = load_json(cache_path)
    conn.row_factory = sqlite3.Row
    centers = load_json(CENTERS)
    rows = {r["id"]: r for r in conn.execute("SELECT id, name, address, city FROM locations WHERE lat IS NULL")}
    known = {r[0] for r in conn.execute("SELECT DISTINCT city FROM locations WHERE city IS NOT NULL")}
    names = sorted({c for c in list(centers) + list(known) if len(c) >= 3 and re.search("[א-ת]", c)},
                   key=len, reverse=True)
    last = 0.0
    done = 0

    def fetch(q: str) -> list:
        nonlocal last, done
        if q in cache:
            return cache[q]
        wait = MIN_DELAY_S - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        url = ("https://nominatim.openstreetmap.org/search?format=json&limit=1&addressdetails=1"
               "&accept-language=he&countrycodes=il&q=" + urllib.parse.quote(q))
        last = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20) as resp:
                cache[q] = json.loads(resp.read())
        except Exception as exc:  # leave it uncached so a later run retries
            print(f"  failed {q}: {exc}")
            return [None]
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        done += 1
        print(f"  [{done}] {q}")
        return cache[q]

    for r in rows.values():
        town = settlement_of(r, names)
        for q in queries_for(r, town) if town else []:
            if fetch(q):
                break
    return done


def apply(conn: sqlite3.Connection, resolved: list) -> None:
    conn.executemany("UPDATE locations SET lat=?, lng=?, approx=? WHERE id=? AND lat IS NULL",
                     [(r["lat"], r["lng"], r.get("approx", 0), r["id"]) for r in resolved])
    conn.commit()


def format_report(rep: Dict[str, list]) -> str:
    r, l = rep["resolved"], rep["left"]
    out = [f"unlocated rows: {len(r) + len(l)}  placed: {len(r)}  rejected: {len(l)}"]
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
    args = sys.argv[1:]
    if args and args[0] == "geocode":
        geocode(sqlite3.connect(Path(args[1]) if len(args) > 1 else LIVE_DB))
    else:
        main(Path(args[0]) if args else LIVE_DB)
