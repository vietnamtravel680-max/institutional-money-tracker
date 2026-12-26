"""Daily AMFI NAV ingestion into Supabase.

This first production adapter imports official AMFI scheme/NAV records only.
It deliberately does not invent AUM, category, or return figures.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import requests
from supabase import create_client

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
BATCH_SIZE = 500


def parse_amfi_nav(text: str):
    records = []
    for raw_line in text.splitlines():
        parts = [part.strip() for part in raw_line.split(";")]
        if len(parts) < 6 or not parts[0].isdigit():
            continue
        try:
            scheme_code = parts[0]
            scheme_name = parts[3]
            nav = Decimal(parts[4])
            nav_date = datetime.strptime(parts[5], "%d-%b-%Y").date().isoformat()
        except (ValueError, InvalidOperation, IndexError):
            continue
        if not scheme_name or nav < 0:
            continue
        records.append({
            "scheme_code": scheme_code,
            "scheme_name": scheme_name,
            "nav": str(nav),
            "nav_date": nav_date,
            "isin_growth": parts[1] or None,
            "isin_reinvestment": parts[2] or None,
            "source_url": AMFI_NAV_URL,
        })
    # AMFI can list multiple plan variants. Keep each scheme code once per file.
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
        headers={"User-Agent": "InstitutionalMoneyTracker/1.0 contact: project owner"},
        timeout=60,
    )
    response.raise_for_status()
    response.encoding = "utf-8"
    records = parse_amfi_nav(response.text)
    if not records:
        raise RuntimeError("AMFI response was received but no valid NAV records were parsed.")

    # Upsert the scheme master without fabricating category/AUM/performance.
    funds = [{
        "scheme_code": r["scheme_code"],
        "scheme_name": r["scheme_name"],
        "source_url": AMFI_NAV_URL,
    } for r in records]
    for batch in chunks(funds, BATCH_SIZE):
        client.table("funds").upsert(batch, on_conflict="scheme_code").execute()

    nav_rows = [{
        "scheme_code": r["scheme_code"],
        "nav_date": r["nav_date"],
        "nav": r["nav"],
        "isin_growth": r["isin_growth"],
        "isin_reinvestment": r["isin_reinvestment"],
        "source_url": r["source_url"],
    } for r in records]
    for batch in chunks(nav_rows, BATCH_SIZE):
        client.table("scheme_nav_history").upsert(
            batch, on_conflict="scheme_code,nav_date"
        ).execute()

    client.table("data_runs").insert({
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "status": "SUCCESS",
        "source": "AMFI_NAV",
        "records_inserted": len(nav_rows),
        "message": "Imported official AMFI NAV records; AUM/category/returns not inferred.",
    }).execute()
    print(f"Successfully imported {len(nav_rows)} AMFI NAV records.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"PIPELINE FAILED: {exc}", file=sys.stderr)
        raise
