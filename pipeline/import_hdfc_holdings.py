"""Import official HDFC November 2026 portfolios for HDFC schemes in current Top 100."""
from __future__ import annotations
from datetime import date
from decimal import Decimal
from io import BytesIO
import os
import re
import requests
from openpyxl import load_workbook
from supabase import create_client
from import_sbi_holdings import norm, number

REPORT_DATE = date(2026, 11, 30)
PARSER_VERSION = "hdfc-xlsx-v1"
FILES = {
    "HDFC Defence Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Defence%20Fund%20-%2030%20November%202026.xlsx?VersionId=s1ApH8OBVF4LwYI2.MaTGpkiyc1jmuOL",
    "HDFC Flexi Cap Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Flexi%20Cap%20Fund%20-%2030%20November%202026.xlsx?VersionId=OpbPrKm0L08C5oQW55TJ2NkfODnlXdKn",
    "HDFC Focused Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Focused%20Fund%20-%2030%20November%202026.xlsx?VersionId=I6YQTisTyHOGyQ36yx4ffTW0ppv4qql9",
    "HDFC Mid Cap Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Mid%20Cap%20Fund%20-%2030%20November%202026.xlsx?VersionId=2JU5JAode9EkbVyx3ZNkl6gBWCPdFTOc",
    "HDFC Pharma and Healthcare Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Pharma%20and%20Healthcare%20Fund%20-%2030%20November%202026.xlsx?VersionId=XFlkDeO7nn6bPMcj2QV1zYpEleyhfVx.",
    "HDFC Transportation and Logistics Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Transportation%20and%20Logistics%20Fund%20-%2030%20November%202026.xlsx?VersionId=VDVw7gP2jkg7.z5Vh71AngKOp81hgcmq",
    "HDFC Value Fund": "https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Value%20Fund%20-%2030%20November%202026.xlsx?VersionId=3RTkRvWh0mnQ9AhroUL7bywv7byPIms0",
}
HEADERS = {"User-Agent": "InstitutionalMoneyTracker/1.0 (public portfolio disclosure ingestion)"}

def parse_workbook(content):
    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    parsed = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        header_row = None
        for rn, row in enumerate(ws.iter_rows(min_row=1, max_row=40, values_only=True), 1):
            cells = [str(v or "").strip().lower() for v in row]
            if "isin" in cells and "name of the instrument" in cells and "quantity" in cells and any("market/" in x and "value" in x for x in cells):
                header_row = rn
                break
        if header_row is None:
            continue
        holdings = []
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            values = list(row) + [None] * max(0, 8 - len(row))
            isin = str(values[1]).strip() if values[1] not in (None, "") else None
            name = str(values[3] or "").strip()
            qty = number(values[5])
            market_lakhs = number(values[6])
            weight = number(values[7])
            if not name:
                continue
            if norm(name).startswith(("TOTAL", "GRANDTOTAL", "SUBTOTAL", "NETASSETS", "NETASSETVALUE")) or norm(name) == "DERIVATIVESTOTAL":
                continue
            if isin and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", isin.upper()):
                continue
            if qty is None and market_lakhs is None and weight is None:
                continue
            holdings.append({
                "isin": isin,
                "security_name_raw": name,
                "quantity": str(qty) if qty is not None else None,
                "market_value_inr": str(market_lakhs * Decimal("100000")) if market_lakhs is not None else None,
                "portfolio_weight_pct": str(weight) if weight is not None else None,
            })
        if holdings:
            unique = {}
            for item in holdings:
                unique[(item["isin"] or "", item["security_name_raw"])] = item
            parsed.extend(unique.values())
            break
    wb.close()
    if not parsed:
        raise RuntimeError("No HDFC portfolio holdings parsed; refusing to import.")
    return parsed

def main():
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    funds = (sb.table("funds").select("id,scheme_name,scheme_code")
             .eq("is_in_top_100", True).eq("plan", "Direct Plan").execute().data or [])
    by_name = {}
    for f in funds:
        by_name.setdefault(norm(f["scheme_name"]), []).append(f)
    prepared = []
    for official_name, url in FILES.items():
        response = requests.get(url, headers=HEADERS, timeout=120)
        print("SOURCE:", official_name, response.status_code, len(response.content))
        response.raise_for_status()
        holdings = parse_workbook(response.content)
        matches = by_name.get(norm(official_name), [])
        if len(matches) != 1:
            print("SKIPPED_NOT_UNIQUE_TOP100_MATCH:", official_name, len(matches))
            continue
        prepared.append((official_name, url, matches[0], holdings))
    if not prepared:
        raise RuntimeError("No ranked HDFC schemes matched the official workbooks.")
    imported_rows = 0
    for official_name, url, fund, holdings in prepared:
        rows = [{
            "fund_id": fund["id"],
            "report_month": REPORT_DATE.isoformat(),
            **holding,
            "source_url": url,
            "parser_version": PARSER_VERSION,
        } for holding in holdings]
        sb.table("portfolio_snapshots").delete().eq("fund_id", fund["id"]).eq("report_month", REPORT_DATE.isoformat()).execute()
        for offset in range(0, len(rows), 500):
            sb.table("portfolio_snapshots").insert(rows[offset:offset+500]).execute()
        weight_sum = sum(Decimal(x["portfolio_weight_pct"] or "0") for x in holdings)
        imported_rows += len(rows)
        print("IMPORTED:", official_name, "rows:", len(rows), "weight_sum_pct:", str(weight_sum), "scheme_code:", fund["scheme_code"])
    print("RESULT:", {"report_month": REPORT_DATE.isoformat(), "schemes_imported": len(prepared), "holding_rows": imported_rows})
    changes = sb.rpc("refresh_fund_holding_changes").execute()
    print("HOLDING_CHANGES_REFRESHED:", changes.data)

if __name__ == "__main__":
    main()
