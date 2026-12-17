import asyncio
from dataclasses import dataclass, field
import html
import logging
import os
import re
from typing import Awaitable, Callable, Literal, Optional

from telethon import TelegramClient, events
from telethon.tl.custom import Button

from bot.config import settings
from bot.handlers.common import CANCEL_PATTERN, is_cancel, reset_trip_state
from bot.keyboards.inline import (
    geocode_selection_keyboard,
    interactive_map_keyboard,
    no_results_keyboard,
    station_card_keyboard,
    welcome_keyboard,
)
from bot.keyboards.reply import location_request_keyboard
from bot.services.formatter import format_station_card
from bot.services.geocoder import geocode, parse_coordinates
from bot.services.map_renderer import render_map
from bot.services.station_search import find_nearby, is_in_israel
from bot.states import get_session
from bot.storage.users_db import (
    DEFAULT_MAP_FORMAT,
    ensure_user,
    get_user_settings,
    record_search_event,
)

logger = logging.getLogger(__name__)

SEARCHING_MESSAGE = '🔍 מחפש עמדות טעינה ברדיוס {radius} ק"מ...'
SEARCHING_GEO_MESSAGE = '🔍 מחפש עמדות טעינה סביב <b>{name}</b> (ברדיוס {radius} ק"מ)...'
SEARCHING_LOCATION_MESSAGE = '🔍 מאתר את המיקום "<b>{query}</b>"...'
NO_RESULTS_MESSAGE = (
    '😕 <b>לא נמצאו עמדות טעינה ברדיוס {radius} ק"מ.</b>\n\n'
    "💡 אפשר להרחיב את טווח החיפוש בכפתורים למטה, או לעדכן את אפשרויות הסינון ב-⚙️ הגדרות."
)
NO_GEOCODE_RESULTS = (
    '❌ <b>לא מצאנו את המיקום "<i>{query}</i>"</b>\n\n'
    '💡 <b>טיפים לחיפוש:</b>\n'
    '• כתבו רחוב או שכונה, ואז פסיק ועיר (למשל: <i>רוטשילד 1, תל אביב</i>, <i>ביאליק, חיפה</i>)\n'
    '• שלח קואורדינטות GPS (למשל: <code>32.0853, 34.7818</code>)\n'
    '• שתף מיקום נוכחי באמצעות הכפתור למטה'
)
GEOCODE_CHOICE_MESSAGE = (
    '📍 <b>נמצאו מספר מיקומים עבור "<i>{query}</i>":</b>\n'
    'בחר את המיקום הרצוי לחיפוש:'
)
LOCATION_PROMPT_MESSAGE = (
    "📍 <b>איך תרצה לחפש עמדות טעינה?</b>\n\n"
    "1️⃣ שתף מיקום נוכחי בכפתור למטה\n"
    "2️⃣ שלח רחוב או שכונה ועיר מופרדים בפסיק (למשל: <i>הרצל 7, חיפה</i>)\n"
    "3️⃣ שלח קואורדינטות (למשל: <code>32.0853, 34.7818</code>)"
)
MISSING_CITY_MESSAGE = (
    '📍 כדי למצוא מיקום מדויק, כתבו רחוב או שכונה וגם עיר, מופרדים בפסיק.\n'
    'לדוגמה: <i>הרצל 7, חיפה</i> או <i>ביאליק, תל אביב</i>\n\n'
    'אפשר גם לשלוח קואורדינטות GPS (למשל: <code>32.0853, 34.7818</code>) או לשתף מיקום נוכחי.'
)
ERROR_GENERIC = "❌ אירעה שגיאה. כדאי לנסות שוב בעוד מספר רגעים."
ERROR_OUTSIDE_ISRAEL = "❌ המיקום שנשלח נמצא מחוץ לישראל. המאגר מכיל עמדות בארץ בלבד."
MAP_CAPTION = (
    "🗺️ מפת האזור: המיקום שלך מסומן באדום 🔴. "
    "סמן ירוק עם ברק = עמדת טעינה אחת. "
    "סמן ירוק עם מספר = מספר עמדות טעינה באותו אזור."
)
INTERACTIVE_MAP_MESSAGE = (
    "🗺️ <b>מפת העמדות באזור</b>\n"
    "הכפתור פותח מפה חיה, ממורכזת על אזור החיפוש, עם כל העמדות, סינון וחיפוש."
)


