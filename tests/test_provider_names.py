import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data"))

from build_db import normalize_provider  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
