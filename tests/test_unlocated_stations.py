import _testenv  # noqa: F401
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "webapp"))

import unlocated_stations  # noqa: E402
import export_stations  # noqa: E402

SCHEMA = """CREATE TABLE locations (id INTEGER PRIMARY KEY, cello_id TEXT, name TEXT, address TEXT,
 city TEXT, lat REAL, lng REAL, provider_id TEXT, provider_name TEXT, max_per_kwh REAL,
 has_tariffs INTEGER, payment_options TEXT, facilities TEXT, status_summary TEXT, connectors TEXT,
 stations_count INTEGER, updated_at TEXT, sources TEXT, is_gov_official INTEGER, approx INTEGER NOT NULL DEFAULT 0)"""


def make_db(path):
    c = sqlite3.connect(path)
    c.execute(SCHEMA)
    ins = "INSERT INTO locations (id,name,address,city,lat,lng,provider_id,provider_name,sources,approx) VALUES (?,?,?,?,?,?,?,?,?,0)"
    c.execute(ins, (1, "חניון העירייה", "הרצל 1", "חיפה", 32.80, 34.99, "Gnrgy", "Gnrgy", "cello,data_gov"))
    c.execute(ins, (2, "חניון העירייה חיפה", "הרצל 1", None, None, None, None, "AfconEv", "data_gov"))
    c.execute(ins, (3, "הרצל 5 רחוב ראשי", "Herzl 5", None, None, None, None, "AfconEv", "data_gov"))
    c.commit()
    return c


class UnlocatedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "t.db"
        self.conn = make_db(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_trusted_match_keeps_source_coordinate(self):
        rep = unlocated_stations.resolve(self.conn)
        self.assertEqual([r["id"] for r in rep["resolved"]], [2])
        r = rep["resolved"][0]
        self.assertEqual((r["lat"], r["lng"]), (32.80, 34.99))
        self.assertEqual(r["source"], "cello")

    def test_unresolvable_row_is_reported_and_not_exported(self):
        rep = unlocated_stations.resolve(self.conn)
        self.assertEqual([r["id"] for r in rep["left"]], [3])
        self.assertIn("הרצל 5 רחוב ראשי", unlocated_stations.format_report(rep))
        unlocated_stations.apply(self.conn, rep["resolved"])
        out = Path(self.tmp.name) / "s.json"
        export_stations.export(self.db, out)
        ids = {s["id"] for s in json.loads(out.read_text(encoding="utf-8"))}
        self.assertEqual(ids, {1, 2})

    def test_street_name_alone_never_resolves(self):
        self.conn.execute("UPDATE locations SET name='הרצל 1' WHERE id=3")
        rep = unlocated_stations.resolve(self.conn)
        self.assertNotIn(3, [r["id"] for r in rep["resolved"]])

    def test_different_city_does_not_match(self):
        self.conn.execute("UPDATE locations SET city='עכו' WHERE id=1")
        rep = unlocated_stations.resolve(self.conn)
        self.assertEqual(rep["resolved"], [])

    def _geo_db(self, name, address):
        self.conn.execute("INSERT INTO locations (id,name,address,city,lat,lng,provider_name,sources,approx)"
                          " VALUES (9,?,?,NULL,NULL,NULL,'X','data_gov',0)", (name, address))
        self.conn.commit()

    @staticmethod
    def _hit(locality, lat, lng):
        return [{"lat": str(lat), "lon": str(lng), "address": {"city": locality}}]

    def test_geocode_with_other_locality_is_rejected(self):
        self._geo_db("התעשייה 1 חיפה", "התעשייה 1")
        q = unlocated_stations.queries_for({"name": "התעשייה 1 חיפה", "address": "התעשייה 1"}, "חיפה")[0]
        centers = {"חיפה": {"lat": 32.80, "lng": 34.99}}
        rep = unlocated_stations.resolve(self.conn, {q: self._hit("עכו", 32.92, 35.07)}, centers)
        self.assertNotIn(9, [r["id"] for r in rep["resolved"]])
        why = [x["why"] for x in rep["left"] if x["id"] == 9][0]
        self.assertIn("locality mismatch", why)

    def test_accepted_geocode_is_approx_and_near_settlement(self):
        self._geo_db("התעשייה 1 חיפה", "התעשייה 1")
        q = unlocated_stations.queries_for({"name": "התעשייה 1 חיפה", "address": "התעשייה 1"}, "חיפה")[0]
        centers = {"חיפה": {"lat": 32.80, "lng": 34.99}}
        rep = unlocated_stations.resolve(self.conn, {q: self._hit("חיפה", 32.81, 34.99)}, centers)
        placed = [r for r in rep["resolved"] if r["id"] == 9][0]
        self.assertEqual(placed["approx"], 1)
        self.assertLessEqual(unlocated_stations._meters((placed["lat"], placed["lng"]), (32.80, 34.99)), 3000)
        unlocated_stations.apply(self.conn, rep["resolved"])
        self.assertEqual(self.conn.execute("SELECT approx FROM locations WHERE id=9").fetchone()[0], 1)

    def test_geocode_far_from_settlement_is_rejected(self):
        self._geo_db("התעשייה 1 חיפה", "התעשייה 1")
        q = unlocated_stations.queries_for({"name": "התעשייה 1 חיפה", "address": "התעשייה 1"}, "חיפה")[0]
        centers = {"חיפה": {"lat": 32.80, "lng": 34.99}}
        rep = unlocated_stations.resolve(self.conn, {q: self._hit("חיפה", 32.95, 34.99)}, centers)
        self.assertNotIn(9, [r["id"] for r in rep["resolved"]])

    @unittest.skipUnless((ROOT / "webapp" / "stations.json").exists(), "local station data not present")
    def test_live_export_has_no_row_without_coordinates(self):
        stations = json.loads((ROOT / "webapp" / "stations.json").read_text(encoding="utf-8"))
        self.assertTrue(all(s["lat"] is not None and s["lng"] is not None for s in stations))


if __name__ == "__main__":
    unittest.main()
