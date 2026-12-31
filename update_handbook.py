import docx
from docx.oxml import parse_xml

doc = docx.Document('AFCON360_Production_Handover_Handbook.docx')

# Add version history after paragraph 1
version_text = """VERSION HISTORY
v1.1 - 2026-12-12 - Added two-server Celery architecture documentation; fixed Server 2 worker/beat connectivity by publishing PostgreSQL/Redis ports on Server 1 (<PRIMARY_PRIVATE_IP>:5432, <PRIMARY_PRIVATE_IP>:6379); verified end-to-end task processing.
v1.0 - 2026-10-25 - Initial production handover handbook (pre-cutover baseline)."""

p = doc.paragraphs[1]
new_p = parse_xml('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:r><w:t xml:space="preserve">' + version_text + '</w:t></w:r></w:p>')
p._p.addnext(new_p)

# Update section 2 - Production Architecture
arch_text = """Internet
  |
  v
https://pamoja.space:443
  |
  v
Nginx (host: <PRODUCTION_PUBLIC_IP>)
  |
  v
127.0.0.1:5000
  |
  v
+-------------------------------------------------------------+
|  SERVER 1 (<PRODUCTION_PUBLIC_IP> / <PRIMARY_PRIVATE_IP>)                    |
|  +----------+  +--------+  +------------+  +------------+  |
|  |PostgreSQL|  | Redis  |  |  Gunicorn  |  |   Nginx    |  |
|  |  :5432   |  |  :6379 |  |  (web)     |  |  (host)    |  |
|  +----------+  +--------+  +------------+  +------------+  |
|         ^            ^                                       |
|         | Private VCN (10.0.0.0/24)                          |
|         |            |                                       |
|  +------+------------+--------------------------------------+|
|  |  SERVER 2 (<SECONDARY_PUBLIC_IP> / <SECONDARY_PRIVATE_IP>)                 | |
|  |  +----------------------+  +--------------------------+ | |
|  |  |  Celery Worker       |  |      Celery Beat         | | |
|  |  |  (tasks, queues)     |  |   (scheduled jobs)       | | |
|  |  +----------------------+  +--------------------------+ | |
|  +----------------------------------------------------------+ |
+-------------------------------------------------------------+

Key connectivity:
- Server 1 publishes PostgreSQL on <PRIMARY_PRIVATE_IP>:5432 and Redis on <PRIMARY_PRIVATE_IP>:6379
- Server 2 worker/beat connect via DATABASE_URL and CELERY_BROKER_URL pointing to Server 1 private IPs
- Oracle Cloud iptables on Server 1 allows <SECONDARY_PRIVATE_IP> (Server 2) on ports 5432/6379
- Nginx terminates HTTPS on host, proxies to Gunicorn on 127.0.0.1:5000

The web container is intentionally bound to localhost on the Oracle host rather than exposed directly to the Internet. Nginx is the public entry point. PostgreSQL and Redis are internal Docker services on Server 1, accessible to Server 2 via private VCN.

Future / planned:
- Additional Celery workers on Server 1 or Server 2 as load demands
- Redis Cluster for HA if needed"""

for i, para in enumerate(doc.paragraphs):
    if '2. Production architecture' in para.text:
        p2 = doc.paragraphs[i]
        new_p2 = parse_xml('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:r><w:t xml:space="preserve">' + arch_text + '</w:t></w:r></w:p>')
        p2._p.addnext(new_p2)
        break

