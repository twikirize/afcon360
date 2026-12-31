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

## 1. Export the database inventory, then reconstruct physical locations

First generate a read-only inventory from the exact database being assessed:

```bash
python scripts/media/inventory_legacy_media.py \
  --output /protected/pamoja-media-inventory-<date>.json
```

The output directory must already exist and be access-controlled. The command
refuses to overwrite an existing report and creates the file with restrictive
permissions on POSIX systems. The report records the database/environment,
registered storage locations, every unmapped unified Media/session/chunk/
PropertyPhoto row, and the known legacy pointer fields in the code inventory.
It omits credentials, signed URL query strings, and separate personal
identity fields such as names, emails and document numbers. Each legacy value
has a sanitized preview and SHA-256 fingerprint for later owner-authorized
reconciliation. A preview may still reveal a host, path or filename embedded
in the original pointer; the report also contains operational row IDs and
storage keys. Keep it out of Git and treat it as sensitive operational
evidence.

This is a database inventory, not proof that any physical object exists. It
does not read object contents, query historical object stores, infer locations,
or change database rows. It must be generated against a read-only or otherwise
approved database connection.

Next create one entry for every historical physical storage location. For local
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
Media/chunk/accommodation objects by exact key and pinned provider version
(when recorded), streams the object to calculate SHA-256, and compares the
stored byte count, MIME type (when the backend reports it), and existing
database checksum before invoking the per-record backfill helper. It refuses
unknown rows, Media records without object keys, missing object versions,
integrity mismatches, backend mismatches, and conflicting immutable locations.
The returned report lists the verified record IDs, byte counts, digests and
provider versions without exposing object keys. It never assumes that chunks
share the session location.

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

## 7. URL-only legacy pointers and model-level media inventory

The location backfill in `scripts/media/backfill_storage_locations.py` covers
the unified `Media` rows, resumable upload sessions, upload chunks, and
`PropertyPhoto` rows. It does **not** discover or migrate every column that
happens to contain a URL, file path, object key, or JSON URL collection.
Those records need a separate, owner-aware inventory before any pointer is
rewritten.

### Active flows now using the Media registry

- **Accommodation verification documents:** the active
  `PropertyDocument.file_url` upload route now stores a private
  `accommodation_documents` Media reference. New URLs are application-owned
  `/api/media/{media_public_id}/original` references. Existing
  `accommodation_property_documents` rows are not rewritten by this change;
  inventory them by `PropertyDocument.id`, property/host owner and the
  existing `file_url`.
- **Driver licence onboarding:** new licence evidence is stored in the private
  `transport_documents` namespace and the onboarding metadata keeps the
  returned Media-ID URL. Historical `driver_metadata.licence_document_url`
  values are not automatically converted.
- **Transport vehicle media:** newly supplied `Vehicle.photo_urls` entries
  must reference owner-scoped image Media records. New insurance, registration
  and inspection entries use the private `transport_vehicle_documents`
  namespace. Existing JSON values are preserved when unchanged; the location
  backfill does not traverse or rewrite these JSON arrays/objects. Inventory
  by `Vehicle.id`, `owner_type`, `owner_id`, field and individual URL.
- **KYC and organisation KYB evidence:** new individual web uploads,
  proof-of-address uploads, replacement documents, organisation registration
  certificates, and native submissions use the private `Media` service.
  The form flow posts the file to the KYC handler so it can persist the returned
  Media-ID reference on the owning `KycRecord` or
  `OrganisationKYBDocument`. The KYC form no longer offers direct external
  URL fields or the old presigned shortcut that confirmed an object and
  redirected without creating its compliance record. Companion-phone selfies
  are also explicitly stored as private Media. Compliance resolves evidence
  through record-scoped protected routes and streams the exact recorded
  storage location/version. New organisation KYB submissions reject
  application-external URLs; historical URL-only KYC/KYB records are not
  rewritten and still need the separate inventory described below.
  The `kyb_storage_reference_checksum` column is a SHA-256 fingerprint of
  the reference string; it is **not** the digest of the file bytes. The actual
  file-content SHA-256 is stored on the unified `Media` record.

### Legacy fields requiring a separate inventory

The following are not part of the current location backfill. The notes below
describe the current code paths; they do not prove that every historical row is
empty.

