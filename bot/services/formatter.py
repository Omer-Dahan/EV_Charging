from typing import Optional

from bot.services.station_search import (
    CONNECTOR_NAMES,
    SPEED_FAST_MIN_KW,
    SPEED_SLOW_MAX_KW,
    SPEED_ULTRA_MIN_KW,
    get_station_max_power,
    parse_connectors,
)
from bot.services.trip_planner import TRIP_ROAD_DISTANCE_FACTOR

CONNECTOR_DISPLAY = {
    "ALL": "הכל (ללא סינון)",
    "CCS2_COMBO": f"⚡ {CONNECTOR_NAMES['CCS2_COMBO']}",
    "TYPE2": f"🔌 {CONNECTOR_NAMES['TYPE2']}",
    "CHADEMO": f"🇯🇵 {CONNECTOR_NAMES['CHADEMO']}",
    "OTHER": "🔌 אחר",
}

SPEED_DISPLAY = {
    "ALL": "הכל (ללא סינון)",
    "SLOW": f"🐢 רגילה (עד {int(SPEED_SLOW_MAX_KW)}kW)",
    "FAST": f"⚡ מהירה ({int(SPEED_FAST_MIN_KW)}–{int(SPEED_ULTRA_MIN_KW)}kW)",
    "ULTRA": f"🚀 אולטרה-מהירה ({int(SPEED_ULTRA_MIN_KW)}kW+)",
}


def _connectors_block(connectors_raw) -> str:
    connectors = parse_connectors(connectors_raw)
    if not connectors:
        return "לא צוין"
    parts = []
    for c in connectors:
        standard = c.get("standard", "OTHER")
        display = CONNECTOR_DISPLAY.get(standard, CONNECTOR_DISPLAY["OTHER"])
        power = c.get("maxPower")
        if power is not None:
            parts.append(f"{display} {int(power)}kW")
        else:
            parts.append(display)
    return " | ".join(parts)


def format_price(
    price: Optional[float],
    *,
    none_text: str = "לא צוין",
    short: bool = False,
    with_prefix: bool = True,
) -> str:
    """מעצב מחיר לקוט"ש בעברית."""
    if price is None:
        return none_text
    prefix = "עד " if with_prefix else ""
    suffix = "" if short else ' לקוט"ש'
    return f"{prefix}{price:.2f} ₪{suffix}"


def _gov_badge(is_gov_official) -> str:
    if is_gov_official == 1:
        return "🏛️ מאומתת במאגר משרד האנרגיה"
    return ""


def format_station_card(
    station: dict,
    distance_km: float,
    idx: int,
    total: int,
    radius_km: int,
    location_name: Optional[str] = None,
) -> str:
    """idx: 1-based index of current station within results."""
    name = station.get("name") or "עמדת טעינה"
    address_parts = [p for p in [station.get("address"), station.get("city")] if p]
    address = ", ".join(address_parts) if address_parts else ""
    provider = station.get("provider_name") or "לא צוין"

    connectors_block = _connectors_block(station.get("connectors"))
    price_block = format_price(station.get("max_per_kwh"))
    gov_badge = _gov_badge(station.get("is_gov_official"))

    header = f'⚡ עמדה {idx}/{total} | רדיוס {radius_km} ק"מ'
    if location_name:
        header = f"📍 <b>חיפוש סביב:</b> {location_name}\n" + header

    lines = [
        header,
        "",
        f"🏢 <b>{name}</b>",
    ]
    if address:
        lines.append(f"📍 {address}")
    lines.extend([
        f'📏 מרחק: {distance_km:.1f} ק"מ',
        f"🏭 מפעיל: {provider}",
        "",
        f"🔌 מחברים: {connectors_block}",
        "",
        f"💰 מחיר: {price_block}",
    ])
    if gov_badge:
        lines.append("")
        lines.append(gov_badge)
    return "\n".join(lines)


def _relaxation_note(relaxation: Optional[dict], min_power_kw: Optional[float]) -> Optional[str]:
    """בונה הודעת הקלה קריאה כשעצירה נבחרה רק אחרי הרחבת ההעדפות המקוריות."""
    if not relaxation:
        return None
    eased = []
    if relaxation.get("providers"):
        eased.append("הורחב לכל המפעילים (לא רק המועדפים)")
    if relaxation.get("price"):
        eased.append("הוסרה תקרת המחיר המקסימלי")
    power_used = relaxation.get("power_kw")
    if power_used is not None and min_power_kw is not None and power_used < min_power_kw:
        eased.append(f'הספק מינימלי הורד ל-{power_used:.0f}kW')
    if not eased:
        return None
    return "⚠️ הועדפו הקלות בעצירה זו: " + ", ".join(eased) + "."


