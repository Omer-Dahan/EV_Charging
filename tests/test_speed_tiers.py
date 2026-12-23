import _testenv  # noqa: F401
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from bot.handlers import settings as settings_handler
from bot.keyboards.inline import speed_keyboard
from bot.services.formatter import SPEED_DISPLAY
from bot.services.station_search import station_matches_speed

ROOT = Path(__file__).resolve().parent.parent

JS_SPEED = """
const L = require(process.argv[1]);
const powers = JSON.parse(process.argv[2]);
const tiers = ["ALL", "SLOW", "FAST", "ULTRA"];
const out = {};
for (const p of powers) {
  out[String(p)] = {};
  for (const t of tiers) {
    out[String(p)][t] = L.matchesSpeed(p, t);
  }
}
console.log(JSON.stringify(out));
"""


class TestSpeedTiers(unittest.TestCase):
    def test_unknown_power_is_not_in_any_specific_tier(self):
        for tier in ("SLOW", "FAST", "ULTRA"):
            self.assertFalse(station_matches_speed([], tier))
            self.assertFalse(station_matches_speed([{"maxPower": 0}], tier))
        self.assertTrue(station_matches_speed([], "ALL"))

    def test_boundaries_match_in_python(self):
        def tiers_for(kw):
            cn = [{"maxPower": kw}] if kw is not None else []
            return {t: station_matches_speed(cn, t) for t in ("ALL", "SLOW", "FAST", "ULTRA")}

        self.assertEqual(tiers_for(22), {"ALL": True, "SLOW": True, "FAST": False, "ULTRA": False})
        self.assertEqual(tiers_for(50), {"ALL": True, "SLOW": False, "FAST": True, "ULTRA": False})
        self.assertEqual(tiers_for(150), {"ALL": True, "SLOW": False, "FAST": False, "ULTRA": True})

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_boundaries_and_unknown_power_match_between_python_and_js(self):
        powers = [0, 11, 22, 22.1, 49.9, 50, 100, 149.9, 150, 350]
        res = subprocess.run(
            ["node", "-e", JS_SPEED, str(ROOT / "webapp" / "trip-logic.js"), json.dumps(powers)],
            capture_output=True, text=True, check=True,
        )
        js = json.loads(res.stdout)
        for p in powers:
            cn = [{"maxPower": p}] if p > 0 else []
            for tier in ("ALL", "SLOW", "FAST", "ULTRA"):
                with self.subTest(power=p, tier=tier):
                    self.assertEqual(station_matches_speed(cn, tier), js[str(p)][tier])

    def test_settings_and_keyboard_share_speed_labels(self):
        self.assertIs(settings_handler.SPEED_DISPLAY, SPEED_DISPLAY)
        kb = speed_keyboard("FAST")
        labels = {
            btn.data.decode("utf-8").split(":")[-1]: btn.text
            for row in kb for btn in row if btn.data.startswith(b"filter:speed:")
        }
        for key, label in labels.items():
            expected = f"✅ {SPEED_DISPLAY[key]}" if key == "FAST" else SPEED_DISPLAY[key]
            self.assertEqual(label, expected)


if __name__ == "__main__":
    unittest.main()
