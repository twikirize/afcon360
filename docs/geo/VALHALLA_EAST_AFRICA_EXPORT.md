# Pamoja East Africa Valhalla export

Build a single compressed Valhalla runtime archive for Kenya, Uganda and Tanzania,
with a buffered East Africa routing envelope that retains neighbouring border roads.
The PBF downloads and intermediate build products remain on a GitHub-hosted runner;
they are never committed to Git or downloaded to the developer phone.

## Run

Open GitHub → Actions → **Build East Africa Valhalla export** → **Run workflow**.
The implementation branch also has a one-time push trigger to exercise the pipeline
when its initial commit is pushed.

Download the release asset from the completed run. For archives at least 1.9 GB,
the workflow uploads the compressed tar as a 14-day Actions artifact instead.

## Build and verification

1. Download one Africa PBF snapshot from OpenStreetMap France.
2. Verify its OSM replication timestamp is no more than 60 days old.
3. Extract a buffered East Africa routing envelope (longitude 27 to 43.5,
   latitude -13.5 to 6.5) using Osmium's `complete_ways` strategy. The envelope
   includes the three target countries and neighbouring border connectivity.
4. Delete the full Africa source PBF before tile generation.
5. Build routing graph tiles, the tile tar, admin database, timezone database and
   default speed configuration using the official scripted Valhalla image.
6. Copy only runtime files into the package; exclude source PBFs and unpacked graph
   directories.
7. Start the official image again using the runtime-only package.
8. Verify `/status` and road routes Kampala–Nairobi, Nairobi–Dar es Salaam and
   Kampala–Dar es Salaam.
9. Export `pamoja-valhalla-east-africa-YYYYMMDD.tar.gz`.

The archive contains `valhalla_tiles.tar`, `valhalla.json`, `admins.sqlite`,
`timezones.sqlite`, `default_speeds.json`, hash metadata, build metadata,
checksums and OpenStreetMap attribution.

## Runner constraints

Uses the standard public `ubuntu-24.04` runner (4 CPUs, 16 GB RAM, 14 GB SSD).
Unused preinstalled SDKs are removed to recover disk space. The build checks disk
headroom before PBF download and tile generation and fails closed without creating
a partial export if available storage is insufficient.

The build uses one Africa PBF snapshot, not separate country extracts, so it does not
combine non-history files from different dates. It fails closed when that PBF's
replication timestamp is older than 60 days. The current mirror index listed the
Africa source file as modified on 27 October 2026; inspect the exact internal
replication timestamp in the generated build metadata before production use.

## Safety boundary

- No source PBFs or generated tile binaries are committed to Git.
- No production SSH key or deployment secret is required.
- No deployment to Server 1 is performed.
- No production `.env.docker` or application routing configuration is changed.
- The currently working public Valhalla endpoint remains in place until a separate
  production installation and cutover has been verified.

The output is an export only. Production installation must mount its extracted
runtime files into the official image at `/custom_files`, enable
`use_tiles_ignore_pbf=True`, `force_rebuild=False`, and `serve_tiles=True`,
then prove internal Docker connectivity and real routes from `afcon360_web`.

## OpenStreetMap attribution

Derived from OpenStreetMap data, © OpenStreetMap contributors, available under
the Open Database License (ODbL) 1.0:
<https://www.openstreetmap.org/copyright>.

## Release lifecycle

Generated datasets are published as pre-release assets, not production releases.
The build records its source snapshot and Valhalla image digest inside the package.
A new build creates a separate timestamped export; it does not overwrite a prior
dataset or trigger any server-side deployment.


## Source snapshot note

The OpenStreetMap France Africa extract index showed the Africa PBF snapshot dated 27 October 2026 when this workflow was prepared. The workflow records the internal replication timestamp and fails closed when the source is more than 60 days old. The bounding box deliberately includes a buffer around the three target countries; it is a routing coverage envelope, not exact national borders. Review the recorded source date and refresh with a newer coherent snapshot before production installation.
