# AFCON360 / Pamoja Platform — Capacity Analysis & Scaling Plan

**Document Version:** 1.0
**Date:** 2026-12-12
**Author:** Engineering Team
**Status:** For Management Review — Expansion Request

---

## Executive Summary

This document provides a comprehensive capacity analysis of the current two-server AFCON360/Pamoja production deployment, identifies bottlenecks for instant/real-time operations (payments, trip management, booking confirmations, messaging), and presents a phased scaling plan with exact resource requirements and cost estimates.

**Current Architecture:** A multi-host deployment with Docker Compose services. Exact provider, host addresses, internal routes, bind addresses, and live database identifiers are maintained in an access-controlled private operations record.

**Key Finding:** The current setup handles **launch-scale traffic (~500 instant req/min)** but **cannot sustain AFCON-event peak loads (2,000+ instant req/min)** without Server 1 RAM upgrade.

---

## 1. Current Production Architecture (As of 2026-12-12)

> **Public-documentation boundary:** Host addresses, private-network routes, firewall allowlists, service bind addresses, and production database identifiers are redacted. Consult the access-controlled operations record before making infrastructure changes.

### 1.1 Server Topology

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         INTERNET (HTTPS: pamoja.space)                       │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  SERVER 1 — Primary (<PRODUCTION_PUBLIC_IP> / <PRIMARY_PRIVATE_IP>) — 1 GB RAM               │
│  ┌──────────────┐  ┌────────────┐  ┌──────────────────┐  ┌──────────────┐  │
│  │ PostgreSQL 15│  │ Redis 7    │  │ Gunicorn Web     │  │ Nginx (Host) │  │
│  │ Port 5432    │  │ Port 6379  │  │ 2 Workers × 2    │  │ Port 443/80  │  │
│  │              │  │            │  │ Threads = 4      │  │              │  │
│  └──────────────┘  └────────────┘  └──────────────────┘  └──────────────┘  │
│         ▲                ▲                    ▲                              │
│         │ Private VCN  │                     │                              │
│         │ (10.0.0.0/24)│                     │                              │
│         ▼                ▼                    ▼                              │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  SERVER 2 — Async Workers (<SECONDARY_PUBLIC_IP> / <SECONDARY_PRIVATE_IP>) — 1 GB RAM         │
│  ┌─────────────────────┐  ┌─────────────────────┐  ┌───────────────────┐   │
│  │ Celery Worker 1     │  │ Celery Worker 2     │  │ Celery Beat       │   │
│  │ Concurrency: 1      │  │ Concurrency: 2      │  │ Scheduler       │   │
│  │ Queue: default,     │  │ Queue: default,     │  │ (Periodic Tasks)│   │
│  │ critical, bulk      │  │ critical, bulk      │  │                 │   │
│  └─────────────────────┘  └─────────────────────┘  └───────────────────┘   │
│  ┌─────────────────────┐                                                     │
│  │ Test PostgreSQL     │  (Local only, port 5433 — not production)        │
│  └─────────────────────┘                                                     │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Service Configuration Details

#### Server 1 — Primary Services

| Service | Configuration | Resource Limits | Current Usage |
|---------|---------------|-----------------|---------------|
| **PostgreSQL 15** | `shared_buffers=64MB`, `work_mem=4MB`, `max_connections=80`, `effective_cache_size=192MB`, UTC timezone | 256 MB RAM, 0.30 CPU | 64 MB (25%) |
| **Redis 7** | `maxmemory=64MB`, `allkeys-lru`, AOF enabled, password auth | 96 MB RAM, 0.15 CPU | 17 MB (17%) |
| **Gunicorn (Web)** | 2 workers × 2 threads = 4 concurrent threads, timeout 120s | 400 MB RAM, 0.50 CPU | 172 MB (43%) |
| **Nginx** | Host-level, TLS termination, proxy to 127.0.0.1:5000 | Host process | Minimal |

#### Server 2 — Async Workers

