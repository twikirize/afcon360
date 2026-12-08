---
kind: external_dependency
name: Groq (LLM provider)
slug: groq
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

LLM provider referenced via its own API key variable. Key is expected to be supplied through per-environment files only. Verify exact API shape against the LLM integration module.