def render_station_card(session, is_private: bool = True) -> tuple[str, list]:
    total = len(session.results)
    idx = session.current_idx
    station = session.results[idx]
    text = format_station_card(
        station,
        station["distance_km"],
        idx + 1,
        total,
        session.current_radius,
        location_name=session.location_name,
    )
    buttons = station_card_keyboard(
        station["id"],
        idx,
        total,
        station["lat"],
        station["lng"],
        sort_by=getattr(session, "sort_by", "distance"),
        user_lat=getattr(session, "user_lat", None),
        user_lng=getattr(session, "user_lng", None),
        is_private=is_private,
    )
    return text, buttons


async def perform_search(
    chat_id: int,
    lat: float,
    lng: float,
    radius_km: int,
    location_name: Optional[str] = None,
) -> list[dict]:
    session = get_session(chat_id)
    user_settings = await get_user_settings(chat_id, settings.users_db_path)
    results, all_results = await find_nearby(
        settings.db_path,
        lat,
        lng,
        radius_km=radius_km,
        connector_filter=user_settings.connector_filter,
        speed_filter=user_settings.speed_filter,
        max_price=user_settings.max_price,
        sort_by=getattr(session, "sort_by", "distance"),
        return_all=True,
    )
    session.results = results
    session.all_results = all_results
    session.current_idx = 0
    session.user_lat = lat
    session.user_lng = lng
    session.current_radius = radius_km
    if location_name is not None:
        session.location_name = location_name

    logger.info(
        "search radius=%s results=%d all=%d named=%s sort_by=%s",
        radius_km, len(results), len(all_results), location_name is not None, getattr(session, "sort_by", "distance"),
    )
    try:
        await record_search_event(
            search_type="location" if location_name is None else "geocode",
            results_count=len(results),
            db_path=settings.users_db_path,
        )
    except Exception:
        pass
    return results


async def send_map_image(
    event,
    lat: float,
    lng: float,
    radius_km: int,
    results: list[dict],
    map_format: Optional[str] = None,
    caption: str = MAP_CAPTION,
) -> None:
    """שולח תמונת מפה בנפרד מכרטיסיית העמדה. כשלון כאן (רשת, שגיאת רינדור וכו')
    לא אמור לחסום את החיפוש - לכן נבלע ונרשם ללוג בלבד."""
    try:
        if map_format is None:
            chat_id = getattr(event, "chat_id", None)
            if chat_id is not None:
                user_settings = await get_user_settings(chat_id, settings.users_db_path)
                map_format = user_settings.map_format
            else:
                map_format = DEFAULT_MAP_FORMAT
        if map_format == "interactive":
            # Protects direct callers (incl. map_format=None) and tests; execute_search routes interactive separately.
            return
        map_path = await render_map(lat, lng, radius_km, results)
        if map_path is None:
            return
        try:
            force_doc = (map_format != "photo")
            await event.respond(
                file=map_path,
                message=caption,
                force_document=force_doc,
            )
        finally:
            try:
                os.remove(map_path)
            except OSError:
                logger.warning("failed to remove temp map file %s", map_path)
    except Exception:
        logger.exception("failed to send map image")


async def send_interactive_map(event, lat: float, lng: float, is_private: bool = True) -> None:
    """שולח קישור למפה האינטראקטיבית במקום תמונה סטטית, ממורכז על נקודת החיפוש."""
    try:
        await event.respond(
            INTERACTIVE_MAP_MESSAGE,
            buttons=interactive_map_keyboard(lat, lng, is_private=is_private),
            parse_mode="html",
        )
    except Exception:
        logger.exception("failed to send interactive map link")


async def execute_search(
    event,
    chat_id: int,
    lat: float,
    lng: float,
    location_name: Optional[str] = None,
) -> None:
    """מריץ את תהליך החיפוש המלא: הצגת הודעת טעינה, שליפת נתונים, שליחת מפה וכרטיס עמדה."""
    if not is_in_israel(lat, lng):
        await event.respond(ERROR_OUTSIDE_ISRAEL, buttons=Button.clear())
        return

    try:
        user_settings = await get_user_settings(chat_id, settings.users_db_path)
        radius_km = user_settings.default_radius

        if location_name:
            searching_text = SEARCHING_GEO_MESSAGE.format(
                name=html.escape(location_name), radius=radius_km
            )
        else:
            searching_text = SEARCHING_MESSAGE.format(radius=radius_km)

        searching_msg = await event.respond(
            searching_text,
            buttons=Button.clear(),
            parse_mode="html",
        )

        results = await perform_search(
            chat_id, lat, lng, radius_km, location_name=location_name
        )
        session = get_session(chat_id)

        if not results:
            result_msg = await event.respond(
                NO_RESULTS_MESSAGE.format(radius=radius_km),
                buttons=no_results_keyboard(radius_km),
                parse_mode="html",
            )
        else:
            if user_settings.map_format == "interactive":
                await send_interactive_map(event, lat, lng, is_private=event.is_private)
            else:
                await send_map_image(
                    event,
                    lat,
                    lng,
                    radius_km,
                    session.all_results or results,
                    map_format=user_settings.map_format,
                )
            text, buttons = render_station_card(session, is_private=event.is_private)
            result_msg = await event.respond(
                text, buttons=buttons, parse_mode="html"
            )

        try:
            await searching_msg.delete()
        except Exception:
            pass
    except Exception:
        logger.exception("error executing search for chat_id=%s", chat_id)
        await event.respond(ERROR_GENERIC)


