> **Historical implementation note — reviewed 2026-12-21:** This load-capacity investigation records the code paths observed on 2026-12-13. Its statement that the active paid-ticket registration route calls `EventPaymentService.process_ticket_purchase()` is superseded. Paid PWA, group, bulk and bearer-native attendee purchases now create a Wallet marketplace invoice through `EventMarketplaceCheckoutService`; Wallet owns collection and reconciliation, while Events confirms inventory and entitlement only after full settlement. The old `EventPaymentService` implementation remains legacy code and is not the active attendee route. The historical throughput measurements and production configuration observations below have not been re-measured by this implementation work.

# Load Capacity Findings — 50k Tickets, 1k Hotels, 3k Transport in 5 Minutes

**Date:** 2026-12-13
**Repository:** `afcon360_app`
**Environment checked:** Server 1 (`pamoja.space`, `150.230.155.121`)
**Purpose:** determine what breaks first under 54,000 transactions in 5 minutes, using the real deployed configuration and current code paths.
**Status:** findings complete; actual production load test not run.

---

## 1. Executive finding

The first bottleneck is **Gunicorn request admission**, not Celery and not the PostgreSQL connection pool.

- Deployed web capacity is **2 workers × 2 threads = 4 concurrent requests**.
- 50,000 tickets in 300 seconds is **166.7 tickets/s**.
- 54,000 total transactions in 300 seconds is **180/s**.
- To achieve 180/s with 4 request slots, the average request must complete in **≤22.2 ms**.
- At 50 ms average latency, 4 slots deliver only **80 req/s**.
- At 2,000 attempted req/s, 4 slots would require **2 ms** per request.

Ticket confirmation is a synchronous database transaction. It does **not** wait on Celery. Celery backlog therefore delays post-purchase work, not the ticket state itself.

The second serious issue is **synchronous notification delivery** for hotel and transport confirmations. Those paths call email/SMS handlers inside the request thread and consume the same 4 Gunicorn slots.

Redis is not uncapped: it has a **256 MB maxmemory** with **`allkeys-lru`**. It will evict keys rather than OOM. That can log out active users, reset rate-limit counters, and evict Celery broker keys.

Inventory is protected by an atomic conditional `UPDATE`; the code does not silently oversell. The paid flow does, however, capture payment before the authoritative capacity decrement and refunds if capacity is exhausted.

---

## 2. Live server check — correction on Gunicorn workers

The live container was re-checked on 2026-12-13. Gunicorn has **not** been increased.

Verified values:

```text
GUNICORN_WORKERS=2
GUNICORN_THREADS=2
GUNICORN_TIMEOUT=120
```

Running process command:

```text
gunicorn --bind 0.0.0.0:5000 --workers 2 --threads 2 --timeout 120 ...
```

Container state:

```text
StartedAt=2026-12-13T03:48:00.988509147Z
RestartCount=0
```

Both compose files also still declare the same values:

```text
docker-compose.prod.yml:32: GUNICORN_WORKERS: 2
docker-compose.prod.yml:33: GUNICORN_THREADS: 2
docker-compose.yml:104:    GUNICORN_WORKERS: 2
docker-compose.yml:105:    GUNICORN_THREADS: 2
```

**Conclusion:** if a Gunicorn increase was intended, it is not present in either the compose configuration or the running container. A change to `.env` alone would not apply until the web container is recreated.

This is separate from Celery capacity. Server 2 runs Celery workers, not Gunicorn.

---

## 3. Ticket confirmation path

### 3.1 Free registration

`POST /events/<identifier>/register` calls `EventService.register_for_event()` at `app/events/routes.py:1054`.

`register_for_event()` routes to `register_for_event_optimistic()` (`app/events/services.py:2361-2370`), which commits at `app/events/services.py:1625`.

No `.delay()` is used in this path.

### 3.2 Paid registration