# Update section 3 - Current production state
state_text = """NOTE: Current status is a point-in-time snapshot (2026-12-12). Always run the verification commands before declaring a recovered or upgraded deployment healthy.

CURRENT STATUS (verified 2026-12-12):

SERVER 1 (<PRODUCTION_PUBLIC_IP>) - Primary
  PostgreSQL 15 (afcon360_db) - healthy, UTC timezone, tuned: shared_buffers=64MB, work_mem=4MB, max_connections=80
  Redis 7 (afcon360_redis) - healthy, maxmemory=64MB, password auth
  Gunicorn web (afcon360_web) - healthy, 1 worker, 2 threads
  Nginx (host) - HTTPS on pamoja.space, proxies to 127.0.0.1:5000
  Health endpoint: https://pamoja.space/api/health/ping -> 200 OK

SERVER 2 (<SECONDARY_PUBLIC_IP>) - Async Workers
  Celery Worker (afcon360_worker) - connected to Server 1 PostgreSQL/Redis, processing tasks
  Celery Beat (afcon360_beat) - scheduling recurring tasks (offer_expiry_sweep, cleanup_expired_holds, etc.)
  Test PostgreSQL (afcon360_test_pg) - local only, port 5433 (not used by production)

DATABASE STATE:
  Alembic revision: 20261208220000 (head) - matches Git
  Database: <PRODUCTION_DB_NAME>, user: <PRODUCTION_DB_ROLE>

REDIS STATE:
  Database 0: Celery broker
  Database 1: Celery result backend
  Password protected

VERIFICATION COMMANDS:
  Server 1: curl -i https://pamoja.space/api/health/ping
  Server 1: docker exec afcon360_db pg_isready -U <PRODUCTION_DB_ROLE> -d <PRODUCTION_DB_NAME>
  Server 1: docker exec afcon360_redis redis-cli -a $REDIS_PASSWORD ping
  Server 2: docker exec afcon360_worker pg_isready -h <PRIMARY_PRIVATE_IP> -p 5432 -U <PRODUCTION_DB_ROLE> -d <PRODUCTION_DB_NAME>
  Server 2: docker exec afcon360_worker redis-cli -h <PRIMARY_PRIVATE_IP> -p 6379 -a $REDIS_PASSWORD ping"""

for i, para in enumerate(doc.paragraphs):
    if '3. Current production state' in para.text:
        p3 = doc.paragraphs[i]
        new_p3 = parse_xml('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:r><w:t xml:space="preserve">' + state_text + '</w:t></w:r></w:p>')
        p3._p.addnext(new_p3)
        break

# Add new section at end: Two-Server Celery Connectivity Fix
fix_text = """27. TWO-SERVER CELERY CONNECTIVITY FIX (2026-12-12)

PROBLEM:
Celery worker and beat on Server 2 (<SECONDARY_PUBLIC_IP>) could not connect to PostgreSQL (<PRIMARY_PRIVATE_IP>:5432) and Redis (<PRIMARY_PRIVATE_IP>:6379) on Server 1. Worker logs showed continuous "Error 111 connecting to <PRIMARY_PRIVATE_IP>:6379. Connection refused."

ROOT CAUSES (3 simultaneous):
1. Docker did not publish PostgreSQL/Redis ports on Server 1 host interface (<PRIMARY_PRIVATE_IP>) - containers only listened on Docker bridge network (172.18.0.x)
2. Server 1 iptables allowed <SECONDARY_PRIVATE_IP> (Server 2 private IP) on 5432/6379 - correct
3. Both servers in same VCN subnet (10.0.0.0/24) - routing works, no VCN peering needed

FIX APPLIED:
On Server 1 (/opt/afcon360), created override file /tmp/db_redis_ports.yml:

services:
  db:
    ports:
      - "<PRIMARY_PRIVATE_IP>:5432:5432"
  redis:
    ports:
      - "<PRIMARY_PRIVATE_IP>:6379:6379"

Then recreated containers:
docker compose --env-file .env.docker -f docker-compose.yml -f docker-compose.prod.yml -f /tmp/db_redis_ports.yml up -d --force-recreate db redis

Restarted Server 2 worker/beat:
docker restart afcon360_worker afcon360_beat

VERIFICATION:
- Server 2: pg_isready to <PRIMARY_PRIVATE_IP>:5432 -> "accepting connections"
- Server 2: redis-cli to <PRIMARY_PRIVATE_IP>:6379 -> "PONG"
- Worker logs: "Connected to redis://:**@<PRIMARY_PRIVATE_IP>:6379/0" -> "celery@... ready."
- Beat logs: Scheduler sending due tasks normally
- Web health: https://pamoja.space/api/health/ping -> 200 OK

LESSONS:
- Always publish DB/Redis ports on host private IP when using multi-server Docker Compose
- Oracle Cloud free tier: same VCN = direct private IP routing; different VCNs = need LPG peering
- iptables DOCKER-USER chain on Server 1 must allow Server 2 private IP on 5432/6379 (already configured)
- Worker/beat containers must be restarted after network connectivity is established to pick up new connections

FILES CHANGED:
- Server 1: /opt/afcon360/docker-compose.yml (implicit via override), docker-compose.prod.yml (PostgreSQL tuning)
- No Git commits required - runtime Docker override only"""

last_para = doc.paragraphs[-1]
new_fix = parse_xml('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:r><w:t xml:space="preserve">' + fix_text + '</w:t></w:r></w:p>')
last_para._p.addnext(new_fix)

doc.save('AFCON360_Production_Handover_Handbook.docx')
print('Document updated successfully')