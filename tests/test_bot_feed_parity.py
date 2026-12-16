import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "webapp"))

import export_stations  # noqa: E402
from bot.services import station_search  # noqa: E402

COLS = ("id, cello_id, name, address, city, lat, lng, provider_id, provider_name, max_per_kwh, "
        "has_tariffs, status_summary, connectors, stations_count, is_gov_official, approx, sources")


def make_db(path):
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE locations ({COLS})")
    rows = [
        (1, None, "Good Station", "Herzl 1", "תל אביב", 32.0, 34.8, "Yellow", "Yellow", None, 0, None, "[]", 1, 0, 0, "evm"),
        (2, None, "Autel Tests", "Herzl 2", "תל אביב", 32.0, 34.8, None, "X", None, 0, None, "[]", 1, 0, 0, "evm"),
        (3, None, "Sim Station", "Herzl 3", "תל אביב", 32.0, 34.8, "CelloSIM", "CelloSIM", None, 0, None, "[]", 1, 0, 0, "evm"),
        (4, None, "Sea Station", "Herzl 4", "תל אביב", 32.99957, 34.96720, None, "X", None, 0, None, "[]", 1, 0, 0, "evm"),
    ]
    conn.executemany(f"INSERT INTO locations VALUES ({','.join('?' * 17)})", rows)
    conn.commit()
    conn.close()


class BotFeedParityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "t.db"
        make_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nearby_serves_only_the_normal_row(self):
        res = station_search._find_nearby_sync(str(self.db), 32.0, 34.8, 200)
        self.assertEqual([s["id"] for s in res], [1])

    def test_text_search_serves_only_the_normal_row(self):
        res = station_search._search_stations_sync(str(self.db), "Station", limit=20)
        self.assertEqual([s["id"] for s in res], [1])
        self.assertEqual(station_search._search_stations_sync(str(self.db), "Autel"), [])

    def test_bot_and_feed_agree(self):
        out = Path(self.tmp.name) / "o.json"
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM locations WHERE id = 4")  # the export raises on a water row instead of dropping it
        conn.commit()
        conn.close()
        export_stations.export(self.db, out)
        feed = {s["id"] for s in json.loads(out.read_text(encoding="utf-8"))}
        bot = {s["id"] for s in station_search._find_nearby_sync(str(self.db), 32.0, 34.8, 200)}
        self.assertEqual(bot, feed)


if __name__ == "__main__":
    unittest.main()
