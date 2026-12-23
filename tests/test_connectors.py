import _testenv  # noqa: F401
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "webapp"))

import export_stations  # noqa: E402
from bot.handlers import settings as settings_handler  # noqa: E402
from bot.keyboards.inline import connector_keyboard  # noqa: E402
from bot.services.formatter import CONNECTOR_DISPLAY, _connectors_block  # noqa: E402
from bot.services.station_search import (  # noqa: E402
    CONNECTOR_NAMES,
    get_station_max_power,
    parse_connectors,
    station_matches_connector,
)


class TestConnectorsUnification(unittest.TestCase):
    def test_parse_connectors_handles_all_inputs(self):
        raw = '[{"standard": "CCS2_COMBO", "maxPower": 150}]'
        self.assertEqual(parse_connectors(raw), [{"standard": "CCS2_COMBO", "maxPower": 150}])
        self.assertEqual(parse_connectors({"connectors": raw}), [{"standard": "CCS2_COMBO", "maxPower": 150}])
        self.assertEqual(parse_connectors([{"standard": "TYPE2"}, "bad"]), [{"standard": "TYPE2"}])
        self.assertEqual(parse_connectors("not json"), [])
        self.assertEqual(parse_connectors(None), [])

    def test_canonical_spellings_match_flutter_app(self):
        self.assertEqual(CONNECTOR_NAMES, {
            "CCS2_COMBO": "CCS2",
            "TYPE2": "Type2",
            "CHADEMO": "CHAdeMO",
        })
        self.assertIn("CCS2", CONNECTOR_DISPLAY["CCS2_COMBO"])
        self.assertNotIn("DC", CONNECTOR_DISPLAY["CCS2_COMBO"])
        self.assertIn("Type2", CONNECTOR_DISPLAY["TYPE2"])
        self.assertIn("CHAdeMO", CONNECTOR_DISPLAY["CHADEMO"])

    def test_settings_and_keyboard_share_connector_table(self):
        self.assertIs(settings_handler.CONNECTOR_DISPLAY, CONNECTOR_DISPLAY)
        kb = connector_keyboard("ALL")
        texts = {btn.data.decode("utf-8").split(":")[-1]: btn.text for row in kb for btn in row if btn.data.startswith(b"filter:connector:")}
        for key, label in texts.items():
            expected = f"✅ {CONNECTOR_DISPLAY[key]}" if key == "ALL" else CONNECTOR_DISPLAY[key]
            self.assertEqual(label, expected)

    def test_formatter_and_search_use_same_parser(self):
        raw = json.dumps([
            {"standard": "CCS2_COMBO", "maxPower": 150},
            {"standard": "TYPE2", "maxPower": 22},
        ])
        self.assertEqual(get_station_max_power(raw), 150.0)
        self.assertTrue(station_matches_connector(raw, "CCS2_COMBO"))
        self.assertFalse(station_matches_connector(raw, "CHADEMO"))
        formatted = _connectors_block(raw)
        self.assertIn("CCS2 150kW", formatted)
        self.assertIn("Type2 22kW", formatted)

    def test_export_short_connectors_shape_unchanged(self):
        raw = json.dumps([
            {"standard": "CCS2_COMBO", "maxPower": 150},
            {"standard": "CCS2_COMBO", "maxPower": 50},
            {"standard": "TYPE2", "maxPower": 22},
            {"standard": "CUSTOM", "maxPower": 11},
        ])
        self.assertEqual(
            export_stations.short_connectors(raw),
            [
                {"t": "CCS2", "kw": 150},
                {"t": "Type2", "kw": 22},
                {"t": "Other", "kw": 11},
            ],
        )


if __name__ == "__main__":
    unittest.main()
