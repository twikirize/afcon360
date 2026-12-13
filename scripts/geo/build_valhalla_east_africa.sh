#!/usr/bin/env bash
# Reproducible East Africa Valhalla runtime build. Source PBFs never leave the runner.
set -Eeuo pipefail

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 BUILD_ROOT OUTPUT_DIR VALHALLA_IMAGE" >&2
  exit 2
fi
BUILD_ROOT=$1
OUTPUT_DIR=$2
VALHALLA_IMAGE=$3
case "$BUILD_ROOT" in "$RUNNER_TEMP"/*) ;; *) echo "Build root must be under RUNNER_TEMP" >&2; exit 2 ;; esac

rm -rf "$BUILD_ROOT"
mkdir -p "$BUILD_ROOT/downloads" "$BUILD_ROOT/custom_files" \
  "$BUILD_ROOT/runtime/pamoja-valhalla-east-africa" "$OUTPUT_DIR"
CUSTOM_FILES="$BUILD_ROOT/custom_files"
RUNTIME_DIR="$BUILD_ROOT/runtime/pamoja-valhalla-east-africa"

log() { printf '\n[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
free_kb() { df -Pk "$BUILD_ROOT" | awk 'NR == 2 {print $4}'; }
require_free_gib() {
  local required=$1 stage=$2 avail
  avail=$(free_kb)
  printf 'Free disk before %s: %.2f GiB (need %s GiB)\n' "$stage" \
    "$(awk -v kb="$avail" 'BEGIN {printf "%.2f", kb/1024/1024}')" "$required"
  (( avail >= required * 1024 * 1024 )) || { echo "Insufficient disk before $stage" >&2; exit 1; }
}

log "Runner resources"
nproc
free -h
df -h "$BUILD_ROOT"
require_free_gib 8 "PBF download"

KENYA_FILE="$BUILD_ROOT/downloads/kenya.osm.pbf"
UGANDA_FILE="$BUILD_ROOT/downloads/uganda.osm.pbf"
TANZANIA_FILE="$BUILD_ROOT/downloads/tanzania.osm.pbf"

KENYA_EFFECTIVE_URL=$(curl -fLsS --retry 5 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 3600 -o "$KENYA_FILE" -w '%{url_effective}' https://download.geofabrik.de/africa/kenya-latest.osm.pbf)
UGANDA_EFFECTIVE_URL=$(curl -fLsS --retry 5 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 3600 -o "$UGANDA_FILE" -w '%{url_effective}' https://download.geofabrik.de/africa/uganda-latest.osm.pbf)
TANZANIA_EFFECTIVE_URL=$(curl -fLsS --retry 5 --retry-all-errors --retry-delay 5 --connect-timeout 30 --max-time 3600 -o "$TANZANIA_FILE" -w '%{url_effective}' https://download.geofabrik.de/africa/tanzania-latest.osm.pbf)

KENYA_SIZE=$(stat -c '%s' "$KENYA_FILE")
UGANDA_SIZE=$(stat -c '%s' "$UGANDA_FILE")
TANZANIA_SIZE=$(stat -c '%s' "$TANZANIA_FILE")
for item in "Kenya:$KENYA_FILE:$KENYA_SIZE" "Uganda:$UGANDA_FILE:$UGANDA_SIZE" "Tanzania:$TANZANIA_FILE:$TANZANIA_SIZE"; do
  size=$(printf '%s' "$item" | awk -F: '{print $NF}')
  path=$(printf '%s' "$item" | cut -d: -f2)
  country=$(printf '%s' "$item" | cut -d: -f1)
  if (( size < 50000000 )); then
    echo "$country PBF too small ($size bytes); likely an error response." >&2
    file "$path" || true
    exit 1
  fi
done

KENYA_STAMP=$(osmium fileinfo -g header.option.osmosis_replication_timestamp "$KENYA_FILE" 2>/dev/null || true)
UGANDA_STAMP=$(osmium fileinfo -g header.option.osmosis_replication_timestamp "$UGANDA_FILE" 2>/dev/null || true)
TANZANIA_STAMP=$(osmium fileinfo -g header.option.osmosis_replication_timestamp "$TANZANIA_FILE" 2>/dev/null || true)
if [[ -z "$KENYA_STAMP" || -z "$UGANDA_STAMP" || -z "$TANZANIA_STAMP" ]]; then
  echo "A Geofabrik PBF has no replication timestamp in its header." >&2
  exit 1
fi
if [[ "$KENYA_STAMP" != "$UGANDA_STAMP" || "$KENYA_STAMP" != "$TANZANIA_STAMP" ]]; then
  printf 'Refusing to merge different OSM snapshots: Kenya=%s Uganda=%s Tanzania=%s\n' \
    "$KENYA_STAMP" "$UGANDA_STAMP" "$TANZANIA_STAMP" >&2
  exit 1
fi
KENYA_SHA=$(sha256sum "$KENYA_FILE" | awk '{print $1}')
UGANDA_SHA=$(sha256sum "$UGANDA_FILE" | awk '{print $1}')
TANZANIA_SHA=$(sha256sum "$TANZANIA_FILE" | awk '{print $1}')
SOURCE_TIMESTAMP=$KENYA_STAMP
SOURCE_DATE=$(printf '%s' "$SOURCE_TIMESTAMP" | cut -c1-10)

log "Merging same-snapshot regional extracts; osmium merge deduplicates shared OSM objects"
MERGED_PBF="$CUSTOM_FILES/east-africa.osm.pbf"
osmium merge --progress -o "$MERGED_PBF" "$KENYA_FILE" "$UGANDA_FILE" "$TANZANIA_FILE"
osmium fileinfo "$MERGED_PBF"
MERGED_SIZE=$(stat -c '%s' "$MERGED_PBF")
(( MERGED_SIZE > 500000000 )) || { echo "Merged PBF is unexpectedly small" >&2; exit 1; }
rm -rf "$BUILD_ROOT/downloads"
require_free_gib 6 "Valhalla tile generation"

log "Pulling the official scripted image"
docker pull "$VALHALLA_IMAGE"
IMAGE_DIGEST=$(docker image inspect "$VALHALLA_IMAGE" --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{else}}{{.Id}}{{end}}')
IMAGE_ID=$(docker image inspect "$VALHALLA_IMAGE" --format '{{.Id}}')
IMAGE_UID=$(docker run --rm --entrypoint id "$VALHALLA_IMAGE" -u)
IMAGE_GID=$(docker run --rm --entrypoint id "$VALHALLA_IMAGE" -g)
chown -R "$IMAGE_UID:$IMAGE_GID" "$CUSTOM_FILES"
VALHALLA_VERSION=$(docker run --rm --entrypoint valhalla_service "$VALHALLA_IMAGE" --version 2>&1 | head -n 1 || true)

log "Building graph, admins, timezones and valhalla_tiles.tar"
# Keep the official image ENTRYPOINT and CMD contract; do not wrap it in bash -c.
docker run --rm --name pamoja-valhalla-build \
  -v "$CUSTOM_FILES:/custom_files" \
  -e use_tiles_ignore_pbf=False \
  -e force_rebuild=False \
  -e build_tar=True \
  -e build_admins=True \
  -e build_time_zones=True \
  -e build_elevation=False \
  -e build_transit=False \
  -e use_default_speeds_config=True \
  -e serve_tiles=False \
  -e server_threads=4 \
  "$VALHALLA_IMAGE" build_tiles 2>&1 | tee "$BUILD_ROOT/build.log"

for name in valhalla_tiles.tar valhalla.json admins.sqlite timezones.sqlite default_speeds.json; do
  test -s "$CUSTOM_FILES/$name" || { echo "Missing build output: $name" >&2; find "$CUSTOM_FILES" -maxdepth 2 -type f -printf '%p %s bytes\n'; exit 1; }
  cp -a "$CUSTOM_FILES/$name" "$RUNTIME_DIR/$name"
done
if [[ -s "$CUSTOM_FILES/file_hashes.txt" ]]; then
  cp -a "$CUSTOM_FILES/file_hashes.txt" "$RUNTIME_DIR/file_hashes.txt"
fi
chown -R "$IMAGE_UID:$IMAGE_GID" "$RUNTIME_DIR"
(cd "$RUNTIME_DIR" && md5sum valhalla_tiles.tar > .file_hashes.txt)

jq -e '
  .mjolnir.tile_extract == "/custom_files/valhalla_tiles.tar"
  and .mjolnir.tile_dir == "/custom_files/valhalla_tiles"
  and .mjolnir.admin == "/custom_files/admins.sqlite"
  and .mjolnir.timezone == "/custom_files/timezones.sqlite"
' "$RUNTIME_DIR/valhalla.json" >/dev/null || {
  echo "valhalla.json has unexpected runtime paths" >&2
  jq '.mjolnir | {tile_dir,tile_extract,admin,timezone}' "$RUNTIME_DIR/valhalla.json" >&2
  exit 1
}

jq -n \
  --arg region "East Africa (Kenya, Uganda, Tanzania)" \
  --arg snapshot "$SOURCE_TIMESTAMP" \
  --arg build_time "$(date -u +%FT%TZ)" \
  --arg commit "$GITHUB_SHA" \
  --arg run_id "$GITHUB_RUN_ID" \
  --arg image "$VALHALLA_IMAGE" \
  --arg image_digest "$IMAGE_DIGEST" \
  --arg image_id "$IMAGE_ID" \
  --arg version "$VALHALLA_VERSION" \
  --arg kenya_url "$KENYA_EFFECTIVE_URL" \
  --arg uganda_url "$UGANDA_EFFECTIVE_URL" \
  --arg tanzania_url "$TANZANIA_EFFECTIVE_URL" \
  --arg kenya_stamp "$KENYA_STAMP" \
  --arg uganda_stamp "$UGANDA_STAMP" \
  --arg tanzania_stamp "$TANZANIA_STAMP" \
  --arg kenya_sha "$KENYA_SHA" \
  --arg uganda_sha "$UGANDA_SHA" \
  --arg tanzania_sha "$TANZANIA_SHA" \
  --argjson kenya_size "$KENYA_SIZE" \
  --argjson uganda_size "$UGANDA_SIZE" \
  --argjson tanzania_size "$TANZANIA_SIZE" \
  --argjson merged_size "$MERGED_SIZE" \
  '{
    schema_version:1, region:$region, source_replication_timestamp:$snapshot,
    build_timestamp_utc:$build_time, source_commit:$commit, workflow_run_id:$run_id,
    valhalla_image:$image, valhalla_image_digest_or_id:$image_digest,
    valhalla_image_id:$image_id, valhalla_version:$version, merged_pbf_bytes:$merged_size,
    source_extracts:[
      {country:"Kenya",url:$kenya_url,replication_timestamp:$kenya_stamp,size_bytes:$kenya_size,sha256:$kenya_sha},
      {country:"Uganda",url:$uganda_url,replication_timestamp:$uganda_stamp,size_bytes:$uganda_size,sha256:$uganda_sha},
      {country:"Tanzania",url:$tanzania_url,replication_timestamp:$tanzania_stamp,size_bytes:$tanzania_size,sha256:$tanzania_sha}
    ]
  }' > "$RUNTIME_DIR/build_metadata.json"

cat > "$RUNTIME_DIR/ATTRIBUTION.txt" <<'ATTRIBUTION'
OpenStreetMap data
Copyright OpenStreetMap contributors.
The OpenStreetMap data in this routing dataset is available under the Open
Data Commons Open Database License (ODbL) 1.0.
https://www.openstreetmap.org/copyright
https://opendatacommons.org/licenses/odbl/1-0/

Geographic extracts: Geofabrik GmbH — https://www.geofabrik.de/
Source extracts: Kenya, Uganda and Tanzania from download.geofabrik.de.
ATTRIBUTION

if find "$RUNTIME_DIR" -type f \( -name '*.osm.pbf' -o -name '*.pbf' \) -print -quit | grep -q .; then
  echo "PBF source accidentally included in the runtime package" >&2
  exit 1
fi
test ! -d "$RUNTIME_DIR/valhalla_tiles" || { echo "Unpacked graph directory should not be exported" >&2; exit 1; }
tar -tf "$RUNTIME_DIR/valhalla_tiles.tar" | sed -n '1,5p'

log "Verifying runtime-only package in a clean container (no source PBFs)"
docker run -d --name pamoja-valhalla-verify \
  -p 127.0.0.1:18002:8002 \
  -v "$RUNTIME_DIR:/custom_files" \
  -e use_tiles_ignore_pbf=True \
  -e force_rebuild=False \
  -e build_tar=True \
  -e build_admins=False \
  -e build_time_zones=False \
  -e build_elevation=False \
  -e build_transit=False \
  -e use_default_speeds_config=False \
  -e serve_tiles=True \
  -e server_threads=2 \
  "$VALHALLA_IMAGE" build_tiles

cleanup_verify() { docker rm -f pamoja-valhalla-verify >/dev/null 2>&1 || true; }
trap cleanup_verify EXIT
ready=0
for attempt in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:18002/status > "$BUILD_ROOT/status.json"; then ready=1; break; fi
  if ! docker inspect -f '{{.State.Running}}' pamoja-valhalla-verify 2>/dev/null | grep -q true; then
    docker logs pamoja-valhalla-verify >&2 || true
    exit 1
  fi
  sleep 5
done
if (( ready != 1 )); then docker logs pamoja-valhalla-verify >&2 || true; echo "Valhalla /status timed out" >&2; exit 1; fi
cat "$BUILD_ROOT/status.json"

test_route() {
  label=$1; olat=$2; olon=$3; dlat=$4; dlon=$5
  response="$BUILD_ROOT/route-$label.json"
  log "Testing $label"
  curl -fsS --connect-timeout 20 --max-time 180 \
    -H 'Content-Type: application/json' \
    -d "{\"locations\":[{\"lat\":$olat,\"lon\":$olon},{\"lat\":$dlat,\"lon\":$dlon}],\"costing\":\"auto\",\"units\":\"kilometers\"}" \
    http://127.0.0.1:18002/route > "$response"
  jq -e '.trip.status == 0 and (.trip.summary.length | type == "number" and . > 0) and (.trip.summary.time | type == "number" and . > 0)' "$response" >/dev/null || {
    jq '{trip_status:.trip.status,summary:.trip.summary,error:.error,status_message:.status_message}' "$response" >&2
    echo "Routing verification failed: $label" >&2
    exit 1
  }
  jq -r '"PASS '"$label"': \(.trip.summary.length) km, \(.trip.summary.time) seconds"' "$response"
}
test_route kampala_nairobi 0.3476 32.5825 -1.286389 36.817223
test_route nairobi_dar_es_salaam -1.286389 36.817223 -6.792354 39.208328
test_route kampala_dar_es_salaam 0.3476 32.5825 -6.792354 39.208328
cleanup_verify
trap - EXIT

# The validation startup may update valhalla.json and create its hash marker.
# Generate checksums only after that runtime-only verification has completed.
(cd "$RUNTIME_DIR" && find . -maxdepth 1 -type f ! -name SHA256SUMS -printf '%P\0' | sort -z | xargs -0 sha256sum > SHA256SUMS)

log "Creating the compressed runtime tar only"
DATA_DATE=$(printf '%s' "$SOURCE_DATE" | tr -d '-')
ARCHIVE="$OUTPUT_DIR/pamoja-valhalla-east-africa-$DATA_DATE.tar.gz"
TEMP_TAR="$BUILD_ROOT/pamoja-valhalla-east-africa.tar"
tar --sort=name --mtime="$SOURCE_TIMESTAMP" --owner=0 --group=0 --numeric-owner \
  -cf "$TEMP_TAR" -C "$BUILD_ROOT/runtime" pamoja-valhalla-east-africa
gzip -n -9 -c "$TEMP_TAR" > "$ARCHIVE"
rm -f "$TEMP_TAR"
tar -tzf "$ARCHIVE" >/dev/null

ARCHIVE_BYTES=$(stat -c '%s' "$ARCHIVE")
ARCHIVE_SHA256=$(sha256sum "$ARCHIVE" | awk '{print $1}')
printf 'Export: %s\nSize: %s bytes\nSHA-256: %s\n' "$ARCHIVE" "$ARCHIVE_BYTES" "$ARCHIVE_SHA256"
printf 'archive_path=%s\narchive_bytes=%s\narchive_sha256=%s\n' \
  "$ARCHIVE" "$ARCHIVE_BYTES" "$ARCHIVE_SHA256" >> "$GITHUB_OUTPUT"

{
  echo "## East Africa Valhalla export"
  echo
  echo "- **OSM snapshot:** $SOURCE_TIMESTAMP"
  echo "- **Valhalla image digest:** $IMAGE_DIGEST"
  echo "- **Archive:** \`$(basename "$ARCHIVE")\`"
  echo "- **Size:** $ARCHIVE_BYTES bytes"
  echo "- **SHA-256:** \`$ARCHIVE_SHA256\`"
  echo "- **Tests:** /status and Kampala–Nairobi, Nairobi–Dar es Salaam, Kampala–Dar es Salaam passed."
  echo "- **Production:** no deployment or configuration change performed."
} >> "$GITHUB_STEP_SUMMARY"
log "Build and validation completed"
