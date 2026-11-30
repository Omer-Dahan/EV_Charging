# Vector tiles for Israel (z0-14)

Builds `israel-vector-z0-14.pmtiles` (OpenMapTiles schema, Hebrew `name` labels) from the
Geofabrik extract with planetiler. The archive is not committed.

1. Install Temurin JDK 21 as a tarball (no root) under
   `/mnt/dev-ssd/hermes-vm/toolchains/jdk21` (or set `JDK21_HOME`).
2. In a work directory, download `planetiler.jar` (GitHub releases, v0.10.2 used) and
   `israel-and-palestine-latest.osm.pbf` (download.geofabrik.de/asia). Check the published
   sha256 / md5.
3. `tools/tiles-vector/build.sh <workdir> [heap]` (default heap 6g, about 1 minute; the
   first run also downloads water polygons and Natural Earth into `<workdir>/sources`).
   Do not pass `--nodemap-type=array`: it is for planet builds and thrashes on one country.
4. Check it: `python -I tools/tiles-vector/verify.py tools/tiles-vector/israel-vector-z0-14.pmtiles`
   (needs `pmtiles` and `mapbox-vector-tile`, in a scratch venv).

## Lean variant (driving map)

`tools/tiles-vector/build-lean.sh <workdir> [heap]` builds `israel-vector-lean-z0-14.pmtiles`
with the same bounds, zoom and storage settings, using planetiler's `--exclude-layers` flag to
drop `building`, `housenumber`, `poi`, `aerodrome_label` and `aeroway`. Kept: water, waterway,
water_name, landcover, landuse, park, boundary, transportation, transportation_name, place,
mountain_peak.

Measured (planetiler 0.10.2): lean 69,115,458 bytes vs full 100,322,424 bytes, 31.1% smaller;
15,497 addressed tiles (full: 15,498). `verify.py` on a z14 Tel Aviv tile shows roads, Hebrew
place names and no building layer.

## Station z15 overlay

`build-station-z15.sh <workdir> [buffer_km, default 2]` builds `israel-vector-station-z15.pmtiles`:
zoom 15 only (`--minzoom=15 --maxzoom=15`), tiles within the buffer of any station in
`webapp/stations.json`. planetiler 0.10.2 ignores `--polygon` (a 0.5 km single-station polygon gave
the identical country-wide archive), so the full z15 is built once into the workdir and
`station_clip.py clip` drops tiles outside the buffer union. Needs shapely and pmtiles.

Measured: 2 km buffer, union 7,568 km2, 9,480 tiles, 57,554,742 bytes (6.07 KB/tile, base archive
6.6 KB). 1.5 km would be 5,436 km2, 7,615 tiles, 53,023,454 bytes. Country-wide z15 is 43,517 tiles,
85,344,089 bytes, so the clip saves 27.8 MB (32.6%). Published as release `tiles-station-z15-v1`.

## Zoom-band archives

`build-bands.sh <workdir> [heap]` builds three archives with the same planetiler flags, bounds and
schema (Hebrew `name:he` kept) as `build.sh`: `israel-vector-z0-11.pmtiles` (whole country),
`israel-vector-z12-13.pmtiles` (10 km station buffer union) and `israel-vector-z14.pmtiles`
(`--minzoom=14 --maxzoom=14`, 6 km buffer union). Station bands are clipped with `station_clip.py`.
Releases: `tiles-z0-11-v1`, `tiles-z12-13-v1`, `tiles-z14-v1`.

| archive | bytes | tiles | bytes/tile |
|---|---|---|---|
| z0-11 | 7,534,681 | 368 | 20,475 |
| z12-13 | 27,463,437 | 2,338 | 11,747 |
| z14 | 58,599,765 | 5,171 | 11,332 |
| station z15 (2 km) | 57,554,742 | 9,480 | 6,071 |

Sum of the four: 151,152,625 bytes (about 151 MB; 144.1 MiB), versus 100,322,424 bytes for the single
z0-14 archive. A Negev point (30.6N, 34.9E) has z11 in the z0-11 archive and no z12-14 tile.

## Roads-only country-wide band

`build-roads.sh <workdir> [min=12] [max=13] [heap]` builds `israel-vector-roads-z12-13.pmtiles` with
`--only-layers=transportation,transportation_name,water,waterway,water_name,boundary,place` and no
station clip, so streets exist everywhere (a Negev z13 tile near Kseifa carries road lines, ref 80 and
Hebrew street names). Release `tiles-roads-z12-13-v1`.

| archive | bytes | tiles | bytes/tile |
|---|---|---|---|
| roads-only z12-13, whole country | 18,133,923 | 3,681 | 4,926 |
| all layers z12-13, 10 km station buffer | 27,463,437 | 2,338 | 11,747 |

The roads-only country-wide band costs less: 9.3 MB (34%) smaller than the clipped all-layers band while
covering 1,343 more tiles. It is under 30 MB, so no z12-only fallback was built.