| Model / field | Current code-path finding | Inventory key |
|---|---|---|
| `KycRecord.document_url`, `selfie_url`, `front_image_url`, `back_image_url` (`kyc_records`) | New KYC web/native uploads, address proof, replacement files and companion selfies persist private Media references; the browser form no longer accepts document/selfie URLs or uses the unlinked presigned shortcut. Compliance resolves referenced Media through the record-scoped `kyc_media_original` route. `front_image_url`/`back_image_url` remain supported for historic records but no current writer was found. Historical URL-only records remain unmapped and must be inventoried. | `KycRecord.id`, `user_id`, each populated document URL field |
| `IndividualKYCDocument.file_path` (`individual_documents`) | The legacy admin review template links directly to this field. No active writer/constructor was found in the current code search. Existing rows may still contain local paths or old URLs. | `IndividualKYCDocument.id`, `user_id`, `file_path` |
| `UserProfile.id_document_url` (`user_profiles`) | The field remains in the profile model and UI state, but no current upload writer was found in the code search. | `UserProfile.id`, `user_id`, `id_document_url` |
| `UserProfile.avatar_url` (`user_profiles`) | The profile avatar may be a third-party/static URL or a legacy media pointer; classify it before deciding whether it belongs in storage migration. | `UserProfile.id`, `user_id`, `avatar_url` |
| `OrganisationKYBDocument.storage_key` (`organisation_kyb_documents`) | Current KYB submissions use the Media-backed flow, but pre-existing rows may still have provider object keys or URL-like values. | `OrganisationKYBDocument.id`, `organisation_id`, `storage_key` |
| `GuestRegistration.id_document_url` (`accommodation_guest_registrations`) | The model contains the field, but no current guest-ID upload writer or reader was found. Do not assume the guest ID upload flow is implemented. | `GuestRegistration.id`, `booking_id`, `id_document_url` |
| `GuestIdentityProfile.document_image` (`accommodation_guest_identity_profiles`) | Legacy guest identity evidence may be a URL or storage key; no conversion is implied by current guest-registration changes. | `GuestIdentityProfile.id`, `user_id`, `document_image` |
| `OrganisationDocument.storage_key` (`organisation_documents`) | This is a separate legacy model from the active `OrganisationKYBDocument`; no current writer/query path was found. | `OrganisationDocument.id`, `organisation_id`, `storage_key` |
| `Post.media_url` (`feed_posts`) and `Advertisement.image_url` (`feed_advertisements`) | Feed posts and managed advertisements may reference unified Media IDs, external/static URLs or legacy stored objects; classify each existing value before migration. | Post/Advertisement row ID, author/advertiser and source references, media field |
| Existing `PropertyDocument.file_url` | New uploads use private Media IDs; old rows are not backfilled by the Media/PropertyPhoto location mapper. | `PropertyDocument.id`, property/host owner, `file_url` |
| Existing `Vehicle.photo_urls` / `document_urls` | New writes are validated as Media references; unchanged historical values are retained and are not traversed by the backfill. | `Vehicle.id`, owner identity, field and each URL |
| Existing `DriverProfile.driver_metadata.licence_document_url` | New onboarding uploads use Media IDs; older metadata values may still be local or provider URLs. The canonical JSON field belongs to `DriverProfile`, not `User`. | `DriverProfile.id`, `user_id`, nested metadata value |
| `Property.gallery`, `Property.main_image`, and legacy photo URL values | The property model deliberately preserves explicit external/static URLs. Those are not evidence of an object in the current storage backend. Object-backed `PropertyPhoto` rows require their own exact location mapping. | `Property.id`, gallery position/value, `PropertyPhoto.id` |
| `Event.event_metadata` (`events`) | Legacy event JSON may contain poster/gallery image or document references under nested keys; the inventory records pointer-like JSON leaves and nested paths. | `Event.id`, `public_id`, current owner, nested metadata path |

### Required procedure for these legacy fields

1. Run `scripts/media/inventory_legacy_media.py` against the approved
   database to enumerate the audited model fields. Preserve the row ID,
   parent/resource ID, owner references, field and nested JSON path, pointer
   classification, sanitized preview, and reference fingerprint. The exporter
   does not include the raw value. Retrieve a raw value only through an
   owner-authorized, access-controlled review of the exact row when required.
   Re-run the model/code search before closure to catch fields introduced
   outside the explicit inventory list.
2. Group values only when there is evidence that they share the same physical
   storage location. Recover the actual historical local root or object-store
   bucket/namespace/endpoint from deployment records and backup inventories;
   never infer it from the currently configured backend or the URL's appearance.
3. Verify each referenced object at the declared location. Record object size,
   content type, and a SHA-256 digest of the actual bytes. A reference-string
   fingerprint is not a content-integrity digest.
4. Decide per module whether the legacy pointer should be retained, or replaced
   with a unified Media record and protected Media-ID route. Preserve the
   original value in the migration evidence so rollback can restore it.
5. Implement any conversion as a separate reviewed migration with explicit
   ownership checks, a dry-run report, exact source-location mapping, and
   before/after counts. Do not expand the current Media backfill to guess at
   these fields or apply broad URL rewriting.

Until that work is completed, a row with an unresolved legacy pointer must not
be silently assigned to the current storage location. A visible external URL
or a non-empty database string is not proof that the underlying file is
available, private, or recoverable.

## 8. Still separate from this backfill

This runbook does not create OCI buckets, configure production credentials,
copy production objects, enable bucket versioning, build the independent
recovery bucket, export a media backup manifest, or perform a database-plus-
object restore drill. Capturing `storage_version_id` when the provider returns
one does not itself enable bucket versioning or constitute a backup. Those
remain separate acceptance gates.