| Service | Configuration | Resource Limits | Current Usage |
|---------|---------------|-----------------|---------------|
| **Celery Worker 1** | Concurrency=1, queues: default,critical,bulk, `--max-tasks-per-child=50` | 300 MB RAM, 1 GB swap | 143 MB (48%) |
| **Celery Worker 2** | Concurrency=2, queues: default,critical,bulk, `--max-tasks-per-child=50` | 300 MB RAM, 1 GB swap | 257 MB (86%*) |
| **Celery Beat** | Scheduler for periodic tasks (offer_expiry_sweep, cleanup, etc.) | 200 MB RAM, 512 MB swap | 59 MB (29%) |
| **Test PostgreSQL** | Local only, port 5433 | Unlimited | 13 MB |

*Worker 2 recently started; memory will stabilize lower.

### 1.3 Network & Security

- The deployment uses private inter-host networking for service communication.
- Exact network ranges, host routes, firewall allowlists, bind addresses, and published service ports are intentionally omitted from this public planning document.
- Database and cache access must follow the current private deployment policy; do not infer their exposure or reachability from this document.
- **Nginx:** Terminates TLS and proxies to the application service.
- **Health Endpoint:** `/api/health/ping` — exempt from rate limiting

---

## 2. Current Capacity Analysis

### 2.1 Synchronous (Instant) Operations — The Critical Path

These operations **must complete synchronously** in the HTTP request lifecycle:

| Operation | Typical Latency | DB Work | Concurrency Limit |
|-----------|----------------|---------|-------------------|
| **Payment Confirmation** | 300-500ms | Multi-table transaction (wallet, ledger, booking) | 4 threads |
| **Start Trip** | 100-300ms | UPDATE driver_vehicle, trip, location | 4 threads |
| **Stop Trip** | 100-300ms | UPDATE trip, earnings, driver status | 4 threads |
| **Booking Confirmed** | 300-500ms | INSERT booking, UPDATE inventory, wallet hold | 4 threads |
| **Message Send (polling fallback)** | 50-100ms | INSERT message, UPDATE conversation | 4 threads |

**Bottleneck:** Gunicorn = **2 workers × 2 threads = 4 concurrent synchronous threads**

```
Theoretical max throughput (synchronous):
  4 threads × (60,000ms / 300ms avg) = 800 req/min
  
Real-world with DB contention, lock waits, network overhead:
  ~400-500 instant req/min sustained
```

### 2.2 Asynchronous (Celery) Operations — Background Processing

These operations are **offloaded to Celery** and can tolerate 1-30s delay:

| Operation | Queue | Typical Latency | Current Capacity |
|-----------|-------|-----------------|------------------|
| **Driver Location Pings** | bulk | 1-5s (batched) | ~50,000/min |
| **Notifications (email/SMS/push)** | default | 1-10s | ~1,000/min |
| **Offer Expiry Sweep** | bulk | 30s | Periodic |
| **Cleanup Expired Holds** | bulk | 60s | Periodic |
| **Webhook Processing** | critical | <1s | ~500/min |
| **Report Generation** | bulk | 10-60s | On-demand |

**Current Celery Capacity:** 2 workers × (1+2 concurrency) = **3 concurrent task slots**
- Theoretical: ~1,200 tasks/min
- Real-world: ~600-800 tasks/min

### 2.3 Database Capacity

| Metric | Current | Headroom |
|--------|---------|----------|
| **Max Connections** | 80 | ~60 available (20 used by web + workers) |
| **TPS (Simple SELECT)** | ~2,000 | High |
| **TPS (Complex Transaction)** | ~150 | Moderate |
| **Lock Contention** | Low at current load | Becomes issue >300 TPS |
| **Buffer Cache Hit Ratio** | ~95% | Good |

### 2.4 Redis Capacity

