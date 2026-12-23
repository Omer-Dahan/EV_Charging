import _testenv  # noqa: F401
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))

import junk_rows  # noqa: E402

CENTERS = {"אשקלון": {"lat": 31.6653, "lng": 34.5650}, "תל אביב - יפו": {"lat": 32.0853, "lng": 34.7818}}
PLACE = (31.046051, 34.851612)


def row(id, name, lat=32.0, lng=34.8, city="תל אביב - יפו"):
    return {"id": id, "name": name, "city": city, "lat": lat, "lng": lng}


def signals(rows):
    return {f["id"]: f["signal"] for f in junk_rows.check_rows(rows, CENTERS)}


class JunkRowTests(unittest.TestCase):
    def test_test_and_private_names_are_excluded(self):
        rows = [row(1, "Autel Tests"), row(2, "הרצליה היילס בדיקה"), row(3, "2831 - פרטי"),
                row(4, "Private | Amdocs Israel ltd | Nazareth"), row(5, "Tesla Supercharger"),
                row(6, "פז - דיזנגוף 1")]
        self.assertEqual(signals(rows), {1: "name", 2: "name", 3: "name", 4: "name"})

    def test_two_rows_on_a_placeholder_coordinate_are_flagged(self):
        rows = [row(10, "מחסן מלאי", *PLACE), row(11, "אשדוד DC", *PLACE)]
        self.assertEqual(signals(rows), {10: "placeholder", 11: "placeholder"})

    def test_a_lone_row_on_the_placeholder_or_two_on_an_ordinary_coordinate_are_not(self):
        self.assertEqual(signals([row(12, "אחת", *PLACE)]), {})
        self.assertEqual(signals([row(13, "א", 32.1, 34.8), row(14, "ב", 32.1, 34.8)]), {})

    def test_settlement_in_name_far_from_the_coordinate_is_flagged(self):
        r = row(20, "פז - הרכבת 2, אשקלון, ישראל", 32.0949, 34.7943)
        found = junk_rows.check_rows([r], CENTERS)
        self.assertEqual([(f["id"], f["signal"]) for f in found], [(20, "settlement")])
        self.assertGreater(found[0]["km"], 15)

    def test_normal_rows_are_not_flagged(self):
        near = row(21, "פז - הרכבת 2, אשקלון", 31.67, 34.57, city="אשקלון")
        other_city_close = row(22, "קניון, אשקלון", 31.66, 34.58, city="מבקיעים")
        no_settlement = row(23, "דור אלון - משמר השרון", 32.3, 34.9, city="משמר השרון")
        self.assertEqual(signals([near, other_city_close, no_settlement]), {})


if __name__ == "__main__":
    unittest.main()
