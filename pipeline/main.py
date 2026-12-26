"""Daily AMFI NAV ingestion into Supabase.

Imports official AMFI scheme/NAV records. This adapter does not fabricate
AUM, fund categories, or performance figures.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import requests
from supabase import create_client

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
BATCH_SIZE = 500


def parse_amfi_nav(text: str):
    """Parse the current 8-column AMFI NAVAll.txt format.

    Current fields:
    scheme code; ISIN growth/payout; ISIN reinvestment; scheme name;
    plan; option; NAV; date.
    """
    records = []
    current_category = None
    for raw_line in text.splitlines():
        heading = re.search(r"\((.*?)\)", raw_line)
        if not raw_line.strip().split(";")[0].strip().isdigit():
            if heading and ("scheme" in raw_line.lower() or "fund" in raw_line.lower()):
                current_category = re.sub(r"\s+", " ", heading.group(1)).strip(" -")
            continue
        parts = [part.strip() for part in raw_line.split(";")]
        if len(parts) < 8 or not parts[0].isdigit():
            continue
        try:
            scheme_code = parts[0]
            nav = Decimal(parts[6].replace(",", ""))
            nav_date = datetime.strptime(parts[7], "%d-%b-%Y").date().isoformat()
        except (ValueError, InvalidOperation, IndexError):
            continue

        scheme_name = parts[3]
        if not scheme_name or not nav.is_finite() or nav < 0:
            continue
        records.append({
            "scheme_code": scheme_code,
            "scheme_name": scheme_name,
            "category": current_category,
            "plan": parts[4] or None,
            "option": parts[5] or None,
            "nav": str(nav),
            "nav_date": nav_date,
            "isin_growth": None if parts[1] in ("", "-") else parts[1],
            "isin_reinvestment": None if parts[2] in ("", "-") else parts[2],
            "source_url": AMFI_NAV_URL,
        })

    unique = {}
    for record in records:
        unique[(record["scheme_code"], record["nav_date"])] = record
    return list(unique.values())


def chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def main():
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError(
            "Missing GitHub Actions secrets: SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY. Add them under repository Settings > "
            "Secrets and variables > Actions."
        )

    started = datetime.now(timezone.utc).isoformat()
    client = create_client(supabase_url, supabase_key)
    response = requests.get(
        AMFI_NAV_URL,
        headers={"User-Agent": "InstitutionalMoneyTracker/1.0"},
        timeout=60,
    )
    response.raise_for_status()
    response.encoding = "utf-8"
    records = parse_amfi_nav(response.text)
    if not records:
        raise RuntimeError(
            "AMFI response received, but no valid rows matched the current "
            "8-column format. No data was written."
        )

    funds = [{
        "scheme_code": r["scheme_code"],
        "scheme_name": r["scheme_name"],
        "category": r["category"],
        "plan": r["plan"],
        "source_url": AMFI_NAV_URL,
    } for r in records]
    for batch in chunks(funds, BATCH_SIZE):
        client.table("funds").upsert(batch, on_conflict="scheme_code").execute()

    nav_rows = [{
        "scheme_code": r["scheme_code"],
        "nav_date": r["nav_date"],
        "nav": r["nav"],
        "plan": r["plan"],
        "option": r["option"],
        "isin_growth": r["isin_growth"],
        "isin_reinvestment": r["isin_reinvestment"],
        "source_url": r["source_url"],
    } for r in records]
    for batch in chunks(nav_rows, BATCH_SIZE):
        client.table("scheme_nav_history").upsert(
            batch, on_conflict="scheme_code,nav_date"
        ).execute()

    # Refresh the compact public latest-NAV directory cache after the historical
    # table has been updated. The frontend reads this indexed cache instead of
    # recomputing DISTINCT ON across the entire NAV history on each page load.
    refresh = client.rpc("refresh_scheme_nav_latest").execute()
    print("Refreshed latest NAV directory cache:", refresh.data)

    client.table("data_runs").insert({
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "status": "SUCCESS",
        "source": "AMFI_NAV",
        "records_inserted": len(nav_rows),
        "message": "Imported AMFI NAV snapshot; no AUM/category/returns inferred.",
    }).execute()
    print(f"Successfully imported {len(nav_rows)} AMFI NAV records.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"PIPELINE FAILED: {exc}", file=sys.stderr)
        raise
