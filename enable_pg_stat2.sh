#!/bin/bash
# Enable pg_stat_statements in postgresql.conf
sed -i "s/^#shared_preload_libraries = ''/shared_preload_libraries = 'pg_stat_statements'/" /var/lib/postgresql/data/postgresql.conf