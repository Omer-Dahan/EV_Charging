import _testenv  # noqa: F401
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "webapp"))

import coordinate_guards as cg  # noqa: E402
import export_stations  # noqa: E402

LIVE = ROOT / "data" / "ev_stations.db"


def row(id, name, address, lat, lng, sources="evm", city="חיפה"):
    return {"id": id, "name": name, "address": address, "city": city,
            "lat": lat, "lng": lng, "sources": sources}


def mate(source, address, lat, lng, city="חיפה"):
    return {"source": source, "address": address, "city": city, "lat": lat, "lng": lng}


class WaterSignalTests(unittest.TestCase):
    def test_point_in_the_sea_is_flagged(self):
        found = cg.check_rows([row(1, "at sea", "x", 32.99957, 34.96720)])
        self.assertEqual([(f["id"], f["signal"]) for f in found], [(1, "water")])
        self.assertIn("water", found[0]["reason"])

    def test_lakes_are_water_too(self):
        kinneret = row(2, "lake", "x", 32.82, 35.60)
        dead_sea = row(3, "dead sea", "x", 31.60, 35.45)
        self.assertEqual([f["id"] for f in cg.check_rows([kinneret, dead_sea])], [2, 3])

    def test_coastal_and_inland_stations_are_not_flagged(self):
        rows = [row(4, "Haifa mall", "x", 32.7897, 35.0074),
                row(5, "Tel Aviv", "x", 32.0853, 34.7818, city="תל אביב"),
                row(6, "Tiberias", "x", 32.7922, 35.5312, city="טבריה"),
                row(7, "Eilat", "x", 29.5577, 34.9519, city="אילת")]
        self.assertEqual(cg.check_rows(rows), [])


class MateSignalTests(unittest.TestCase):
    ADDR = "דרך שמחה גולן 54, חיפה"

    def test_address_mate_twelve_km_away_is_flagged(self):
        r = row(10, "Mall", self.ADDR, 32.7897, 35.0074)
        far = mate("auto_coil", self.ADDR, 32.7897, 35.1350)  # 12 km east, on land
        found = cg.check_rows([r], [far])
        self.assertEqual([(f["id"], f["signal"]) for f in found], [(10, "mate")])
        self.assertAlmostEqual(found[0]["km"], 12.0, delta=0.3)

    def test_mate_in_another_language_still_matches(self):
        r = row(11, "Mall", "Derech Simha Golan 54, Haifa, Israel", 32.7897, 35.0074)
        far = mate("data_gov", self.ADDR, 32.7897, 35.1350)
        self.assertEqual(len(cg.check_rows([r], [far])), 1)

    def test_legitimate_row_is_not_flagged(self):
        r = row(12, "Mall", self.ADDR, 32.7897, 35.0074)
        agrees = mate("auto_coil", self.ADDR, 32.7898, 35.0075)
        other_street = mate("evm", "הנביאים 54, חיפה", 32.9, 35.1)
        self.assertEqual(cg.check_rows([r], [agrees, other_street]), [])

    def test_one_agreeing_feed_outvotes_one_far_feed(self):
        r = row(13, "Mall", self.ADDR, 32.7897, 35.0074)
        mates = [mate("auto_coil", self.ADDR, 32.7898, 35.0075), mate("evm", self.ADDR, 32.7897, 35.1350)]
        self.assertEqual(cg.check_rows([r], mates), [])

    def test_row_two_sources_agree_on_is_not_judged_by_address_text(self):
        r = row(14, "Mall", self.ADDR, 32.7897, 35.0074, sources="cello,auto_coil")
        self.assertEqual(cg.check_rows([r], [mate("evm", self.ADDR, 32.7897, 35.1350)]), [])

    def test_mate_that_is_itself_in_the_sea_is_not_evidence(self):
        r = row(15, "Mall", self.ADDR, 32.7897, 35.0074)
        self.assertEqual(cg.check_rows([r], [mate("evm", self.ADDR, 32.99957, 34.9672)]), [])

    def test_bare_road_number_and_other_city_do_not_match(self):
        r = row(16, "Hotel", "כביש 90", 29.5, 34.9, city="אילת")
        far = mate("evm", "כביש 90", 33.1, 35.5, city="קצרין")
        self.assertEqual(cg.check_rows([r], [far]), [])


