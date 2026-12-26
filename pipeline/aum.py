"""Import official AMFI scheme-wise quarterly Average AUM.

AMFI reports scheme-wise AAUM values in INR lakhs. The importer converts
those values to INR crore for the history table and to INR for the funds table.
Historical rows are retained by scheme code and report period.
"""
from __future__ import annotations

import calendar
import os
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

import requests
from supabase import create_client

BASE_URL = "https://www.amfiindia.com"
SOURCE_URL = "https://www.amfiindia.com/aum-data/average-aum"
FINANCIAL_YEARS_URL = f"{BASE_URL}/api/average-aum-fundwise"
SCHEMEWISE_URL = f"{BASE_URL}/api/average-aum-schemewise"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": SOURCE_URL,
}
BATCH_SIZE = 500
MONTHS = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}


def api_json(session: requests.Session, url: str, params=None):
    response = session.get(url, params=params, timeout=60)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("success") is False:
        raise RuntimeError(f"AMFI API reported failure: {payload}")
    return payload


def as_decimal(value, field_name):
    if value is None or value == "":
        return Decimal("0")
    try:
        result = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"Invalid AMFI numeric field {field_name}: {value!r}")
    if not result.is_finite() or result < 0:
        raise ValueError(f"Invalid AMFI numeric field {field_name}: {value!r}")
    return result


def report_period_end(period_label: str, financial_year: str) -> date:
    """Extract the quarter-ending month/date from e.g. 'July - September 2026'."""
    match = re.search(
        r"([A-Za-z]+)\s*(?:-|to)\s*([A-Za-z]+)\s+(\d{4})",
        period_label or "",
        flags=re.IGNORECASE,
    )
    if not match:
        raise ValueError(
            f"Cannot determine report quarter from AMFI period {period_label!r} "
            f"({financial_year!r})"
        )
    month_name = match.group(2).lower()
    month = MONTHS.get(month_name)
    year = int(match.group(3))
    if not month:
        raise ValueError(f"Unknown month in AMFI period: {period_label!r}")
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_scheme_rows(payload, report_date: date, report_label: str):
    groups = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(groups, list):
        raise RuntimeError("AMFI scheme-wise AUM response did not contain a data list.")

    rows_by_code = {}
    for group in groups:
        amc_name = (group.get("Mfname") or "").strip() or None
        category = (group.get("SchemeCat_Desc") or "").strip() or None
        schemes = group.get("schemes") or []
        if not isinstance(schemes, list):
            raise RuntimeError(f"Unexpected schemes field for AMC {amc_name!r}")

        for scheme in schemes:
            code = str(scheme.get("AMFI_Code") or "").strip()
            name = (scheme.get("SchemeNAVName") or "").strip()
            if not code.isdigit() or not name:
                continue

            aum = scheme.get("AverageAumForTheMonth") or {}
            if not isinstance(aum, dict):
                raise RuntimeError(f"Unexpected AUM object for scheme code {code}")

            excluding_domestic_fof = as_decimal(
                aum.get("ExcludingFundOfFundsDomesticButIncludingFundOfFundsOverseas"),
                "ExcludingFundOfFundsDomesticButIncludingFundOfFundsOverseas",
            )
            domestic_fof = as_decimal(
                aum.get("FundOfFundsDomestic"), "FundOfFundsDomestic"
            )
            total_crore = (excluding_domestic_fof + domestic_fof) / Decimal("100")
            row = {
                "scheme_code": code,
                "report_period": report_date.isoformat(),
                "report_label": report_label,
                "amc_name": amc_name,
                "category": category,
                "scheme_name": name,
                "aum_excl_domestic_fof_crore": str(excluding_domestic_fof),
                "domestic_fof_crore": str(domestic_fof),
                "total_aum_crore": str(total_crore),
                "aum_inr": str(total_crore * Decimal("10000000")),
                "source_url": SOURCE_URL,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
            if code in rows_by_code:
                existing = {k: v for k, v in rows_by_code[code].items() if k != "retrieved_at"}
                candidate = {k: v for k, v in row.items() if k != "retrieved_at"}
                if existing != candidate:
                    raise RuntimeError(f"Conflicting AMFI AUM rows for scheme code {code}")
                continue
            rows_by_code[code] = row

    if not rows_by_code:
        raise RuntimeError("No valid scheme AUM rows parsed; refusing to write.")
    return list(rows_by_code.values())


def chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def main():
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY.")

    with requests.Session() as session:
        session.headers.update(HEADERS)
        years_payload = api_json(session, FINANCIAL_YEARS_URL)
        years = years_payload.get("data", years_payload) if isinstance(years_payload, dict) else years_payload
        if not isinstance(years, list) or not years:
            raise RuntimeError("AMFI returned no financial years.")

        latest_fy = years[0]
        fy_id = latest_fy.get("id")
        fy_label = latest_fy.get("financial_year")
        if fy_id is None:
            raise RuntimeError(f"AMFI financial year is missing an id: {latest_fy}")

        periods_payload = api_json(session, FINANCIAL_YEARS_URL, {"fyId": fy_id})
        period_data = periods_payload.get("data", periods_payload) if isinstance(periods_payload, dict) else periods_payload
        periods = period_data.get("periods", []) if isinstance(period_data, dict) else []
        if not periods:
            raise RuntimeError(f"AMFI returned no reporting periods for {fy_label!r}.")

        latest_period = periods[0]
        period_id = latest_period.get("id")
        period_label = latest_period.get("period")
        if period_id is None or not period_label:
            raise RuntimeError(f"AMFI latest reporting period is malformed: {latest_period}")

        report_date = report_period_end(period_label, fy_label)
        payload = api_json(session, SCHEMEWISE_URL, {
            "strType": "Categorywise",
            "fyId": fy_id,
            "periodId": period_id,
            "MF_ID": "0",
        })
        rows = parse_scheme_rows(payload, report_date, f"{fy_label} | {period_label}")

    # Safety checks before any database writes.
    if len(rows) < 500:
        raise RuntimeError(
            f"Only {len(rows)} scheme AUM rows parsed; expected a broad market-wide report."
        )
    codes = {row["scheme_code"] for row in rows}
    if len(codes) != len(rows):
        raise RuntimeError("Duplicate scheme codes remain after parsing.")

    client = create_client(supabase_url, supabase_key)
    for batch in chunks(rows, BATCH_SIZE):
        client.table("scheme_aum_history").upsert(
            batch, on_conflict="scheme_code,report_period"
        ).execute()

    # A single database-side update refreshes the current AUM for matched schemes.
    refresh = client.rpc("refresh_latest_fund_aum").execute()
    print("Latest funds AUM refresh:", refresh.data)
    metadata = client.rpc("refresh_fund_amc_metadata").execute()
    print("Fund AMC/category metadata refresh:", metadata.data)

    print(
        f"Imported {len(rows)} AMFI scheme AUM rows for {period_label} "
        f"(report date {report_date.isoformat()}); source values converted from INR lakhs to INR crore and INR."
    )


if __name__ == "__main__":
    main()
