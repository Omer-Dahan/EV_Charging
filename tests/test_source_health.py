import _testenv  # noqa: F401
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data"))

import build_db  # noqa: E402
from source_health import SourceFailure, check_response_body, evaluate  # noqa: E402

ERROR_BODY = {
    "errors": [{"messageKey": "Message ID: 1 DmsException was thrown", "errorType": "UNEXPECTED_ERROR"}],
    "success": False,
}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SourceHealthTests(unittest.TestCase):
    def test_error_body_is_a_failure(self):
        with self.assertRaises(SourceFailure) as cm:
            check_response_body("afcon", ERROR_BODY)
        self.assertEqual(cm.exception.source, "afcon")

    def test_afcon_fetch_with_200_error_body_fails_loudly(self):
        resp = _Resp(json.dumps(ERROR_BODY).encode())
        with mock.patch.object(build_db.urllib.request, "urlopen", return_value=resp):
            with redirect_stdout(io.StringIO()), self.assertRaises(SourceFailure):
                build_db.fetch_afcon()

    def test_zero_after_nonzero_is_failed(self):
        lines, failed = evaluate({"afcon": 0, "zen": 5}, {"afcon": 120, "zen": 5})
        self.assertIn("afcon", failed)
        self.assertNotIn("zen", failed)
        self.assertTrue(any("FAILED" in l and "afcon" in l for l in lines))

    def test_zero_with_no_history_is_not_failed(self):
        _, failed = evaluate({"afcon": 0}, {})
        self.assertEqual(failed, {})


if __name__ == "__main__":
    unittest.main()
