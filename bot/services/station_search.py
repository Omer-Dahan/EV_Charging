import json
import math
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Optional, Tuple, Union

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "data"))
import asyncio  # noqa: E402
import feed_rules  # noqa: E402


_site_count_cache: dict[str, tuple[int, int]] = {}


def count_located_stations(db_path: str) -> int:
    """מחזיר את מספר אתרי הטעינה בעלי קואורדינטות במאגר, עם cache לפי mtime של הקובץ."""
    if not isinstance(db_path, (str, Path)) or not os.path.exists(db_path):
        return 0
    abs_path = os.path.abspath(db_path)
    mtime_ns = os.stat(abs_path).st_mtime_ns
    cached = _site_count_cache.get(abs_path)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    with closing(sqlite3.connect(abs_path)) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM locations WHERE lat IS NOT NULL AND lng IS NOT NULL"
        ).fetchone()
        count = int(row[0]) if row else 0
    _site_count_cache[abs_path] = (mtime_ns, count)
    return count


def format_approx_site_count(db_path: str) -> str:
    """מעצב את מספר האתרים מעוגל למאה הקרובה (למשל 'כ-3,600'), או 'אלפי' אם המאגר חסר."""
    count = count_located_stations(db_path)
    if count <= 0:
        return "אלפי"
    if count < 100:
        return f"{count:,}"
    rounded = ((count + 50) // 100) * 100
    return f"כ-{rounded:,}"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return R * 2 * math.asin(math.sqrt(a))


CONNECTOR_NAMES = {
    "CCS2_COMBO": "CCS2",
    "TYPE2": "Type2",
    "CHADEMO": "CHAdeMO",
}


def parse_connectors(connectors_raw) -> list[dict]:
    """מפענח שדה מחברים (מחרוזת JSON, רשימה או dict) לרשימת מילונים תקינה."""
    if isinstance(connectors_raw, dict):
        connectors_raw = connectors_raw.get("connectors")
    if isinstance(connectors_raw, str):
        try:
            connectors = json.loads(connectors_raw or "[]")
        except (json.JSONDecodeError, TypeError):
            connectors = []
    elif isinstance(connectors_raw, list):
        connectors = connectors_raw
    else:
        connectors = []
    return [c for c in connectors if isinstance(c, dict)]


def get_station_max_power(connectors_raw) -> float:
    """מחשב מהירות מקסימלית (kW) של עמדה מתוך המחברים. מחזיר 0.0 אם אין מחברים/נתונים."""
    connectors = parse_connectors(connectors_raw)
    powers = []
    for c in connectors:
        p = c.get("maxPower")
        if p is not None:
            try:
                powers.append(float(p))
            except (ValueError, TypeError):
                pass
    return max(powers) if powers else 0.0


def station_matches_connector(connectors_raw, connector_filter: str) -> bool:
    """connector_filter: 'CCS2_COMBO' | 'TYPE2' | 'CHADEMO' | 'ALL'"""
    if connector_filter == "ALL":
        return True
    connectors = parse_connectors(connectors_raw)
    return any(c.get("standard") == connector_filter for c in connectors)


SPEED_SLOW_MAX_KW = 22.0
SPEED_FAST_MIN_KW = 50.0
SPEED_ULTRA_MIN_KW = 150.0

# (min_kw, max_kw, max_inclusive); power <= 0 (לא ידוע) לא מתאים לאף קטגוריית מהירות.
SPEED_TIERS: dict[str, tuple[float, Optional[float], bool]] = {
    "SLOW": (0.0, SPEED_SLOW_MAX_KW, True),
    "FAST": (SPEED_FAST_MIN_KW, SPEED_ULTRA_MIN_KW, False),
    "ULTRA": (SPEED_ULTRA_MIN_KW, None, False),
}


def station_matches_speed(connectors_raw, speed_filter: str) -> bool:
    """
    SLOW: 0 < max_power <= 22 (AC)
    FAST: 50 <= max_power < 150
    ULTRA: max_power >= 150
    ALL: הכל (כולל עמדות ללא נתון הספק)
    """
    if not speed_filter or speed_filter == "ALL":
        return True
    tier = SPEED_TIERS.get(speed_filter)
    if tier is None:
        return True
    max_power = get_station_max_power(connectors_raw)
    if max_power <= 0.0:
        return False
    min_kw, max_kw, max_inclusive = tier
    if max_power < min_kw:
        return False
    if max_kw is None:
        return True
    return max_power <= max_kw if max_inclusive else max_power < max_kw


# תיבת הגבול של פוליגון ישראל מאפליקציית Flutter (lib/core/utils/geo.dart: _israelOutline).
ISRAEL_LAT_MIN = 29.48
ISRAEL_LAT_MAX = 33.35
ISRAEL_LNG_MIN = 34.27
ISRAEL_LNG_MAX = 35.90
ISRAEL_BOUNDS = (ISRAEL_LAT_MIN, ISRAEL_LAT_MAX, ISRAEL_LNG_MIN, ISRAEL_LNG_MAX)


def is_in_israel(lat: float, lng: float) -> bool:
    """בדיקה שהנקודה נמצאת בגבולות ישראל (תיבת הגבול של הפוליגון)."""
    return ISRAEL_LAT_MIN <= lat <= ISRAEL_LAT_MAX and ISRAEL_LNG_MIN <= lng <= ISRAEL_LNG_MAX


def sort_stations(stations: list[dict], sort_by: str = "distance") -> list[dict]:
    """
    ממיין רשימת עמדות לפי distance או speed:
    - distance: מרחק עולה; שובר שוויון לפי מהירות יורדת.
    - speed: מהירות יורדת; שובר שוויון לפי מרחק עולה.
    """
    def _power(s: dict) -> float:
        p = s.get("max_power")
        if p is not None:
            try:
                return float(p)
            except (ValueError, TypeError):
                pass
        return get_station_max_power(s.get("connectors"))

    def _dist(s: dict) -> float:
        d = s.get("distance_km")
        if d is not None:
            try:
                return float(d)
            except (ValueError, TypeError):
                pass
        return float("inf")

    if sort_by == "speed":
        return sorted(
            stations,
            key=lambda x: (
                -_power(x),
                _dist(x),
            ),
        )
    # default: distance
    return sorted(
        stations,
        key=lambda x: (
            _dist(x),
            -_power(x),
        ),
    )


def get_smart_mix_limit(radius_km: float) -> int:
    """
    מחשב את מגבלת התוצאות (limit) לשילוב החכם לפי רדיוס החיפוש (בק"מ):
    - רדיוס <= 10 ק"מ: 15 תוצאות
    - 10 < רדיוס <= 20 ק"מ: 18 תוצאות
    - 20 < רדיוס <= 40 ק"מ: 20 תוצאות
    - רדיוס > 40 ק"מ (כולל 100 ק"מ): 25 תוצאות
    """
    if radius_km <= 10:
        return 15
    elif radius_km <= 20:
        return 18
    elif radius_km <= 40:
        return 20
    else:
        return 25


def apply_smart_mix(
    stations: list[dict],
    limit: Optional[int] = None,
    sort_by: str = "distance",
    radius_km: Optional[float] = None,
) -> list[dict]:
    """
    שילוב חכם לפי רדיוס החיפוש / limit:
    - חישוב limit לפי radius_km אם לא הועבר limit מפורש (ברירת מחדל: 15).
    - חלוקה מאוזנת: Math.ceil(limit / 2) קרובות ביותר + היתר (limit - closest) מהירות ביותר:
      * עבור limit=15 (רדיוס <= 10 ק"מ): 8 קרובות + 7 מהירות
      * עבור limit=18 (רדיוס <= 20 ק"מ): 9 קרובות + 9 מהירות
      * עבור limit=20 (רדיוס <= 40 ק"מ): 10 קרובות + 10 מהירות
      * עבור limit=25 (רדיוס > 40 ק"מ / 100 ק"מ): 13 קרובות + 12 מהירות
    - ממיין את העמדות הנבחרות לפי sort_by המבוקש.
    אם יש <= limit עמדות:
    - ממיין את כל העמדות לפי sort_by ומחזיר.
    """
    if limit is None:
        if radius_km is not None:
            limit = get_smart_mix_limit(radius_km)
        else:
            limit = 15

    if len(stations) <= limit:
        return sort_stations(stations, sort_by=sort_by)

    # 1. מיון לפי מרחק ובחירת הקרובות ביותר
    target_closest = (limit + 1) // 2
    by_distance = sort_stations(stations, sort_by="distance")
    closest_count = min(target_closest, len(by_distance))
    closest = by_distance[:closest_count]
    chosen_ids = {s.get("id") if s.get("id") is not None else id(s) for s in closest}

    # 2. היתר ממוינים לפי מהירות ובחירת המהירות ביותר
    remaining = [
        s for s in by_distance[closest_count:]
        if (s.get("id") if s.get("id") is not None else id(s)) not in chosen_ids
    ]
    by_speed = sort_stations(remaining, sort_by="speed")
    fastest_count = limit - len(closest)
    fastest = by_speed[:fastest_count]

    mixed = closest + fastest

    # 3. הגנה למקרה חריג שאין מספיק תוצאות ייחודיות
    if len(mixed) < limit:
        mixed_ids = {s.get("id") if s.get("id") is not None else id(s) for s in mixed}
        for s in by_distance:
            s_id = s.get("id") if s.get("id") is not None else id(s)
            if s_id not in mixed_ids:
                mixed.append(s)
                mixed_ids.add(s_id)
                if len(mixed) == limit:
                    break

    # 4. מיון סופי של העמדות הנבחרות לפי בחירת המשתמש
    return sort_stations(mixed, sort_by=sort_by)


def _search_box(lat: float, lng: float, radius_km: float) -> tuple[float, float, float, float]:
    lat_delta = radius_km / 111.32
    lon_delta = radius_km / (111.32 * math.cos(math.radians(lat)))
    return lat - lat_delta, lat + lat_delta, lng - lon_delta, lng + lon_delta


def _find_along_points_sync(
    db_path: str,
    points: list[tuple[float, float]],
    radius_km: float,
) -> list[list[dict]]:
    """
    One query for a whole corridor: for each point, the stations within radius_km of it
    (same rows, same order and same distance_km as _find_nearby_sync(return_all=True)
    would give for that point), from a single connection and a single scan of the union box.
    """
    if not points:
        return []
    boxes = [_search_box(lat, lng, radius_km) for lat, lng in points]
    query = """
        SELECT
            id, cello_id, name, address, city,
            lat, lng, provider_name, max_per_kwh,
            has_tariffs, connectors,
            stations_count, is_gov_official, sources
        FROM locations
        WHERE
            lat IS NOT NULL AND lng IS NOT NULL
            AND lat BETWEEN :lat_min AND :lat_max
            AND lng BETWEEN :lon_min AND :lon_max
    """
    params = {
        "lat_min": min(b[0] for b in boxes), "lat_max": max(b[1] for b in boxes),
        "lon_min": min(b[2] for b in boxes), "lon_max": max(b[3] for b in boxes),
    }
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query, params).fetchall()
        rejected = feed_rules.rejected_ids(conn)
    rows = [r for r in rows if r["id"] not in rejected]

    max_power: dict = {}
    per_point: list[list[dict]] = []
    for (lat, lng), (lat_min, lat_max, lon_min, lon_max) in zip(points, boxes):
        found = []
        for row in rows:
            if not (lat_min <= row["lat"] <= lat_max and lon_min <= row["lng"] <= lon_max):
                continue
            dist = haversine_km(lat, lng, row["lat"], row["lng"])
            if dist > radius_km:
                continue
            if row["id"] not in max_power:
                max_power[row["id"]] = get_station_max_power(parse_connectors(row["connectors"]))
            d = dict(row)
            d["distance_km"] = dist
            d["max_power"] = max_power[row["id"]]
            found.append(d)
        per_point.append(found)
    return per_point