| Metric | Current | Headroom |
|--------|---------|----------|
| **Memory Used** | 17 MB / 64 MB | 73% free |
| **Ops/sec (Peak)** | ~5,000 | High (Redis handles 100k+) |
| **Pub/Sub Channels** | ~20 | Minimal overhead |
| **Key Expiry** | Automatic | Managed |

---

## 3. Load Scenarios & Capacity Limits

### 3.1 Scenario Definitions

| Scenario | Concurrent Users | Instant Req/Min | Async Tasks/Min | Description |
|----------|------------------|-----------------|-----------------|-------------|
| **Launch / Beta** | 100 | 20 | 50 | Initial launch, invited users |
| **Steady State** | 500 | 50 | 200 | Normal daily operations |
| **Match Day** | 1,000 | 150 | 500 | Event day, high booking volume |
| **Peak Match Day** | 3,000 | 400 | 1,500 | Popular match, surge |
| **AFCON Final** | 10,000 | 1,500+ | 5,000+ | Maximum predicted load |

### 3.2 Current Capacity vs. Scenarios

| Scenario | Instant Capacity | Async Capacity | Verdict |
|----------|------------------|----------------|---------|
| Launch / Beta | ✅ 500/min | ✅ 600/min | **Comfortable** |
| Steady State | ✅ 500/min | ✅ 600/min | **Comfortable** |
| Match Day | ⚠️ 500/min | ⚠️ 600/min | **At Limit** |
| Peak Match Day | ❌ 500/min | ❌ 600/min | **Overloaded** |
| AFCON Final | ❌ 500/min | ❌ 600/min | **Severely Overloaded** |

### 3.3 Failure Modes at Overload

| Load Level | Symptoms | User Impact |
|------------|----------|-------------|
| **300-400 instant req/min** | p99 latency > 1s, queue buildup | Slow payments, delayed confirmations |
| **400-500 instant req/min** | Gunicorn queue full, 502 errors from Nginx | Payment timeouts, booking failures |
| **>500 instant req/min** | Worker OOM kills, DB connection pool exhausted | Complete service degradation |
| **Async queue backup** | Redis memory growth, task delays >30s | Delayed notifications, stale driver locations |

---

## 4. Scaling Plan — Phased Approach

### Phase 1: Immediate (Same Hardware, Config Only) — **Week 1**

**Goal:** 2x instant capacity, 2x async capacity — **Cost: $0**

#### Server 1 Changes
```yaml
# docker-compose.prod.yml
web:
  environment:
    GUNICORN_WORKERS: 4      # 4 workers × 2 threads = 8 threads
    GUNICORN_THREADS: 2
    GUNICORN_TIMEOUT: 120
  deploy:
    limits:
      memory: 600M           # Requires host RAM upgrade (see Phase 2)
      cpus: 0.80

db:
  command: >
    postgres
    -c timezone=UTC
    -c shared_buffers=128MB
    -c work_mem=8MB
    -c maintenance_work_mem=64MB
    -c max_connections=120
    -c effective_cache_size=384MB
  deploy:
    limits:
      memory: 384M
      cpus: 0.50

redis:
  command: >
    redis-server
    --maxmemory 96mb
    --maxmemory-policy allkeys-lru
  deploy:
    limits:
      memory: 128M
      cpus: 0.20
```

#### Server 2 Changes
```yaml
# docker-compose.worker.yml (add 3rd worker)
celery-worker-3:
  image: afcon360-web:latest
  container_name: afcon360_celery_worker_3
  restart: unless-stopped
  env_file:
    - .env.docker.worker
  extra_hosts:
    - "redis:<PRIMARY_PRIVATE_IP>"
    - "db:<PRIMARY_PRIVATE_IP>"
  command:
    - sh
    - -c
    - "exec celery -A app.celery_app worker --loglevel=info --concurrency=2 -Q default,critical,bulk --max-tasks-per-child=50 --without-gossip --without-mingle --without-heartbeat"
  mem_limit: 300m
  memswap_limit: 1g
```

