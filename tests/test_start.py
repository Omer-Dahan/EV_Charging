import _testenv  # noqa: F401
from _helpers import make_mock_on
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from bot.handlers.start import get_welcome_message, register_handlers
from bot.storage.users_db import init_users_db


class TestStartHandler(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.users_db_path = os.path.join(self.temp_dir.name, "test_users.db")
        await init_users_db(self.users_db_path)

        mock_client = MagicMock()
        self.handlers = []

        mock_client.on = make_mock_on(self.handlers)
        register_handlers(mock_client)
        self.handle_start = self.handlers[0][1]

    async def asyncTearDown(self):
        self.temp_dir.cleanup()

    async def test_start_creates_user_row_and_sends_welcome(self):
        event = AsyncMock()
        event.chat_id = 4242
        event.is_private = True
        event.get_sender = AsyncMock(return_value=SimpleNamespace(first_name="Dana", username="dana_ev"))

        with patch("bot.handlers.start.settings") as mock_settings:
            mock_settings.users_db_path = self.users_db_path
            await self.handle_start(event)

        event.respond.assert_awaited_once()
        self.assertEqual(event.respond.call_args[0][0], get_welcome_message())

        conn = sqlite3.connect(self.users_db_path)
        try:
            row = conn.execute(
                "SELECT chat_id, first_name, username FROM users WHERE chat_id = ?",
                (4242,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row, (4242, "Dana", "dana_ev"))

    async def test_start_logs_sender_fetch_failure_and_still_creates_user(self):
        event = AsyncMock()
        event.chat_id = 5353
        event.is_private = True
        event.get_sender = AsyncMock(side_effect=ConnectionError("rpc timeout"))

        with patch("bot.handlers.start.settings") as mock_settings, \
                self.assertLogs("bot.handlers.start", level="WARNING") as logs:
            mock_settings.users_db_path = self.users_db_path
            await self.handle_start(event)

        self.assertTrue(any("Could not fetch sender" in line for line in logs.output))
        event.respond.assert_awaited_once()

        conn = sqlite3.connect(self.users_db_path)
        try:
            row = conn.execute(
                "SELECT chat_id, first_name, username FROM users WHERE chat_id = ?",
                (5353,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row, (5353, "", ""))

    async def test_start_does_not_swallow_programming_error(self):
        event = AsyncMock()
        event.chat_id = 6464
        event.is_private = True
        event.get_sender = AsyncMock(return_value=SimpleNamespace(first_name="Avi", username="avi"))

        with patch("bot.handlers.start.settings") as mock_settings, \
                patch("bot.handlers.start.ensure_user", AsyncMock(side_effect=TypeError("bad call"))):
            mock_settings.users_db_path = self.users_db_path
            with self.assertRaises(TypeError):
                await self.handle_start(event)

    @unittest.skipUnless((Path(__file__).resolve().parent.parent / "data" / "ev_stations.db").exists(), "local station data not present")
    def test_site_count_and_search_hints_come_from_shared_sources(self):
        from bot.config import settings
        from bot.handlers import callbacks, location, trip_screens
        from bot.handlers.common import SEARCH_COORDS_HINT, SEARCH_TEXT_HINT
        from bot.handlers.start import get_welcome_message

        # Current live DB count (3,564) rounds to כ-3,600 and is not hard-coded as 3,500
        self.assertIn("כ-3,600", get_welcome_message(settings.db_path))
        self.assertIn("כ-3,600", callbacks.get_info_how_message(settings.db_path))

        # Shared hint strings appear in all five places
        for msg in (
            get_welcome_message(settings.db_path),
            callbacks.get_info_how_message(settings.db_path),
            location.NO_GEOCODE_RESULTS.format(query="x"),
            location.LOCATION_PROMPT_MESSAGE,
            location.MISSING_CITY_MESSAGE,
            trip_screens.render_missing_city()[0],
        ):
            self.assertIn(SEARCH_TEXT_HINT, msg)
            self.assertIn(SEARCH_COORDS_HINT, msg)

        # Updating a temp DB updates the count automatically
        db_path = os.path.join(self.temp_dir.name, "dynamic_stations.db")
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, lat REAL, lng REAL)")
        conn.executemany(
            "INSERT INTO locations (lat, lng) VALUES (?, ?)",
            [(32.0, 34.8)] * 4210,
        )
        conn.commit()
        conn.close()
        self.assertIn("כ-4,200", get_welcome_message(db_path))
        self.assertIn("כ-4,200", callbacks.get_info_how_message(db_path))


if __name__ == "__main__":
    unittest.main()
