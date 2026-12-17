from typing import Optional
from urllib.parse import urlencode

from telethon.tl.custom import Button
from telethon.tl.types import KeyboardButtonWebView

from bot.config import WEBAPP_URL
from bot.services.formatter import CONNECTOR_DISPLAY, SPEED_DISPLAY, format_price


def webapp_map_url(lat: float = None, lng: float = None) -> str:
    """כתובת המפה האינטראקטיבית. עם lat/lng המפה נפתחת ממורכזת על נקודת החיפוש."""
    if lat is None or lng is None:
        return WEBAPP_URL
    return f"{WEBAPP_URL}?{urlencode({'lat': lat, 'lng': lng})}"


def webapp_trip_url(
    origin: tuple[float, float],
    destination: tuple[float, float],
    plan: Optional[dict] = None,
) -> str:
    """כתובת המפה עם פרמטרי מסלול. ה-WebApp נפתח ישירות בטאב תכנון הנסיעה,
    ממלא את שדות המוצא והיעד ומחשב את המסלול בעצמו.

    עם plan (התוכנית שהבוט חישב) נוספים גם העצירות שלו (stops=id:km,...) ופרטי הרכב
    (range/consumption/margin/battery), כדי שהמפה תצייר את אותן עצירות שבטקסט ולא
    תתכנן מחדש עם ברירות המחדל שלה."""
    params = {
        "from_lat": origin[0],
        "from_lng": origin[1],
        "to_lat": destination[0],
        "to_lng": destination[1],
    }
    if plan is not None:
        car = plan.get("car_params") or {}
        for key, name in (
            ("real_range_km", "range"),
            ("consumption_kwh_per_100km", "consumption"),
            ("safety_margin_percent", "margin"),
            ("battery_percent", "battery"),
        ):
            if car.get(key) is not None:
                params[name] = car[key]
        params["stops"] = ",".join(
            f"{stop['station']['id']}:{stop['distance_from_origin_km']:.1f}"
            for stop in plan.get("stops") or []
            if stop["station"].get("id") is not None
        )
    return f"{WEBAPP_URL}?{urlencode(params)}"


def _webapp_button(text: str, url: str, is_private: bool = True):
    """כפתור אינליין שפותח את המפה האינטראקטיבית.

    בצ'אט פרטי - כפתור web_app (KeyboardButtonWebView) שפותח את המפה בתוך טלגרם.
    בקבוצות - טלגרם אוסרת כפתורי web_app (BUTTON_TYPE_INVALID), אז נופלים לכפתור
    URL רגיל שפותח את אותה מפה בדפדפן החיצוני.
    """
    if is_private:
        return KeyboardButtonWebView(text, url)
    return Button.url(text, url)


def interactive_map_keyboard(lat: float, lng: float, is_private: bool = True) -> list:
    """המקלדת שמחליפה את תמונת המפה כשהמשתמש בחר בפורמט "מפה אינטראקטיבית"."""
    return [[_webapp_button("🗺️ פתיחת המפה", webapp_map_url(lat, lng), is_private=is_private)]]


def trip_map_keyboard(
    origin: tuple[float, float],
    destination: tuple[float, float],
    is_private: bool = True,
    plan: Optional[dict] = None,
) -> list:
    """המקלדת שמחליפה את תמונת מפת המסלול כשהמשתמש בחר בפורמט "מפה אינטראקטיבית"."""
    return [[
        _webapp_button("🗺️ פתיחת מפת המסלול", webapp_trip_url(origin, destination, plan), is_private=is_private)
    ]]


def nav_urls(lat: float, lng: float) -> tuple[str, str]:
    """Return (waze_url, google_maps_url) for navigating to (lat, lng)."""
    return (
        f"https://waze.com/ul?ll={lat},{lng}&navigate=yes",
        f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}",
    )


