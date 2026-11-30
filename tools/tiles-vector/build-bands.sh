#!/usr/bin/env bash
# Three zoom-band archives that replace the single z0-14 archive:
#   israel-vector-z0-11.pmtiles    z0-11, whole country, no clip
#   israel-vector-z12-13.pmtiles   z12-13, clipped to a 10 km buffer union around every station
#   israel-vector-z14.pmtiles      z14 only, clipped to a 6 km buffer union around every station
# Same planetiler flags, bounds and schema as build.sh. planetiler 0.10.2 ignores --polygon, so the
# station bands are built country-wide into the workdir and station_clip.py drops tiles outside the buffer.
# Usage: build-bands.sh <workdir-with-planetiler.jar-and-pbf> [heap, default 6g]
# Needs PY=<python with shapely+pmtiles> (default: python3).
set -euo pipefail
WORK=${1:?workdir}
HEAP=${2:-6g}
PY=${PY:-python3}
HERE=$(cd "$(dirname "$0")" && pwd)
export JAVA_HOME=${JDK21_HOME:-/mnt/dev-ssd/hermes-vm/toolchains/jdk21}
mkdir -p "$WORK/bands"

build() { # <min> <max> <output>
  "$JAVA_HOME/bin/java" -Xmx"$HEAP" -jar "$WORK/planetiler.jar" \
    --osm-path="$WORK/israel-and-palestine-latest.osm.pbf" \
    --bounds=34.20,29.30,35.95,33.40 --minzoom="$1" --maxzoom="$2" \
    --download --storage=mmap \
    --download_dir="$WORK/sources" --tmp="$WORK/tmp" \
    --output="$3" --force
}

build 0 11 "$HERE/israel-vector-z0-11.pmtiles"
for band in "12 13 10" "14 14 6"; do
  set -- $band
  name=z$1-$2; [ "$1" = "$2" ] && name=z$1
  full="$WORK/bands/full-$name.pmtiles"
  [ -f "$full" ] || build "$1" "$2" "$full"
  "$PY" -I "$HERE/station_clip.py" clip "$HERE/../../webapp/stations.json" "$3" "$full" \
    "$HERE/israel-vector-$name.pmtiles"
done
