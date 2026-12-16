"""The rows the station feed refuses to ship, as one reusable set of ids.

webapp/export_stations.py drops junk rows and excluded operators, then blocks on
suspect coordinates. The bot reads the same table, so it asks this module which ids
to leave out and the two surfaces cannot drift apart.
"""
import sqlite3
from typing import Set

import coordinate_guards
import junk_rows
import provider_names


def rejected_ids(conn: sqlite3.Connection) -> Set[int]:
    cols = {c[1] for c in conn.execute("PRAGMA table_info(locations)")}
    pid = "provider_id" if "provider_id" in cols else "NULL"
    cur = conn.execute(
        f"SELECT id, name, address, city, lat, lng, {pid} AS provider_id, provider_name, sources "
        "FROM locations WHERE lat IS NOT NULL AND lng IS NOT NULL")
    names = [d[0] for d in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]

    skip = {f["id"] for f in junk_rows.check_rows(rows)}
    skip |= {r["id"] for r in rows if provider_names.is_excluded(r["provider_id"], r["provider_name"])}
    kept = [r for r in rows if r["id"] not in skip]
    guarded = coordinate_guards.unwaived(
        coordinate_guards.check_rows(kept, coordinate_guards.read_mates(conn)),
        coordinate_guards.load_waivers())
    return skip | {f["id"] for f in guarded}