#### Phase 1 Capacity Gains
| Metric | Current | Phase 1 | Gain |
|--------|---------|---------|------|
| **Instant Req/Min** | 500 | **800-1,000** | 1.6-2x |
| **Async Tasks/Min** | 600 | **1,200-1,500** | 2x |
| **DB Connections** | 80 | 120 | 1.5x |
| **Redis Memory** | 64MB | 96MB | 1.5x |

**Risk:** Requires **Server 1 RAM upgrade to 2 GB** (see Phase 2).

---

### Phase 2: Server 1 RAM Upgrade — **Week 2**

**Goal:** Enable Phase 1 config, add headroom — **Cost: ~$15-25/mo**

#### Oracle Cloud Upgrade
- **Current:** 1 GB RAM (Always Free)
- **Target:** 2 GB RAM (Flexible Shape: 1 OCPU + 2 GB) or 4 GB RAM (2 OCPU + 4 GB)
- **Cost Estimate:** $15-20/mo for 2 GB, $30-40/mo for 4 GB

#### With 2 GB RAM (Phase 1 Config Enabled)
| Service | Memory Limit | Total |
|---------|-------------|-------|
| PostgreSQL | 384 MB | |
| Redis | 128 MB | |
| Gunicorn (4 workers) | 600 MB | |
| **Total** | | **1,112 MB** |
| **Host OS / Docker Overhead** | ~300 MB | |
| **Grand Total** | | **~1.4 GB / 2 GB** ✅ |

#### With 4 GB RAM (Future-Proof)
| Service | Memory Limit | Total |
|---------|-------------|-------|
| PostgreSQL | 768 MB | |
| Redis | 256 MB | |
| Gunicorn (8 workers) | 1,200 MB | |
| **Total** | | **2,224 MB** |
| **Host OS / Docker Overhead** | ~400 MB | |
| **Grand Total** | | **~2.6 GB / 4 GB** ✅ |

---

### Phase 3: Read Replica & Connection Pooling — **Week 3-4**

**Goal:** Offload read traffic, reduce DB contention — **Cost: ~$20/mo (managed) or $0 (self-hosted on Server 2)**

#### Option A: PostgreSQL Read Replica on Server 2
```bash
# On Server 2 (new Docker service)
postgres-replica:
  image: postgres:15-alpine
  command: >
    postgres
    -c hot_standby=on
    -c max_connections=100
    -c shared_buffers=128MB
  environment:
    POSTGRES_USER: <PRODUCTION_DB_ROLE>
    POSTGRES_PASSWORD: ${DB_PASS}
  volumes:
    - replica_data:/var/lib/postgresql/data
  ports:
    - "<SECONDARY_PRIVATE_IP>:5432:5432"
```
- Configure `primary_conninfo` on Server 2 pointing to Server 1
- Update application: read queries → replica, writes → primary

#### Option B: PgBouncer Connection Pooler (Recommended First)
```yaml
# Add to Server 1 docker-compose
pgbouncer:
  image: edoburu/pgbouncer:latest
  ports:
    - "127.0.0.1:6432:6432"
  environment:
    DATABASE_URL: postgresql://<PRODUCTION_DB_ROLE>:xxx@db:5432/<PRODUCTION_DB_NAME>
    POOL_MODE: transaction
    MAX_CLIENT_CONN: 200
    DEFAULT_POOL_SIZE: 25
    MAX_DB_CONNECTIONS: 50
```
- Gunicorn connects to PgBouncer (localhost:6432)
- Reduces DB connections from 80 → 50 actual
- Handles connection spikes gracefully

#### Phase 3 Capacity Gains
| Metric | Phase 2 | Phase 3 | Gain |
|--------|---------|---------|------|
| **Read Query Throughput** | 1x | **2-3x** | Read replica |
| **Connection Overhead** | High | **Low** | PgBouncer |
| **Write TPS** | 150 | **200+** | Less contention |
| **Instant Req/Min** | 1,000 | **1,500-2,000** | Combined |

---

### Phase 4: Real-Time Infrastructure — **Month 2**

