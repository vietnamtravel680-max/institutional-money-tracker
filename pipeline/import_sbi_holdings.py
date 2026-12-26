"""Import SBI Mutual Fund's official consolidated monthly portfolio for tracker top-100 schemes.

This first adapter intentionally imports only SBI schemes that are in the tracker ranking.
It uses the workbook's Index sheet to resolve official scheme names and short-code tabs.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
import os
import re
import requests
from openpyxl import load_workbook
from supabase import create_client

SOURCE_URL = os.getenv(
    "SBI_HOLDINGS_URL",
    "https://www.sbimf.com/docs/default-source/scheme-portfolios/all-schemes-monthly-portfolio---as-on-30th-november-2026178a56e5-b4b8-4f5f-9e4d-94d0d77aaa7c.xlsx?sfvrsn=1891a80e_2",
)
REPORT_DATE = date.fromisoformat(os.getenv("SBI_REPORT_DATE", "2026-11-30"))
PARSER_VERSION = "sbi-xlsx-v3"
HEADERS = {"User-Agent": "InstitutionalMoneyTracker/1.0 (public portfolio disclosure ingestion)"}


def norm(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper().replace("&", " AND "))


def number(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip().replace(",", "").replace("%", "")
    if text in {"-", "--", "NA", "N.A.", "NIL"}:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_workbook(content):
    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    if "Index" not in wb.sheetnames:
        raise RuntimeError("SBI workbook has no Index sheet; refusing to import.")
    index = wb["Index"]
    sheet_meta = {}
    for row in index.iter_rows(min_row=4, values_only=True):
        code, short_code, scheme_name = (list(row) + [None, None, None])[:3]
        if short_code and scheme_name:
            sheet_meta[str(short_code).strip()] = str(scheme_name).strip()

    parsed = {}
    for short_code, scheme_name in sheet_meta.items():
        if short_code not in wb.sheetnames:
            continue
        ws = wb[short_code]
        header_row = None
        for row_num, row in enumerate(ws.iter_rows(min_row=1, max_row=30, values_only=True), 1):
            cells = [str(x or "").strip().lower() for x in row]
            if "name of the instrument / issuer" in cells and "isin" in cells and "quantity" in cells:
                header_row = row_num
                break
        if header_row is None:
            continue

        holdings = []
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            values = list(row) + [None] * max(0, 8 - len(row))
            name = str(values[2] or "").strip()
            isin = str(values[3]).strip() if values[3] not in (None, "") else None
            qty = number(values[5])
            market_lakhs = number(values[6])
            weight = number(values[7])
            if not name or norm(name).startswith(("TOTAL", "GRANDTOTAL", "SUBTOTAL", "NETASSETS", "NETASSETVALUE")) or norm(name) == "DERIVATIVESTOTAL":
                continue
            if isin and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", isin.upper()):
                continue
            if qty is None and market_lakhs is None and weight is None:
                continue
            if isin and isin.lower() in {"none", "nan"}:
                isin = None
            holdings.append({
                "isin": isin,
                "security_name_raw": name,
                "quantity": str(qty) if qty is not None else None,
                "market_value_inr": str(market_lakhs * Decimal("100000")) if market_lakhs is not None else None,
                "portfolio_weight_pct": str(weight) if weight is not None else None,
            })
        if holdings:
            # The workbook may repeat subtotal labels or duplicate the same line.
            unique = {}
            for holding in holdings:
                key = (holding["isin"] or "", holding["security_name_raw"])
                unique[key] = holding
            parsed[scheme_name] = list(unique.values())
    wb.close()
    return parsed


def main():
    supabase = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    response = requests.get(SOURCE_URL, headers=HEADERS, timeout=120)
    print("SBI_SOURCE_HTTP:", response.status_code, "bytes:", len(response.content))
    response.raise_for_status()
    parsed = parse_workbook(response.content)
    print("SBI_SCHEMES_PARSED:", len(parsed))
    print("SBI_BANKING_SCHEME_NAMES:", [name for name in parsed if "BANK" in norm(name)])

    funds_response = (
        supabase.table("funds")
        .select("id,scheme_name,scheme_code")
        .eq("is_in_top_100", True)
        .eq("plan", "Direct Plan")
        .execute()
    )
    funds = funds_response.data or []
    fund_by_name = {}
    for fund in funds:
        fund_by_name.setdefault(norm(fund["scheme_name"]), []).append(fund)

    imported_schemes = 0
    imported_rows = 0
    unmatched = []
    for official_name, holdings in parsed.items():
        matches = fund_by_name.get(norm(official_name), [])
        if not matches:
            continue
        # Only the exact ranked direct-plan scheme is imported. A scheme-name collision
        # is rejected rather than duplicating a portfolio across plan/option variants.
        if len(matches) != 1:
            unmatched.append(f"{official_name} (ambiguous {len(matches)} ranked fund rows)")
            continue
        fund = matches[0]
        rows = [{
            "fund_id": fund["id"],
            "report_month": REPORT_DATE.isoformat(),
            **holding,
            "source_url": SOURCE_URL,
            "parser_version": PARSER_VERSION,
        } for holding in holdings]
        # Re-runs replace only this fund's exact report month, after parsing succeeded.
        supabase.table("portfolio_snapshots").delete().eq("fund_id", fund["id"]).eq("report_month", REPORT_DATE.isoformat()).execute()
        for offset in range(0, len(rows), 500):
            supabase.table("portfolio_snapshots").insert(rows[offset:offset + 500]).execute()
        imported_schemes += 1
        imported_rows += len(rows)
        print("IMPORTED:", official_name, "rows:", len(rows), "scheme_code:", fund["scheme_code"])

    print("SBI_UNMATCHED_TOP100_NAMES:", [fund["scheme_name"] for fund in funds if norm(fund["scheme_name"]) not in {norm(name) for name in parsed}])
    print("RESULT:", {
        "report_month": REPORT_DATE.isoformat(),
        "official_sbi_sheets_with_holdings": len(parsed),
        "ranked_sbi_schemes_imported": imported_schemes,
        "holding_rows_imported": imported_rows,
        "unmatched_or_ambiguous": unmatched,
        "source": SOURCE_URL,
    })
    if imported_schemes == 0:
        raise RuntimeError("No ranked SBI schemes matched. No holdings were imported.")
    change_result = supabase.rpc("refresh_fund_holding_changes").execute()
    print("HOLDING_CHANGES_REFRESHED:", change_result.data)

if __name__ == "__main__":
    main()
