#!/usr/bin/env bash
# Station-clipped z15-only archive: zoom 15 for tiles within <buffer_km> of any station in webapp/stations.json.
# planetiler gets --minzoom=15 --maxzoom=15 so the archive does not repeat the zooms of the base z0-14 archive.
# planetiler 0.10.2 ignores --polygon (verified: a 0.5 km single-station polygon gave the same 85,344,089
# byte archive), so the full z15 is built into the workdir and station_clip.py drops tiles outside the buffer.
# Usage: build-station-z15.sh <workdir-with-planetiler.jar-and-pbf> [buffer_km, default 2] [heap, default 6g]
# Needs PY=<python with shapely+pmtiles> (default: python3).
set -euo pipefail
WORK=${1:?workdir}
KM=${2:-2}
HEAP=${3:-6g}
PY=${PY:-python3}
HERE=$(cd "$(dirname "$0")" && pwd)
export JAVA_HOME=${JDK21_HOME:-/mnt/dev-ssd/hermes-vm/toolchains/jdk21}
mkdir -p "$WORK/station"
FULL="$WORK/station/full-z15.pmtiles"
if [ ! -f "$FULL" ]; then
  "$JAVA_HOME/bin/java" -Xmx"$HEAP" -jar "$WORK/planetiler.jar" \
    --osm-path="$WORK/israel-and-palestine-latest.osm.pbf" \
    --bounds=34.20,29.30,35.95,33.40 --minzoom=15 --maxzoom=15 \
    --download --storage=mmap \
    --download_dir="$WORK/sources" --tmp="$WORK/tmp" \
    --output="$FULL" --force
fi
"$PY" -I "$HERE/station_clip.py" clip "$HERE/../../webapp/stations.json" "$KM" "$FULL" \
  "$HERE/israel-vector-station-z15.pmtiles"
