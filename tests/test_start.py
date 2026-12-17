import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from bot.handlers.start import WELCOME_MESSAGE, register_handlers
from bot.storage.users_db import init_users_db


class TestStartHandler(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.users_db_path = os.path.join(self.temp_dir.name, "test_users.db")
        await init_users_db(self.users_db_path)

        mock_client = MagicMock()
        self.handlers = []

        def mock_on(event_builder):
            def decorator(fn):
                self.handlers.append((event_builder, fn))
                return fn
            return decorator

        mock_client.on = mock_on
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
        self.assertEqual(event.respond.call_args[0][0], WELCOME_MESSAGE)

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


if __name__ == "__main__":
    unittest.main()
