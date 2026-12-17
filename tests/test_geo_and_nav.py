import math
import unittest

from bot.services.station_search import haversine_km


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


if __name__ == "__main__":
    unittest.main()
