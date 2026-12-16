#!/bin/bash
curl -s -L -b /tmp/cookies.txt -c /tmp/cookies.txt -w "DNS: %{time_namelookup}s\nConnect: %{time_connect}s\nTLS: %{time_appconnect}s\nTTFB: %{time_starttransfer}s\nTotal: %{time_total}s\n" \
  "https://pamoja.space/accommodation" --max-time 30 2>&1 | tail -5