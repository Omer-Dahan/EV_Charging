import _testenv  # noqa: F401
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.services import station_search  # noqa: E402

SCHEMA = """CREATE TABLE locations (id INTEGER PRIMARY KEY, cello_id TEXT, name TEXT, address TEXT,
 city TEXT, lat REAL, lng REAL, provider_name TEXT, max_per_kwh REAL, has_tariffs INTEGER,
 status_summary TEXT, connectors TEXT, stations_count INTEGER, is_gov_official INTEGER, sources TEXT)"""


class AlongPointsIgnoresUserFiltersTests(unittest.TestCase):
    """The trip path returns the full pool; the trip planner applies and relaxes preferences itself."""

    def setUp(self):
        # rejected_ids reads the gitignored data/city_centers_cache.json; stub it so a fresh clone passes
        patcher = mock.patch.object(station_search.feed_rules, "rejected_ids", return_value=set())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "t.db")
        c = sqlite3.connect(self.db)
        c.execute(SCHEMA)
        rows = [
            (1, "Cheap", 1.0, '[{"standard":"CCS2_COMBO","maxPower":150}]'),
            (2, "Pricey", 3.0, '[{"standard":"TYPE2","maxPower":7}]'),
        ]
        for i, name, price, conn in rows:
            c.execute(
                "INSERT INTO locations (id, name, lat, lng, max_per_kwh, connectors) VALUES (?,?,?,?,?,?)",
                (i, name, 32.0 + i * 0.001, 34.8, price, conn),
            )
        c.commit()
        c.close()
        self.point = (32.0, 34.8)

    def test_along_points_returns_stations_above_max_price(self):
        per_point = station_search._find_along_points_sync(self.db, [self.point], 5.0)
        self.assertEqual({s["id"] for s in per_point[0]}, {1, 2})

    def test_nearby_with_max_price_filters_but_along_points_does_not(self):
        nearby = station_search._find_nearby_sync(
            self.db, *self.point, 5.0, max_price=2.0, return_all=True)[1]
        nearby_connector = station_search._find_nearby_sync(
            self.db, *self.point, 5.0, connector_filter="CCS2_COMBO", return_all=True)[1]
        self.assertEqual({s["id"] for s in nearby}, {1})
        self.assertEqual({s["id"] for s in nearby_connector}, {1})
        along = station_search._find_along_points_sync(self.db, [self.point], 5.0)[0]
        self.assertEqual({s["id"] for s in along}, {1, 2})

    def test_unfiltered_nearby_matches_along_points(self):
        nearby = station_search._find_nearby_sync(self.db, *self.point, 5.0, return_all=True)[1]
        along = station_search._find_along_points_sync(self.db, [self.point], 5.0)[0]
        self.assertEqual(sorted(s["id"] for s in nearby), sorted(s["id"] for s in along))


if __name__ == "__main__":
    unittest.main()
