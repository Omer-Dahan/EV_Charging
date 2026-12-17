"""עזרים משותפים ל-handlers."""
import re

CANCEL_PATTERN = r"^(?:/cancel|(?:❌\s*)?ביטול$)"
CANCEL_RE = re.compile(CANCEL_PATTERN)


def is_cancel(text: str) -> bool:
    """מחזיר True אם ההודעה היא פקודת או כפתור ביטול."""
    return bool(CANCEL_RE.match(text))
