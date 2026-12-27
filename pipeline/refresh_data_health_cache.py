#!/usr/bin/env python3
"""Refresh the public data-health cache using the Supabase service role."""

import json
import os
import urllib.request

base_url = os.environ["SUPABASE_URL"].rstrip("/")
service_key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
endpoint = f"{base_url}/rest/v1/rpc/refresh_data_health_summary_cache"

request = urllib.request.Request(
    endpoint,
    data=b"{}",
    headers={
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
    },
    method="POST",
)

with urllib.request.urlopen(request, timeout=90) as response:
    payload = response.read().decode("utf-8")
    result = json.loads(payload)

if result != 9:
    raise SystemExit(f"Expected 9 refreshed health rows, received: {result!r}")

print(f"DATA_HEALTH_CACHE_REFRESHED rows={result}")
