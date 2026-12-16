#!/bin/bash
docker exec afcon360_redis redis-cli INFO memory | grep -E "used_memory|used_memory_human|maxmemory"