"""Blocking coordinate check for the station table. Offline, no address geocoding.

A wrong coordinate used to ship to every user and stay for months. Two signals,
both deterministic, neither needs a geocoder (so neither can inherit a geocoder's
mistakes on a coarse free-text address):

  water      the coordinate falls in water (sea, Kinneret, Dead Sea), read from
             data/water_mask.bin, a 1 bit/pixel raster committed once
             (see build_water_mask.py). A point must be about 130 m from land.
  patterns   four name-based checks (see check_patterns): same_site, marker,
             not_station, settlement. REPORT ONLY: they are printed for review and never
             block an insert or the export (only water and mate do)
  mate       a row that only ONE source vouches for, while another feed holds
             the same address (by address text, across Hebrew and Latin
             spelling) only at a coordinate more than MIN_KM away, and no feed
             holds it nearby. Rows two or more sources agree on are not judged
             by this signal: the feeds' address text is too coarse to outvote them
             (it flagged correct rows whose cello address was a generic one).

`check_rows` returns one finding per flagged row: its id, name, coordinate and
reason. `assert_clean` raises `CoordinateGuardError` listing them, unless the row
is waived in data/coordinate_waivers.json (a reviewed decision, keyed by id AND
coordinate so that changing the coordinate re-triggers the check).

Usage: python data/coordinate_guards.py [db]   (prints every flagged row; exit 1 if any is unwaived)
"""
import difflib
import json
import math
import re
import sqlite3
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DATA_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DATA_DIR))

from bad_duplicates import house_number, km, n_sources, norm_provider, street_skeleton  # noqa: E402
import junk_rows  # noqa: E402

LIVE_DB = DATA_DIR / "ev_stations.db"
MASK_PATH = DATA_DIR / "water_mask.bin"
WAIVERS_PATH = DATA_DIR / "coordinate_waivers.json"
MIN_KM = 2.0
SAME_SITE_KM = 3.0
SAME_SITE_RATIO = 0.85


class CoordinateGuardError(Exception):
    def __init__(self, findings: List[Dict[str, Any]]):
        self.findings = findings
        super().__init__(format_findings(findings))


class WaterMask:
    def __init__(self, path: Path = MASK_PATH):
        raw = Path(path).read_bytes()
        head, body = raw.split(b"\n", 1)
        self.zoom, self.x0, self.y0, self.w, self.h = (int(v) for v in head.split())
        self.bits = zlib.decompress(body)

    def _pixel(self, lat: float, lng: float):
        scale = (1 << self.zoom) * 256
        px = (lng + 180) / 360 * scale
        s = math.sin(math.radians(lat))
        py = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * scale
        return int(px) - self.x0 * 256, int(py) - self.y0 * 256

    def _bit(self, x: int, y: int) -> bool:
        i = y * self.w + x
        return bool(self.bits[i >> 3] & (0x80 >> (i & 7)))

    def is_water(self, lat: float, lng: float) -> bool:
        """True when the pixel and all 8 neighbours are water (about 130 m of margin to land)."""
        x, y = self._pixel(lat, lng)
        if not (1 <= x < self.w - 1 and 1 <= y < self.h - 1):
            return False  # outside the committed grid: not this check's call
        return all(self._bit(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))


_mask: Optional[WaterMask] = None


def water_mask() -> WaterMask:
    global _mask
    if _mask is None:
        _mask = WaterMask()
    return _mask