`POST /events/<identifier>/register` calls `EventPaymentService.process_ticket_purchase()` at `app/events/routes.py:957-968` and `:1019-1039`.

The service:

1. captures payment,
2. atomically reserves capacity at `app/events/payment_service.py:186-206`,
3. creates registrations, and
4. commits at `app/events/payment_service.py:224`.

No `.delay()` is used in this path.

### 3.3 Celery is not in the confirmation path

`process_event_registration` is imported at `app/events/routes.py:54` but is not called by the route.

The only `event_registered.send()` sites are:

- `app/events/services.py:1811` in `register_for_event_with_payment()`,
- `app/events/services.py:2493` in `_register_for_event_pessimistic()`.

Neither is on the normal optimistic/free or paid route. Therefore the reachable ticket-confirmation paths do not emit the event-registration signal at all; ticket email is not merely delayed by Celery, it is absent from these paths.

This is a separate correctness finding, not a capacity finding.

### 3.4 Hotel and transport confirmations are synchronous

`booking_confirmed` is handled synchronously by `app/notifications/listeners.py:186-193`, which calls `NotificationService.notify_booking_confirmed()`.

`notify_booking_confirmed()` requests email delivery for guests and hosts at `app/notifications/services.py:1706-1721`.

`NotificationService.send()` invokes the channel handler inline at `app/notifications/services.py:471` and commits at `:526`.

This means one hotel or transport confirmation can hold a Gunicorn request slot for the duration of SMTP/SMS delivery. With only 4 slots, this is a direct bottleneck.

---

## 4. Capacity arithmetic

### 4.1 Required throughput

| Workload | Count | Per 300 s |
|---|---:|---:|
| Ticket sales | 50,000 | 166.7/s |
| Hotel bookings | 1,000 | 3.3/s |
| Transport bookings | 3,000 | 10.0/s |
| **Total** | **54,000** | **180.0/s** |

### 4.2 Gunicorn capacity

With 4 request slots:

| Average request latency | Maximum throughput |
|---:|---:|
| 20 ms | 200 req/s |
| 30 ms | 133 req/s |
| 50 ms | 80 req/s |
| 100 ms | 40 req/s |
| 200 ms | 20 req/s |
| 500 ms | 8 req/s |

To serve 180/s, average latency must be **≤22.2 ms**.

To serve 2,000 attempted req/s, average latency must be **2 ms**.

The paid ticket path includes session/Redis access, database reads, wallet/payment work, inventory update, registration inserts, and commit. A sub-22 ms average across the combined workload is not supported by the current 4-slot configuration.

### 4.3 Illustrative queue growth at 2,000 attempted req/s

If 2,000 req/s arrive for 300 seconds:

| Latency | Served in 300 s | Unserved after 300 s |
|---:|---:|---:|
| 50 ms | 24,000 | 576,000 |
| 100 ms | 12,000 | 588,000 |
| 200 ms | 6,000 | 594,000 |

These figures are illustrative of admission saturation, not a prediction of exact request counts.

### 4.4 Celery arithmetic

If 1% of 54,000 transactions generated a Celery task:

- 540 tasks × 200 ms = **108 seconds** of serial work on one worker.
- 5% = 2,700 tasks = **540 seconds**.
- 10% = 5,400 tasks = **1,080 seconds**.

This is real backlog, but it is not in the ticket-confirmation path. It delays receipts and notifications, not the ticket database state.

---

## 5. PostgreSQL connection pool

### 5.1 Effective configuration