**Goal:** True real-time messaging, driver tracking, WebSocket support — **Cost: $50-100/mo**

#### 4.1 WebSocket Server for Instant Messaging
```yaml
# New service on Server 1 (or dedicated small instance)
websocket:
  image: afcon360-web:latest
  command: python -m app.websocket_server
  ports:
    - "127.0.0.1:8001:8001"
  environment:
    REDIS_URL: redis://:xxx@redis:6379/2
  deploy:
    limits:
      memory: 256M
      cpus: 0.25
```
- Socket.IO or native WebSocket
- Redis Pub/Sub for horizontal scaling
- Nginx proxy: `/ws/` → websocket:8001

#### 4.2 Driver Location — Redis Streams + Valhalla
```yaml
# Dedicated Valhalla instance for routing
valhalla:
  image: gisops/valhalla:latest
  ports:
    - "<PRIMARY_PRIVATE_IP>:8002:8002"
  volumes:
    - valhalla_data:/custom_files
  deploy:
    limits:
      memory: 1G
      cpus: 1.0
```
- Driver pings → Redis Stream (high-throughput, consumer groups)
- Celery consumers batch-process location updates
- Valhalla handles route matching, ETA calculation

#### 4.3 Phase 4 Capacity Gains
| Feature | Current | Phase 4 |
|---------|---------|---------|
| **Messaging Latency** | 1-5s (polling) | **<100ms (WebSocket)** |
| **Driver Ping Throughput** | ~1,000/min | **50,000+/min** |
| **Route Calculation** | External API | **Local, <50ms** |
| **Concurrent Drivers** | 100 | **1,000+** |

---

### Phase 5: Managed Services & Horizontal Scale — **Month 3+**

**Goal:** Remove single-server bottlenecks, enable auto-scaling — **Cost: $200-500/mo**

| Component | Current | Phase 5 Target |
|-----------|---------|----------------|
| **PostgreSQL** | Self-hosted 1 Primary | **RDS/Cloud SQL Multi-AZ + Read Replicas** |
| **Redis** | Single instance | **ElastiCache Cluster / Redis Enterprise** |
| **Web Workers** | 4-8 on 1 server | **K8s/ECS Auto-scaling Group (2-20 instances)** |
| **Celery Workers** | 3 on 1 server | **K8s/ECS Auto-scaling (5-50 workers)** |
| **Load Balancer** | Nginx on host | **ALB / Cloud Load Balancer** |
| **Monitoring** | Docker logs | **Datadog / Grafana Cloud / Prometheus** |

#### Estimated Phase 5 Capacity
| Metric | Capacity |
|--------|----------|
| **Instant Req/Min** | 10,000+ |
| **Async Tasks/Min** | 50,000+ |
| **Concurrent Users** | 50,000+ |
| **Driver Fleet** | 5,000+ |
| **Availability** | 99.95% (Multi-AZ) |

---

## 5. Cost Summary by Phase

| Phase | Description | Monthly Cost (Est.) | One-Time Effort |
|-------|-------------|---------------------|-----------------|
| **Current** | 2× Free Tier (1 GB) | **$0** | — |
| **Phase 1** | Config only (needs RAM) | $0 | 1 day |
| **Phase 2** | Server 1 → 2 GB RAM | **$15-25** | 30 min |
| **Phase 3** | Read Replica + PgBouncer | $0-20 | 2-3 days |
| **Phase 4** | WebSocket + Valhalla | $50-100 | 1-2 weeks |
| **Phase 5** | Managed Services + K8s | $200-500 | 1-2 months |

**Recommended Path for AFCON 2027:**
- **By Launch:** Phase 1 + 2 (2 GB RAM, Gunicorn=4, 3 Celery workers) — **~$20/mo**
- **By Match Day:** Phase 3 (PgBouncer + Read Replica) — **~$40/mo**
- **By Tournament:** Phase 4 (WebSocket + Valhalla) — **~$100/mo**

---

