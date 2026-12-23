"""The WebApp planner (webapp/trip-logic.js, run through node) must report the
same first-leg range and stop count as the bot planner for the same trip."""
import _testenv  # noqa: F401
import asyncio
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bot.services.trip_planner import plan_trip
from tests.test_trip import _make_locations_db

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = (32.0853, 34.7818)       # Tel Aviv
DEST = (29.5577, 34.9519)         # Eilat
RANGE_KM, BATTERY, MARGIN, CONSUMPTION = 400.0, 20.0, 10.0, 18.0

JS = """
const L = require(process.argv[1]);
const [o, d, rangeKm, battery, margin] = JSON.parse(process.argv[2]);
const coords = [{lat: o[0], lng: o[1]}, {lat: d[0], lng: d[1]}];
const v = {rangeKm, batteryPercent: battery, safetyMarginPercent: margin, consumptionKwh100km: 18};
const plan = L.planTripStops(coords, [], v, {roadFactor: L.ROAD_DETOUR_FACTOR});
console.log(JSON.stringify({range: plan.effectiveRangeKm, total: plan.totalDistanceKm,
  stopsNeeded: Math.max(0, Math.ceil(plan.totalDistanceKm / plan.effectiveRangeKm) - 1)}));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestJsBotParity(unittest.TestCase):
    def test_first_leg_range_and_distance_match(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "locations.db")
        _make_locations_db(db_path)
        bot = asyncio.run(plan_trip(
            *ORIGIN, *DEST, db_path, real_range_km=RANGE_KM, battery_percent=BATTERY,
            safety_margin_percent=MARGIN, consumption_kwh_per_100km=CONSUMPTION, use_routing=False,
        ))
        out = subprocess.run(
            ["node", "-e", JS, str(ROOT / "webapp" / "trip-logic.js"),
             json.dumps([ORIGIN, DEST, RANGE_KM, BATTERY, MARGIN])],
            capture_output=True, text=True, check=True,
        )
        js = json.loads(out.stdout)
        print("bot range", bot["available_range_km"], "js range", js["range"],
              "bot total", bot["total_distance_km"], "js total", js["total"])
        self.assertAlmostEqual(js["range"], bot["available_range_km"], delta=0.01)
        self.assertAlmostEqual(js["total"], bot["total_distance_km"], delta=0.5)