`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, and `DB_POOL_TIMEOUT` are not set in the web container.

The effective defaults from `app/config.py:283-289` are:

```text
pool_size     = 10
max_overflow  = 15
pool_timeout  = 30 seconds
pool_recycle  = 300 seconds
pool_pre_ping = True
```

Each process can therefore reach 25 pooled connections.

### 5.2 Actual server limits

```text
PostgreSQL max_connections = 80
Current afcon360_prod connections = 13
```

### 5.3 Why this is not the first wall

Gunicorn has 2 threads per worker process. At most 4 web requests are active at once, so the web tier will not use 25 connections per process under normal request handling.

The pool is oversized relative to the current thread count and is not the first bottleneck.

If the pool is exhausted after a future concurrency increase:

- requests wait up to `pool_timeout=30` seconds,
- then the request fails; it does not fail fast with an immediate 503.

### 5.4 Event-level lock

If `event.max_capacity` is set, `_atomic_decrement()` locks the event row with `SELECT ... FOR UPDATE` at `app/events/inventory.py:224-235`.

That serializes capacity decisions for the entire event. The database connection also sets:

```text
lock_timeout = 5000 ms
statement_timeout = 60000 ms
```

Under heavy contention, event-row lock waits can become a throughput and failure source after Gunicorn concurrency is increased.

---

## 6. Redis

### 6.1 Verified configuration

From the previously verified Server 1 Redis configuration:

```text
maxmemory        = 268435456 (256 MB)
maxmemory-policy = allkeys-lru
AOF              = yes
appendfsync      = everysec
AOF status       = ok
RDB save         = 60 1
idle used memory = approximately 3.55 MB
```

### 6.2 Implication

Redis is not configured to OOM. It is configured to evict under pressure, including:

- active session keys,
- rate-limit counters,
- Celery broker keys.

Symptoms would include users being logged out mid-purchase, rate-limit counters resetting, and queued task loss.

`noeviction` would make writes fail instead of silently evicting. A separate Redis instance for the Celery broker would prevent broker keys from competing with session/cache data.

### 6.3 Redis load

At 4 Gunicorn slots, actual Redis operation rates are far below the hypothetical 4,000 ops/s. At 80 req/s and roughly 3–4 Redis operations per purchase request, Redis would see roughly 240–320 ops/s. Redis CPU is not the first bottleneck; memory pressure/eviction is the risk.

If Gunicorn is scaled, Redis load and memory pressure must be re-measured.

---

## 7. Inventory race

### 7.1 Atomic decrement

The authoritative inventory operation is a conditional update at `app/events/inventory.py:239-248`:

```sql
UPDATE event_ticket_types
SET available_seats = available_seats - :quantity
WHERE id = :ticket_type_id
  AND event_id = :event_id
  AND is_active IS TRUE
  AND available_seats >= :quantity
