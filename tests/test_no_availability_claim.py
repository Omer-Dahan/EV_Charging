import _testenv  # noqa: F401
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))

from bot.handlers.admin import _insert_manual_station_sync  # noqa: E402
from bot.services.formatter import format_station_card  # noqa: E402

SCHEMA = (
    "CREATE TABLE locations (id INTEGER PRIMARY KEY AUTOINCREMENT, cello_id TEXT UNIQUE, name TEXT, "
    "address TEXT, city TEXT, lat REAL, lng REAL, provider_id TEXT, provider_name TEXT, max_per_kwh REAL, "
    "has_tariffs INTEGER, payment_options TEXT, facilities TEXT, status_summary TEXT, connectors TEXT, "
    "stations_count INTEGER, updated_at TEXT, sources TEXT, is_gov_official INTEGER, approx INTEGER DEFAULT 0)"
)


class NoAvailabilityClaimTests(unittest.TestCase):
    def test_card_has_no_availability_wording(self):
        station = {
            "name": "עמדה", "address": "הרצל 1", "city": "חיפה", "provider_name": "EV-Edge",
            "max_per_kwh": 1.5, "is_gov_official": 0,
            "connectors": json.dumps([{"standard": "TYPE2", "maxPower": 22}]),
            "status_summary": json.dumps({"AVAILABLE": 2, "BUSY": 1, "INACTIVE": 0}),
        }
        card = format_station_card(station, 1.2, 1, 3, 10)
        for word in ("פנויות", "תפוסות", 'סה"כ', "🟢", "🔴"):
            self.assertNotIn(word, card)
        self.assertIn("עמדה", card)
        self.assertIn("22kW", card)

    def test_admin_insert_writes_no_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ev_stations.db"
            conn = sqlite3.connect(db)
            conn.execute(SCHEMA)
            conn.commit()
            conn.close()
            _insert_manual_station_sync(str(db), {
                "name": "ידנית", "address": "דיזנגוף 50, תל אביב", "lat": 32.0745, "lng": 34.7915,
                "provider": "EV-Edge", "price": 1.5,
                "connectors": [{"standard": "TYPE2", "maxPower": 22}],
            })
            row = sqlite3.connect(db).execute("SELECT status_summary FROM locations").fetchone()
            self.assertIsNone(row[0])
            ledger = json.loads((Path(tmp) / "manual_stations.json").read_text(encoding="utf-8"))
            self.assertNotIn("status_summary", ledger[0])


if __name__ == "__main__":
    unittest.main()
