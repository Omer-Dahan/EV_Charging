import _testenv  # noqa: F401
import math
import unittest

from bot.handlers.admin import is_valid_israel_coord
from bot.handlers.trip_screens import render_plan
from bot.keyboards.inline import nav_urls, station_card_keyboard
from bot.services.station_search import ISRAEL_BOUNDS, haversine_km, is_in_israel


class TestHaversine(unittest.TestCase):
    def test_known_distance_tel_aviv_to_eilat(self):
        # Tel Aviv (32.0853, 34.7818) -> Eilat (29.5577, 34.9519)
        dist = haversine_km(32.0853, 34.7818, 29.5577, 34.9519)
        self.assertAlmostEqual(dist, 281.525, delta=0.001)

    def test_known_distance_tel_aviv_to_haifa(self):
        # Tel Aviv (32.0853, 34.7818) -> Haifa (32.7940, 34.9896)
        dist = haversine_km(32.0853, 34.7818, 32.7940, 34.9896)
        self.assertAlmostEqual(dist, 81.181, delta=0.001)

    def test_zero_and_symmetry(self):
        self.assertEqual(haversine_km(32.0853, 34.7818, 32.0853, 34.7818), 0.0)
        d1 = haversine_km(32.0853, 34.7818, 31.7683, 35.2137)
        d2 = haversine_km(31.7683, 35.2137, 32.0853, 34.7818)
        self.assertTrue(math.isclose(d1, d2, rel_tol=1e-12))


class TestNavUrls(unittest.TestCase):
    def test_nav_urls_exact_strings(self):
        waze, gmap = nav_urls(32.0853, 34.7818)
        self.assertEqual(waze, "https://waze.com/ul?ll=32.0853,34.7818&navigate=yes")
        self.assertEqual(gmap, "https://www.google.com/maps/dir/?api=1&destination=32.0853,34.7818")

    def test_station_card_and_trip_plan_use_exact_nav_urls(self):
        waze, gmap = nav_urls(31.0, 35.0)
        kb = station_card_keyboard(1, 0, 1, 31.0, 35.0)
        urls = [btn.url for row in kb for btn in row if hasattr(btn, "url")]
        self.assertIn(waze, urls)
        self.assertIn(gmap, urls)

        plan = {
            "total_distance_km": 200.0,
            "duration_hours": 2.2,
            "num_stops": 1,
            "stops": [{
                "segment_index": 1,
                "distance_from_origin_km": 100.0,
                "station": {"id": 1, "name": "S", "lat": 31.0, "lng": 35.0, "max_power": 150.0},
            }],
        }
        _, trip_kb = render_plan(plan, "A", "B", None)
        trip_urls = [btn.url for row in trip_kb for btn in row if hasattr(btn, "url")]
        self.assertEqual(trip_urls, [waze])


class TestIsInIsrael(unittest.TestCase):
    def test_bounds_match_app_polygon(self):
        self.assertEqual(ISRAEL_BOUNDS, (29.48, 33.35, 34.27, 35.9))

    def test_tel_aviv_inside_and_cairo_outside(self):
        self.assertTrue(is_in_israel(32.0853, 34.7818))   # Tel Aviv
        self.assertFalse(is_in_israel(30.0444, 31.2357))  # Cairo
        self.assertTrue(is_in_israel(29.48, 34.91))       # Polygon south edge (Eilat)
        self.assertTrue(is_in_israel(33.35, 35.80))       # Polygon north edge (Hermon)
        self.assertFalse(is_in_israel(33.36, 35.80))
        self.assertTrue(is_valid_israel_coord(32.0853, 34.7818))
        self.assertFalse(is_valid_israel_coord(30.0444, 31.2357))


if __name__ == "__main__":
    unittest.main()
