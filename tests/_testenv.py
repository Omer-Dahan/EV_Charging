"""Make the suite runnable on a fresh clone, which has neither .env nor the gitignored data caches.

Import this module before anything from bot/ or data/. It only fills in what is missing, so a
developer machine with a real .env and city_centers_cache.json keeps using them.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "data"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

for _k, _v in {
    "TELEGRAM_API_ID": "1",
    "TELEGRAM_API_HASH": "test",
    "BOT_TOKEN": "1:test",
    "DB_PATH": str(ROOT / "data" / "ev_stations.db"),
    "USERS_DB_PATH": str(ROOT / "users.db"),
}.items():
    os.environ.setdefault(_k, _v)

import junk_rows  # noqa: E402

if not junk_rows.CITY_CENTERS_PATH.exists():
    _real = junk_rows.load_city_centers

    def _load_city_centers_or_empty(path=junk_rows.CITY_CENTERS_PATH):
        try:
            return _real(path)
        except FileNotFoundError:
            return {}

    junk_rows.load_city_centers = _load_city_centers_or_empty
