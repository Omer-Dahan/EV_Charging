import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))

import insert_candidates  # noqa: E402

SCHEMA = """CREATE TABLE locations (id INTEGER PRIMARY KEY AUTOINCREMENT, cello_id TEXT UNIQUE, name TEXT,
 address TEXT, city TEXT, lat REAL, lng REAL, provider_id TEXT, provider_name TEXT, max_per_kwh REAL,
 has_tariffs INTEGER, payment_options TEXT, facilities TEXT, status_summary TEXT, connectors TEXT,
 stations_count INTEGER, updated_at TEXT, sources TEXT, is_gov_official INTEGER, approx INTEGER NOT NULL DEFAULT 0)"""


def cand(name, lat, lng, sources, provider="Sonol EVI"):
    return {"name": name, "all_names": [name], "lat": lat, "lng": lng, "sources": sources,
            "provider": provider, "verdict": "ACCEPT"}


class InsertCandidatesTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute(SCHEMA)
        self.conn.execute("INSERT INTO locations (name, address, city, lat, lng, provider_name, sources) "
                          "VALUES ('הרצל 1, חיפה, ישראל', 'הרצל 1, חיפה, ישראל', 'חיפה', 32.80, 34.99, "
                          "'SonolEvi', 'cello')")

    def run_plan(self, *cands):
        return insert_candidates.plan(self.conn, list(cands))

    def test_operator_goes_through_the_canonical_map(self):
        res = self.run_plan(cand("ויצמן 5, כפר סבא, ישראל", 32.18, 34.91, ["cello", "paz"]))
        self.assertEqual([r["provider_name"] for r in res["insert"]], ["SonolEvi"])

    def test_single_source_is_approx_and_two_sources_are_not(self):
        res = self.run_plan(cand("ויצמן 5, כפר סבא, ישראל", 32.18, 34.91, ["cello"]),
                            cand("סוקולוב 9, הוד השרון, ישראל", 32.15, 34.89, ["cello", "paz"]))
        self.assertEqual({r["name"][:5]: r["approx"] for r in res["insert"]}, {"ויצמן": 1, "סוקול": 0})
        self.assertEqual(res["insert"][0]["sources"], "cello")

    def test_candidate_duplicating_a_held_row_is_skipped(self):
        res = self.run_plan(cand("הרצל 1 חיפה", 32.81, 34.99, ["cello", "paz"], "Sonol EVI"))
        self.assertEqual((len(res["insert"]), len(res["duplicates"])), (0, 1))

    def test_same_name_under_another_operator_is_not_a_duplicate(self):
        res = self.run_plan(cand("הרצל 1 חיפה", 32.81, 34.99, ["cello", "paz"], "Tesla"))
        self.assertEqual(len(res["insert"]), 1)

    def test_apply_writes_the_row(self):
        res = self.run_plan(cand("ויצמן 5, כפר סבא, ישראל", 32.18, 34.91, ["cello"]))
        insert_candidates.apply(self.conn, res["insert"])
        self.conn.row_factory = None
        self.assertEqual(self.conn.execute("SELECT provider_name, approx, sources, city FROM locations "
                                           "WHERE id = 2").fetchone(), ("SonolEvi", 1, "cello", "כפר סבא"))

    def test_owner_accepted_file_has_the_expected_shape(self):
        path = Path.home() / "hermes-briefs" / "ev-candidates-check-accepted.json"
        if not path.exists():
            self.skipTest("accepted-candidates file not present")
        cands = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(cands), 65)
        self.assertTrue(all(c["verdict"] == "ACCEPT" for c in cands))
        res = self.run_plan(*cands)
        self.assertEqual(len(res["insert"]) + len(res["duplicates"]) + len(res["rejected"]), 65)
        self.assertEqual(sum(1 for c in cands if len(set(c["sources"])) == 1), 51)
        self.assertTrue(all(r["approx"] == 1 for r in res["insert"] if "," not in r["sources"]))


if __name__ == "__main__":
    unittest.main()