def station_card_keyboard(
    station_id: int,
    idx: int,          # 0-based
    total: int,
    lat: float,
    lng: float,
    sort_by: str = "distance",
    user_lat: float = None,
    user_lng: float = None,
    is_private: bool = True,
) -> list:
    waze_url, gmap_url = nav_urls(lat, lng)

    prev_disabled = idx == 0
    next_disabled = idx == total - 1

    dist_btn_text = "📏 לפי מרחק ✅" if sort_by == "distance" else "📏 לפי מרחק"
    speed_btn_text = "⚡ לפי מהירות ✅" if sort_by == "speed" else "⚡ לפי מהירות"

    rows = [
        [
            Button.inline(
                "◀ הקודמת" if not prev_disabled else "·",
                data=b"nav:prev" if not prev_disabled else b"nav:noop",
            ),
            Button.inline(
                f"{idx + 1} / {total}",
                data=b"nav:noop",
            ),
            Button.inline(
                "הבאה ▶" if not next_disabled else "·",
                data=b"nav:next" if not next_disabled else b"nav:noop",
            ),
        ],
        [
            Button.inline(dist_btn_text, data=b"sort:distance"),
            Button.inline(speed_btn_text, data=b"sort:speed"),
        ],
        [
            Button.url("🚗 ניווט ב-Waze", url=waze_url),
            Button.url("🗺️ Google Maps", url=gmap_url),
        ],
        [
            Button.inline("🔄 חיפוש חדש", data=b"nav:new_search"),
            Button.inline("⚙️ הגדרות", data=b"settings:main"),
        ],
    ]
    rows.insert(
        3,
        [_webapp_button("🗺️ מפת עמדות", webapp_map_url(user_lat, user_lng), is_private=is_private)],
    )
    return rows


def welcome_keyboard(is_private: bool = True) -> list:
    rows = [
        [Button.inline("📍 שיתוף מיקום GPS", data=b"loc:request")],
    ]
    rows.append([_webapp_button("🗺️ מפת עמדות", webapp_map_url(), is_private=is_private)])
    rows.append([Button.inline("⚙️ הגדרות", data=b"settings:main")])
    rows.append([
        Button.url("📢 ערוץ עדכונים", "https://t.me/YD_IL_BOTS"),
        Button.inline("ℹ️ איך הבוט עובד?", data=b"info:how"),
    ])
    return rows


def no_results_keyboard(current_radius: int) -> list:
    rows = []
    if current_radius < 20:
        rows.append([Button.inline('🔍 הרחב ל-20 ק"מ', data=b"range:20")])
    if current_radius < 40:
        rows.append([Button.inline('🔍 הרחב ל-40 ק"מ', data=b"range:40")])
    if current_radius < 100:
        rows.append([Button.inline('🔍 הרחב ל-100 ק"מ', data=b"range:100")])
    rows.append([
        Button.inline("⚙️ הגדרות סינון", data=b"settings:main"),
        Button.inline("🔄 חיפוש חדש", data=b"nav:new_search"),
    ])
    return rows


def geocode_selection_keyboard(candidates: list[dict]) -> list:
    """מקלדת בחירה כאשר נמצאו מספר תוצאות עבור חיפוש כתובת טקסטואלי."""
    rows = []
    for i, item in enumerate(candidates):
        lat = item["lat"]
        lng = item["lng"]
        name = item["name"]
        btn_text = f"📍 {name}"
        if len(btn_text) > 42:
            btn_text = btn_text[:39] + "..."
        # קידוד אינדקס וקואורדינטות ב-callback data (עד 64 בתים בטלגרם)
        data = f"geo:{i}:{lat:.5f}:{lng:.5f}".encode("utf-8")
        rows.append([Button.inline(btn_text, data=data)])
    rows.append([Button.inline("❌ ביטול", data=b"nav:new_search")])
    return rows


def trip_geocode_selection_keyboard(candidates: list[dict]) -> list:
    """מקלדת בחירה כאשר נמצאו מספר תוצאות עבור יעד/מוצא במצב נסיעה (Trip Mode)."""
    rows = []
    for i, item in enumerate(candidates):
        lat = item["lat"]
        lng = item["lng"]
        name = item["name"]
        btn_text = f"📍 {name}"
        if len(btn_text) > 42:
            btn_text = btn_text[:39] + "..."
        data = f"tripgeo:{i}:{lat:.5f}:{lng:.5f}".encode("utf-8")
        rows.append([Button.inline(btn_text, data=data)])
    rows.append([Button.inline("❌ ביטול", data=b"trip:cancel")])
    return rows


def trip_myplans_keyboard(plans: list[dict]) -> list:
    """מקלדת רשימת תוכניות הנסיעה השמורות האחרונות של המשתמש (עד 5)."""
    rows = []
    for p in plans:
        date_part = (p.get("created_at") or "")[:10]
        if len(date_part) == 10 and date_part.count("-") == 2:
            year, month, day = date_part.split("-")
            date_part = f"{day}/{month}"
        dest = p.get("destination_name") or "יעד לא ידוע"
        label = f"🕘 {dest} ({date_part})"
        if len(label) > 42:
            label = label[:39] + "..."
        rows.append([Button.inline(label, data=f"trip:plan:{p['id']}".encode("utf-8"))])
    rows.append([Button.inline("🚗 תכנון נסיעה חדשה", data=b"trip:new")])
    rows.append([Button.inline("↩️ חזרה", data=b"trip:cancel")])
    return rows


