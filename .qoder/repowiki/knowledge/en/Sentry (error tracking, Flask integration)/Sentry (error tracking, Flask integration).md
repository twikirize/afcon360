---
kind: external_dependency
name: Sentry (error tracking, Flask integration)
slug: sentry
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

Error and exception tracking via `sentry-sdk[flask]`. DSN and sampling are supplied through environment variables. Verify exact Flask integration hook against the app bootstrap.