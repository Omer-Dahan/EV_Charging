import _testenv  # noqa: F401
import unittest

from bot.handlers.admin import admin_location_keyboard
from bot.keyboards.inline import (
    geocode_selection_keyboard,
    price_keyboard,
    trip_geocode_selection_keyboard,
    trip_price_keyboard,
)
from bot.keyboards.reply import location_request_keyboard


class TestKeyboardPairs(unittest.TestCase):
    def test_geocode_keyboard_pair(self):
        candidates = [
            {"lat": 32.0853, "lng": 34.7818, "name": "תל אביב-יפו"},
            {"lat": 31.7683, "lng": 35.2137, "name": "א" * 50},
        ]
        geo_kb = geocode_selection_keyboard(candidates)
        trip_kb = trip_geocode_selection_keyboard(candidates)

        self.assertEqual(
            [[(b.text, b.data) for b in row] for row in geo_kb],
            [
                [("📍 תל אביב-יפו", b"geo:0:32.08530:34.78180")],
                [(f"📍 {'א' * 37}...", b"geo:1:31.76830:35.21370")],
                [("❌ ביטול", b"nav:new_search")],
            ],
        )
        self.assertEqual(
            [[(b.text, b.data) for b in row] for row in trip_kb],
            [
                [("📍 תל אביב-יפו", b"tripgeo:0:32.08530:34.78180")],
                [(f"📍 {'א' * 37}...", b"tripgeo:1:31.76830:35.21370")],
                [("❌ ביטול", b"trip:cancel")],
            ],
        )

    def test_price_keyboard_pair(self):
        regular = price_keyboard(1.5)
        trip = trip_price_keyboard(None)

        self.assertEqual(
            [[(b.text, b.data) for b in row] for row in regular],
            [
                [("ללא הגבלה", b"filter:price:NONE"), ("✅ עד 1.50 ₪", b"filter:price:1.5")],
                [("עד 2.00 ₪", b"filter:price:2.0"), ("עד 2.50 ₪", b"filter:price:2.5")],
                [("↩️ חזרה", b"settings:main")],
            ],
        )
        self.assertEqual(
            [[(b.text, b.data) for b in row] for row in trip],
            [
                [("✅ ללא הגבלה", b"filter:tripprice:NONE"), ("עד 1.50 ₪", b"filter:tripprice:1.5")],
                [("עד 2.00 ₪", b"filter:tripprice:2.0"), ("עד 2.50 ₪", b"filter:tripprice:2.5")],
                [("↩️ חזרה", b"settings:trip")],
            ],
        )

    def test_location_reply_keyboard_pair(self):
        user_kb = location_request_keyboard()
        admin_kb = admin_location_keyboard()

        self.assertEqual(len(user_kb), 2)
        self.assertEqual(user_kb[0][0].button.text, "📍 שתף מיקום נוכחי")
        self.assertEqual(user_kb[1][0].button.text, "❌ ביטול")
        self.assertEqual(len(admin_kb), 2)
        self.assertEqual(admin_kb[0][0].button.text, "📍 שתף מיקום GPS נוכחי")
        self.assertEqual(admin_kb[1][0].button.text, "❌ ביטול")
        self.assertTrue(admin_kb[0][0].resize)
        self.assertTrue(admin_kb[0][0].single_use)


if __name__ == "__main__":
    unittest.main()
