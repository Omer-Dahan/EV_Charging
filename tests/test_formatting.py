import unittest

from bot.handlers import trip_screens
from bot.keyboards.inline import price_keyboard, trip_price_keyboard
from bot.services.formatter import format_price, format_station_card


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


if __name__ == "__main__":
    unittest.main()
