"""Verify a vector PMTiles archive: header, zoom range, tile count, decoded layers.
Usage: python -I verify.py <archive.pmtiles>   (needs: pmtiles, mapbox-vector-tile)"""
import gzip, math, sys
from pmtiles.reader import Reader, MmapSource
import mapbox_vector_tile as mvt

path = sys.argv[1]
with open(path, "rb") as f:
    r = Reader(MmapSource(f))
    h = r.header()
    print({k: h[k] for k in ("min_zoom", "max_zoom", "addressed_tiles_count",
                              "tile_entries_count", "tile_contents_count", "tile_compression")})
    print("size bytes:", __import__("os").path.getsize(path))

    def tile(z, lat, lon):
        n = 2 ** z
        x = int((lon + 180) / 360 * n)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        d = r.get(z, x, y)
        if d is None:
            return None
        if d[:2] == b"\x1f\x8b":
            d = gzip.decompress(d)
        return mvt.decode(d)

    for z in (14, 10):
        t = tile(z, 32.0853, 34.7818)  # Tel Aviv
        print(f"--- z{z} Tel Aviv tile layers:")
        for name, layer in t.items():
            gt = {}
            for ft in layer["features"]:
                k = ft["geometry"]["type"]; gt[k] = gt.get(k, 0) + 1
            print(" ", name, len(layer["features"]), gt)
        for lname in ("transportation", "water", "place"):
            if lname in t and t[lname]["features"]:
                print("  sample", lname, t[lname]["features"][0]["properties"])
        hits = set()
        for layer in t.values():
            for ft in layer["features"]:
                for k, v in ft["properties"].items():
                    if isinstance(v, str) and "תל אביב" in v:
                        hits.add((k, v))
        print("  Hebrew 'תל אביב' hits:", sorted(hits)[:6])
