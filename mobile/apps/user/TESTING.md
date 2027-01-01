# Native User app testing

The User app uses a layered test strategy. Keep test files outside `app/` so Expo Router does not interpret them as routes.

## Fast local checks

Run from `mobile/`:

```bash
pnpm --filter @afcon360/user-app test
pnpm --filter @afcon360/user-app test:watch
pnpm --filter @afcon360/user-app test:coverage
pnpm user:typecheck
```

## Test placement

- `apps/user/tests/unit/`: pure business rules and utility functions. Do not mock logic that can run directly.
- `apps/user/tests/components/`: React Native components, accessibility roles/states and user interactions with React Native Testing Library.
- `apps/user/tests/integration/`: Expo Router navigation and app-level composition with the Router testing utilities.
- Keep tests out of `apps/user/app/`; that directory is an Expo Router route tree.

## What belongs in each layer

- Unit tests cover deterministic validation, formatting, URL safety, cache keys and business rules.
- Component tests verify the visible state and actual user interaction, not implementation details.
- Router tests verify route rendering and navigation semantics.
- API/database authority, native module behavior, permissions and real device integration remain covered by their appropriate integration, native and E2E gates.

Use deterministic inputs and mock external boundaries only. Never connect tests to production APIs, wallets, accounts or databases. Never put real credentials, tokens or private user data in fixtures. Keep backend financial and identity decisions server-authoritative.

The CI order is intentional: install dependencies, run these fast tests, then run source/contract checks, type checking and Android/iOS bundle exports. Expensive native build and emulator journeys remain reserved for changes that require them.

## CI delivery qualification and Preview release

For an OTA-eligible User app change on the canonical Native User branch, the single `Mobile workspace CI` workflow owns the full sequence:

1. Jest unit/component/Router tests, source contracts, TypeScript checks, and Android/iOS bundle exports.
2. Disposable PostgreSQL/Redis backend API, wallet-read, and session-revocation integration tests.
3. Expo native-fingerprint calculation, followed by a checksum-verified APK cache reuse or a fresh APK build only when the fingerprint/cache requires it.
4. A PR/ref-isolated EAS update for the test lane, then the authenticated Android emulator journey and backend logout/protected-API assertions.
5. The wider Android OS compatibility matrix only when a new APK was built. For JavaScript-only updates using a verified fingerprint-matched APK, the primary authenticated emulator journey is still required; repeating the wider native compatibility matrix is not.
6. A readiness gate verifies all required job results and the staged APK checksum before invoking the shared Preview publisher.

Automatic Preview publishing is part of that same workflow after a successful canonical-branch push. Manual publishing is the same job with `publish_preview_ota=true`. Both call `shared-user-preview-ota.yml`, which performs the final Preview identity/runtime and duplicate-SHA checks before publication.

Test-only changes intentionally stop after the fast suite, typecheck/bundle, and source contracts. They do not build an APK, run backend/device journeys, or publish an OTA. Pull requests use only isolated E2E update branches; they never publish to the stable `preview` channel. Backend integration tests use disposable CI services and synthetic accounts, never production data.
