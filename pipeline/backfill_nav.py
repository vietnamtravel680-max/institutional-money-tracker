"""Backfill up to 36 months of AMFI historical NAV for open-ended equity Direct Growth schemes.

Uses AMFI's historical text report, whose column order differs from NAVAll.txt.
The import is deliberately restricted to equity-category Direct Growth schemes to
keep the dataset relevant and control database size.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import requests
from supabase import create_client

BASE_URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
BATCH_SIZE = 500
WINDOW_DAYS = 80


def parse_history(text: str, source_url: str):
    rows = []
    category = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = re.search(r"(?:Open|Close|Interval)\s+Ended?\s+Schemes\s*\(\s*(.*?)\s*\)", line, re.I)
        if match:
            category = re.sub(r"\s+", " ", match.group(1)).strip()
            continue
        if re.search(r"(?:Open|Close|Interval).*Schemes", line, re.I):
            category = None
            continue
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 8 or not parts[0].isdigit():
            continue
        # Historical report columns are:
        # code;name;plan;option;ISIN growth;ISIN reinvestment;NAV;date
        # Keep equity-category Direct Growth schemes only.
        plan_name = parts[2].upper()
        option_name = parts[3].upper()
        if not category or "EQUITY SCHEME" not in category.upper():
            continue
        if "DIRECT" not in plan_name or "GROWTH" not in option_name:
            continue
        try:
            nav = Decimal(parts[6].replace(",", ""))
            nav_date = datetime.strptime(parts[7], "%d-%b-%Y").date().isoformat()
        except (ValueError, InvalidOperation, IndexError):
            continue
        if not nav.is_finite() or nav <= 0:
            continue
        rows.append({
            "scheme_code": parts[0],
            "nav_date": nav_date,
            "nav": str(nav),
            "plan": "Direct",
            "option": "Growth",
            "isin_growth": parts[4] or None,
            "isin_reinvestment": parts[5] or None,
            "source_url": source_url,
        })
    unique = {(r["scheme_code"], r["nav_date"]): r for r in rows}
    return list(unique.values())


def chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def main():
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError("Missing Supabase GitHub Actions secrets.")
    months = int(os.environ.get("BACKFILL_MONTHS", "36"))
    if months < 1 or months > 36:
        raise ValueError("BACKFILL_MONTHS must be between 1 and 36.")

    end_date = date.today()
    # Approximate calendar-month subtraction without external dependencies.
    start_year = end_date.year
    start_month = end_date.month - months
    while start_month <= 0:
        start_month += 12
        start_year -= 1
    try:
        start_date = end_date.replace(year=start_year, month=start_month)
    except ValueError:
        start_date = end_date.replace(year=start_year, month=start_month, day=28)

    # Include a small buffer before the 36-month cutoff so the nearest available
    # trading-day NAV is present for trailing 3-year return calculations.
    start_date -= timedelta(days=7)

    client = create_client(supabase_url, supabase_key)
    session = requests.Session()
    session.headers.update({"User-Agent": "InstitutionalMoneyTracker/1.0"})
    total = 0
    cursor = start_date
    while cursor <= end_date:
        window_end = min(cursor + timedelta(days=WINDOW_DAYS - 1), end_date)
        fr = cursor.strftime("%d-%b-%Y")
        to = window_end.strftime("%d-%b-%Y")
        url = f"{BASE_URL}?frmdt={fr}&todt={to}"
        response = session.get(url, timeout=120)
        response.raise_for_status()
        rows = parse_history(response.text, url)
        for batch in chunks(rows, BATCH_SIZE):
            client.table("scheme_nav_history").upsert(
                batch, on_conflict="scheme_code,nav_date"
            ).execute()
        total += len(rows)
        print(f"{fr} to {to}: {len(rows)} equity Direct Growth NAV rows; total {total}")
        cursor = window_end + timedelta(days=1)

    if total == 0:
        raise RuntimeError(
            "AMFI returned no matching equity Direct Growth NAV rows. "
            "Refusing to mark an empty backfill as SUCCESS."
        )

    client.table("data_runs").insert({
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "status": "SUCCESS",
        "source": "AMFI_NAV_HISTORY",
        "records_inserted": total,
        "message": f"Historical backfill for equity Direct Growth schemes, {months} months.",
    }).execute()
    print(f"Historical NAV backfill complete: {total} rows.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"HISTORICAL BACKFILL FAILED: {exc}", file=sys.stderr)
        raise
