---
kind: external_dependency
name: Twilio (SMS / voice notifications)
slug: twilio
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

Outbound SMS and voice notification channel via the Twilio SDK. Credentials are injected via environment variables, not committed. Verify exact client setup and message templates against the notification module.