```

This is atomic at row level. It prevents negative inventory and prevents two buyers from consuming the same seat.

### 7.2 Paid-flow order

`process_ticket_purchase()` captures payment before the authoritative decrement.

If capacity is exhausted after payment, it attempts a refund at `app/events/payment_service.py:197-206`.

This avoids oversell, but under demand above capacity it creates a refund load and a paid-without-ticket risk if the refund itself fails.

### 7.3 Event cap serialization

When `event.max_capacity` is configured, all decrements for that event serialize on the event row. The derived-cap sum is calculated under that lock. This is correct but reduces throughput.

### 7.4 Concurrency test status

`tests/test_event_inventory_concurrency.py` was attempted.

It refused to run:

```text
RuntimeError: Refusing to run the test suite against a non-test database
'afcon360_prod' (resolved from TEST_DATABASE_URL/DATABASE_URL).
```

The guard was not overridden. No production test or production load test was run.

---

## 8. Existing load-test harness

`loadtest/locustfile.py:80` posts to:

```text
POST /events/<slug>/reserve
```

No such route exists in the current application. The real registration route is:

```text
POST /events/<identifier>/register
```

Therefore the repository's existing Locust harness cannot exercise the current ticket path as written. It must be adapted to the real route, or the intended reserve endpoint must be implemented and reviewed.

---

## 9. What breaks first

### At current configuration

1. **Gunicorn request admission.**
   - Approximately 80 req/s at 50 ms average latency.
   - Approximately 133 req/s at 30 ms.
   - Required: 180/s.
   - At 2,000 attempted req/s, saturation is immediate.

2. **Synchronous hotel/transport notifications.**
   - Guest and host emails are sent inside the request thread.
   - 1,000 hotel + 3,000 transport confirmations can consume all 4 slots.
   - This becomes dominant even if ticket confirmation is fast.

3. **Event-row lock / DB write serialization** when `event.max_capacity` is set.

4. **Redis eviction** of sessions, rate-limit keys, and broker keys.

5. **Celery backlog** for post-purchase work. Non-blocking for ticket state, but still a delivery delay.

### At 2,000 attempted req/s

The system is oversubscribed at the first layer. Requests queue, client retries add more load, and the queue grows for the full window and beyond. This is the retry-storm failure mode.

---

## 10. Candidate updates (not applied)

These are candidate changes only. None were applied by this analysis.

1. **Measure before scaling Gunicorn.**
   - Establish p50/p95 latency for `/events/<id>/register` and hotel/transport booking under controlled load.
   - Increase workers/threads only with measured headroom and DB/Redis limits in view.

2. **Move synchronous notification delivery off the request thread.**
   - Hotel/transport confirmation email/SMS currently runs inline.
   - Celery, a durable outbox, or a dedicated notification worker would remove SMTP/SMS from the request slot.

3. **Fix Redis memory policy.**
   - Prefer `noeviction` for session/rate-limit data, or separate the Celery broker onto its own Redis.
   - Do not rely on `allkeys-lru` for session state or queue durability.

4. **Review event-level capacity locking.**
   - If `event.max_capacity` is used, measure lock hold time and consider a pre-aggregated counter or a different serialization strategy.

5. **Fix the load-test harness.**
   - Point it at the real `/register` route, or implement the intended `/reserve` endpoint through the normal contract process.

6. **Provision an isolated `_test` database.**
   - Required before running the inventory concurrency suite or any meaningful load test.
   - Do not point `TEST_DATABASE_URL` at production.

7. **Verify ticket notification behavior.**
   - The normal optimistic/free and paid paths do not emit `event_registered`.
   - Confirm whether ticket confirmation email is intentionally absent or a missing integration.

---

## 11. Evidence summary

| Check | Result |
|---|---|
| Live Gunicorn env | `workers=2`, `threads=2`, `timeout=120` |
| Running Gunicorn command | `--workers 2 --threads 2` |
| Compose files | Both declare `GUNICORN_WORKERS: 2`, `GUNICORN_THREADS: 2` |
| Container start | `2026-12-13T03:48:00Z`, restart count `0` |
| PostgreSQL `max_connections` | `80` |
| Current DB connections | `13` |
| DB pool defaults | `10 + 15`, `pool_timeout=30` |
| Redis maxmemory | `256 MB` |
| Redis policy | `allkeys-lru` |
| Ticket confirmation path | Synchronous DB commit; no `.delay()` |
| Hotel/transport notification path | Synchronous email/SMS in request thread |
| Inventory decrement | Atomic conditional `UPDATE` |
| Inventory concurrency test | Blocked by production-DB guard |
| Production load test | Not run |

### Key file references

- `app/config.py:283-289` — DB pool and timeout defaults
- `app/events/routes.py:54` — unused `process_event_registration` import
- `app/events/routes.py:659` — real registration route
- `app/events/routes.py:1054` — free registration call
- `app/events/services.py:1625` — free registration commit
- `app/events/payment_service.py:186-206` — capacity reserve/refund
- `app/events/payment_service.py:224` — paid registration commit
- `app/events/inventory.py:190-248` — atomic decrement
- `app/events/inventory.py:224-235` — event-row lock
- `app/notifications/listeners.py:186-193` — synchronous booking confirmation handler
- `app/notifications/services.py:471` — inline channel delivery
- `app/notifications/services.py:526` — notification commit
- `app/notifications/services.py:1706-1721` — booking email recipients
- `app/celery_app.py:295` — code-level `worker_max_tasks_per_child=50` (deployed worker flags use 20)
- `loadtest/locustfile.py:80` — stale `/events/<slug>/reserve` target
- `tests/test_event_inventory_concurrency.py` — concurrency proof, blocked by test-DB guard

---

## 12. Final status

**The current 4-slot Gunicorn configuration cannot carry 54,000 transactions in 5 minutes.** It fails at HTTP admission before Celery or the database pool becomes the primary constraint.

The next honest step is not a production load test. It is:

1. provision an isolated `_test` database,
2. adapt or replace the stale Locust harness,
3. measure the real p50/p95 latency of the ticket and booking paths,
4. only then decide whether to raise Gunicorn concurrency and how to isolate synchronous notifications and Redis memory.

---

## Appendix A — Redis/Celery outage audit and 1 GB improvement plan (2026-12-13)

### A.1 What the last commit actually wired

- HEAD `61961d31` is merge PR #224. Commit `c1d18949` registers `redis_health_bp` at `app/__init__.py:2015-2021`.
- PR #223 added `app/utils/redis_fallback.py`, `app/utils/celery_db_broker.py`, `app/utils/redis_health.py`, root `redis_fallback_integration.py`, and documentation.
- `redis_fallback` is imported only by `app/utils/redis_health.py`. It is not used by cache, sessions, rate limiting, or Celery.
- `create_redis_aware_celery_config()` and `register_database_transport()` are never called. `app/celery_app.py:78` always uses `Config.CELERY_BROKER_URL`.
- `redis_fallback_integration.py` is a “changes needed” guide, not applied code.

### A.2 Runtime behavior during a Redis outage

- **Startup is fail-closed.** `app/__init__.py:766-791` requires Redis in a deployed runtime and refuses local fallbacks. That is intentional.
- **There is no runtime fallback.** Sessions use `SESSION_TYPE=redis` at `app/__init__.py:864-867`; rate limiting uses the Redis URL at `app/__init__.py:798-801`; cache initializes Redis at `:873-874`. If Redis fails after startup, these existing clients continue to fail.
- `RATELIMIT_SWALLOW_ERRORS=False` at `app/config.py:344`, so rate-limit storage errors are not swallowed. A Redis outage is a likely 500 path on rate-limited routes; this needs a controlled failure test, not an assumption.
- **Health endpoint is not a live check.** `/api/health/redis` judges only circuit-breaker state. Circuits start `CLOSED` and are updated only by fallback operations that are not used. It can return 200 while Redis is down.
- **Health surface is risky.** `/redis/test` is a GET that publishes/consumes through the DB broker and triggers `CREATE TABLE IF NOT EXISTS`; `/redis/reset-circuits` has no authentication; `/redis/circuits` exposes internals. These must be removed or protected before production.
- **The DB Celery fallback is not safe to enable as-is.** `create_redis_aware_celery_config()` names a non-existent `app.utils.redis_fallback.DatabaseBackedBroker` transport. `celery_db_broker.DatabaseTransport` is not a complete kombu transport: `_get` returns a list, `consume` marks messages processed before the handler runs, and there is no requeue. The DB broker also creates tables at runtime. Enabling it would bypass migration rules and can lose jobs.
- **Notification fallback is unbounded.** `dispatch_notification()` (`app/notifications/dispatch.py:36-65`) checks `celery_worker_available()` and otherwise starts a daemon thread (`app/utils/async_fallback.py:48-65`). With Redis/Celery down, KYC submit/approve fan-out runs in threads, each with its own app context/DB session and SMTP work. This is the main 1 GB risk: unbounded concurrency and no backpressure.
- `media` and `events` call `.delay()` directly; those paths do not use `dispatch_notification`. Their outage behavior depends on local exception handling and must be tested.
- Celery sets `task_publish_retry=False` and `broker_connection_timeout=0.75`; a short Redis blip can drop an enqueue. `task_acks_late=True` is set, but there is no global `task_reject_on_worker_lost`, so a killed child can lose work.

### A.3 What 1,000 transactions/hour means

- 1,000/hour is **0.28/s average**. Four Gunicorn slots at even 500 ms per request give 8/s; at 100 ms they give 40/s. The current setup has large headroom for this target.
- 100/hour is trivial. A machine upgrade is not justified by either number.
- The real 1 GB limits are memory, synchronous SMTP, and failure behavior — not the four request slots.
- The previously analyzed 54,000 transactions in 5 minutes (180/s) is a different target and is not supported by the current setup.

### A.4 Prioritized improvements for the 1 GB boxes

1. **Replace the unbounded thread fallback with a bounded DB outbox/poller.**
   - Write the notification/job row in the same transaction as the business state.
   - A poller claims rows with `FOR UPDATE SKIP LOCKED`, sends, marks done, and retries with a dead-letter state.
   - This is the only approach here that survives Redis down and Celery down without spawning unlimited threads or adding a large process.

2. **Move all SMTP/SMS/receipt work off the request thread.**
   - Hotel/transport confirmations, ticket confirmations, KYC fan-out, and receipt generation should enqueue a durable row only.
   - The request should not wait for an SMTP connection or a printer.

3. **Define and prove the Redis-down policy.**
   - At minimum, set `RATELIMIT_SWALLOW_ERRORS=True` or implement a fail-open limiter so rate-limit storage errors do not turn into 500s.
   - Add a session interface that safely falls back (for example, signed cookie or filesystem within the single web container) or accept forced sign-out as an explicit product decision.
   - Test by stopping Redis during login, purchase, KYC, and booking.

4. **Fix Redis memory policy.**
   - `noeviction` prevents silent loss of session/rate-limit keys; writes fail instead. Isolate the Celery broker or remove broker dependence via the DB outbox.
   - Monitor `used_memory`, evictions, blocked clients, and AOF.

5. **Treat Celery as best-effort until the outbox exists.**
   - Do not wire the current DB broker as-is.
   - After the outbox, set `task_reject_on_worker_lost=True` for idempotent tasks and add idempotency keys.
   - Keep concurrency 1 on the 1 GB worker.

6. **Remove or protect the Redis health surface.**
   - Make `/api/health/redis` perform a live ping and report outbox/queue backlog, not just circuit state.
   - Remove `/redis/test` from production or make it admin-only; guard `/redis/reset-circuits`.
   - Never expose a GET that writes to the database.

7. **KYC/media uploads.**
   - Stream to object storage, cap file size, and process one job at a time on the worker.
   - Do not hold large images in the web process; use DB job state and retries.

8. **Driver pooling/matching.**
   - Keep PostgreSQL as the source of truth and claim matching jobs with `SKIP LOCKED`.
   - Use Redis only as an optional cache/geo index; fall back to a DB bounding-box query when Redis is down.
   - Avoid long transactions and do not hold the event row lock for matching work.

9. **Gunicorn.**
   - Keep 2x2 until measured. If more concurrency is needed, try 2x4 threads before adding workers; each worker re-loads the app and costs memory.

10. **Load and failure drills.**
    - Provision an isolated `_test` database.
    - Measure p50/p95, RSS, thread count, and DB connections at 1k/hour and at 10x expected.
    - Run Redis-stop and Celery-stop drills and prove outbox drain and no duplicate/lost side effects.

### A.5 Required proofs before claiming “works with Redis down”

- Stop Redis during an authenticated session, a paid ticket purchase, a KYC submission, and a hotel/transport booking. Assert no 500, no lost business state, and bounded memory/threads.
- Stop Celery during KYC/media/booking work. Assert queued work drains when the worker returns.
- Kill a Celery child mid-task. Assert retry/requeue for idempotent tasks.
- Confirm `/api/health/redis` returns 503 on a live Redis stop; the current implementation likely returns a false 200.
- Confirm no unbounded `async-fallback` threads accumulate during a Redis/Celery outage.

**No code changes were applied by this audit.**

### A.6 Implementation update (2026-12-13)

The audit above records the pre-change state. The following changes were then
applied; the old statements about startup fail-closed and the unfixed health
surface no longer describe the working tree.

**Implemented**

- `app/utils/resilient_cache.py` — `FallbackRedisCache` writes Redis and a
  bounded in-process `SimpleCache`, reads Redis first, and opens a 15-second
  circuit after a failure. It is wired as `CACHE_TYPE` in `app/__init__.py`.
- `app/utils/resilient_sessions.py` — `ResilientRedisSessionInterface` dual
  writes Redis and a filesystem `FileSystemCache`, reads Redis first, and opens a
  30-second circuit on failure. Wired in `app/__init__.py`; a filesystem-only
  `Session(app)` remains the last resort when no Redis client can be built.
- `app/utils/durable_jobs.py` — `job.*` rows in the existing `outbox_events`
  table; `enqueue_job` validates an importable `app.*` callable; `DurableJobPoller`
  claims with `FOR UPDATE SKIP LOCKED`, retries with back-off, and dead-letters.
  The ordinary outbox relay excludes `job.*` rows.
- `app/notifications/dispatch.py` — Celery when a worker answers, otherwise a
  durable outbox job, otherwise a bounded in-process thread with a 4-slot
  semaphore. A bug that passed the kwargs dict as one positional argument to
  `_run_in_thread` was corrected to `**kwargs`.
- `app/config.py` — `RATELIMIT_IN_MEMORY_FALLBACK_ENABLED=True`; durable poller
  enabled with a 10-second default; testing disables the poller.
- `app/__init__.py` — startup no longer raises when deployed Redis is unreachable;
  the resilient cache/session interfaces are configured and the poller starts.
- `app/utils/redis_health.py` — `/api/health/redis` now performs a live
  short-timeout ping and returns 503 when Redis does not answer. `/redis/test`
  no longer publishes to the DB or creates tables; it only pings Redis and
  exercises the local fallback cache. `/redis/reset-circuits` is POST +
  login-required + owner/super-admin only. `/redis/circuits` remains read-only.

**Verification performed**

- `python -m py_compile` on every changed module: `PY_COMPILE_OK`.
- Import check for the new modules: `IMPORT_OK`.
- App factory under `APP_ENV=testing` / `FLASK_ENV=testing`: `APP_FACTORY_OK`;
  cache backend `FallbackRedisCache`; session interface
  `ResilientRedisSessionInterface`; `RATELIMIT_IN_MEMORY_FALLBACK_ENABLED=True`;
  `DURABLE_JOB_POLL_ENABLED=False` in testing.
- Cache proof: with a deliberately failing primary, `set` returned `False`,
  `get` returned the mirrored value, and `delete` cleared it. With the local
  Redis reachable, both the primary and fallback stores held the probe value.
- Session proof: with the Redis parent methods forced to fail, the interface
  stored and retrieved the session from the filesystem and deleted it.
- Dispatch proof: `callable_path`/`resolve_callable` accept
  `app.notifications.delivery:deliver_kyc_submitted` and reject `os:system` and
  local helpers. The semaphore rejects a fifth concurrent fallback thread.
- Health proof: `/api/health/redis`, `/api/health/redis/test`, and
  `/api/health/redis/circuits` returned 200 against the running local Redis;
  unauthenticated `POST /api/health/redis/reset-circuits` returned 401.
- `tests/test_resilient_redis_wiring.py` now has six `no_database` contracts
  and executes against the local migration-built `afcon360_test` database at
  Alembic head `20261208220000`. The combined idempotency + resilience suite
  is **10 passed in 72.57s**.
- Socket.IO outage proof: `ResilientRedisManager._publish` with
  `redis://127.0.0.1:1/0` dropped ten broadcasts in 0.504s and emitted exactly
  one `Socket.IO Redis unavailable` warning. App startup with Redis down logs
  `Socket.IO Redis message queue unavailable; continuing in single-process
  mode` and does not start a retrying Redis manager.
