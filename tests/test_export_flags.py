import _testenv  # noqa: F401
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "webapp"))

import export_stations  # noqa: E402
import identity_flag  # noqa: E402


def export_rows(rows):
    with tempfile.TemporaryDirectory() as d:
        db, out = Path(d) / "t.db", Path(d) / "o.json"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, name, address, city, lat, lng, "
                     "provider_id, provider_name, max_per_kwh, connectors, is_gov_official, approx, sources)")
        conn.executemany("INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()
        export_stations.export(db, out)
        return {s["id"]: s for s in json.loads(out.read_text(encoding="utf-8"))}


def r(i, name, sources, lat=32.0, lng=34.8, gov=0, approx=0):
    return (i, name, name, "תל אביב", lat, lng, None, "Test", None, "[]", gov, approx, sources)


class IdentityFlagTests(unittest.TestCase):
    def test_generic_names(self):
        for n in ("עמדת DC 40KW", "מגרש 23", "בניין 401", "12345"):
            self.assertTrue(identity_flag.generic_name(n), n)
        self.assertFalse(identity_flag.generic_name("קניון עזריאלי"))

    def test_flag_set_and_absent(self):
        out = export_rows([
            r(1, "עמדת DC 40KW", "cello,data_gov", 32.0, 34.8),
            r(2, "הרצל 5, תל אביב", "cello", 32.1, 34.9),
            r(4, "מגרש 23", "cello", 32.3, 34.9),
            r(3, "Some Mall Parking", "cello,data_gov,evm", 32.2, 34.9, gov=1),
        ])
        self.assertEqual(out[1]["u"], 1)
        self.assertEqual(out[4]["u"], 1)
        self.assertNotIn("u", out[2])
        self.assertNotIn("u", out[3])
        self.assertEqual(out[3]["g"], 1)
        self.assertNotIn("approx", out[3])

    def test_g_and_approx_unchanged(self):
        out = export_rows([r(1, "Some Mall Parking", "cello", gov=1, approx=1)])
        self.assertEqual((out[1]["g"], out[1]["approx"], "u" in out[1]), (1, 1, False))

    def test_export_sets_wal_journal_mode(self):
        with tempfile.TemporaryDirectory() as d:
            db, out = Path(d) / "t.db", Path(d) / "o.json"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, name, address, city, lat, lng, "
                         "provider_id, provider_name, max_per_kwh, connectors, is_gov_official, approx, sources)")
            conn.execute("INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", r(1, "Some Mall Parking", "cello"))
            conn.commit()
            conn.close()
            export_stations.export(db, out)
            conn = sqlite3.connect(db)
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            conn.close()
            self.assertEqual(mode.lower(), "wal")


if __name__ == "__main__":
    unittest.main()
