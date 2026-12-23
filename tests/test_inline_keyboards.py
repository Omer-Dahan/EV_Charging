import _testenv  # noqa: F401
import unittest

from bot.keyboards import inline

GOLDEN = {
    ('trip_range_keyboard', 250.0): [[('✅ 250 ק"מ', 'filter:triprange:250'), ('300 ק"מ', 'filter:triprange:300'), ('350 ק"מ', 'filter:triprange:350')], [('400 ק"מ', 'filter:triprange:400'), ('450 ק"מ', 'filter:triprange:450'), ('500 ק"מ', 'filter:triprange:500')], [('↩️ חזרה', 'settings:trip')]],
    ('trip_margin_keyboard', 10.0): [[('5%', 'filter:tripmargin:5'), ('✅ 10%', 'filter:tripmargin:10'), ('15%', 'filter:tripmargin:15')], [('20%', 'filter:tripmargin:20'), ('25%', 'filter:tripmargin:25')], [('↩️ חזרה', 'settings:trip')]],
    ('trip_consumption_keyboard', None): [[('14', 'filter:tripconsumption:14'), ('16', 'filter:tripconsumption:16'), ('18', 'filter:tripconsumption:18')], [('20', 'filter:tripconsumption:20'), ('22', 'filter:tripconsumption:22')], [('✅ 🔄 ברירת מחדל (18)', 'filter:tripconsumption:DEFAULT')], [('↩️ חזרה', 'settings:trip')]],
    ('trip_power_keyboard', 100.0): [[('50kW', 'filter:trippower:50'), ('✅ 100kW', 'filter:trippower:100')], [('150kW', 'filter:trippower:150'), ('200kW', 'filter:trippower:200')], [('↩️ חזרה', 'settings:trip')]],
    ('trip_price_keyboard', 2.0): [[('ללא הגבלה', 'filter:tripprice:NONE'), ('עד 1.50 ₪', 'filter:tripprice:1.5')], [('✅ עד 2.00 ₪', 'filter:tripprice:2.0'), ('עד 2.50 ₪', 'filter:tripprice:2.5')], [('↩️ חזרה', 'settings:trip')]],
    ('price_keyboard', None): [[('✅ ללא הגבלה', 'filter:price:NONE'), ('עד 1.50 ₪', 'filter:price:1.5')], [('עד 2.00 ₪', 'filter:price:2.0'), ('עד 2.50 ₪', 'filter:price:2.5')], [('↩️ חזרה', 'settings:main')]],
    ('connector_keyboard', 'TYPE2'): [[('⚡ CCS2', 'filter:connector:CCS2_COMBO'), ('✅ 🔌 Type2', 'filter:connector:TYPE2')], [('🇯🇵 CHAdeMO', 'filter:connector:CHADEMO'), ('הכל (ללא סינון)', 'filter:connector:ALL')], [('↩️ חזרה', 'settings:main')]],
    ('speed_keyboard', 'FAST'): [[('🐢 רגילה (עד 22kW)', 'filter:speed:SLOW')], [('✅ ⚡ מהירה (50–150kW)', 'filter:speed:FAST')], [('🚀 אולטרה-מהירה (150kW+)', 'filter:speed:ULTRA')], [('הכל (ללא סינון)', 'filter:speed:ALL')], [('↩️ חזרה', 'settings:main')]],
    ('range_keyboard', 20): [[('10 ק"מ', 'filter:range:10'), ('✅ 20 ק"מ', 'filter:range:20'), ('40 ק"מ', 'filter:range:40'), ('100 ק"מ', 'filter:range:100')], [('↩️ חזרה', 'settings:main')]],
    ('map_format_keyboard', 'photo'): [[('🗺️ מפה אינטראקטיבית (מומלץ)', 'settings:mapfmt:interactive')], [('📄 קובץ (חד, ללא דחיסה)', 'settings:mapfmt:document')], [("✅ 🖼️ תמונה (תצוגה ישירה בצ'אט)", 'settings:mapfmt:photo')], [('↩️ חזרה', 'settings:main')]],
}


class InlineKeyboardGoldenTests(unittest.TestCase):
    def test_labels_and_callback_data_are_unchanged(self):
        for (name, current), expected in GOLDEN.items():
            with self.subTest(keyboard=name, current=current):
                rows = getattr(inline, name)(current)
                actual = [[(b.text, b.data.decode()) for b in row] for row in rows]
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
