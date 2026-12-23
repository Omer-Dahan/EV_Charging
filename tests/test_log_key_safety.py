import _testenv  # noqa: F401
import logging
import unittest
from unittest import mock

import requests

from bot.services import geocoder, map_renderer

FAKE_KEY = "fake-key-0123456789abcdef"


def _failing_get(*args, **kwargs):
    url = args[0] if args else f"https://api.geoapify.com/v1/x?apiKey={FAKE_KEY}"
    resp = requests.Response()
    resp.status_code = 500
    resp.url = url
    resp.request = requests.Request("GET", url).prepare()
    raise requests.HTTPError(f"500 Server Error for url: {url}", response=resp, request=resp.request)


class KeyNotLoggedTest(unittest.TestCase):
    def _assert_clean(self, cm):
        text = "\n".join(cm.output)
        self.assertNotIn(FAKE_KEY, text)
        self.assertNotIn("apiKey=", text)
        self.assertIn("HTTPError", text)
        self.assertIn("api.geoapify.com", text)

    def test_geocoder_failure_does_not_log_key(self):
        class Sess:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def get(self, url, **kw):
                return _failing_get(f"{url}?apiKey={kw['params']['apiKey']}")

        with mock.patch.object(geocoder.requests, "Session", Sess):
            with self.assertLogs(level=logging.DEBUG) as cm:
                self.assertEqual(geocoder._geocode_geoapify_sync("tel aviv", FAKE_KEY), [])
        self._assert_clean(cm)

    def test_static_map_failure_does_not_log_key(self):
        url = f"https://maps.geoapify.com/v1/staticmap?apiKey={FAKE_KEY}&style=x"
        with mock.patch.object(map_renderer.requests, "get", _failing_get), \
                mock.patch.object(map_renderer.time, "sleep"):
            with self.assertLogs(level=logging.DEBUG) as cm:
                self.assertIsNone(map_renderer._fetch_geoapify_png(url))
        self.assertNotIn(FAKE_KEY, "\n".join(cm.output))
        self.assertNotIn("apiKey=", "\n".join(cm.output))
        self.assertIn("HTTPError", "\n".join(cm.output))


if __name__ == "__main__":
    unittest.main()
