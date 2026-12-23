import _testenv  # noqa: F401
import unittest


class TelethonPinTest(unittest.TestCase):
    def test_webview_button_class_exists(self):
        # bot/keyboards/inline.py imports this; newer telethon releases dropped it.
        from telethon.tl.types import KeyboardButtonWebView
        self.assertTrue(KeyboardButtonWebView)


if __name__ == "__main__":
    unittest.main()
