---
kind: external_dependency
name: Amazon S3-compatible object storage
slug: amazon-s3
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

S3-compatible storage accessed through boto3/botocore/s3transfer. Used alongside OCI as an alternative or additional object store. Verify exact endpoint/region/credential resolution against the app's storage abstraction.