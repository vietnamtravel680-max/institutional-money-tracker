"""Populate the tracked security master from every NSE-listed EQ series security.

This deliberately maps the full NSE equity master, not only securities currently
appearing in mutual-fund portfolios. That lets the stock ownership importer grow
beyond the portfolio-linked universe.
"""
from __future__ import annotations
import csv
import io
import requests
from supabase import create_client

URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
HEADERS = {
    "User-Agent": "Mozilla/5.0 InstitutionalMoneyTracker/1.0",
    "Referer": "https://www.nseindia.com/",
    "Accept": "text/csv,*/*",
}

def pick_column(headers, *needles):
    def norm(value):
        return "".join(ch for ch in (value or "").upper() if ch.isalnum())
    return next((h for h in headers if any(n in norm(h) for n in needles)), None)

def main():
    sb = create_client(__import__("os").environ["SUPABASE_URL"], __import__("os").environ["SUPABASE_SERVICE_ROLE_KEY"])
    response = requests.get(URL, headers=HEADERS, timeout=90)
    print("NSE_EQUITY_MASTER", response.status_code, len(response.content))
    response.raise_for_status()

    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig", errors="replace")))
    headers = reader.fieldnames or []
    symbol_col = pick_column(headers, "SYMBOL")
    name_col = pick_column(headers, "NAMEOFCOMPANY", "COMPANYNAME")
    isin_col = pick_column(headers, "ISINNUMBER", "ISIN")
    series_col = pick_column(headers, "SERIES")
    if not all((symbol_col, name_col, isin_col, series_col)):
        raise RuntimeError("Unexpected NSE equity master headers: " + repr(headers))

    securities = {}
    skipped = 0
    for row in reader:
        symbol = (row.get(symbol_col) or "").strip().upper()
        name = (row.get(name_col) or "").strip()
        isin = (row.get(isin_col) or "").strip().upper()
        series = (row.get(series_col) or "").strip().upper()
        if not symbol or not name or not isin or series != "EQ":
            skipped += 1
            continue
        # One ISIN should have one EQ record; prefer the first canonical row.
        securities[isin] = {
            "isin": isin,
            "security_name": name,
            "issuer_name": name,
            "nse_symbol": symbol,
            "instrument_type": "EQUITY",
        }

    if len(securities) < 500:
        raise RuntimeError("NSE equity master unexpectedly small; refusing to overwrite security universe.")

    existing = 0
    for start in range(0, 10000, 1000):
        batch = sb.table("securities").select("isin").range(start, start + 999).execute().data or []
        existing += sum(1 for row in batch if row["isin"] in securities)
        if len(batch) < 1000:
            break

    values = list(securities.values())
    for start in range(0, len(values), 500):
        sb.table("securities").upsert(values[start:start + 500], on_conflict="isin").execute()

    print("NSE_EQUITY_UNIVERSE_RESULT", {
        "master_eq_securities": len(values),
        "existing_isins_refreshed": existing,
        "new_isins_added": len(values) - existing,
        "rows_skipped": skipped,
    })

if __name__ == "__main__":
    main()