- Notification idempotency proof: KYC delivery now derives stable keys
  (`kyc-submitted:<id>`, `kyc-approved:<id>`), persists them as
  `Notification.external_id`, and `EmailHandler` derives a deterministic
  `Message-ID` from `external_id + recipient`. Keys longer than 128 characters
  are SHA-256 hashed instead of truncated, so admin/user suffixes cannot
  collide. `send_smtp_email` strips whitespace/CRLF and wraps the header once in
  angle brackets.
- `noeviction` OOM proof: a `ResponseError` containing `OOM command not allowed`
  on `set()` falls through to the local mirror and returns `True`, while
  `_available()` stays true and a subsequent `get()` still calls Redis. The
  read circuit is not tripped by write-side memory pressure.
- Redis memory-policy fix: `docker-compose.yml` now uses
  `--maxmemory-policy noeviction`; the production compose file and running
  Redis must receive the same setting (see follow-up).

**Still unproven / residual**

- Flask-Limiter fallback was proven with a controlled local Redis stop on port
  6398: `2/minute` returned `[200, 200, 429]` while Redis was up and
  `[200, 200, 429]` after Redis was terminated, proving the in-memory fallback
  enforces per-process limits. This used a micro-app with the same
  `in_memory_fallback_enabled=True` configuration; the production limiter still
  needs its own post-deploy check.