def format_duration(hours: float) -> str:
    """שעות עשרוניות -> '45 דק׳' / '1 שע׳' / '1 שע׳ 35 דק׳' (תואם ל-WebApp)."""
    total_minutes = round(hours * 60)
    h, m = divmod(max(0, total_minutes), 60)
    if h <= 0:
        return f"{m} דק׳"
    return f"{h} שע׳ {m} דק׳" if m else f"{h} שע׳"


def format_trip_plan(plan: dict, origin_name: str, dest_name: str) -> str:
    """מעצב כרטיסיית תוכנית נסיעה (מרחק, זמן, עצירות טעינה) מתוך dict של trip_planner.plan_trip."""
    total_km = plan["total_distance_km"]
    straight_km = plan.get("straight_line_km", total_km)
    num_stops = plan["num_stops"]
    car = plan.get("car_params", {})
    available_range_km = plan.get("available_range_km")
    recharged_range_km = plan.get("recharged_range_km")
    min_power_kw = car.get("min_power_kw")

    lines = [
        "🚗 <b>תכנון נסיעה</b>",
        f"📍 <b>מ:</b> {origin_name}",
        f"🏁 <b>אל:</b> {dest_name}",
        "",
        f'📏 מרחק כביש משוער: {total_km:.0f} ק"מ (קו אווירי: {straight_km:.0f} ק"מ)',
        f'⏱️ זמן נסיעה משוער: {format_duration(plan["duration_hours"])} (ללא זמני טעינה)',
        f"🔋 עצירות טעינה נדרשות: {num_stops}",
        "",
    ]

    if car:
        lines.append(
            f'🚙 <b>פרמטרי הרכב:</b> טווח אמיתי {car["real_range_km"]:.0f} ק"מ, '
            f'סוללה {car["battery_percent"]:.0f}%, מרווח ביטחון {car["safety_margin_percent"]:.0f}%'
        )
        if available_range_km is not None:
            lines.append(f'📊 טווח עד העצירה הראשונה: {available_range_km:.0f} ק"מ')
        if recharged_range_km is not None:
            lines.append(
                f'🔌 טווח אחרי טעינה ל-{car.get("recharge_target_percent", 100.0):.0f}%: '
                f'{recharged_range_km:.0f} ק"מ'
            )
        lines.append("")

    if num_stops == 0:
        lines.append("✅ טווח הסוללה מספיק להגעה ישירה, ללא עצירת טעינה.")
    else:
        for stop in plan["stops"]:
            station = stop["station"]
            idx = stop["segment_index"]
            dist = stop["distance_from_origin_km"]
            name = station.get("name") or "עמדת טעינה"
            provider = station.get("provider_name") or "לא צוין"
            max_power = station.get("max_power")
            if max_power is None:
                max_power = get_station_max_power(station.get("connectors"))
            price_block = format_price(station.get("max_per_kwh"))
            lines.append(f'🔌 <b>עצירה {idx}</b> — אחרי כ-{dist:.0f} ק"מ:')
            lines.append(f"🏢 {name} ({provider}, {max_power:.0f}kW)")
            arrival = stop.get("battery_arrival_percent")
            departure = stop.get("battery_departure_percent")
            if arrival is not None and departure is not None:
                leg_km = stop.get("leg_distance_km")
                leg_note = f' (רגל של {leg_km:.0f} ק"מ)' if leg_km is not None else ""
                lines.append(f"🔋 מגיע עם {arrival:.0f}% · טען ל-{departure:.0f}%{leg_note}")
            lines.append(f"💰 {price_block}")
            note = _relaxation_note(stop.get("relaxation"), min_power_kw)
            if note:
                lines.append(note)
            lines.append("")

        for missing in plan.get("missing_segments", []):
            lines.append(
                f'⚠️ לא נמצאה עמדת טעינה מתאימה בקטע שאחרי כ-{missing["distance_km"]:.0f} ק"מ מהמוצא, '
                "גם אחרי הקלת ההעדפות."
            )
        if plan.get("missing_segments"):
            lines.append("")

    arrival_percent = plan.get("arrival_battery_percent")
    if arrival_percent is not None:
        lines.append(f"🏁 צפי הגעה ליעד עם כ-{arrival_percent:.0f}% סוללה.")
        lines.append("")

    consumption = car.get("consumption_kwh_per_100km", 18.0) if car else 18.0
    if plan.get("route_source") == "osrm":
        route_note = "מרחק וזמן לפי ניתוב אמיתי בכבישים"
    else:
        route_note = (
            f"שירות הניתוב לא היה זמין, ולכן מרחק הכביש מוערך ב-"
            f"{(TRIP_ROAD_DISTANCE_FACTOR - 1) * 100:.0f}% יותר מקו אווירי"
        )
    lines.append(
        f'ℹ️ הנחות: צריכה {consumption:.0f}kWh/100 ק"מ, {route_note}. '
        "ניתן להתאים את פרמטרי הרכב וההעדפות דרך ⚙️ הגדרות נסיעה."
    )
    return "\n".join(lines)