class BlockingTests(unittest.TestCase):
    def test_assert_clean_raises_with_row_coordinate_and_reason(self):
        with self.assertRaises(cg.CoordinateGuardError) as ctx:
            cg.assert_clean([row(20, "at sea", "x", 32.99957, 34.9672)], waivers=[])
        msg = str(ctx.exception)
        self.assertIn("id 20", msg)
        self.assertIn("32.99957", msg)
        self.assertIn("water", msg)

    def test_waiver_is_keyed_by_id_and_coordinate(self):
        bad = row(21, "pier", "x", 32.99957, 34.9672)
        waiver = [{"id": 21, "lat": 32.99957, "lng": 34.9672, "reason": "reviewed"}]
        cg.assert_clean([bad], waivers=waiver)
        moved = dict(bad, lat=33.0)
        with self.assertRaises(cg.CoordinateGuardError):
            cg.assert_clean([moved], waivers=waiver)

    def test_export_refuses_a_row_in_the_sea(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, out = Path(tmp) / "t.db", Path(tmp) / "stations.json"
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE locations (id INTEGER PRIMARY KEY, name TEXT, address TEXT,
                city TEXT, lat REAL, lng REAL, provider_name TEXT, max_per_kwh REAL, connectors TEXT,
                is_gov_official INTEGER, approx INTEGER, sources TEXT)""")
            conn.execute("INSERT INTO locations VALUES (1,'at sea','x','חיפה',32.99957,34.9672,'p',1,'[]',0,0,'evm')")
            conn.commit()
            conn.close()
            with self.assertRaises(cg.CoordinateGuardError):
                export_stations.export(str(db), str(out))
            self.assertFalse(out.exists())


def prow(id, name, lat=32.0, lng=34.8, op="Pazomat", city="חיפה"):
    return {"id": id, "name": name, "address": "", "city": city, "lat": lat, "lng": lng, "provider_name": op}


CENTERS = {"אשקלון": {"lat": 31.669, "lng": 34.571}, "תל אביב": {"lat": 32.0853, "lng": 34.7818}}


def signals(rows, signal):
    return [f["id"] for f in cg.check_patterns(rows, CENTERS) if f["signal"] == signal]


class NamePatternTests(unittest.TestCase):
    def test_same_site_same_operator_within_3km(self):
        rows = [prow(1, "פז הרכבת 2"), prow(2, "פז הרכבת 2 ", lat=32.02)]
        self.assertEqual(signals(rows, "same_site"), [2])

    def test_same_site_not_for_other_operator_or_far_away(self):
        rows = [prow(1, "פז הרכבת 2"), prow(2, "פז הרכבת 2", op="Other"), prow(3, "פז הרכבת 2", lat=32.1)]
        self.assertEqual(signals(rows, "same_site"), [])

    def test_marker_name_is_rejected(self):
        rows = [prow(1, "Autel Tests"), prow(2, "חניון לעובדים בלבד"), prow(3, "Mall Reservations")]
        self.assertEqual(signals(rows, "marker"), [1, 2, 3])

    def test_marker_ignores_ordinary_name(self):
        self.assertEqual(signals([prow(1, "פז - הרכבת 2, חיפה")], "marker"), [])

    def test_not_station_names(self):
        rows = [prow(1, "אשקלון"), prow(2, "CCS2 150kW"), prow(3, "12")]
        self.assertEqual(signals(rows, "not_station"), [1, 2, 3])

    def test_not_station_ignores_street_name_with_settlement(self):
        self.assertEqual(signals([prow(1, "הרכבת 2, אשקלון", lat=31.67, lng=34.57)], "not_station"), [])

    def test_settlement_mismatch_is_reported(self):
        self.assertEqual(signals([prow(1, "פז - הרכבת 2, אשקלון", lat=32.0853, lng=34.7818)], "settlement"), [1])

    def test_settlement_agreeing_with_coordinate_is_not(self):
        self.assertEqual(signals([prow(1, "פז - הרכבת 2, אשקלון", lat=31.67, lng=34.57)], "settlement"), [])

    def test_report_prints_counts(self):
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cg.report_patterns([prow(1, "Autel Tests")])
        self.assertIn("pattern marker: 1 of 1 rows", buf.getvalue())


class ReportOnlyPatternTests(unittest.TestCase):
    """The name patterns report; they never block an insert or the export."""

    def test_same_site_and_settlement_return_findings_without_blocking(self):
        rows = [prow(1, "פז הרכבת 2"), prow(2, "פז הרכבת 2", lat=32.02),
                prow(3, "פז - הרכבת 2, אשקלון", lat=32.0853, lng=34.7818, op="Other")]
        found = cg.check_patterns(rows, CENTERS)
        self.assertEqual({(f["id"], f["signal"]) for f in found}, {(2, "same_site"), (3, "settlement")})
        cg.assert_clean(rows, waivers=[])  # no raise: patterns are not blocking
        self.assertEqual(cg.check_rows(rows), [])

    def test_insert_plan_inserts_a_pattern_flagged_candidate_and_reports_it(self):
        import insert_candidates
        conn = sqlite3.connect(":memory:")
        conn.execute("""CREATE TABLE locations (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, address TEXT,
            city TEXT, lat REAL, lng REAL, provider_id TEXT, provider_name TEXT, sources TEXT)""")
        conn.execute("INSERT INTO locations (name, address, city, lat, lng, provider_name, sources) VALUES "
                     "('Kibbutz Ein Dor','x','',32.6556,35.4181,'SonolEvi','cello')")
        cand = {"name": "Kibbutz Ein Dor ", "all_names": ["Kibbutz Ein Dor "], "lat": 32.6580, "lng": 35.4181,
                "sources": ["paz"], "provider": "Sonol EVI", "verdict": "ACCEPT"}
        res = insert_candidates.plan(conn, [dict(cand, all_names=["Kibbutz Ein Dor Lot"], name="Kibbutz Ein Dor Lot")])
        self.assertEqual((len(res["insert"]), len(res["rejected"])), (1, 0))
        self.assertEqual([f["signal"] for _, f in res["reported"]], ["same_site"])

    def test_water_stays_a_hard_stop(self):
        with self.assertRaises(cg.CoordinateGuardError):
            cg.assert_clean([row(30, "at sea", "x", 32.99957, 34.9672)], waivers=[])


ELEVEN = ["Municipality Herzliya - Alterman Street, number 7 | Herzliya", "H. Bayer Parking Lot | Rosh Haayin",
          "Hevra Hadasha Parking  lot - Ahuzot Hahof ltd | Tel-Aviv Jaffa",
          "Yossi Banai parking lot | Ramla Municipality", "Sderot Municipality | Pamonit Parking Lot",
          "Sderot Municipality | Dog Park Parking Lot", "Petah Tikva Development Company | 12 Moshe Nakkash St",
          "Kibbutz Ein Dor", "אורים", "בני יהודה", "2834 - רמות מנשה - השדות צפוני"]


class PatternRowsHeldTests(unittest.TestCase):
    @unittest.skipUnless(LIVE.exists() and (ROOT / "webapp" / "stations.json").exists(), "local station data not present")
    def test_the_eleven_are_held_exported_and_waived(self):
        import json
        conn = sqlite3.connect(f"file:{LIVE}?mode=ro", uri=True)
        held = {n: (i, a) for i, n, a in conn.execute(
            "SELECT id, name, approx FROM locations WHERE name IN (%s)" % ",".join("?" * len(ELEVEN)), ELEVEN)}
        conn.close()
        self.assertEqual(set(held), set(ELEVEN))
        exported = json.loads((ROOT / "webapp" / "stations.json").read_text(encoding="utf-8"))
        text = json.dumps(exported, ensure_ascii=False)
        waived = {w["name"] for w in cg.load_waivers() if w.get("reason")}
        for n in ELEVEN:
            self.assertIn(n, text)
            self.assertIn(n, waived)


class CurrentTableTests(unittest.TestCase):
    @unittest.skipUnless(LIVE.exists(), "local station data not present")
    def test_current_table_has_no_unwaived_flagged_rows(self):
        conn = sqlite3.connect(f"file:{LIVE}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(
            "SELECT id, name, address, city, lat, lng, sources FROM locations")]
        found = cg.check_rows(rows, cg.read_mates(conn))
        conn.close()
        left = cg.unwaived(found, cg.load_waivers())
        self.assertEqual(left, [], cg.format_findings(left))


if __name__ == "__main__":
    unittest.main()
