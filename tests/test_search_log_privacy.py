import _testenv  # noqa: F401
import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.handlers import location  # noqa: E402

LAT, LNG, NAME = 31.23456, 35.65432, "secret-place-xyz"


class SearchLogPrivacyTests(unittest.TestCase):
    def test_search_log_has_no_coordinates_or_place_name(self):
        session = SimpleNamespace(sort_by="distance", location_name=None)
        find = mock.AsyncMock(return_value=([{"id": 1}], [{"id": 1}, {"id": 2}]))
        with mock.patch.object(location, "get_session", return_value=session), \
             mock.patch.object(location, "get_user_settings", mock.AsyncMock(
                 return_value=SimpleNamespace(connector_filter=None, speed_filter=None, max_price=None))), \
             mock.patch.object(location, "find_nearby", find), \
             mock.patch.object(location, "record_search_event", mock.AsyncMock()), \
             self.assertLogs(location.logger, level="INFO") as cm:
            asyncio.run(location.perform_search(4242, LAT, LNG, 5, location_name=NAME))
        text = "\n".join(cm.output)
        for secret in ("31.23", "35.65", NAME, "4242"):
            self.assertNotIn(secret, text)
        self.assertIn("search", text)
        self.assertIn("results=1", text)


if __name__ == "__main__":
    unittest.main()