async def find_along_points(
    db_path: str, points: list[tuple[float, float]], radius_km: float
) -> list[list[dict]]:
    """Async wrapper for _find_along_points_sync."""
    return await asyncio.to_thread(_find_along_points_sync, db_path, points, radius_km)


def _find_nearby_sync(
    db_path: str,
    user_lat: float,
    user_lng: float,
    radius_km: float,
    connector_filter: str = "ALL",
    speed_filter: str = "ALL",
    max_price: Optional[float] = None,
    limit: Optional[int] = None,
    sort_by: str = "distance",
    return_all: bool = False,
) -> Union[list[dict], Tuple[list[dict], list[dict]]]:
    lat_delta = radius_km / 111.32
    lon_delta = radius_km / (111.32 * math.cos(math.radians(user_lat)))
    lat_min = user_lat - lat_delta
    lat_max = user_lat + lat_delta
    lon_min = user_lng - lon_delta
    lon_max = user_lng + lon_delta

    query = """
        SELECT
            id, cello_id, name, address, city,
            lat, lng, provider_name, max_per_kwh,
            has_tariffs, connectors,
            stations_count, is_gov_official, sources
        FROM locations
        WHERE
            lat IS NOT NULL AND lng IS NOT NULL
            AND lat BETWEEN :lat_min AND :lat_max
            AND lng BETWEEN :lon_min AND :lon_max
            AND (:max_price IS NULL OR max_per_kwh <= :max_price)
    """
    params = {
        "lat_min": lat_min, "lat_max": lat_max,
        "lon_min": lon_min, "lon_max": lon_max,
        "max_price": max_price,
    }
    # WAL mode is set once when the DB is built/exported (webapp/export_stations.py);
    # the read path issues no mode-changing pragmas.
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query, params).fetchall()
        rejected = feed_rules.rejected_ids(conn)
    rows = [r for r in rows if r["id"] not in rejected]

    results = []
    for row in rows:
        dist = haversine_km(user_lat, user_lng, row["lat"], row["lng"])
        if dist > radius_km:
            continue
        connectors = parse_connectors(row["connectors"])
        if not station_matches_connector(connectors, connector_filter):
            continue
        if not station_matches_speed(connectors, speed_filter):
            continue
        d = dict(row)
        d["distance_km"] = dist
        d["max_power"] = get_station_max_power(connectors)
        results.append(d)

    selected = apply_smart_mix(results, limit=limit, sort_by=sort_by, radius_km=radius_km)
    if return_all:
        return selected, results
    return selected


def _get_distinct_providers_sync(db_path: str) -> list[str]:
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT DISTINCT provider_name FROM locations "
            "WHERE provider_name IS NOT NULL AND provider_name != '' "
            "ORDER BY provider_name COLLATE NOCASE"
        ).fetchall()
    return [row[0] for row in rows]


async def get_distinct_providers(db_path: str) -> list[str]:
    """רשימת שמות מפעילים ייחודיים ב-DB, למסך בחירת מפעילים מועדפים במצב נסיעה."""
    return await asyncio.to_thread(_get_distinct_providers_sync, db_path)


async def find_nearby(
    db_path: str,
    user_lat: float,
    user_lng: float,
    radius_km: float = 10.0,
    connector_filter: str = "ALL",
    speed_filter: str = "ALL",
    max_price: Optional[float] = None,
    limit: Optional[int] = None,
    sort_by: str = "distance",
    return_all: bool = False,
) -> Union[list[dict], Tuple[list[dict], list[dict]]]:
    """Async wrapper — מריץ את החיפוש ב-thread pool."""
    return await asyncio.to_thread(
        _find_nearby_sync,
        db_path, user_lat, user_lng, radius_km,
        connector_filter, speed_filter, max_price, limit, sort_by,
        return_all,
    )