def settings_main_keyboard() -> list:
    return [
        [
            Button.inline("🔌 סוג שקע", data=b"settings:connector"),
            Button.inline("⚡ מהירות טעינה", data=b"settings:speed"),
        ],
        [
            Button.inline("📏 רדיוס ברירת מחדל", data=b"settings:range"),
            Button.inline("💰 מחיר מקסימלי", data=b"settings:price"),
        ],
        [
            Button.inline("🗺️ תצוגת מפה", data=b"settings:mapfmt"),
        ],
        [
            Button.inline("🚗 הגדרות נסיעה", data=b"settings:trip"),
        ],
        [
            Button.inline("↩️ חזרה לתוצאות", data=b"nav:back_to_results"),
        ],
    ]


def trip_settings_main_keyboard(in_trip_flow: bool = False) -> list:
    """in_trip_flow: המשתמש נכנס להגדרות באמצע תכנון נסיעה, אז כפתור החזרה מחזיר
    אותו לשלב שבו היה ולא למסך ההגדרות הכללי."""
    back = (
        Button.inline("↩️ חזרה לתכנון הנסיעה", data=b"trip:resume")
        if in_trip_flow
        else Button.inline("↩️ חזרה", data=b"settings:main")
    )
    return [
        [
            Button.inline("🔋 טווח רכב אמיתי", data=b"settings:trip:range"),
            Button.inline("🛡️ מרווח ביטחון", data=b"settings:trip:margin"),
        ],
        [
            Button.inline("🔢 צריכת חשמל", data=b"settings:trip:consumption"),
            Button.inline("⚡ הספק מינימלי", data=b"settings:trip:power"),
        ],
        [
            Button.inline("💰 מחיר מקסימלי", data=b"settings:trip:price"),
            Button.inline("🏭 מפעילים מועדפים", data=b"settings:trip:providers"),
        ],
        [back],
    ]


def trip_range_keyboard(current: float) -> list:
    def mark(val: float, label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark(250.0, '250 ק"מ'), data=b"filter:triprange:250"),
            Button.inline(mark(300.0, '300 ק"מ'), data=b"filter:triprange:300"),
            Button.inline(mark(350.0, '350 ק"מ'), data=b"filter:triprange:350"),
        ],
        [
            Button.inline(mark(400.0, '400 ק"מ'), data=b"filter:triprange:400"),
            Button.inline(mark(450.0, '450 ק"מ'), data=b"filter:triprange:450"),
            Button.inline(mark(500.0, '500 ק"מ'), data=b"filter:triprange:500"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:trip"),
        ],
    ]


def trip_margin_keyboard(current: float) -> list:
    def mark(val: float, label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark(5.0, "5%"), data=b"filter:tripmargin:5"),
            Button.inline(mark(10.0, "10%"), data=b"filter:tripmargin:10"),
            Button.inline(mark(15.0, "15%"), data=b"filter:tripmargin:15"),
        ],
        [
            Button.inline(mark(20.0, "20%"), data=b"filter:tripmargin:20"),
            Button.inline(mark(25.0, "25%"), data=b"filter:tripmargin:25"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:trip"),
        ],
    ]


def trip_consumption_keyboard(current: Optional[float]) -> list:
    def mark(val: Optional[float], label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark(14.0, "14"), data=b"filter:tripconsumption:14"),
            Button.inline(mark(16.0, "16"), data=b"filter:tripconsumption:16"),
            Button.inline(mark(18.0, "18"), data=b"filter:tripconsumption:18"),
        ],
        [
            Button.inline(mark(20.0, "20"), data=b"filter:tripconsumption:20"),
            Button.inline(mark(22.0, "22"), data=b"filter:tripconsumption:22"),
        ],
        [
            Button.inline(mark(None, "🔄 ברירת מחדל (18)"), data=b"filter:tripconsumption:DEFAULT"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:trip"),
        ],
    ]


def trip_power_keyboard(current: Optional[float]) -> list:
    def mark(val: Optional[float], label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark(50.0, "50kW"), data=b"filter:trippower:50"),
            Button.inline(mark(100.0, "100kW"), data=b"filter:trippower:100"),
        ],
        [
            Button.inline(mark(150.0, "150kW"), data=b"filter:trippower:150"),
            Button.inline(mark(200.0, "200kW"), data=b"filter:trippower:200"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:trip"),
        ],
    ]


