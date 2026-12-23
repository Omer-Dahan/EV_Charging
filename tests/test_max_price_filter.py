import _testenv  # noqa: F401
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.services import station_search  # noqa: E402

SCHEMA = """CREATE TABLE locations (id INTEGER PRIMARY KEY, cello_id TEXT, name TEXT, address TEXT,
 city TEXT, lat REAL, lng REAL, provider_name TEXT, max_per_kwh REAL, has_tariffs INTEGER,
 status_summary TEXT, connectors TEXT, stations_count INTEGER, is_gov_official INTEGER, sources TEXT)"""


class MaxPriceFilterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "t.db")
        c = sqlite3.connect(self.db)
        c.execute(SCHEMA)
        ins = "INSERT INTO locations (id,name,lat,lng,max_per_kwh,connectors) VALUES (?,?,?,?,?,'[]')"
        c.execute(ins, (1, "cheap", 32.0800, 34.7800, 1.2))
        c.execute(ins, (2, "pricey", 32.0801, 34.7801, 2.0))
        c.execute(ins, (3, "no price", 32.0802, 34.7802, None))
        c.commit()
        c.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _ids(self, max_price):
        res = station_search._find_nearby_sync(self.db, 32.08, 34.78, 5.0, max_price=max_price)
        return {r["id"] for r in res}

    def test_unpriced_station_absent_when_max_price_set(self):
        self.assertEqual(self._ids(1.5), {1})

    def test_unpriced_station_present_without_max_price(self):
        self.assertEqual(self._ids(None), {1, 2, 3})

    def test_search_closes_sqlite_connection(self):
        closed = []
        real_connect = sqlite3.connect

        class _TrackedConnection(sqlite3.Connection):
            def close(self):
                closed.append(True)
                super().close()

        def tracked_connect(*args, **kwargs):
            kwargs.setdefault("factory", _TrackedConnection)
            return real_connect(*args, **kwargs)

        with patch.object(station_search.sqlite3, "connect", side_effect=tracked_connect):
            res = station_search._find_nearby_sync(self.db, 32.08, 34.78, 5.0)
            providers = station_search._get_distinct_providers_sync(self.db)

        self.assertEqual(len(res), 3)
        self.assertEqual(providers, [])
        self.assertEqual(len(closed), 2)

    def test_search_does_not_issue_journal_mode_pragma(self):
        executed = []
        real_connect = sqlite3.connect

        class _SqlRecordingConnection(sqlite3.Connection):
            def execute(self, sql, *args, **kwargs):
                executed.append(sql)
                return super().execute(sql, *args, **kwargs)

        def tracked_connect(*args, **kwargs):
            kwargs.setdefault("factory", _SqlRecordingConnection)
            return real_connect(*args, **kwargs)

        with patch.object(station_search.sqlite3, "connect", side_effect=tracked_connect):
            station_search._find_nearby_sync(self.db, 32.08, 34.78, 5.0)
            station_search._get_distinct_providers_sync(self.db)

        self.assertFalse(any("journal_mode" in sql.lower() for sql in executed), executed)


if __name__ == "__main__":
    unittest.main()
