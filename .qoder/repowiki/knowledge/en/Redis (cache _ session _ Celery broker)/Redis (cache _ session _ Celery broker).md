---
kind: external_dependency
name: Redis (cache / session / Celery broker)
slug: redis
category: external_dependency
category_hints:
    - framework_behavior
scope:
    - '**'
---

Used as cache backend, Flask-Session store, and Celery/Kombu message broker. It is configured via `REDIS_URL` / `REDIS_PASSWORD` environment variables rather than inline credentials — the base `.env` contains an inline Redis password that overrides the intended pattern, which is a known footgun. Verify exact key names and URL shape against `app/config.py`.