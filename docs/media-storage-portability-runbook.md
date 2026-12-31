# Media storage portability: historical mapping runbook

This runbook covers the read-only inventory and explicitly mapped backfill. It is
not an OCI cutover procedure and does not authorize a production database
mutation or object migration.

## Non-negotiable rules

- Never assign a historical row to the currently configured STORAGE_TYPE merely
  because its previous location is unknown.
- Reconstruct each physical location from deployment records, container
  configuration history, old server paths, OCI bucket/namespace/endpoint/region
  records, and backup inventories.
- Treat a local directory path as a physical identity. A container path such as
  /tmp/afcon360_media is not proof that the same host directory or files
  survived a container replacement.
- Map unified Media records by media_public_id, resumable sessions by their
  public ID, chunks by their database row ID, and legacy accommodation photos
  by their row ID. Do not infer chunk locations from their parent session.
- Store only non-secret location data in the registry and mapping document.
  OCI secrets must be loaded from the runtime credential profile. Never put
  access keys, secret keys, private keys, or passwords in the mapping file.
- The backfill script verifies each explicitly mapped physical object before
  assigning the row. It does not copy, move, rewrite, or delete objects.

## 1. Build a verified location inventory

Create one entry for every historical physical storage location. For local
storage, record the exact host-mounted directory and URL prefix. For OCI,
record the namespace, bucket, endpoint, region, optional CDN base, and the name
of the runtime credentials profile that can read that location.

Do not combine locations just because they once shared a backend type. Two
different local roots or two different OCI buckets are separate identities.

## 2. Build the protected mapping document

Keep the real mapping file outside Git, in an access-controlled location.
The following is only a format example; use actual IDs and verified paths:

\`\`\`json
{
  "locations": [
    {
      "location_key": "legacy-local-2026-a",
      "backend": "local",
      "local_root": "/srv/pamoja/media",
      "local_url_prefix": "/api/media/files",
      "is_legacy": true
    },
    {
      "location_key": "legacy-oci-bucket-a",
      "backend": "oci",
      "oci_namespace": "example-namespace",
      "oci_bucket": "pamoja-media-archive",
      "oci_endpoint": "https://example-namespace.compat.objectstorage.us-ashburn-1.oraclecloud.com",
      "oci_region": "us-ashburn-1",
      "credentials_profile": "oci-media-archive",
      "is_legacy": true
    }
  ],
  "media_location_by_public_id": {
    "00000000-0000-4000-8000-000000000001": "legacy-local-2026-a"
  },
  "upload_session_location_by_public_id": {
    "00000000-0000-4000-8000-000000000002": "legacy-local-2026-a"
  },
  "chunk_location_by_id": {
    "501": "legacy-local-2026-a",
    "502": "legacy-oci-bucket-a"
  },
  "property_photo_location_by_id": {
    "901": "legacy-local-2026-a"
  }
}
\`\`\`

Every mapping value must refer to one of the declared location keys. Use
per-record mappings wherever a backend had more than one physical root or
bucket. Do not use broad backend-wide shortcuts in the operator mapping.

## 3. Review the plan without writing

Run the command against the intended database with no --apply flag:

\`\`\`bash
python scripts/media/backfill_storage_locations.py --mapping /protected/media-location-map.json
\`\`\`

This prints the connected database name, environment and mapping counts. It
does not register locations or change rows.

Before proceeding, independently review the database target and compare each
mapped object with its inventory record. For OCI, the runtime profile must have
read access to the historical bucket. For local storage, the configured root
must actually be mounted and readable by the process.

## 4. Explicitly apply a reviewed mapping

Only after the owner has approved the target database, the mappings, the
backups and the evidence that the mapped objects exist:

\`\`\`bash
python scripts/media/backfill_storage_locations.py \
  --mapping /protected/media-location-map.json \
  --apply \
  --confirm-database <exact_database_name>
\`\`\`

For a production database, the script additionally requires --allow-production.
That extra flag is a guardrail, not an approval. Do not use it until the owner
separately authorizes the production operation.

The script registers immutable location snapshots, verifies explicitly mapped
Media/chunk/accommodation objects, then invokes the existing per-record
backfill helper. It refuses unknown rows, missing objects, backend mismatches,
and conflicting immutable locations. It never assumes that chunks share the
session location.

## 5. Review the result and unresolved rows

The command reports mapped and unmapped counts. Any row left without a location
identity remains deliberately unresolved and retrieval fails closed. Do not
replace a missing identity with the active bucket or local root.

Before a deployment that makes the location-aware resolver authoritative for
existing data, prepare and review a complete inventory for every historical
file that must remain accessible. Unmapped rows must be explicitly accepted as
inaccessible or resolved with additional evidence first.

## 6. Persistent local container storage

docker-compose.yml and docker-compose.prod.yml define a named media_data volume
mounted at /tmp/afcon360_media by both web and Celery. This makes new local
writes survive container replacement and keeps workers on the same filesystem.

**First production deployment warning:** attaching a new named volume over an
existing container path hides that container's prior files. Before enabling the
mount on a live server, copy the existing media into the named volume, verify
file counts and SHA-256 values, and retain the old source unchanged until
acceptance. This PR does not perform that copy or restart any service.

## 7. Still separate from this backfill

This runbook does not create OCI buckets, configure production credentials,
copy production objects, enable bucket versioning, build the independent
recovery bucket, export a media backup manifest, or perform a database-plus-
object restore drill. Capturing storage_version_id when the provider returns
one does not itself enable bucket versioning or constitute a backup. Those
remain separate acceptance gates.
