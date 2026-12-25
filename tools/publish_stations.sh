#!/usr/bin/env bash
# Publishes the station file to the private R2 bucket that ev-api serves from.
# Usage: publish_stations.sh [--skip-export] [--dry-run]
# Exit codes: 2 bad usage, 3 no credentials, 4 broken station file, 5 uploaded copy differs.
set -euo pipefail

die() {
  local code=$1
  shift
  printf 'publish_stations: %s\n' "$*" >&2
  exit "$code"
}

skip_export=0
dry_run=0
for arg in "$@"; do
  case $arg in
    --skip-export) skip_export=1 ;;
    --dry-run) dry_run=1 ;;
    *) die 2 "unknown argument: $arg" ;;
  esac
done

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python=${EV_PYTHON:-$HOME/venvs/main/bin/python}
object=ev-data/stations/current.json

if ((!dry_run)); then
  env_file=${EV_API_ENV:-$HOME/.config/cloudflare/ev-api.env}
  [[ -f $env_file ]] || die 3 "credentials file not found: $env_file"
  # Without the directory part, "." would search PATH instead of reading this file.
  [[ $env_file == */* ]] || env_file=./$env_file
  set -a
  # shellcheck disable=SC1090
  . "$env_file"
  set +a
  for name in CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID; do
    [[ -n ${!name:-} ]] || die 3 "$name is not set in $env_file"
  done
fi

file=${EV_STATIONS_FILE:-$root/webapp/stations.json}
[[ $file == /* ]] || file=$PWD/$file
cd -- "$root"

if ((!skip_export)); then
  "$python" webapp/export_stations.py
fi

rows=$("$python" - "$file" <<'PY'
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        rows = json.load(handle)
except (OSError, ValueError) as error:
    sys.exit(f"cannot read the station file: {error}")
if not isinstance(rows, list) or len(rows) < 3000:
    sys.exit("expected a JSON list of at least 3000 rows")
for index, row in enumerate(rows):
    if not isinstance(row, dict) or any(row.get(key) is None for key in ("id", "lat", "lng")):
        sys.exit(f"row {index} lacks id, lat or lng")
print(len(rows))
PY
) || die 4 "refusing to publish $file"

bytes=$(($(wc -c <"$file")))
md5=$(md5sum <"$file")
md5=${md5%% *}

if ((dry_run)); then
  echo "dry run: would upload $file to $object ($rows rows, $bytes bytes, md5 $md5)"
  exit 0
fi

wrangler() {
  CI=1 WRANGLER_SEND_METRICS=false worker/node_modules/.bin/wrangler "$@"
}

# --remote is mandatory: without it wrangler writes to a local emulator and still reports success.
wrangler r2 object put "$object" --file "$file" \
  --content-type "application/json; charset=utf-8" --remote --config worker/wrangler.toml

copy=$(mktemp)
trap 'rm -f -- "$copy"' EXIT
wrangler r2 object get "$object" --file "$copy" --remote --config worker/wrangler.toml
cmp -s -- "$file" "$copy" || die 5 "the object in the bucket differs from $file"

echo "published $object: $rows rows, $bytes bytes, md5 $md5"