- Session survival was proven with a controlled local Redis stop on port 6399:
  a session value written before the stop was read back after the stop, and
  `/api/health/redis` changed from 200 to 503. Cache reads continued from the
  local mirror (`CACHE_FALLBACK_GET value2`); the fallback write now returns the
  local mirror's result instead of a misleading `False`. Socket.IO publish
  returned `None` instead of retrying.
- The durable poller has not been exercised end to end against a stopped
  Redis and a real pending job. `enqueue_job` commits the caller's session;
  callers must not depend on it to commit unrelated pending work.
- KYC email retries are now provider-idempotent via a deterministic
  `Message-ID`. Other notification types still create a fresh row/key per
  dispatch, so a send-then-crash remains at-least-once for those types.
- `/redis/circuits` still exposes circuit state without authentication; it does
  not expose credentials, but it is an internal diagnostic surface.
- The native User/Driver apps still need a Socket.IO disconnect-to-HTTP-polling
  fallback. That work belongs on `feat/native-mobile-apps-20261104`, not on
  `main` (AGENTS.md ?53); this server change only stops the outage cascade.
- The two-worker limiter fallback is per worker, so effective limits are higher
  during a Redis outage; this is the accepted trade-off, not exact enforcement.
- The repository compose file now uses `noeviction`, but the deployed Redis
  has not been changed yet. Under `noeviction`, cache writes fail into the
  local fallback; sessions and Celery state are no longer silently evicted.
  The production `docker-compose.prod.yml`/running container still needs the
  same `CONFIG SET maxmemory-policy noeviction` + `CONFIG REWRITE`.

**No migration was created or applied.**
- Live Redis-down proof: with `REDIS_URL` and `CACHE_REDIS_URL` pointed at
  `redis://127.0.0.1:1/0`, the app factory completed without raising. Session
  interface remained `ResilientRedisSessionInterface`, cache backend remained
  `FallbackRedisCache`, and a cache write/read succeeded from the local mirror.
  `/api/health/redis` and `/api/health/redis/test` both returned 503;
  unauthenticated reset returned 401.
- Socket.IO no longer starts a Redis manager when the startup probe failed;
  when Redis fails after startup, `ResilientRedisManager` drops broadcasts for
  30 seconds after one warning instead of retrying each emit.