def _same_city(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Equal city, or a feed that omits the city but names the row's city in its address."""
    ca, cb = (a.get("city") or "").strip().lower(), (b.get("city") or "").strip().lower()
    if ca and cb:
        return ca == cb
    other = b if ca else a
    named = ca or cb
    return bool(named) and named in (other.get("address") or "").lower()


def _street_forms(row: Dict[str, Any]) -> List[str]:
    """Consonant skeletons of each comma segment that is not the city (feeds put it first or last)."""
    city = (row.get("city") or "").strip().lower()
    forms = []
    for seg in (row.get("address") or "").split(","):
        if seg.strip().lower() in (city, "israel", "ישראל"):
            continue
        sk = street_skeleton({"address": seg})
        if len(sk) >= 4:
            forms.append(sk)
    return forms


def same_address(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Same site by address text alone: same city, same house number, same street.

    A bare road number ("כביש 90") has no street name and never matches.
    """
    if not house_number(a) or house_number(a) != house_number(b) or not _same_city(a, b):
        return False
    return any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.75 for x in _street_forms(a) for y in _street_forms(b))


def check_rows(rows: Iterable[Dict[str, Any]], mates: Iterable[Dict[str, Any]] = (),
               min_km: float = MIN_KM, mask: Optional[WaterMask] = None) -> List[Dict[str, Any]]:
    """Flag rows in water, or whose address-mate in another feed sits more than min_km away.

    `mates` are per-feed rows with `source`, `address`, `city`, `lat`, `lng`.
    """
    mask = mask or water_mask()
    by_number: Dict[str, List[Dict[str, Any]]] = {}
    for m in mates:
        # a mate that is itself in water is not trusted evidence of where the site is
        if m.get("lat") is not None and house_number(m) and not mask.is_water(m["lat"], m["lng"]):
            by_number.setdefault(house_number(m), []).append(m)
    findings = []
    for row in rows:
        lat, lng = row.get("lat"), row.get("lng")
        if lat is None or lng is None:
            continue
        base = {"id": row.get("id"), "name": row.get("name"), "address": row.get("address"),
                "lat": lat, "lng": lng}
        if mask.is_water(lat, lng):
            findings.append({**base, "signal": "water", "reason": "coordinate is in water"})
            continue
        if n_sources(row) >= 2:
            continue  # two feeds already agreed on this coordinate; a third feed's address text is weaker evidence
        near, far = False, []
        for m in by_number.get(house_number(row), []):
            if not same_address(row, m):
                continue
            d = km(lat, lng, m["lat"], m["lng"])
            if d <= min_km:
                near = True
            else:
                far.append((d, m))
        if far and not near:
            d, m = min(far, key=lambda t: t[0])
            findings.append({**base, "signal": "mate", "mate_source": m.get("source"),
                             "mate_lat": m["lat"], "mate_lng": m["lng"], "km": round(d, 1),
                             "reason": f"{m.get('source')} holds the same address {d:.1f} km away "
                                       f"at ({m['lat']:.5f},{m['lng']:.5f})"})
    return findings


# ---- name patterns found by hand in a 405-candidate review (see check_patterns) ----

_MARKERS = re.compile(
    r"(?<![A-Za-z])(tests?|private|staff|employees?\s+only|reserved|reservations?|permitted)(?![A-Za-z])"
    r"|בדיקה|בדיקות|פרטי|פרטית|פרטיות|לעובדים|עובדי|למורשים|מורשים|בהזמנה|הזמנות|שמור\b",
    re.IGNORECASE)
_SPEC = re.compile(r"\b\d+(\.\d+)?\s*(kw|kwh|a|v)\b|\b(ccs2?|chademo|type\s*[12]|j1772|ac|dc)\b\s*\d*$", re.IGNORECASE)
_BUILDING = re.compile(r"^(מבנה|בניין|בנין|building|bldg)?\s*\d+[א-ת]?$", re.IGNORECASE)
_NAME_NOISE = {"ישראל", "israel", "תחנת", "טעינה", "עמדת", "חניון", "חניה", "station", "charging", "ev"}


def _name_tokens(row: Dict[str, Any]) -> List[str]:
    city = (row.get("city") or "").strip()
    text = re.sub(r"[^\w\s]", " ", (row.get("name") or "").lower())
    toks = [t for t in text.split() if t not in _NAME_NOISE and t != city.lower()]
    return toks


def _same_name(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return False
    return difflib.SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() >= SAME_SITE_RATIO


def check_patterns(rows: Iterable[Dict[str, Any]], centers: Optional[Dict[str, Any]] = None,
                   same_site_km: float = SAME_SITE_KM, max_km: float = junk_rows.MAX_KM) -> List[Dict[str, Any]]:
    """Name-based findings: same_site, marker, not_station, settlement.

    same_site     same operator, normalised name alike, within same_site_km of a row kept
                  (the lower id of the pair is kept, the later one is reported)
    marker        name carries a test, private, workplace, reservations or permitted-users marker
    not_station   the name is a settlement alone, a technical specification or a bare building number
    settlement    the name's trailing settlement is more than max_km from the coordinate
    """
    rows = list(rows)
    centers = junk_rows.load_city_centers() if centers is None else centers
    findings = []

    def add(r, signal, reason, **extra):
        findings.append({"id": r.get("id"), "name": r.get("name"), "address": r.get("address"),
                         "lat": r.get("lat"), "lng": r.get("lng"), "signal": signal, "reason": reason, **extra})

    by_op: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        name = (r.get("name") or "").strip()
        bare = re.sub(r"[,\s]*(ישראל|israel)\s*$", "", name, flags=re.IGNORECASE).strip(" ,")
        m = _MARKERS.search(name)
        if m:
            add(r, "marker", f"name carries the marker {m.group(0)!r}")
            continue
        if bare in centers or _SPEC.search(bare) or _BUILDING.match(bare):
            add(r, "not_station", "name is a settlement alone, a technical specification or a bare building number")
            continue
        if r.get("lat") is None or r.get("lng") is None:
            continue
        city = junk_rows.named_settlement(name, centers)
        if city:
            d = km(r["lat"], r["lng"], centers[city]["lat"], centers[city]["lng"])
            if d > max_km:
                add(r, "settlement", f"name carries {city!r} but the coordinate is {d:.0f} km from it", km=round(d, 1))
                continue
        op = norm_provider(r)
        if op:
            by_op.setdefault(op, []).append(r)
    for group in by_op.values():
        group.sort(key=lambda r: (r.get("id") is None, r.get("id")))
        for i, r in enumerate(group):
            for k in group[:i]:
                d = km(r["lat"], r["lng"], k["lat"], k["lng"])
                if d <= same_site_km and _same_name(r, k):
                    add(r, "same_site", f"same operator and name as id {k.get('id')}, {d:.2f} km away", km=round(d, 2))
                    break
    return findings


def load_waivers(path: Path = WAIVERS_PATH) -> List[Dict[str, Any]]:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def unwaived(findings: List[Dict[str, Any]], waivers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ok = {(w["id"], round(w["lat"], 4), round(w["lng"], 4)) for w in waivers}
    return [f for f in findings if (f["id"], round(f["lat"], 4), round(f["lng"], 4)) not in ok]


def read_mates(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    try:
        cur = conn.execute("SELECT source, address, city, lat, lng FROM stations "
                           "WHERE lat IS NOT NULL AND lng IS NOT NULL")
    except sqlite3.OperationalError:
        return []  # a database without the per-feed table: only the water signal runs
    return [dict(zip(("source", "address", "city", "lat", "lng"), r)) for r in cur]


def format_findings(findings: List[Dict[str, Any]]) -> str:
    lines = [f"{len(findings)} row(s) have a suspect coordinate:"]
    for f in findings:
        lines.append(f"  id {f['id']} {f['name']!r} ({f['lat']:.5f},{f['lng']:.5f}) "
                     f"[{f['signal']}] {f['reason']}")
    return "\n".join(lines)


def assert_clean(rows: List[Dict[str, Any]], mates: Iterable[Dict[str, Any]] = (),
                 waivers: Optional[List[Dict[str, Any]]] = None) -> None:
    left = unwaived(check_rows(rows, mates), load_waivers() if waivers is None else waivers)
    if left:
        raise CoordinateGuardError(left)


def report_patterns(rows: List[Dict[str, Any]], samples: int = 8) -> Dict[str, int]:
    """Print how many rows each name pattern catches, with samples, so false positives are judged."""
    found = check_patterns(rows)
    counts = {}
    for sig in ("same_site", "marker", "not_station", "settlement"):
        hit = [f for f in found if f["signal"] == sig]
        counts[sig] = len(hit)
        print(f"pattern {sig}: {len(hit)} of {len(rows)} rows")
        for f in hit[:samples]:
            print(f"    id {f['id']} {f['name']!r}: {f['reason']}")
    return counts


def main() -> None:
    db = sys.argv[1] if len(sys.argv) > 1 else LIVE_DB
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT id, name, address, city, lat, lng, sources, provider_name FROM locations ORDER BY id")]
    found = check_rows(rows, read_mates(conn))
    conn.close()
    report_patterns(rows)
    held = unwaived(found, load_waivers())
    print(f"{len(rows)} rows checked, {len(found)} flagged "
          f"({sum(f['signal'] == 'water' for f in found)} water, "
          f"{sum(f['signal'] == 'mate' for f in found)} mate), {len(held)} not waived")
    for f in found:
        print(("WAIVED " if f not in held else "FLAG   ") + format_findings([f]).split("\n", 1)[1].strip())
    sys.exit(1 if held else 0)


if __name__ == "__main__":
    main()
