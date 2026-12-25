import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "publish_stations.sh"


class PublishScriptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def publish(self, content, *args):
        stations = self.tmp / "stations.json"
        stations.write_text(content, encoding="utf-8")
        env = dict(
            os.environ,
            EV_STATIONS_FILE=str(stations),
            EV_API_ENV=str(self.tmp / "absent.env"),
        )
        return subprocess.run(
            ["bash", str(SCRIPT), "--skip-export", *args],
            cwd=self.tmp,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    @staticmethod
    def rows(count):
        return json.dumps([{"id": i, "lat": 32.0, "lng": 34.8} for i in range(count)])

    def test_good_file_passes(self):
        result = self.publish(self.rows(3000), "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3000 rows", result.stdout)

    def test_short_file_is_refused(self):
        self.assertEqual(self.publish(self.rows(10), "--dry-run").returncode, 4)

    def test_non_json_file_is_refused(self):
        self.assertEqual(self.publish("<html></html>", "--dry-run").returncode, 4)

    def test_missing_credentials_file_is_refused(self):
        result = self.publish(self.rows(3000))
        self.assertEqual(result.returncode, 3, result.stderr)


if __name__ == "__main__":
    unittest.main()
