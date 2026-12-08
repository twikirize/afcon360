---
kind: external_dependency
name: Gmail SMTP (outbound email)
slug: gmail-smtp
category: external_dependency
category_hints:
    - vendor_identity
    - auth_protocol
scope:
    - '**'
---

Outbound email sent through Gmail SMTP using Flask-Mail. Authentication uses a Gmail App Password supplied via `MAIL_PASSWORD`, which must live in per-environment files only. Verify exact SMTP host/port/SSL settings against the mail configuration.