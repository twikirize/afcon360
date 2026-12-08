---
kind: business_term
name: Business Glossary
category: business_term
scope:
    - '**'
---

### APP_ENV
- Definition：Environment discriminator that selects which `.env.*` file the application loads (e.g. `local`, `docker`, `prod`). Defaults to `local` when unset, which in turn points at the test database; setting it incorrectly can cause accidental writes to production.
- Aliases：app_env、environment mode

### pgpass
- Definition：PostgreSQL password-less authentication mechanism used instead of embedding passwords in connection URIs. The application constructs `postgresql://user@host/db` URIs and relies on a local `~/.pgpass` file for credential lookup.
- Aliases：passwordless postgres auth

### afcon360_test
- Definition：Dedicated PostgreSQL database used for contract and integration tests, selected by default through the `APP_ENV=local` chain. Separate from the production database name.
- Aliases：test db

### afcon360_prod
- Definition：Production PostgreSQL database name. Present as a default in the base `.env`; if `APP_ENV` resolves unexpectedly, commands can connect here instead of the test database.
- Aliases：prod db