@dataclass(frozen=True)
class FreeTextResolution:
    """תוצאת פענוח טקסט חופשי למיקום (קואורדינטות -> פסיק -> גיאוקודינג)."""

    status: Literal["resolved", "missing_city", "no_results", "multiple"]
    lat: Optional[float] = None
    lng: Optional[float] = None
    name: Optional[str] = None
    candidates: list[dict] = field(default_factory=list)


async def resolve_free_text_location(
    raw_text: str,
    *,
    geocode_fn: Callable[[str], Awaitable[list[dict]]] = geocode,
    on_geocoding: Optional[Callable[[], Awaitable[None]]] = None,
) -> FreeTextResolution:
    """מפענח טקסט חופשי לפי סדר קבוע: קואורדינטות, כלל הפסיק, גיאוקודינג (0 / 1 / רבים)."""
    coords = parse_coordinates(raw_text)
    if coords is not None:
        lat, lng = coords
        return FreeTextResolution("resolved", lat=lat, lng=lng, name=f"{lat:.4f}, {lng:.4f}")

    if "," not in raw_text:
        return FreeTextResolution("missing_city")

    if on_geocoding is not None:
        await on_geocoding()

    candidates = await geocode_fn(raw_text)
    if not candidates:
        return FreeTextResolution("no_results")

    if len(candidates) == 1:
        chosen = candidates[0]
        return FreeTextResolution(
            "resolved",
            lat=chosen["lat"],
            lng=chosen["lng"],
            name=chosen["name"],
        )

    return FreeTextResolution("multiple", candidates=list(candidates))


def _is_text_search(e: events.NewMessage.Event) -> bool:
    chat_id = e.chat_id
    if chat_id is not None:
        session = get_session(chat_id)
        if getattr(session, "admin_add_state", None) is not None:
            return False
        if getattr(session, "trip_state", None) is not None:
            return False
    if bool(e.geo):
        return False
    text = (e.text or "").strip()
    if not text or text.startswith("/"):
        return False
    if is_cancel(text):
        return False
    return True


_background_tasks: set = set()


