"""One-off: derive data/water_mask.bin from the committed-once OSM raster tiles.

The coordinate guard (`coordinate_guards.py`) must decide offline whether a point
is in water. The Israel boundary polygon in data/israel_boundary.json includes
territorial waters, so it cannot do that. The basemap tiles already used by the
app paint every water body (sea, Kinneret, Dead Sea) in one flat colour, so a
z10 tile pyramid level is turned into a 1 bit/pixel mask (about 130 m per pixel).

Run once, commit the output; nothing at runtime reads the tiles or the network.
Usage: python data/build_water_mask.py [path/to/israel-z6-13.mbtiles]
"""
import io
import sqlite3
import sys
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

DATA_DIR = Path(__file__).resolve().parent
DEFAULT_TILES = DATA_DIR.parent / "tools" / "tiles" / "israel-z6-13.mbtiles"
OUT = DATA_DIR / "water_mask.bin"
ZOOM = 10
WATER_RGB = (170, 211, 223)  # OSM standard style water fill
TOLERANCE = 6


def build(tiles_path: Path) -> None:
    conn = sqlite3.connect(f"file:{tiles_path}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT tile_column, tile_row, tile_data FROM tiles WHERE zoom_level=?", (ZOOM,)).fetchall()
    top = (1 << ZOOM) - 1
    tiles = {(c, top - r): d for c, r, d in rows}  # mbtiles rows are TMS, flip to XYZ
    x0, x1 = min(k[0] for k in tiles), max(k[0] for k in tiles)
    y0, y1 = min(k[1] for k in tiles), max(k[1] for k in tiles)
    mask = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), dtype=bool)
    for (x, y), data in tiles.items():
        rgb = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)
        water = (np.abs(rgb - np.array(WATER_RGB)) <= TOLERANCE).all(axis=2)
        mask[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = water
    header = f"{ZOOM} {x0} {y0} {mask.shape[1]} {mask.shape[0]}\n".encode()
    OUT.write_bytes(header + zlib.compress(np.packbits(mask).tobytes(), 9))
    print(f"{OUT.name}: {OUT.stat().st_size} bytes, grid {mask.shape[1]}x{mask.shape[0]}, "
          f"{mask.mean():.1%} water")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TILES)
