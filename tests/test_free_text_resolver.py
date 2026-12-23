import _testenv  # noqa: F401
import unittest
from unittest.mock import AsyncMock, patch

from bot.handlers import location, trip
from bot.handlers.location import (
    MISSING_CITY_MESSAGE,
    NO_GEOCODE_RESULTS,
    GEOCODE_CHOICE_MESSAGE,
)
from bot.states import get_session, user_states
from tests.test_trip_flow import FakeClient, FakeMessageEvent


class FreeTextResolverBranchTests(unittest.IsolatedAsyncioTestCase):
    chat_id = 710

    def setUp(self):
        user_states.clear()
        self.session = get_session(self.chat_id)

    def tearDown(self):
        user_states.clear()

    async def test_location_all_five_branches(self):
        client = FakeClient()
        location.register_handlers(client)

        with patch.object(location, "ensure_user", AsyncMock()), \
             patch.object(location, "execute_search", AsyncMock()) as mock_search, \
             patch.object(location, "geocode", AsyncMock()) as mock_geo:
            # 1. Plain coordinates
            await client.dispatch(FakeMessageEvent(self.chat_id, "32.0853, 34.7818"))
            mock_geo.assert_not_awaited()
            mock_search.assert_awaited_once()
            self.assertAlmostEqual(mock_search.await_args.args[2], 32.0853)
            self.assertAlmostEqual(mock_search.await_args.args[3], 34.7818)
            self.assertEqual(mock_search.await_args.kwargs["location_name"], "32.0853, 34.7818")
            mock_search.reset_mock()

            # 2. Missing comma (no city)
            ev_nocomma = FakeMessageEvent(self.chat_id, "רוטשילד")
            await client.dispatch(ev_nocomma)
            mock_geo.assert_not_awaited()
            mock_search.assert_not_awaited()
            self.assertEqual(ev_nocomma.respond.await_args.args[0], MISSING_CITY_MESSAGE)

            # 3. Comma pair -> 1 geocode candidate
            mock_geo.return_value = [{"lat": 32.81, "lng": 34.99, "name": "הרצל 7, חיפה"}]
            await client.dispatch(FakeMessageEvent(self.chat_id, "הרצל 7, חיפה"))
            mock_geo.assert_awaited_once_with("הרצל 7, חיפה")
            mock_search.assert_awaited_once_with(
                unittest.mock.ANY, self.chat_id, 32.81, 34.99, location_name="הרצל 7, חיפה"
            )
            mock_search.reset_mock()
            mock_geo.reset_mock()

            # 4. Comma pair -> several candidates
            cands = [
                {"lat": 32.81, "lng": 34.99, "name": "הרצל 7, חיפה"},
                {"lat": 32.07, "lng": 34.77, "name": "הרצל 7, תל אביב"},
            ]
            mock_geo.return_value = cands
            ev_many = FakeMessageEvent(self.chat_id, "הרצל, ישראל")
            await client.dispatch(ev_many)
            self.assertEqual(self.session.geocode_candidates, cands)
            self.assertIn("הרצל, ישראל", ev_many.respond.await_args_list[-1].args[0])
            self.assertEqual(
                ev_many.respond.await_args_list[-1].args[0],
                GEOCODE_CHOICE_MESSAGE.format(query="הרצל, ישראל"),
            )
            mock_geo.reset_mock()

            # 5. Comma pair -> 0 candidates
            mock_geo.return_value = []
            ev_none = FakeMessageEvent(self.chat_id, "איןמקוםכזה, ארץ")
            await client.dispatch(ev_none)
            self.assertEqual(
                ev_none.respond.await_args_list[-1].args[0],
                NO_GEOCODE_RESULTS.format(query="איןמקוםכזה, ארץ"),
            )

    async def test_trip_all_five_branches(self):
        client = FakeClient()
        trip.register_handlers(client)
        self.session.trip_message_id = 10

        with patch.object(trip, "geocode", AsyncMock()) as mock_geo:
            # 1. Plain coordinates
            self.session.trip_state = "awaiting_destination"
            ev_coords = FakeMessageEvent(self.chat_id, "29.5570, 34.9520")
            await client.dispatch(ev_coords)
            mock_geo.assert_not_awaited()
            self.assertEqual(self.session.trip_destination["name"], "29.5570, 34.9520")
            self.assertEqual(self.session.trip_state, "awaiting_origin")

            # 2. Missing comma
            self.session.trip_state = "awaiting_destination"
            ev_nocomma = FakeMessageEvent(self.chat_id, "רוטשילד")
            await client.dispatch(ev_nocomma)
            mock_geo.assert_not_awaited()
            self.assertIn("בלי שם יישוב", ev_nocomma.client.edit_message.await_args.args[2])

            # 3. Comma pair -> 1 geocode candidate
            self.session.trip_state = "awaiting_destination"
            mock_geo.return_value = [{"lat": 32.81, "lng": 34.99, "name": "הרצל 7, חיפה"}]
            await client.dispatch(FakeMessageEvent(self.chat_id, "הרצל 7, חיפה"))
            self.assertEqual(self.session.trip_destination["name"], "הרצל 7, חיפה")
            self.assertEqual(self.session.trip_state, "awaiting_origin")
            mock_geo.reset_mock()

            # 4. Comma pair -> several candidates
            self.session.trip_state = "awaiting_destination"
            cands = [
                {"lat": 32.81, "lng": 34.99, "name": "הרצל 7, חיפה"},
                {"lat": 32.07, "lng": 34.77, "name": "הרצל 7, תל אביב"},
            ]
            mock_geo.return_value = cands
            ev_many = FakeMessageEvent(self.chat_id, "הרצל, ישראל")
            await client.dispatch(ev_many)
            self.assertEqual(self.session.trip_geocode_candidates, cands)
            self.assertIn("נמצאו כמה מיקומים", ev_many.client.edit_message.await_args.args[2])
            mock_geo.reset_mock()

            # 5. Comma pair -> 0 candidates
            self.session.trip_state = "awaiting_destination"
            mock_geo.return_value = []
            ev_none = FakeMessageEvent(self.chat_id, "איןמקוםכזה, ארץ")
            await client.dispatch(ev_none)
            self.assertIn("לא מצאנו את", ev_none.client.edit_message.await_args.args[2])


if __name__ == "__main__":
    unittest.main()
