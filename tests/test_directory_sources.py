import _testenv  # noqa: F401
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data"))

import build_db  # noqa: E402
from source_health import SourceFailure  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class ChashmalinkParseTests(unittest.TestCase):
    def test_parses_the_saved_map_page(self):
        raw = build_db.parse_chashmalink_html(fixture("chashmalink_map.html"))
        self.assertEqual(len(raw), 5)
        records, stats = build_db.normalize_chashmalink(raw)
        self.assertEqual(stats, {"private": 1, "not_operational": 1})
        self.assertEqual(len(records), 3)
        first = records[0]
        self.assertEqual(first["name"], "5019 - אגף רווחה")
        self.assertEqual(first["city"], "רמת גן")
        self.assertEqual(first["operator"], "Greems")
        self.assertAlmostEqual(first["lat"], 32.0682762)
        self.assertEqual(first["connectors"], [{"standard": "TYPE2", "powerType": "AC", "maxPower": 22.2}])
        self.assertEqual(first["count_total"], 2)
        operators = {r["operator"] for r in records}
        self.assertIn("Yellow", operators)
        self.assertIn(None, {r["city"] for r in records})  # town "$undefined"

    def test_a_page_without_stations_is_a_source_failure(self):
        with self.assertRaises(SourceFailure):
            build_db.parse_chashmalink_html("<html></html>")


class ChargingIsraelParseTests(unittest.TestCase):
    def test_parses_the_saved_map_page_and_stations_json(self):
        url = build_db.parse_charging_israel_map(fixture("charging_israel_map.html"))
        self.assertTrue(url.startswith("https://charging-israel.com/wp-content/uploads/ci-map/stations.json"))
        raw = json.loads(fixture("charging_israel_stations.json"))["stations"]
        records, stats = build_db.normalize_charging_israel(raw)
        self.assertEqual(stats, {"approx_position": 2})
        self.assertEqual([r["name"] for r in records], ["BIG Mall Eilat", "Tesla Destination Charger"])
        self.assertEqual([r["operator"] for r in records], ["ON-EV", "Tesla"])
        self.assertEqual(records[0]["city"], "אילת")
        self.assertTrue(all(r["connectors"] for r in records))


class PrivateRecordTests(unittest.TestCase):
    def test_private_and_home_records_are_rejected(self):
        self.assertTrue(build_db.is_private_record("5022 - החרטום 14 (פרטי)"))
        self.assertTrue(build_db.is_private_record("Home charger", access="private"))
        self.assertTrue(build_db.is_private_record("עמדה", access="customers"))
        self.assertTrue(build_db.is_private_record("חניה", address="בית פרטי, רחוב הגפן 3"))
        self.assertFalse(build_db.is_private_record("BIG Mall Eilat", access="public"))
        self.assertFalse(build_db.is_private_record("קניון עזריאלי"))

    def test_normalizers_drop_private_records(self):
        ci = [{"id": "osm-1", "name": "Villa", "lat": 32.1, "lng": 34.8, "access": "private",
               "op": "other", "conns": [{"t": "type2", "kw": 11, "n": 1}]}]
        records, stats = build_db.normalize_charging_israel(ci)
        self.assertEqual((records, stats), ([], {"private": 1}))
        cl = [{"id": 1, "name": "עמדה (פרטי)", "address": "הגפן 3", "town": "חיפה",
               "lat": 32.8, "lng": 35.0, "operator": "Gnrgy", "isOperational": True, "connections": []}]
        records, stats = build_db.normalize_chashmalink(cl)
        self.assertEqual((records, stats), ([], {"private": 1}))


class FoldTests(unittest.TestCase):
    def test_fold_joins_duplicates_inserts_new_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            conn = sqlite3.connect(db)
            build_db.init_db(conn)
            conn.execute(
                "INSERT INTO locations (name, address, city, lat, lng, provider_name, connectors, sources) "
                "VALUES ('קיים', 'רחוב 1', 'חיפה', 32.80000, 35.00000, 'Gnrgy', "
                "'[{\"standard\": \"CCS2_COMBO\", \"powerType\": \"DC\", \"maxPower\": 50}]', 'cello')")
            conn.commit()
            conn.close()
            records = [
                {"name": "x", "address": None, "city": "חיפה", "lat": 32.80030, "lng": 35.00010,
                 "operator": "Gnrgy", "connectors": [{"standard": "TYPE2", "powerType": "AC", "maxPower": 22}],
                 "count_total": 2},
                {"name": "חדש", "address": "הגפן 3", "city": "Haifa", "lat": 32.70000, "lng": 35.10000,
                 "operator": "Greems", "connectors": [], "count_total": 1},
            ]
            fetchers = {"chashmalink": lambda: list(records)}
            counts = Path(tmp) / "counts.json"
            with mock.patch("source_health.COUNTS_PATH", str(counts)), \
                    mock.patch.object(build_db, "load_counts", lambda: {}), \
                    mock.patch.object(build_db, "save_counts", lambda c: None), \
                    mock.patch("builtins.print"):
                first = build_db.fold_directory_sources(str(db), fetchers)
                second = build_db.fold_directory_sources(str(db), fetchers)
            self.assertEqual((first["chashmalink"]["merged"], first["chashmalink"]["new"]), (1, 1))
            self.assertEqual((second["chashmalink"]["merged"], second["chashmalink"]["new"]), (2, 0))
            conn = sqlite3.connect(db)
            rows = conn.execute("SELECT name, city, sources, connectors FROM locations ORDER BY id").fetchall()
            conn.close()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][:3], ("קיים", "חיפה", "cello,chashmalink"))
            self.assertEqual(len(json.loads(rows[0][3])), 2)
            self.assertEqual(rows[1][:3], ("חדש", "חיפה", "chashmalink"))


if __name__ == "__main__":
    unittest.main()
