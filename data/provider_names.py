"""One canonical map from provider_id to the operator name the user sees.

A row's display name comes from its provider_id, never from whatever string a feed
sent. Government-feed rows carry no provider_id and put the id in the name column
(for example "AfconEv"); that bare string is looked up in the same map.

  YELLOW        rows merged with the Paz/Yellow network keep that name on purpose
  EXCLUDED      ids that are test or simulator artefacts, not operators: the rows
                are reported and removed, never renamed

Usage: python data/provider_names.py [db]   (applies the map to `locations`, prints the operator list)
"""
import re
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

LIVE_DB = Path(__file__).resolve().parent / "ev_stations.db"

YELLOW = "Yellow"


def _key(s: str) -> str:
    return re.sub(r"[^0-9a-z֐-׿]", "", s.lower())


PROVIDER_ID_NAMES: Dict[str, str] = {
    "Advice": "Advice",
    "AdviceCPW": "Advice",
    "AfconEv": "ON-EV",
    "AmisraGreen": "AmisraGreen",
    "DoralUrban": "Doral Urban Energy",
    "EVlink": "EvLink",
    "EdgeControl": "EdgeControl",
    "Elexify": "Elexify",
    "Enova": "Enova",
    "Ev4u": "SYNC",
    "EvEdge": "EvEdge",
    "EvTech": "EvTech",
    "GenCell": "GenCell",
    "Gnrgy": "Gnrgy",
    "Greems": "Greems",
    "Greenspot": "Greenspot",
    "InterEv": "InterEV",
    "Lishatech": "Energy One",
    "LishatechCEL": "Energy One",
    "LishatechCPW": "Energy One",
    "Nofar": "Nofar",
    "ScalaEv": "Scala Energy",
    "SevenEv": "Seven EV",
    "ShayCohen": "EV-PLUG",
    "SonolEvi": "SonolEvi",
    "ViMore": "ViMore",
    "Xeed": "XeeD",
    "ZenEv": "Zen Energy",
    "ZenEvCEP": "Zen Energy",
}

EXCLUDED_IDS = {"CelloSIM"}  # Cello simulator / QA records

_BY_KEY = {_key(k): v for k, v in PROVIDER_ID_NAMES.items()}
_EXCLUDED_KEYS = {_key(k) for k in EXCLUDED_IDS}


def is_excluded(provider_id: Optional[str], raw_name: Optional[str]) -> bool:
    return any(_key(s) in _EXCLUDED_KEYS for s in (provider_id, raw_name) if s)


def display_name(provider_id: Optional[str], raw_name: Optional[str]) -> Optional[str]:
    """The operator name to show for a row (None when the row has no operator)."""
    raw = (raw_name or "").strip()
    if raw and _key(raw) == _key(YELLOW):
        return YELLOW
    for s in (provider_id, raw_name):
        if s and s.strip() and _key(s) in _BY_KEY:
            return _BY_KEY[_key(s)]
    from build_db import normalize_provider
    return normalize_provider(raw_name)


def apply_to_db(conn: sqlite3.Connection) -> Tuple[int, List[Tuple[int, str, str]]]:
    """Rename every row to its canonical name and delete excluded rows.

    Returns (renamed count, [(id, name, provider) of removed rows])."""
    cur = conn.cursor()
    removed, renamed = [], 0
    for lid, name, pid, pname in cur.execute(
            "SELECT id, name, provider_id, provider_name FROM locations").fetchall():
        if is_excluded(pid, pname):
            removed.append((lid, name, pname or pid))
            continue
        new = display_name(pid, pname)
        if new != pname:
            cur.execute("UPDATE locations SET provider_name = ? WHERE id = ?", (new, lid))
            renamed += 1
    for lid, _, _ in removed:
        cur.execute("DELETE FROM locations WHERE id = ?", (lid,))
    conn.commit()
    return renamed, removed


def operator_counts(conn: sqlite3.Connection) -> List[Tuple[str, int]]:
    return conn.execute(
        "SELECT provider_name, COUNT(*) FROM locations "
        "WHERE provider_name IS NOT NULL AND provider_name != '' "
        "GROUP BY provider_name ORDER BY 2 DESC, 1").fetchall()


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else str(LIVE_DB)
    con = sqlite3.connect(path)
    n, gone = apply_to_db(con)
    print(f"renamed {n} rows; excluded and removed {len(gone)}: {gone}")
    ops = operator_counts(con)
    print(f"{len(ops)} operators:")
    for name, cnt in ops:
        print(f"  {cnt:5d}  {name}")