def trip_price_keyboard(current) -> list:
    def mark(val, label: str) -> str:
        return f"✅ {label}" if current == val else label

    def label(val) -> str:
        return mark(val, format_price(val, none_text="ללא הגבלה", short=True))

    return [
        [
            Button.inline(label(None), data=b"filter:tripprice:NONE"),
            Button.inline(label(1.5), data=b"filter:tripprice:1.5"),
        ],
        [
            Button.inline(label(2.0), data=b"filter:tripprice:2.0"),
            Button.inline(label(2.5), data=b"filter:tripprice:2.5"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:trip"),
        ],
    ]


def trip_providers_keyboard(all_providers: list[str], selected: list[str]) -> list:
    """מקלדת בחירה מרובה של מפעילים מועדפים למצב נסיעה, לפי אינדקס ברשימה הממוינת מה-DB."""
    rows = []
    row: list = []
    for i, provider in enumerate(all_providers):
        label = f"✅ {provider}" if provider in selected else provider
        if len(label) > 28:
            label = label[:25] + "..."
        row.append(Button.inline(label, data=f"filter:tripprov:{i}".encode("utf-8")))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([Button.inline("🔄 איפוס (הכל)", data=b"filter:tripprovreset:1")])
    rows.append([Button.inline("↩️ חזרה", data=b"settings:trip")])
    return rows


def connector_keyboard(current: str) -> list:
    def mark(val: str, label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark("CCS2_COMBO", CONNECTOR_DISPLAY["CCS2_COMBO"]), data=b"filter:connector:CCS2_COMBO"),
            Button.inline(mark("TYPE2", CONNECTOR_DISPLAY["TYPE2"]), data=b"filter:connector:TYPE2"),
        ],
        [
            Button.inline(mark("CHADEMO", CONNECTOR_DISPLAY["CHADEMO"]), data=b"filter:connector:CHADEMO"),
            Button.inline(mark("ALL", CONNECTOR_DISPLAY["ALL"]), data=b"filter:connector:ALL"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:main"),
        ],
    ]


def speed_keyboard(current: str) -> list:
    def mark(val: str, label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [Button.inline(mark("SLOW", SPEED_DISPLAY["SLOW"]), data=b"filter:speed:SLOW")],
        [Button.inline(mark("FAST", SPEED_DISPLAY["FAST"]), data=b"filter:speed:FAST")],
        [Button.inline(mark("ULTRA", SPEED_DISPLAY["ULTRA"]), data=b"filter:speed:ULTRA")],
        [Button.inline(mark("ALL", SPEED_DISPLAY["ALL"]), data=b"filter:speed:ALL")],
        [Button.inline("↩️ חזרה", data=b"settings:main")],
    ]


def range_keyboard(current: int) -> list:
    def mark(val: int, label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark(10, '10 ק"מ'), data=b"filter:range:10"),
            Button.inline(mark(20, '20 ק"מ'), data=b"filter:range:20"),
            Button.inline(mark(40, '40 ק"מ'), data=b"filter:range:40"),
            Button.inline(mark(100, '100 ק"מ'), data=b"filter:range:100"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:main"),
        ],
    ]


def price_keyboard(current) -> list:
    def mark(val, label: str) -> str:
        return f"✅ {label}" if current == val else label

    def label(val) -> str:
        return mark(val, format_price(val, none_text="ללא הגבלה", short=True))

    return [
        [
            Button.inline(label(None), data=b"filter:price:NONE"),
            Button.inline(label(1.5), data=b"filter:price:1.5"),
        ],
        [
            Button.inline(label(2.0), data=b"filter:price:2.0"),
            Button.inline(label(2.5), data=b"filter:price:2.5"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:main"),
        ],
    ]


def map_format_keyboard(current: str) -> list:
    def mark(val: str, label: str) -> str:
        return f"✅ {label}" if current == val else label

    return [
        [
            Button.inline(mark("interactive", "🗺️ מפה אינטראקטיבית (מומלץ)"), data=b"settings:mapfmt:interactive"),
        ],
        [
            Button.inline(mark("document", "📄 קובץ (חד, ללא דחיסה)"), data=b"settings:mapfmt:document"),
        ],
        [
            Button.inline(mark("photo", "🖼️ תמונה (תצוגה ישירה בצ'אט)"), data=b"settings:mapfmt:photo"),
        ],
        [
            Button.inline("↩️ חזרה", data=b"settings:main"),
        ],
    ]

