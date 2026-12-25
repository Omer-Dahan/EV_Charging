import _testenv  # noqa: F401
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))

import bad_duplicates as bd  # noqa: E402

LIVE = ROOT / "data" / "ev_stations.db"
SHIPPED = ROOT / "webapp" / "stations.json"


def row(id, name, address, lat, lng, sources, city="חיפה", provider="Scala Energy"):
    return {"id": id, "name": name, "address": address, "city": city, "lat": lat,
            "lng": lng, "sources": sources, "provider_name": provider}


class BadDuplicateTests(unittest.TestCase):
    def test_single_source_far_duplicate_is_detected_across_languages(self):
        rows = [
            row(1, "Grand Canyon - Haifa", "Derech Simha Golan 54, Haifa, Israel",
                32.7898, 35.0074, "cello,auto_coil,data_gov"),
            row(2, "גראנד קניון- חיפה", "דרך שמחה גולן 54, חיפה", 32.9996, 34.9672, "evm"),
        ]
        found = bd.find_bad_duplicates(rows)
        self.assertEqual([(f["id"], f["held_id"], f["action"]) for f in found], [(2, 1, "remove")])
        self.assertGreater(found[0]["km"], 2)

    def test_second_charge_point_at_same_address_metres_away_is_kept(self):
        rows = [
            row(1, "Grand Canyon - Haifa", "Derech Simha Golan 54, Haifa, Israel",
                32.7898, 35.0074, "cello,auto_coil,data_gov"),
            row(2, "Grand Canyon - Haifa (South)", "Derech Simha Golan 54, Haifa, Israel",
                32.7886, 35.0074, "evm"),
        ]
        self.assertEqual(bd.find_bad_duplicates(rows), [])

    def test_same_number_on_another_street_is_not_removed(self):
        rows = [
            row(1, "A", "Dubnov 4", 32.074, 34.783, "cello,auto_coil", city="x", provider="EvEdge"),
            row(2, "B", "Klatzkin 4", 32.117, 34.804, "cello", city="x", provider="EvEdge"),
        ]
        found = bd.find_bad_duplicates(rows)
        self.assertTrue(all(f["action"] == "keep" for f in found))

    def test_well_sourced_row_is_never_flagged(self):
        rows = [row(1, "A", "Main 1", 32.0, 34.8, "cello,data_gov"),
                row(2, "A", "Main 1", 32.5, 34.8, "cello,data_gov")]
        self.assertEqual(bd.find_bad_duplicates(rows), [])

    @unittest.skipUnless(LIVE.exists() and SHIPPED.exists(), "local station data not present")
    def test_the_two_reported_rows_are_gone(self):
        conn = sqlite3.connect(f"file:{LIVE}?mode=ro", uri=True)
        left = conn.execute("SELECT id FROM locations WHERE id IN (3283, 3284)").fetchall()
        rows = bd.read_rows(conn)
        conn.close()
        self.assertEqual(left, [])
        shipped = {s["id"] for s in json.loads(SHIPPED.read_text(encoding="utf-8"))}
        self.assertFalse(shipped & {3283, 3284})
        self.assertEqual([f for f in bd.find_bad_duplicates(rows) if f["action"] == "remove"], [])


if __name__ == "__main__":
    unittest.main()
