#!/bin/bash
docker exec afcon360_db cat /var/lib/postgresql/data/postgresql.conf | grep -E "shared_preload_libraries|pg_stat_statements"