## 6. Instant Operations — Detailed Latency Budgets

### 6.1 Payment Confirmation (Critical Path)

```
Target: <500ms p99

Current Breakdown (300ms avg):
  ├─ Nginx → Gunicorn:          2ms
  ├─ Gunicorn → App (auth):     15ms
  ├─ App → DB (SELECT wallet):  25ms
  ├─ App → DB (BEGIN):          5ms
  ├─ App → DB (UPDATE ledger):  35ms
  ├─ App → DB (UPDATE wallet):  35ms
  ├─ App → DB (INSERT booking): 40ms
  ├─ App → DB (COMMIT):         40ms
  ├─ App → Payment Gateway:    100ms (async in Celery)
  └─ Response serialization:    10ms

Optimization Targets:
  - Prepared statements: -20ms
  - Pipeline DB calls: -30ms
  - Async payment gateway: -100ms (move to Celery)
  - Read replica for wallet SELECT: -15ms
```

### 6.2 Start/Stop Trip (Driver App)

```
Target: <300ms p99

Current Breakdown (150ms avg):
  ├─ Nginx → Gunicorn:          2ms
  ├─ Auth (JWT validate):       10ms
  ├─ DB (UPDATE trip status):   30ms
  ├─ DB (UPDATE driver status): 25ms
  ├─ DB (INSERT location):      20ms
  ├─ Redis (Pub/Sub notify):    15ms
  └─ Response:                   5ms

Optimization Targets:
  - Batch location inserts: -15ms
  - Redis Pub/Sub async: -15ms
```

### 6.3 Booking Confirmation (User App)

```
Target: <500ms p99

Current Breakdown (350ms avg):
  ├─ Nginx → Gunicorn:          2ms
  ├─ Auth + Validation:         20ms
  ├─ DB (SELECT inventory):     30ms
  ├─ DB (BEGIN):                 5ms
  ├─ DB (INSERT booking):       40ms
  ├─ DB (UPDATE inventory):     35ms
  ├─ DB (Wallet hold):          40ms
  ├─ DB (COMMIT):                40ms
  ├─ Celery (async confirm):    10ms (enqueue)
  └─ Response:                   10ms

Optimization Targets:
  - Optimistic locking: -20ms
  - Read replica for inventory: -20ms
```

---

## 7. Monitoring & Alerting Requirements

### 7.1 Key Metrics to Track

| Metric | Warning Threshold | Critical Threshold | Action |
|--------|-------------------|-------------------|--------|
| **Instant Req Latency (p99)** | >500ms | >1s | Scale Gunicorn |
| **Gunicorn Queue Depth** | >10 | >50 | Add workers |
| **DB Active Connections** | >60 | >75 | Add PgBouncer / Read Replica |
| **Redis Memory %** | >70% | >85% | Increase maxmemory / Cluster |
| **Celery Queue Lag** | >100 tasks | >1,000 tasks | Add workers |
| **Server 1 RAM %** | >75% | >85% | Upgrade RAM |
| **Server 2 RAM %** | >75% | >85% | Add worker / Upgrade |
| **5xx Error Rate** | >0.1% | >1% | Investigate immediately |
| **Payment Failure Rate** | >0.5% | >2% | Page on-call |

### 7.2 Required Dashboards
1. **Instant Operations Dashboard** — Latency, throughput, errors for payment/booking/trip
2. **Async Operations Dashboard** — Celery queue depth, task duration, worker count
3. **Infrastructure Dashboard** — CPU, RAM, Disk, Network per server
4. **Database Dashboard** — Connections, TPS, Lock waits, Replication lag
5. **Business Dashboard** — Bookings/min, Payments/min, Active trips, Driver online

---

