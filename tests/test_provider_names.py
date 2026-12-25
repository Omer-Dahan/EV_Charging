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

import provider_names  # noqa: E402
from build_db import normalize_provider  # noqa: E402
import export_stations  # noqa: E402

LIVE_DB = ROOT / "data" / "ev_stations.db"


class ProviderNameTests(unittest.TestCase):
    def test_case_spacing_dash_parentheses_are_folded(self):
        pairs = [
            ("ON EV", "ON-EV"),
            ("on-ev", "ON-EV"),
            ("ZEN Energy", "Zen Energy"),
            ("gnrgy", "Gnrgy"),
            ("Xeed", "XeeD"),
            ("Scala", "Scala Energy"),
            ("Energy One (Advice)", "Energy One"),
            ("  Energy  One ", "Energy One"),
        ]
        for raw, canonical in pairs:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_provider(raw), canonical)

    def test_different_brands_stay_apart(self):
        self.assertNotEqual(normalize_provider("Advice"), normalize_provider("Energy One"))
        self.assertNotEqual(normalize_provider("Zen Energy"), normalize_provider("ON-EV"))
        self.assertEqual(normalize_provider("Advice"), "Advice")


class ProviderIdDrivesNameTests(unittest.TestCase):
    def test_provider_id_wins_over_the_feed_string(self):
        self.assertEqual(provider_names.display_name("AfconEv", "whatever the feed said"), "ON-EV")
        self.assertEqual(provider_names.display_name("Lishatech", "Xyz"), "Energy One")

    def test_afcon_resolves_to_on_ev_with_or_without_id(self):
        self.assertEqual(provider_names.display_name("AfconEv", "ON-EV"), "ON-EV")
        self.assertEqual(provider_names.display_name(None, "AfconEv"), "ON-EV")
        self.assertEqual(provider_names.display_name(None, "ZenEvCEP"), "Zen Energy")
        self.assertEqual(provider_names.display_name(None, "Ev4u"), "SYNC")

    def test_simulator_is_excluded_not_renamed(self):
        self.assertTrue(provider_names.is_excluded(None, "CelloSIM"))
        self.assertFalse(provider_names.is_excluded("AfconEv", "ON-EV"))

    def test_no_raw_id_survives_as_a_display_name(self):
        shown = {provider_names.display_name(pid, pid) for pid in provider_names.PROVIDER_ID_NAMES}
        for pid, canonical in provider_names.PROVIDER_ID_NAMES.items():
            if pid != canonical:
                with self.subTest(pid=pid):
                    self.assertNotIn(pid, shown)

    @unittest.skipUnless(LIVE_DB.exists(), "live database not present")
    def test_operator_set_in_table_equals_export(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "stations.json"
            export_stations.export(LIVE_DB, out)
            # A station with no known operator exports p="" (the app filters it out).
            exported = {s["p"] for s in json.loads(out.read_text(encoding="utf-8")) if s["p"]}
        con = sqlite3.connect(LIVE_DB)
        in_table = {n for n, _ in provider_names.operator_counts(con)}
        raw_ids = {p for p, in con.execute("SELECT DISTINCT provider_id FROM locations") if p}
        con.close()
        self.assertEqual(len(in_table), len(exported))
        self.assertEqual(in_table, exported)
        for pid in raw_ids:
            if provider_names.PROVIDER_ID_NAMES.get(pid, pid) != pid:
                self.assertNotIn(pid, in_table)
        self.assertNotIn("CelloSIM", in_table)


if __name__ == "__main__":
    unittest.main()
