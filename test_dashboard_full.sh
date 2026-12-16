#!/bin/bash
curl -s -L -b /tmp/cookies.txt -c /tmp/cookies.txt -w "DNS: %{time_namelookup}s\nConnect: %{time_connect}s\nTLS: %{time_appconnect}s\nTTFB: %{time_starttransfer}s\nTotal: %{time_total}s\n" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=OBED&password=OBED2024" \
  "https://pamoja.space/login" --max-time 30 2>&1 | tail -1

# Now test dashboard
curl -s -L -b /tmp/cookies.txt -c /tmp/cookies.txt -w "DNS: %{time_namelookup}s\nConnect: %{time_connect}s\nTLS: %{time_appconnect}s\nTTFB: %{time_starttransfer}s\nTotal: %{time_total}s\n" \
  "https://pamoja.space/dashboard" --max-time 30 2>&1 | tail -5