## 8. Risk Assessment & Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| **Single Server 1 Failure** | Medium | **Complete Outage** | Phase 3: Read Replica + Multi-AZ (Phase 5) |
| **PostgreSQL OOM** | Low | Data Corruption | Memory limits, monitoring, swap |
| **Redis OOM** | Low | Queue Backup | maxmemory policy, monitoring |
| **Celery Worker Crash** | Medium | Task Delay | `--max-tasks-per-child`, health checks, auto-restart |
| **Network Partition (VCN)** | Low | Split Brain | Same VCN, iptables rules documented |
| **Payment Gateway Timeout** | Medium | Revenue Loss | Async payment flow, idempotency keys |
| **AFCON Traffic Surge** | High | Service Degradation | Phased scaling plan, load testing |

---

## 9. Recommendations for Management

### Immediate Decisions Required (This Week)

1. **Approve Server 1 RAM Upgrade to 2 GB** (~$20/mo)
   - Enables Gunicorn=4 (8 threads) → 2x instant capacity
   - Required for Phase 1 config

2. **Approve Phase 1 Config Deployment**
   - Gunicorn=4, PostgreSQL tuned, Redis increased
   - 3rd Celery worker on Server 2
   - Zero cost, 1 day effort

### Decisions for Next 2 Weeks

3. **Approve PgBouncer Deployment**
   - Connection pooling, handles spikes
   - Low risk, high value
   - 1 day effort

4. **Evaluate Read Replica vs. Managed PostgreSQL**
   - Self-hosted on Server 2: $0, 2 days effort
   - Oracle MySQL/PostgreSQL Service: ~$50/mo, managed
   - AWS RDS: ~$100/mo, fully managed

### Decisions for Month 2

5. **WebSocket Infrastructure for Real-Time Messaging**
   - Required for <100ms message delivery
   - Estimated $50/mo for dedicated instance

6. **Valhalla Routing Engine for Driver Tracking**
   - Required for 50k+ location pings/min
   - Estimated $50/mo for dedicated instance

---

## 10. Appendix: Current Verification Commands

### Server 1 Health Checks
```bash
# Overall health
curl -i https://pamoja.space/api/health/ping

# PostgreSQL
docker exec afcon360_db pg_isready -U <PRODUCTION_DB_ROLE> -d <PRODUCTION_DB_NAME>
docker exec afcon360_db psql -U <PRODUCTION_DB_ROLE> -d <PRODUCTION_DB_NAME> -c "SELECT count(*) FROM pg_stat_activity;"

# Redis
docker exec afcon360_redis redis-cli -a $REDIS_PASSWORD ping
docker exec afcon360_redis redis-cli -a $REDIS_PASSWORD info memory

# Gunicorn
docker exec afcon360_web ps aux | grep gunicorn

# Resources
docker stats --no-stream
free -h
```

### Server 2 Health Checks
```bash
# Celery Workers
docker exec afcon360_worker celery -A app.celery_app inspect ping
docker exec afcon360_celery_worker_2 celery -A app.celery_app inspect ping
docker exec afcon360_worker celery -A app.celery_app inspect active

# Beat
docker logs --tail=20 afcon360_beat

# Connectivity to Server 1
docker exec afcon360_worker pg_isready -h <PRIMARY_PRIVATE_IP> -p 5432 -U <PRODUCTION_DB_ROLE> -d <PRODUCTION_DB_NAME>
docker exec afcon360_worker redis-cli -h <PRIMARY_PRIVATE_IP> -p 6379 -a $REDIS_PASSWORD ping

# Resources
docker stats --no-stream
free -h
```

### Load Testing (Pre-Event)
```bash
# Install hey or vegeta
# Test instant endpoint
hey -n 1000 -c 10 https://pamoja.space/api/payments/confirm

# Test async task enqueue
hey -n 5000 -c 20 https://pamoja.space/api/trips/start

# Monitor during test
watch -n 2 'docker stats --no-stream'
```

---

## 11. Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-12 | Engineering | Initial version — current state, 5-phase scaling plan |

**Distribution:** CTO, VP Engineering, DevOps Lead, Backend Lead
**Review Cycle:** Monthly or pre-major-event
**Next Review:** 2027-01-12

---

*End of Document*