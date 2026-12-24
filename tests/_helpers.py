"""Helpers shared by several test modules (the stubs that were copy-pasted per test)."""
import os
import tempfile
import unittest

from bot.storage.users_db import init_users_db


def make_mock_on(handlers):
    """Return a stand-in for ``client.on`` that records ``(event_builder, handler)`` in ``handlers``."""
    def mock_on(event_builder):
        def decorator(f):
            handlers.append((event_builder, f))
            return f
        return decorator
    return mock_on


class UsersDbTestCase(unittest.IsolatedAsyncioTestCase):
    """Gives each test a temp dir with an initialised ``test_users.db`` at ``self.users_db_path``."""

    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.users_db_path = os.path.join(self.temp_dir.name, "test_users.db")
        await init_users_db(self.users_db_path)

    async def asyncTearDown(self):
        self.temp_dir.cleanup()
