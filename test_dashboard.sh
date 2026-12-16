#!/bin/bash
curl -s -L -b /tmp/cookies.txt -c /tmp/cookies.txt -w "%{http_code} %{time_total}" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=OBED&password=OBED2024" \
  "https://pamoja.space/login" --max-time 30 2>&1 | tail -1