async def _track_user(event, chat_id: int) -> None:
    """רושם את המשתמש ברקע. כשל צפוי בשליפת השולח נרשם ללוג; שגיאת תכנות לא נבלעת."""
    try:
        sender = await event.get_sender()
    except Exception:
        logger.warning("Could not fetch sender for chat_id=%s", chat_id, exc_info=True)
        return
    first_name = getattr(sender, "first_name", "") or ""
    username = getattr(sender, "username", "") or ""
    task = asyncio.create_task(ensure_user(chat_id, first_name, username, settings.users_db_path))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def register_handlers(client: TelegramClient) -> None:
    @client.on(events.NewMessage(func=lambda e: bool(e.geo)))
    async def handle_location(event: events.NewMessage.Event) -> None:
        chat_id = event.chat_id
        session = get_session(chat_id)
        if getattr(session, "admin_add_state", None) is not None:
            return
        if getattr(session, "trip_state", None) is not None:
            return
        await _track_user(event, chat_id)
        session = get_session(chat_id)
        session.location_name = None
        await execute_search(event, chat_id, event.geo.lat, event.geo.long, location_name=None)

    @client.on(events.NewMessage(func=_is_text_search))
    async def handle_text_query(event: events.NewMessage.Event) -> None:
        chat_id = event.chat_id
        await _track_user(event, chat_id)
        raw_text = event.text.strip()

        searching_msg = None

        async def _send_searching() -> None:
            nonlocal searching_msg
            searching_msg = await event.respond(
                SEARCHING_LOCATION_MESSAGE.format(query=html.escape(raw_text)),
                buttons=Button.clear(),
                parse_mode="html",
            )

        async def _clear_searching() -> None:
            nonlocal searching_msg
            if searching_msg is not None:
                try:
                    await searching_msg.delete()
                except Exception:
                    pass
                searching_msg = None

        try:
            res = await resolve_free_text_location(
                raw_text, geocode_fn=geocode, on_geocoding=_send_searching
            )
            await _clear_searching()

            if res.status == "resolved":
                session = get_session(chat_id)
                session.location_name = res.name
                await execute_search(event, chat_id, res.lat, res.lng, location_name=res.name)
            elif res.status == "missing_city":
                await event.respond(
                    MISSING_CITY_MESSAGE,
                    buttons=welcome_keyboard(is_private=event.is_private),
                    parse_mode="html",
                )
            elif res.status == "no_results":
                await event.respond(
                    NO_GEOCODE_RESULTS.format(query=html.escape(raw_text)),
                    buttons=welcome_keyboard(is_private=event.is_private),
                    parse_mode="html",
                )
            else:
                session = get_session(chat_id)
                session.geocode_candidates = res.candidates
                await event.respond(
                    GEOCODE_CHOICE_MESSAGE.format(query=html.escape(raw_text)),
                    buttons=geocode_selection_keyboard(res.candidates),
                    parse_mode="html",
                )
        except Exception:
            logger.exception("error handling text query for chat_id=%s query=%r", chat_id, raw_text)
            await _clear_searching()
            await event.respond(ERROR_GENERIC)

    @client.on(events.CallbackQuery(pattern=rb"^geo:"))
    async def handle_geo_selection(event: events.CallbackQuery.Event) -> None:
        chat_id = event.chat_id
        data = event.data.decode("utf-8")
        parts = data.split(":")
        try:
            if len(parts) < 4:
                raise ValueError(f"malformed geo callback data: {data!r}")
            idx = int(parts[1])
            lat = float(parts[2])
            lng = float(parts[3])

            # Validate that the coordinates are within a reasonable world range.
            # execute_search also checks is_in_israel, but this guards against
            # obviously bad/tampered callback data before we touch the session.
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
                await event.answer(ERROR_GENERIC, alert=True)
                return

            session = get_session(chat_id)
            location_name = None
            if session.geocode_candidates and 0 <= idx < len(session.geocode_candidates):
                location_name = session.geocode_candidates[idx].get("name")

            await event.answer()
            try:
                await event.delete()
            except Exception:
                # If delete fails (e.g. message too old), at least clear the keyboard.
                try:
                    await event.edit(buttons=None)
                except Exception:
                    pass

            await execute_search(event, chat_id, lat, lng, location_name=location_name)
        except Exception:
            logger.exception("error handling geo selection callback for chat_id=%s data=%r", chat_id, data)
            await event.answer(ERROR_GENERIC, alert=True)

    @client.on(events.NewMessage(pattern=CANCEL_PATTERN))
    async def handle_cancel(event: events.NewMessage.Event) -> None:
        chat_id = event.chat_id
        session = get_session(chat_id)
        if getattr(session, "admin_add_state", None) is not None:
            return
        had_trip_flow = session.trip_state is not None
        trip_message_id = session.trip_message_id
        reset_trip_state(session)
        gps_prompt_id = session.trip_gps_prompt_msg_id
        session.trip_gps_prompt_msg_id = None
        if gps_prompt_id is not None:
            # "ביטול" מגיע ממקלדת בקשת ה-GPS של זרימת הנסיעה - ההודעה שנשאה אותה מיותרת.
            try:
                await event.client.delete_messages(chat_id, gps_prompt_id)
            except Exception:
                pass
        if had_trip_flow and trip_message_id is not None:
            # מנטרלים את הכפתורים בהודעת הזרימה שבוטלה, כדי שלא תישאר אינטראקטיבית.
            try:
                await event.client.edit_message(chat_id, trip_message_id, buttons=None)
            except Exception:
                pass
            session.trip_message_id = None
        try:
            await event.delete()
        except Exception:
            pass
        await event.respond(LOCATION_PROMPT_MESSAGE, buttons=Button.clear(), parse_mode="html")

    @client.on(events.CallbackQuery(pattern=rb"^loc:request"))
    async def handle_loc_request(event: events.CallbackQuery.Event) -> None:
        await event.answer()
        await event.respond(LOCATION_PROMPT_MESSAGE, buttons=location_request_keyboard(), parse_mode="html")
