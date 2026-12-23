import _testenv  # noqa: F401
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from bot.handlers import admin, location, trip
from bot.handlers.common import CANCEL_PATTERN, is_cancel
from bot.states import get_session, user_states
from tests.test_trip_flow import FakeClient, FakeMessageEvent


class TestCancelMatcher(unittest.TestCase):
    def setUp(self):
        user_states.clear()

    def tearDown(self):
        user_states.clear()

    def test_accepts_exact_union_of_all_four_matchers(self):
        accepted = [
            "ביטול",
            "❌ ביטול",
            "❌ביטול",
            "❌  ביטול",
            "❌\tביטול",
            "/cancel",
            "/cancel something",
        ]
        for s in accepted:
            with self.subTest(text=s):
                self.assertTrue(is_cancel(s))

        rejected = [
            "",
            "   ",
            "ביטול בבקשה",
            "לא ביטול",
            "cancel",
            "/start",
            "תל אביב, ישראל",
        ]
        for s in rejected:
            with self.subTest(text=s):
                self.assertFalse(is_cancel(s))

    def test_location_and_trip_filters_ignore_cancel_strings(self):
        chat_id = 4242
        session = get_session(chat_id)
        session.trip_state = "awaiting_destination"
        for text in ("ביטול", "❌ ביטול", "❌ביטול", "/cancel"):
            with self.subTest(text=text):
                self.assertFalse(location._is_text_search(FakeMessageEvent(chat_id, text)))
                self.assertFalse(trip._is_trip_text(FakeMessageEvent(chat_id, text)))

    def test_location_cancel_handler_pattern_matches_union(self):
        client = FakeClient()
        location.register_handlers(client)
        cancel_builders = [
            b for b, fn in client.handlers if fn.__name__ == "handle_cancel"
        ]
        self.assertEqual(len(cancel_builders), 1)
        builder = cancel_builders[0]
        self.assertEqual(builder.pattern.__self__.pattern if hasattr(builder.pattern, "__self__") else CANCEL_PATTERN, CANCEL_PATTERN)
        for text in ("ביטול", "❌ ביטול", "❌ביטול", "/cancel"):
            self.assertTrue(builder.pattern(text), text)
        self.assertFalse(builder.pattern("הרצל 7, חיפה"))


class TestAdminWizardCancelUnion(unittest.IsolatedAsyncioTestCase):
    async def test_admin_wizard_accepts_all_cancel_forms(self):
        mock_client = MagicMock()
        handlers = []
        mock_client.on = lambda b: lambda f: handlers.append((b, f)) or f
        admin.register_handlers(mock_client)
        wizard = handlers[2][1]

        admin_id = 999999999
        for text in ("ביטול", "❌ ביטול", "❌ביטול", "/cancel"):
            session = get_session(admin_id)
            session.admin_add_state = "name"
            session.admin_add_data = {"x": 1}
            ev = AsyncMock(sender_id=admin_id, chat_id=admin_id, text=text, geo=None)
            with patch("bot.config.settings.admin_id", admin_id):
                await wizard(ev)
            self.assertIsNone(session.admin_add_state)
            self.assertEqual(session.admin_add_data, {})


if __name__ == "__main__":
    unittest.main()
