#!/usr/bin/env bash
# Lean driving-map build: same as build.sh but without building/housenumber/poi/aerodrome_label/aeroway.
# Uses planetiler's --exclude-layers flag. Output: israel-vector-lean-z0-14.pmtiles.
# Usage: build-lean.sh <workdir-with-planetiler.jar-and-pbf> [heap, default 6g]
set -euo pipefail
WORK=${1:?workdir}
HEAP=${2:-6g}
HERE=$(cd "$(dirname "$0")" && pwd)
export JAVA_HOME=${JDK21_HOME:-/mnt/dev-ssd/hermes-vm/toolchains/jdk21}
"$JAVA_HOME/bin/java" -Xmx"$HEAP" -jar "$WORK/planetiler.jar" \
  --osm-path="$WORK/israel-and-palestine-latest.osm.pbf" \
  --bounds=34.20,29.30,35.95,33.40 --maxzoom=14 \
  --exclude-layers=building,housenumber,poi,aerodrome_label,aeroway \
  --download --storage=mmap \
  --download_dir="$WORK/sources" --tmp="$WORK/tmp" \
  --output="$HERE/israel-vector-lean-z0-14.pmtiles" --force
