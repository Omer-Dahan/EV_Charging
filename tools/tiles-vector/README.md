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
