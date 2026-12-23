import _testenv  # noqa: F401
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from bot import hosts
from bot.services import geocoder, trip_planner

ROOT = Path(__file__).resolve().parent.parent


class TestExternalHosts(unittest.TestCase):
    def test_host_constants_have_expected_values(self):
        self.assertEqual(hosts.OSRM_HOST, "https://router.project-osrm.org")
        self.assertEqual(hosts.NOMINATIM_HOST, "https://nominatim.openstreetmap.org")
        self.assertEqual(hosts.OSM_TILE_HOST, "https://tile.openstreetmap.org")
        self.assertEqual(hosts.GEOAPIFY_API_HOST, "https://api.geoapify.com")
        self.assertEqual(hosts.GEOAPIFY_MAPS_HOST, "https://maps.geoapify.com")

    def test_changing_host_changes_bot_requests(self):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"code": "NoRoute", "routes": []}
        with patch.object(hosts, "OSRM_HOST", "https://osrm.example.test"), \
             patch("bot.services.trip_planner.requests.get", return_value=mock_resp) as mock_get:
            trip_planner._fetch_osrm_route_sync(32.0, 34.8, 31.0, 35.0, 1.0)
        self.assertTrue(mock_get.call_args[0][0].startswith("https://osrm.example.test/route/v1/driving/"))

        mock_nom = MagicMock()
        mock_nom.json.return_value = []
        with patch.object(hosts, "NOMINATIM_HOST", "https://nom.example.test"), \
             patch("bot.services.geocoder.requests.get", return_value=mock_nom) as mock_get:
            geocoder._geocode_nominatim_sync("חיפה")
        self.assertEqual(mock_get.call_args[0][0], "https://nom.example.test/search")

    def test_no_hardcoded_service_hosts_outside_hosts_modules(self):
        for rel in (
            "bot/services/trip_planner.py",
            "bot/services/geocoder.py",
            "bot/services/map_renderer.py",
            "bot/services/bot_health.py",
            "webapp/trip-ui.js",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            for host in ("router.project-osrm.org", "nominatim.openstreetmap.org", "tile.openstreetmap.org", "maps.geoapify.com", "api.geoapify.com"):
                self.assertNotIn(host, src, f"{host} still hardcoded in {rel}")


if __name__ == "__main__":
    unittest.main()
