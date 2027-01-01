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

The CI order is intentional: install dependencies, run these fast tests, then run source/contract checks, type checking and bundle exports. Expensive native build and emulator journeys remain reserved for changes that require them.
