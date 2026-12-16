#!/bin/bash
docker exec afcon360_redis redis-cli -a "d6468323471f1b052e76459757bb9245715d67d99d8e3821" INFO memory | grep -E "used_memory|used_memory_human|maxmemory"