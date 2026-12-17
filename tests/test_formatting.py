import json
import shutil
import subprocess
import unittest
from pathlib import Path

from bot.handlers import trip_screens
from bot.keyboards.inline import price_keyboard, trip_price_keyboard
from bot.services.formatter import format_duration, format_price, format_station_card

ROOT = Path(__file__).resolve().parent.parent

JS_FORMAT_DURATION = """
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
const m = src.match(/function formatDuration\\(totalMinutes\\)[\\s\\S]*?\\n  \\}/);
if (!m) throw new Error("formatDuration not found");
const fn = vm.runInNewContext("(" + m[0] + ")");
const mins = JSON.parse(process.argv[2]);
console.log(JSON.stringify(mins.map((x) => fn(x))));
"""


class TestFormatPrice(unittest.TestCase):
    def test_price_1_5_0_99_and_none(self):
        self.assertEqual(format_price(1.5), 'עד 1.50 ₪ לקוט"ש')
        self.assertEqual(format_price(0.99), 'עד 0.99 ₪ לקוט"ש')
        self.assertEqual(format_price(None), "לא צוין")

    def test_price_variants_match_existing_copy(self):
        self.assertEqual(format_price(None, none_text="ללא הגבלה"), "ללא הגבלה")
        self.assertEqual(format_price(1.5, none_text="ללא הגבלה", short=True), "עד 1.50 ₪")
        self.assertEqual(format_price(1.8, with_prefix=False), '1.80 ₪ לקוט"ש')

    def test_station_card_and_keyboards_and_trip_stop(self):
        card = format_station_card({"name": "S", "max_per_kwh": 1.5}, 1.0, 1, 1, 10)
        self.assertIn('עד 1.50 ₪ לקוט"ש', card)
        card_none = format_station_card({"name": "S", "max_per_kwh": None}, 1.0, 1, 1, 10)
        self.assertIn("💰 מחיר: לא צוין", card_none)

        kb = price_keyboard(1.5)
        self.assertEqual(kb[0][0].text, "ללא הגבלה")
        self.assertEqual(kb[0][1].text, "✅ עד 1.50 ₪")
        self.assertEqual(trip_price_keyboard(2.0)[1][0].text, "✅ עד 2.00 ₪")

        plan = {
            "total_distance_km": 100.0,
            "duration_hours": 1.0,
            "num_stops": 1,
            "stops": [{
                "segment_index": 1,
                "distance_from_origin_km": 50.0,
                "station": {"id": 1, "name": "S", "lat": 32.0, "lng": 34.8, "max_power": 150.0, "max_per_kwh": 0.99},
            }],
        }
        text, _ = trip_screens.render_plan(plan, "A", "B", None)
        self.assertIn('0.99 ₪ לקוט"ש', text)


class TestFormatDuration(unittest.TestCase):
    def test_bot_duration_for_95_60_125_and_under_hour(self):
        self.assertEqual(format_duration(95 / 60), "1 שע׳ 35 דק׳")
        self.assertEqual(format_duration(60 / 60), "1 שע׳")
        self.assertEqual(format_duration(125 / 60), "2 שע׳ 5 דק׳")
        self.assertEqual(format_duration(45 / 60), "45 דק׳")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_bot_and_webapp_agree_on_95_60_125_minutes(self):
        minutes = [45, 60, 95, 125]
        res = subprocess.run(
            ["node", "-e", JS_FORMAT_DURATION, str(ROOT / "webapp" / "trip-ui.js"), json.dumps(minutes)],
            capture_output=True, text=True, check=True,
        )
        js_outputs = json.loads(res.stdout)
        for m, js_out in zip(minutes, js_outputs):
            with self.subTest(minutes=m):
                self.assertEqual(format_duration(m / 60), js_out)


if __name__ == "__main__":
    unittest.main()
