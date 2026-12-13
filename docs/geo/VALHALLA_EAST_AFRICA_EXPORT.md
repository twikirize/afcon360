# Pamoja East Africa Valhalla export

Build a single compressed Valhalla runtime archive for Kenya, Uganda and Tanzania.
The PBF downloads and intermediate build products remain on a GitHub-hosted runner;
they are never committed to Git or downloaded to the developer phone.

## Run

Open GitHub → Actions → **Build East Africa Valhalla export** → **Run workflow**.
The implementation branch also has a one-time push trigger to exercise the pipeline
when its initial commit is pushed.

Download the release asset from the completed run. For archives at least 1.9 GB,
the workflow uploads the compressed tar as a 14-day Actions artifact instead.

## Build and verification

1. Download Geofabrik Kenya, Uganda and Tanzania PBF extracts.
2. Read their PBF header replication timestamps and require one common snapshot.
3. Merge the sorted extracts with `osmium merge`, which emits overlapping OSM
   objects once and requires same-time non-history input files.
4. Build routing graph tiles, the tile tar, admin database, timezone database and
   default speed configuration using the official scripted Valhalla image.
5. Copy only runtime files into the package; exclude source PBFs and unpacked graph
   directories.
6. Start the official image again using the runtime-only package.
7. Verify `/status` and road routes Kampala–Nairobi, Nairobi–Dar es Salaam and
   Kampala–Dar es Salaam.
8. Export `pamoja-valhalla-east-africa-YYYYMMDD.tar.gz`.

The archive contains `valhalla_tiles.tar`, `valhalla.json`, `admins.sqlite`,
`timezones.sqlite`, `default_speeds.json`, hash metadata, build metadata,
checksums and OpenStreetMap attribution.

## Runner constraints

Uses the standard public `ubuntu-24.04` runner (4 CPUs, 16 GB RAM, 14 GB SSD).
Unused preinstalled SDKs are removed to recover disk space. The build checks disk
headroom before PBF download and tile generation and fails closed without creating
a partial export if available storage is insufficient.

If Geofabrik's extracts do not have identical replication timestamps, the workflow
stops rather than combining non-history extracts from different OSM snapshots.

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
