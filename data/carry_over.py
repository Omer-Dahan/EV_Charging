"""Carry-over step for a database rebuild.

`build_db.py` rebuilds the `locations` table from scratch. Three things are
not produced by any fetcher and would be lost silently:

  * the `approx` flag (location precision) per station,
  * rows removed by hand (data/removed_stations.json),
  * the exclusion of stations outside the country.

`carry_over()` restores them on a *copy* of the database and returns a report
of what it carried, what it could not match and what it dropped. It also
restores the row ids of matched stations, so the export of the rebuilt copy
lines up with the shipped webapp/stations.json.

It never writes to the reference database and refuses to run on it.
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA_DIR = Path(__file__).resolve().parent
REPO_ROOT = DATA_DIR.parent
LIVE_DB = DATA_DIR / "ev_stations.db"
REMOVED_PATH = DATA_DIR / "removed_stations.json"

# Same box the manual cleanup used to decide a station is outside the country.
ISRAEL_BBOX = {"lat_min": 29.4, "lat_max": 33.4, "lng_min": 34.2, "lng_max": 35.95}


def _keys(row: Dict[str, Any]) -> List[Tuple]:
    """Match keys, strongest first: the source id, then name plus position."""
    keys: List[Tuple] = []
    if row.get("cello_id"):
        keys.append(("cello", row["cello_id"]))
    if row.get("lat") is not None and row.get("lng") is not None:
        keys.append(("pos", row.get("name"), round(row["lat"], 5), round(row["lng"], 5)))
    else:
        keys.append(("nopos", row.get("name"), row.get("address"), row.get("city")))
    return keys


def _index(rows: List[Dict[str, Any]]) -> Dict[Tuple, List[int]]:
    idx: Dict[Tuple, List[int]] = {}
    for i, row in enumerate(rows):
        for k in _keys(row):
            idx.setdefault(k, []).append(i)
    return idx


def _match(row: Dict[str, Any], idx: Dict[Tuple, List[int]], used: set) -> Optional[int]:
    for k in _keys(row):
        for i in idx.get(k, []):
            if i not in used:
                return i
    return None


def _read(path: str, readonly: bool) -> List[Dict[str, Any]]:
    uri = f"file:{path}?mode=ro" if readonly else path
    conn = sqlite3.connect(uri, uri=readonly)
    conn.row_factory = sqlite3.Row
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(locations)")]
        sel = ", ".join(cols)
        return [dict(r) for r in conn.execute(f"SELECT {sel} FROM locations ORDER BY id")]
    finally:
        conn.close()


def is_foreign(row: Dict[str, Any]) -> bool:
    lat, lng = row.get("lat"), row.get("lng")
    if lat is None or lng is None:
        return False
    b = ISRAEL_BBOX
    return not (b["lat_min"] <= lat <= b["lat_max"] and b["lng_min"] <= lng <= b["lng_max"])


def carry_over(new_db: str, reference_db: str = str(LIVE_DB),
               removed_path: str = str(REMOVED_PATH)) -> Dict[str, Any]:
    """Restore hand-made state onto a rebuilt copy (`new_db`, modified in place)."""
    if Path(new_db).resolve() == LIVE_DB.resolve() or \
            Path(new_db).resolve() == Path(reference_db).resolve():
        raise ValueError("carry_over only runs on a copy, never on the tracked database")

    reference = _read(reference_db, readonly=True)
    rows = _read(new_db, readonly=False)
    removed = json.loads(Path(removed_path).read_text(encoding="utf-8"))

    ref_idx = _index(reference)
    removed_idx = _index(removed)

    # Which new rows correspond to a reference row (one to one).
    ref_used: set = set()
    new_to_ref: Dict[int, int] = {}
    for i, row in enumerate(rows):
        j = _match(row, ref_idx, ref_used)
        if j is not None:
            ref_used.add(j)
            new_to_ref[i] = j

    report: Dict[str, Any] = {
        "rows_before": len(rows),
        "removed_by_hand": [], "removed_not_present": 0,
        "dropped_foreign": [],
        "approx_carried": 0, "approx_unmatched": [],
        "ids_restored": 0, "new_rows": 0,
        "missing_from_rebuild": 0, "missing_by_source": {},
    }

    drop: set = set()
    # 1. hand-made removals (a row that still matches a kept reference row stays)
    rem_used: set = set()
    for i, row in enumerate(rows):
        if i in new_to_ref:
            continue
        r = _match(row, removed_idx, rem_used)
        if r is not None:
            rem_used.add(r)
            drop.add(i)
            report["removed_by_hand"].append(
                {"id": row["id"], "name": row.get("name"),
                 "reason": removed[r].get("_removal_reason")})
    report["removed_not_present"] = len(removed) - len(rem_used)

    # 2. stations outside the country
    for i, row in enumerate(rows):
        if i not in drop and is_foreign(row):
            drop.add(i)
            report["dropped_foreign"].append(
                {"id": row["id"], "name": row.get("name"),
                 "lat": row.get("lat"), "lng": row.get("lng")})

    kept = [(i, r) for i, r in enumerate(rows) if i not in drop]

    # 3. approx flag + stable ids
    for j, ref in enumerate(reference):
        if j in ref_used:
            continue
        report["missing_from_rebuild"] += 1
        src = (ref.get("sources") or "unknown").split(",")[0]
        report["missing_by_source"][src] = report["missing_by_source"].get(src, 0) + 1
        if ref.get("approx") == 1:
            report["approx_unmatched"].append({"id": ref["id"], "name": ref.get("name")})

    taken = {reference[new_to_ref[i]]["id"] for i, _ in kept if i in new_to_ref}
    next_id = max([r["id"] for r in reference] + [0]) + 1
    out: List[Dict[str, Any]] = []
    for i, row in kept:
        row = dict(row)
        if i in new_to_ref:
            ref = reference[new_to_ref[i]]
            if row["id"] != ref["id"]:
                report["ids_restored"] += 1
            row["id"] = ref["id"]
            if ref.get("approx") == 1:
                row["approx"] = 1
                report["approx_carried"] += 1
            else:
                row["approx"] = row.get("approx") or 0
        else:
            report["new_rows"] += 1
            while next_id in taken:
                next_id += 1
            row["id"] = next_id
            taken.add(next_id)
            row["approx"] = row.get("approx") or 0
        out.append(row)

    conn = sqlite3.connect(new_db)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(locations)")]
        if "approx" not in cols:
            conn.execute("ALTER TABLE locations ADD COLUMN approx INTEGER NOT NULL DEFAULT 0")
            cols.append("approx")
        conn.execute("DELETE FROM locations")
        marks = ", ".join("?" for _ in cols)
        conn.executemany(
            f"INSERT INTO locations ({', '.join(cols)}) VALUES ({marks})",
            [tuple(r.get(c) for c in cols) for r in sorted(out, key=lambda r: r["id"])])
        conn.commit()
    finally:
        conn.close()

    report["rows_after"] = len(out)
    return report


def format_report(rep: Dict[str, Any]) -> str:
    lines = [
        "carry-over report",
        f"  rows: {rep['rows_before']} -> {rep['rows_after']}",
        f"  carried: approx flag on {rep['approx_carried']} stations, "
        f"ids restored on {rep['ids_restored']}",
        f"  dropped: {len(rep['removed_by_hand'])} removed by hand, "
        f"{len(rep['dropped_foreign'])} outside the country",
        f"  could not match: {len(rep['approx_unmatched'])} approx stations, "
        f"{rep['removed_not_present']} hand removals already absent",
        f"  new in this build (no earlier row): {rep['new_rows']}",
        f"  earlier rows missing from this build: {rep['missing_from_rebuild']}",
    ]
    for src, n in sorted(rep["missing_by_source"].items()):
        lines.append(f"    - first source {src}: {n}")
    for a in rep["approx_unmatched"]:
        lines.append(f"    ! approx station not found: id={a['id']} {a['name']}")
    return "\n".join(lines)


def rebuild_safely(workdir: Optional[str] = None) -> Path:
    """Rebuild on a copy under `workdir`, carry over, export. Live files untouched."""
    import build_db
    sys.path.insert(0, str(REPO_ROOT / "webapp"))
    import export_stations

    work = Path(workdir or tempfile.mkdtemp(prefix="ev_rebuild_"))
    work.mkdir(parents=True, exist_ok=True)
    reference = work / "reference.db"
    src = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True)
    dst = sqlite3.connect(reference)
    src.backup(dst)
    src.close()
    dst.close()
    target = work / "ev_stations.db"
    shutil.copy2(reference, target)

    build_db.build_database(str(target))
    print(format_report(carry_over(str(target), str(reference))))
    out = work / "stations.json"
    export_stations.export(str(target), str(out))
    print(f"rebuilt copy: {target}\nexport: {out}\n(the tracked files were not touched)")
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workdir", help="directory for the copy (default: a new temp dir)")
    rebuild_safely(ap.parse_args().workdir)
