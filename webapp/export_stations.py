"""
מייצא את מאגר עמדות הטעינה (data/ev_stations.db) לקובץ JSON קומפקטי
עבור ה-WebApp הסטטי (webapp/stations.json).

הרצה:
    python3 webapp/export_stations.py
"""
import json
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = REPO_ROOT / "data" / "ev_stations.db"
OUT_PATH = Path(__file__).resolve().parent / "stations.json"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "data"))
import coordinate_guards  # noqa: E402
import identity_flag  # noqa: E402
import junk_rows  # noqa: E402
import manual_stations  # noqa: E402
import provider_names  # noqa: E402
import unlocated_stations  # noqa: E402
from bot.services.station_search import CONNECTOR_NAMES, parse_connectors  # noqa: E402


def short_connectors(connectors_raw: str) -> list[dict]:
    connectors = parse_connectors(connectors_raw)

    best_power: dict[str, float] = {}
    for c in connectors:
        standard = c.get("standard", "OTHER")
        label = CONNECTOR_NAMES.get(standard, "Other")
        power = c.get("maxPower") or 0
        try:
            power = float(power)
        except (TypeError, ValueError):
            power = 0.0
        if power > best_power.get(label, -1):
            best_power[label] = power

    return [{"t": label, "kw": int(kw)} for label, kw in best_power.items()]


def max_power(connectors_short: list[dict]) -> float:
    return max((c["kw"] for c in connectors_short), default=0)


def export(db_path=DB_PATH, out_path=OUT_PATH) -> None:
    manual_stations.restore(db_path)
    conn = sqlite3.connect(db_path)
    mode = conn.execute("PRAGMA journal_mode").fetchone()
    if not mode or str(mode[0]).lower() != "wal":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    cols = {c[1] for c in conn.execute("PRAGMA table_info(locations)")}
    has_pid = "provider_id" in cols
    rows = conn.execute(
        """
        SELECT id, name, address, city, lat, lng, {provider_id} AS provider_id, provider_name,
               max_per_kwh, connectors, is_gov_official, approx, sources, {marked} AS marked
        FROM locations
        WHERE lat IS NOT NULL AND lng IS NOT NULL
        """.format(provider_id="provider_id" if has_pid else "NULL",
               marked="identity_unconfirmed" if "identity_unconfirmed" in cols else "0")
    ).fetchall()
    mates = coordinate_guards.read_mates(conn)
    unlocated = unlocated_stations.resolve(conn)["left"]
    conn.close()
    if unlocated:
        print(f"{len(unlocated)} rows have no coordinates and are not exported:")
        for u in unlocated:
            print(f"  {u['name']} | {u['city'] or '-'}")

    # Test records, private installations, placeholder and name-contradicted rows are
    # reported and left out; nothing is moved to a guessed coordinate.
    dropped = junk_rows.check_rows([dict(r) for r in rows])
    if dropped:
        print(junk_rows.format_findings(dropped))
    skip = {f["id"] for f in dropped}
    skip |= {r["id"] for r in rows if provider_names.is_excluded(r["provider_id"], r["provider_name"])}
    rows = [r for r in rows if r["id"] not in skip]

    # Blocking: a row in water, or contradicted by another feed, must not ship silently.
    coordinate_guards.assert_clean([dict(r) for r in rows], mates)

    stations = []
    for row in rows:
        connectors = short_connectors(row["connectors"])
        station = {
            "id": row["id"],
            "n": row["name"],
            "a": row["address"],
            "c": row["city"],
            "lat": round(row["lat"], 6),
            "lng": round(row["lng"], 6),
            "p": provider_names.display_name(row["provider_id"], row["provider_name"]) or "",
            "pr": row["max_per_kwh"],
            "mp": max_power(connectors),
            "cn": connectors,
            "g": 1 if row["is_gov_official"] == 1 else 0,
        }
        if row["approx"] == 1:
            station["approx"] = 1
        if identity_flag.is_unconfirmed(row["name"], row["sources"], row["marked"]):
            station["u"] = 1
        stations.append(station)

    Path(out_path).write_text(
        json.dumps(stations, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    flagged = [st for st in stations if st.get("u")]
    print(f"exported {len(stations)} stations -> {out_path}")
    print(f"{len(flagged)} rows carry the identity-unconfirmed flag u:")
    for st in flagged:
        print(f"  {st['id']} | {st['n']} | {st['p']}")


if __name__ == "__main__":
    export()
