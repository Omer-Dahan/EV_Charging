import _testenv  # noqa: F401
import junk_rows
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "data"))
sys.path.insert(0, str(ROOT / "webapp"))

import build_db  # noqa: E402
import carry_over  # noqa: E402
import export_stations  # noqa: E402

LIVE = ROOT / "data" / "ev_stations.db"
SHIPPED = ROOT / "webapp" / "stations.json"
REMOVED = ROOT / "data" / "removed_stations.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def simulate_rebuild(target: Path) -> None:
    """What a plain build_db run produces from the same sources: no approx
    column, fresh ids, the hand-removed rows and foreign stations back."""
    src = sqlite3.connect(f"file:{LIVE}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    live = [dict(r) for r in src.execute("SELECT * FROM locations ORDER BY id DESC")]
    src.close()
    removed = json.loads(REMOVED.read_text(encoding="utf-8"))
    foreign = [dict(live[0], cello_id="FOREIGN-%d" % i, name="Abroad %d" % i,
                    lat=48.85, lng=2.35 + i) for i in range(3)]
    conn = sqlite3.connect(target)
    build_db.init_db(conn)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(locations)") if r[1] != "id"]
    for row in live + removed + foreign:  # reversed order: ids differ from live
        conn.execute(
            f"INSERT INTO locations ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [row.get(c) for c in cols])
    conn.commit()
    conn.close()


class CarryOverTests(unittest.TestCase):
    @unittest.skipUnless(LIVE.exists() and SHIPPED.exists(), "local station data not present")
    def test_rebuild_on_a_copy_keeps_hand_made_state(self):
        before = sha(LIVE)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "rebuilt.db"
            simulate_rebuild(copy)
            raw = sqlite3.connect(copy)
            self.assertNotIn("approx", [r[1] for r in raw.execute("PRAGMA table_info(locations)")])
            raw.close()

            rep = carry_over.carry_over(str(copy), str(LIVE), str(REMOVED))

            conn = sqlite3.connect(copy)
            rows = conn.execute("SELECT id, cello_id, name, lat, lng, approx FROM locations").fetchall()
            conn.close()
            live = sqlite3.connect(f"file:{LIVE}?mode=ro", uri=True)
            live_approx = {r[0] for r in live.execute("SELECT id FROM locations WHERE approx=1")}
            live.close()

            self.assertEqual({r[0] for r in rows if r[5] == 1}, live_approx)
            self.assertEqual(len(live_approx), rep["approx_carried"])
            self.assertEqual(len(json.loads(REMOVED.read_text())), len(rep["removed_by_hand"]))
            removed_cello = {x["cello_id"] for x in json.loads(REMOVED.read_text()) if x["cello_id"]}
            self.assertFalse(removed_cello & {r[1] for r in rows})
            self.assertEqual(len(rep["dropped_foreign"]), 3)
            self.assertTrue(all(not carry_over.is_foreign({"lat": r[3], "lng": r[4]}) for r in rows))

            out = Path(tmp) / "stations.json"
            export_stations.export(str(copy), str(out))
            got = json.loads(out.read_text(encoding="utf-8"))
            shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
            if not junk_rows.CITY_CENTERS_PATH.exists():
                # shipped stations.json was built with the gitignored city centers; without them
                # the export keeps a couple of settlement-named junk rows, so only compare the flags.
                got = [s for s in got if s["id"] in {x["id"] for x in shipped}]
            self.assertEqual(len(got), len(shipped))
            self.assertEqual({s["id"] for s in got}, {s["id"] for s in shipped})
            self.assertEqual({s["id"] for s in got if s.get("approx")},
                             {s["id"] for s in shipped if s.get("approx")})
        self.assertEqual(sha(LIVE), before)

    def test_refuses_to_run_on_the_tracked_database(self):
        with self.assertRaises(ValueError):
            carry_over.carry_over(str(LIVE))


if __name__ == "__main__":
    unittest.main()
