import _testenv  # noqa: F401
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "webapp"))

import export_stations  # noqa: E402
import manual_stations  # noqa: E402
from bot.handlers.admin import _insert_manual_station_sync  # noqa: E402

SCHEMA = (
    "CREATE TABLE locations (id INTEGER PRIMARY KEY AUTOINCREMENT, cello_id TEXT UNIQUE, name TEXT, "
    "address TEXT, city TEXT, lat REAL, lng REAL, provider_id TEXT, provider_name TEXT, max_per_kwh REAL, "
    "has_tariffs INTEGER, payment_options TEXT, facilities TEXT, status_summary TEXT, connectors TEXT, "
    "stations_count INTEGER, updated_at TEXT, sources TEXT, is_gov_official INTEGER, approx INTEGER DEFAULT 0)"
)
STATION = {"name": "עמדת הוספה ידנית", "address": "דיזנגוף 50, תל אביב", "lat": 32.0745, "lng": 34.7915,
           "provider": "EV-Edge", "price": 1.5,
           "connectors": [{"standard": "TYPE2", "maxPower": 22}]}


class ManualStationSurvivalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "ev_stations.db"
        conn = sqlite3.connect(self.db)
        conn.execute(SCHEMA)
        conn.commit()
        conn.close()
        self.shipped = Path(self.tmp.name) / "shipped.db"
        shutil.copy(self.db, self.shipped)  # what git tracks

    def names(self):
        with sqlite3.connect(self.db) as c:
            return [r[0] for r in c.execute("SELECT name FROM locations")]

    def test_survives_pull_and_reaches_export(self):
        _insert_manual_station_sync(str(self.db), dict(STATION))
        self.assertIn(STATION["name"], self.names())
        shutil.copy(self.shipped, self.db)  # git pull replaces the database
        self.assertNotIn(STATION["name"], self.names())
        self.assertEqual(manual_stations.restore(self.db), 1)
        self.assertIn(STATION["name"], self.names())
        self.assertEqual(manual_stations.restore(self.db), 0)  # idempotent

    def test_export_restores_after_pull(self):
        _insert_manual_station_sync(str(self.db), dict(STATION))
        shutil.copy(self.shipped, self.db)
        out = Path(self.tmp.name) / "stations.json"
        export_stations.export(self.db, out)
        exported = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([s["n"] for s in exported], [STATION["name"]])

    def test_success_copy_matches_behaviour(self):
        src = (ROOT / "bot" / "handlers" / "admin.py").read_text(encoding="utf-8")
        self.assertNotIn("ובמפת העמדות.", src)
        self.assertIn("נשמרת גם לאחר עדכון השרת", src)
        self.assertIn("רק אחרי ייצוא", src)


if __name__ == "__main__":
    unittest.main()
