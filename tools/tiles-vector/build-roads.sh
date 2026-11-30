#!/usr/bin/env bash
# Country-wide roads-only band, no station clip. Same OSM extract, bounds and schema as build.sh, but
# only transportation, transportation_name, water, waterway, water_name, boundary and place are kept
# (building, housenumber, poi, aerodrome_label, aeroway, landcover, landuse, park, mountain_peak dropped).
# Output: israel-vector-roads-z<min>-<max>.pmtiles (z12-13 by default, z12 only when min = max).
# Usage: build-roads.sh <workdir-with-planetiler.jar-and-pbf> [minzoom=12] [maxzoom=13] [heap=6g]
set -euo pipefail
WORK=${1:?workdir}
MIN=${2:-12}
MAX=${3:-13}
HEAP=${4:-6g}
HERE=$(cd "$(dirname "$0")" && pwd)
export JAVA_HOME=${JDK21_HOME:-/mnt/dev-ssd/hermes-vm/toolchains/jdk21}
name=z$MIN-$MAX; [ "$MIN" = "$MAX" ] && name=z$MIN
"$JAVA_HOME/bin/java" -Xmx"$HEAP" -jar "$WORK/planetiler.jar" \
  --osm-path="$WORK/israel-and-palestine-latest.osm.pbf" \
  --bounds=34.20,29.30,35.95,33.40 --minzoom="$MIN" --maxzoom="$MAX" \
  --only-layers=transportation,transportation_name,water,waterway,water_name,boundary,place \
  --download --storage=mmap \
  --download_dir="$WORK/sources" --tmp="$WORK/tmp" \
  --output="$HERE/israel-vector-roads-$name.pmtiles" --force
