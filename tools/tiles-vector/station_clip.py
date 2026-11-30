"""Helper for build-station-z15.sh.
  clip  <stations.json> <buffer_km> <in.pmtiles> <out.pmtiles>   keep only tiles that touch the union of station buffers
(planetiler 0.10.2 ignores --polygon, so the clip is done on the finished archive.)
Run with the scratch venv that has shapely and pmtiles: python -I station_clip.py ..."""
import json, math, sys
from shapely.geometry import Point, box
from shapely.ops import unary_union

LAT0 = 31.8                      # equirectangular local metres, fine for a 1.5 km buffer
KX = 111320 * math.cos(math.radians(LAT0))
KY = 110574

def union(stations, km):
    pts = [Point(s["lng"] * KX, s["lat"] * KY).buffer(km * 1000, 16) for s in stations]
    return unary_union(pts)

def tile_box(z, x, y):
    n = 2 ** z
    def lon(i): return i / n * 360 - 180
    def lat(j): return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * j / n))))
    w, e, no, so = lon(x), lon(x + 1), lat(y), lat(y + 1)
    return box(w * KX, so * KY, e * KX, no * KY)

def cmd_clip(a):
    from pmtiles.reader import Reader, MmapSource, all_tiles
    from pmtiles.writer import Writer
    from pmtiles.tile import zxy_to_tileid
    from shapely.prepared import prep
    st = json.load(open(a[0])); km = float(a[1])
    g = union(st, km)
    print(f"buffer {km} km: {len(st)} stations, union area {g.area / 1e6:.0f} km2, parts {len(getattr(g, 'geoms', [g]))}")
    pg = prep(g)
    kept = total = 0
    with open(a[2], "rb") as fi, open(a[3], "wb") as fo:
        r = Reader(MmapSource(fi)); h = r.header(); meta = r.metadata()
        w = Writer(fo); zs = set()
        for (z, x, y), data in all_tiles(MmapSource(fi)):
            total += 1
            if pg.intersects(tile_box(z, x, y)):
                w.write_tile(zxy_to_tileid(z, x, y), data); kept += 1; zs.add(z)
        hd = {k: h[k] for k in ("tile_type", "tile_compression", "min_lon_e7", "min_lat_e7",
                                "max_lon_e7", "max_lat_e7", "center_zoom", "center_lon_e7", "center_lat_e7")}
        hd["min_zoom"], hd["max_zoom"] = min(zs), max(zs)
        w.finalize(hd, meta)
    print(f"kept {kept} of {total} tiles")

if __name__ == "__main__":
    {"clip": cmd_clip}[sys.argv[1]](sys.argv[2:])
