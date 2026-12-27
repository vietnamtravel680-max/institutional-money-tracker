"""Retry NSE shareholding XBRL filings for issuers missing the latest quarter."""

from __future__ import annotations

import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from supabase import create_client

from import_nse_shareholding import (
    HEADERS,
    PAGE,
    get_bulk_filings,
    parse_date_field,
    process_item,
    quarter_end_for,
    requests,
)


def main() -> None:
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    stale = sb.rpc("get_stale_shareholding_symbols").execute().data or []
    if not stale:
        print("NO_STALE_SHAREHOLDING_SYMBOLS")
        sb.rpc("refresh_data_health_summary_cache").execute()
        return

    latest_quarter = date.fromisoformat(stale[0]["latest_quarter"])
    from_date = latest_quarter + timedelta(days=1)
    to_date = date.today()
    stale_by_symbol = {
        row["nse_symbol"].strip().upper(): {
            "isin": row["isin"],
            "security_name": row["nse_symbol"],
        }
        for row in stale
    }
    print(
        "STALE_SHAREHOLDING_QUEUE",
        {"symbols": len(stale_by_symbol), "previous_quarter": stale[0]["last_quarter"],
         "target_quarter": latest_quarter.isoformat(), "from": from_date.isoformat(),
         "to": to_date.isoformat()},
    )

    session = requests.Session()
    warm = session.get(PAGE, headers=HEADERS, timeout=45)
    warm.raise_for_status()
    raw_items, api_url = get_bulk_filings(session, from_date, to_date)
    latest_by_symbol = {}
    for item in raw_items:
        symbol = (item.get("symbol") or "").strip().upper()
        if symbol not in stale_by_symbol or not item.get("xbrl"):
            continue
        filing_date = parse_date_field(item.get("date", ""))
        if not filing_date or quarter_end_for(filing_date) != latest_quarter:
            continue
        broadcast = parse_date_field(item.get("broadcastDate", "")) or filing_date
        old = latest_by_symbol.get(symbol)
        old_broadcast = (
            parse_date_field(old.get("broadcastDate", "")) or
            parse_date_field(old.get("date", "")) or date.min
        ) if old else date.min
        if old is None or broadcast >= old_broadcast:
            latest_by_symbol[symbol] = item

    print("LATEST_QUARTER_FILINGS_FOUND", len(latest_by_symbol), "of", len(stale_by_symbol))
    rows_by_key = {}
    failures = []
    incomplete = []
    empty_parses = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(process_item, item, stale_by_symbol[symbol]): symbol
            for symbol, item in latest_by_symbol.items()
        }
        for future in as_completed(futures):
            symbol = futures[future]
            try:
                rows = future.result()
                if not rows:
                    empty_parses.append((symbol, latest_by_symbol[symbol].get("xbrl")))
                types = {row["investor_type"] for row in rows}
                if not {"FII", "DII"}.issubset(types):
                    incomplete.append((symbol, sorted(types)))
                for row in rows:
                    key = (row["issuer_isin"], row["quarter_end"], row["investor_type"])
                    rows_by_key[key] = row
            except Exception as exc:
                failures.append((symbol, str(exc)[:240]))

    values = list(rows_by_key.values())
    for start in range(0, len(values), 500):
        sb.table("shareholding_disclosures").upsert(
            values[start:start + 500],
            on_conflict="issuer_isin,quarter_end,investor_type",
        ).execute()

    missing_filings = sorted(set(stale_by_symbol) - set(latest_by_symbol))
    refreshed = sb.rpc("refresh_data_health_summary_cache").execute().data
    print(
        "STALE_SHAREHOLDING_RETRY_RESULT",
        {
            "target_quarter": latest_quarter.isoformat(),
            "stale_symbols": len(stale_by_symbol),
            "filings_found": len(latest_by_symbol),
            "rows_upserted": len(values),
            "missing_filings": missing_filings,
            "incomplete_investor_types": incomplete,
            "empty_xbrl_parses": empty_parses,
            "download_failures": failures,
            "data_health_rows_refreshed": refreshed,
            "source_api": api_url,
        },
    )
    if failures:
        raise RuntimeError(f"{len(failures)} stale issuer XBRL downloads still failed; see retry result.")


if __name__ == "__main__":
    main()
