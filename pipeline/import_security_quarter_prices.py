"""Import quarter-end NSE closing prices for marked-to-market FII/DII position values.

For each mapped NSE equity and quarter end, this finds the latest actual EQ/BE close
on or before the reporting date. It prices the position disclosed by NSE; it does not
claim that the resulting value is money bought or sold during that quarter.
"""
from __future__ import annotations

import csv
import io
import os
import time
import zipfile
from datetime import date, datetime, timedelta

import requests
from supabase import create_client

try:
    from curl_cffi import requests as curl_requests
except ImportError:
    curl_requests = None

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/zip,application/octet-stream,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
HISTORY_YEARS = 3
MAX_LOOKBACK_DAYS = 22
NEW_FORMAT_START = date(2024, 7, 8)


def quarter_ends(start: date, end: date) -> list[date]:
    result = []
    for year in range(start.year, end.year + 1):
        for month, day in ((3, 31), (6, 30), (9, 30), (12, 31)):
            q = date(year, month, day)
            if start <= q <= end:
                result.append(q)
    return result


def parse_date(raw: str | None, default: date) -> date:
    value = (raw or "").strip()
    if not value:
        return default
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(value[:10]).date()
    except ValueError:
        return default


def bhavcopy_url(day: date) -> str:
    if day >= NEW_FORMAT_START:
        return "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_" + day.strftime("%Y%m%d") + "_F_0000.csv.zip"
    mon = day.strftime("%b").upper()
    return "https://archives.nseindia.com/content/historical/EQUITIES/" + day.strftime("%Y") + "/" + mon + "/cm" + day.strftime("%d") + mon + day.strftime("%Y") + "bhav.csv.zip"


def download_bhavcopy(session: requests.Session, day: date):
    url = bhavcopy_url(day)
    for attempt in range(3):
        try:
            if curl_requests is not None:
                response = curl_requests.get(url, headers=HEADERS, timeout=55, impersonate="chrome")
            else:
                response = session.get(url, headers=HEADERS, timeout=(20, 55))
            if response.status_code == 404:
                return None, url
            if response.status_code in (403, 429, 500, 502, 503, 504):
                time.sleep(1.25 * (attempt + 1))
                continue
            response.raise_for_status()
            return response.content, url
        except Exception as exc:
            if attempt == 2:
                print("BHAVCOPY_DOWNLOAD_FAILED", day.isoformat(), str(exc)[:180])
            time.sleep(1.0 * (attempt + 1))
    return None, url


def csv_rows(content: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not csv_names:
            raise RuntimeError("Bhavcopy ZIP did not contain a CSV.")
        with archive.open(csv_names[0]) as stream:
            wrapper = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
            return list(csv.DictReader(wrapper))


def parse_close(value) -> float | None:
    try:
        val = float(str(value or "").strip().replace(",", ""))
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


def get_universe(sb):
    securities = []
    for offset in range(0, 10000, 1000):
        batch = sb.table("securities").select("isin,nse_symbol,instrument_type").range(offset, offset + 999).execute().data or []
        securities.extend(
            row for row in batch
            if row.get("isin") and row.get("nse_symbol") and row.get("instrument_type") == "EQUITY"
        )
        if len(batch) < 1000:
            break
    return securities


def read_prices(content: bytes, day: date, by_isin: dict, by_symbol: dict) -> dict:
    found = {}
    for row in csv_rows(content):
        series = (row.get("SctySrs") or row.get("SERIES") or "").strip().upper()
        if series not in {"EQ", "BE"}:
            continue
        isin = (row.get("ISIN") or "").strip().upper()
        symbol = (row.get("TckrSymb") or row.get("SYMBOL") or "").strip().upper()
        security = by_isin.get(isin) if isin else None
        if security is None and symbol:
            security = by_symbol.get(symbol)
        if security is None:
            continue
        close = parse_close(row.get("ClsPric") or row.get("CLOSE"))
        if close is None:
            continue
        trade_date = parse_date(row.get("TradDt") or row.get("TIMESTAMP"), day)
        rec = {
            "isin": security["isin"],
            "symbol": symbol or security["nse_symbol"],
            "price_date": trade_date.isoformat(),
            "close_price": close,
            "series": series,
            "source_url": bhavcopy_url(day),
            "_priority": 0 if series == "EQ" else 1,
        }
        prior = found.get(security["isin"])
        if prior is None or rec["_priority"] < prior["_priority"]:
            found[security["isin"]] = rec
    return found


def existing_price_pairs(sb) -> set[tuple[str, str]]:
    pairs = set()
    offset = 0
    while True:
        batch = sb.table("security_quarter_prices").select("isin,quarter_end").range(offset, offset + 999).execute().data or []
        pairs.update((row["isin"], row["quarter_end"]) for row in batch)
        if len(batch) < 1000:
            break
        offset += 1000
    return pairs


def main():
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    securities = get_universe(sb)
    if not securities:
        raise RuntimeError("No mapped NSE equity securities were found.")
    by_isin = {row["isin"].strip().upper(): row for row in securities}
    by_symbol = {row["nse_symbol"].strip().upper(): row for row in securities}

    today = date.today()
    start = today.replace(year=today.year - HISTORY_YEARS)
    periods = quarter_ends(start, today)
    already = existing_price_pairs(sb)
    session = requests.Session()
    imported = 0
    coverage = []
    failures = []
    output = []

    for period in periods:
        missing = [isin for isin in by_isin if (isin, period.isoformat()) not in already]
        found = {}
        # Quarter ends often fall on weekends or exchange holidays. Walk backward
        # until each mapped security has a published close or the lookback is exhausted.
        for offset in range(MAX_LOOKBACK_DAYS + 1):
            day = period - timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            if not missing:
                break
            content, url = download_bhavcopy(session, day)
            if not content:
                continue
            try:
                day_prices = read_prices(content, day, by_isin, by_symbol)
            except Exception as exc:
                failures.append((day.isoformat(), str(exc)[:150]))
                continue
            for isin in list(missing):
                rec = day_prices.get(isin)
                if rec:
                    found[isin] = rec
                    missing.remove(isin)
            time.sleep(0.08)

        for isin, rec in found.items():
            output.append({
                "isin": isin,
                "quarter_end": period.isoformat(),
                "price_date": rec["price_date"],
                "close_price": rec["close_price"],
                "symbol": rec["symbol"],
                "series": rec["series"],
                "source_url": rec["source_url"],
            })
        coverage.append({
            "quarter_end": period.isoformat(),
            "priced": len(found) + len(by_isin) - len(missing) - len(found),
            "total_mapped": len(by_isin),
            "missing": len(missing),
        })
        print("QUARTER_PRICE_COVERAGE", period.isoformat(), len(found), "new rows", "/", len(by_isin), "mapped; missing", len(missing))

    for offset in range(0, len(output), 500):
        sb.table("security_quarter_prices").upsert(
            output[offset:offset + 500], on_conflict="isin,quarter_end"
        ).execute()
        imported += len(output[offset:offset + 500])

    print("PRICE_IMPORT_RESULT", {
        "mapped_equities": len(by_isin),
        "quarters": len(periods),
        "new_price_rows": imported,
        "coverage": coverage,
        "parse_failures": failures[:15],
    })


if __name__ == "__main__":
    main()
