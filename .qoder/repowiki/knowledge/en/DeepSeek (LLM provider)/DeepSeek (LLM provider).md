---
kind: external_dependency
name: DeepSeek (LLM provider)
slug: deepseek
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

LLM provider referenced via `DEEPSEEK_API_KEY`. Key is expected to be provided through per-environment files (`.env.local` / `.env.docker` / `.env.prod`), not the base `.env`. Verify exact HTTP/API shape against the LLM integration module.