import _testenv  # noqa: F401
import asyncio
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.services import station_search, trip_planner  # noqa: E402

SCHEMA = """CREATE TABLE locations (id INTEGER PRIMARY KEY, cello_id TEXT, name TEXT, address TEXT,
 city TEXT, lat REAL, lng REAL, provider_name TEXT, max_per_kwh REAL, has_tariffs INTEGER,
 status_summary TEXT, connectors TEXT, stations_count INTEGER, is_gov_official INTEGER, sources TEXT)"""

# Tel Aviv -> Eilat
ORIGIN = (32.0853, 34.7818)
DEST = (29.5577, 34.9519)


async def _legacy_collect(db_path, route, from_km, to_km, reachable_limit_km,
                          min_progress_km, exclude_ids):
    """The pre-change collector: one find_nearby search per sample point."""
    tp = trip_planner
    segment_bounds = tp._segment_index_range(route, from_km, to_km, tp.TRIP_ROUTE_POOL_RADIUS_KM)
    candidates, seen = {}, set(exclude_ids)
    for sample_km in tp._leg_sample_points(from_km, to_km):
        lat, lng = tp.point_at_km(route, sample_km)
        _, nearby = await station_search.find_nearby(
            db_path, lat, lng, radius_km=tp.TRIP_ROUTE_POOL_RADIUS_KM, return_all=True)
        for station in nearby:
            sid = station.get("id")
            key = sid if sid is not None else (station.get("lat"), station.get("lng"))
            if key in seen:
                continue
            seen.add(key)
            along, off = tp.project_on_route(route, station["lat"], station["lng"], segment_bounds)
            if off > tp.TRIP_MAX_OFF_ROUTE_KM:
                continue
            if not (min_progress_km <= along <= reachable_limit_km):
                continue
            candidates[key] = {"station": station, "along_km": along, "off_route_km": off}
    return list(candidates.values())


def _summary(plan):
    return [
        (s["station"]["id"], s["segment_index"], round(s["distance_from_origin_km"], 9),
         round(s["off_route_km"], 9), s["relaxation"], s["station"]["distance_km"])
        for s in plan["stops"]
    ]


class CorridorQueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "t.db")
        rng = random.Random(7)
        c = sqlite3.connect(self.db)
        c.execute(SCHEMA)
        providers = ["A", "B", "C"]
        for i in range(1, 400):
            t = rng.random()
            lat = ORIGIN[0] + (DEST[0] - ORIGIN[0]) * t + rng.uniform(-0.06, 0.06)
            lng = ORIGIN[1] + (DEST[1] - ORIGIN[1]) * t + rng.uniform(-0.06, 0.06)
            kw = rng.choice([7, 22, 50, 150])
            conn = '[{"type":"CCS","maxPower":%d}]' % kw
            c.execute(
                "INSERT INTO locations (id,name,lat,lng,provider_name,max_per_kwh,connectors)"
                " VALUES (?,?,?,?,?,?,?)",
                (i, f"s{i}", lat, lng, rng.choice(providers), rng.choice([None, 1.2, 2.0]), conn))
        c.commit()
        c.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _plan(self, **kw):
        return asyncio.run(trip_planner.plan_trip(
            *ORIGIN, *DEST, self.db, use_routing=False, **kw))

    def test_stops_identical_to_per_point_search(self):
        cases = [
            {"battery_percent": 40.0},
            {"battery_percent": 30.0},
            {"battery_percent": 30.0, "min_power_kw": 100.0},
            {"battery_percent": 30.0, "max_price": 1.5, "allowed_providers": ["A"]},
        ]
        for kw in cases:
            new = self._plan(**kw)
            with patch.object(trip_planner, "_collect_leg_candidates", _legacy_collect):
                old = self._plan(**kw)
            self.assertTrue(new["stops"], kw)
            self.assertEqual(_summary(old), _summary(new), kw)

    def test_query_count_does_not_grow_with_sample_points(self):
        counts = {}
        for spacing in (30.0, 5.0):
            calls = []
            real = station_search._find_along_points_sync

            def counting(*a, **k):
                calls.append(1)
                return real(*a, **k)

            with patch.object(trip_planner, "TRIP_SAMPLE_SPACING_KM", spacing), \
                    patch.object(trip_planner, "TRIP_MAX_SAMPLES_PER_LEG", 200), \
                    patch.object(station_search, "_find_along_points_sync", counting):
                self._plan(battery_percent=30.0)
            counts[spacing] = len(calls)
        self.assertEqual(counts[30.0], counts[5.0])


if __name__ == "__main__":
    unittest.main()
