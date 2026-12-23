import _testenv  # noqa: F401
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.main import drop_stale_wal_sidecars  # noqa: E402


class StaleWalSidecarTests(unittest.TestCase):
    def test_removes_sidecars_older_than_main_db_and_logs_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "stations.db"
            wal = Path(tmp) / "stations.db-wal"
            shm = Path(tmp) / "stations.db-shm"
            db.write_bytes(b"db")
            wal.write_bytes(b"wal")
            shm.write_bytes(b"shm")

            os.utime(db, (2_000_000, 2_000_000))
            os.utime(wal, (1_000_000, 1_000_000))
            os.utime(shm, (1_500_000, 1_500_000))

            with self.assertLogs(level=logging.INFO) as cm:
                removed = drop_stale_wal_sidecars(str(db))

            self.assertEqual(removed, [str(wal), str(shm)])
            self.assertFalse(wal.exists())
            self.assertFalse(shm.exists())
            self.assertTrue(db.exists())
            self.assertEqual(len(cm.output), 1)

    def test_keeps_sidecars_newer_than_main_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "stations.db"
            wal = Path(tmp) / "stations.db-wal"
            shm = Path(tmp) / "stations.db-shm"
            db.write_bytes(b"db")
            wal.write_bytes(b"wal")
            shm.write_bytes(b"shm")

            os.utime(db, (1_000_000, 1_000_000))
            os.utime(wal, (2_000_000, 2_000_000))
            os.utime(shm, (2_000_000, 2_000_000))

            with self.assertNoLogs(level=logging.DEBUG):
                removed = drop_stale_wal_sidecars(str(db))

            self.assertEqual(removed, [])
            self.assertTrue(wal.exists())
            self.assertTrue(shm.exists())


if __name__ == "__main__":
    unittest.main()
