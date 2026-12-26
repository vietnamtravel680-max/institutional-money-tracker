"""Backfill SBI monthly portfolio disclosures for the current ranked SBI schemes."""
from __future__ import annotations
import os
import requests
from supabase import create_client
from import_sbi_holdings import parse_workbook, norm

BASE = "https://www.sbimf.com/docs/default-source/scheme-portfolios/"
MONTHS = [
    ("2026-01-31", BASE + "all-schemes-monthly-portfolio---as-on-31st-january-2026.xlsx?sfvrsn=bf862a46_2"),
    ("2026-02-28", BASE + "all-schemes-monthly-portfolio---as-on-28th-february-2026.xlsx?sfvrsn=5ca2382d_2"),
    ("2026-03-31", BASE + "all-schemes-monthly-portfolio---as-on-31st-march-2026.xlsx?sfvrsn=e7c44034_2"),
    ("2026-04-30", BASE + "all-schemes-monthly-portfolio---as-on-30th-april-2026.xlsx?sfvrsn=fbc4d18a_2"),
    ("2026-05-31", BASE + "all-schemes-monthly-portfolio---as-on-31st-may-2026.xlsx?sfvrsn=1e792ce4_2"),
    ("2026-06-30", BASE + "all-schemes-monthly-portfolio---as-on-30th-june-2026.xlsx?sfvrsn=2891d9a4_2"),
    ("2026-07-31", BASE + "all-schemes-monthly-portfolio---as-on-31st-july-2026.xlsx?sfvrsn=94250cc6_2"),
    ("2026-08-31", BASE + "all-schemes-monthly-portfolio---as-on-31st-august-2026.xlsx?sfvrsn=a7fdc2ec_2"),
    ("2026-09-30", BASE + "all-schemes-monthly-portfolio---as-on-30th-september-2026.xlsx?sfvrsn=2a79126c_2"),
    ("2026-10-31", BASE + "all-schemes-monthly-portfolio---as-on-31st-october-2026.xlsx?sfvrsn=95fe7a7e_2"),
    ("2026-11-30", "https://www.sbimf.com/docs/default-source/scheme-portfolios/all-schemes-monthly-portfolio---as-on-30th-november-2026178a56e5-b4b8-4f5f-9e4d-94d0d77aaa7c.xlsx?sfvrsn=1891a80e_2"),
]
HEADERS = {"User-Agent": "InstitutionalMoneyTracker/1.0 (public portfolio disclosure ingestion)"}
PARSER_VERSION = "sbi-xlsx-v3"

def main():
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    funds = (sb.table("funds").select("id,scheme_name,scheme_code")
             .eq("is_in_top_100", True).eq("plan", "Direct Plan").execute().data or [])
    sbi_funds = [f for f in funds if norm(f["scheme_name"]).startswith("SBI")]
    by_name = {}
    for f in sbi_funds:
        by_name.setdefault(norm(f["scheme_name"]), []).append(f)
    if not sbi_funds:
        raise RuntimeError("No current ranked SBI direct-plan schemes found.")

    # Download and parse every month first. No database rows are changed unless all sources pass.
    prepared = []
    for report_month, url in MONTHS:
        response = requests.get(url, headers=HEADERS, timeout=120)
        print("SOURCE:", report_month, response.status_code, len(response.content), url)
        response.raise_for_status()
        parsed = parse_workbook(response.content)
        if not parsed:
            raise RuntimeError(f"No holdings parsed for {report_month}; refusing partial backfill.")
        prepared.append((report_month, url, parsed))

    total_schemes = total_rows = 0
    for report_month, url, parsed in prepared:
        month_schemes = month_rows = 0
        for official_name, holdings in parsed.items():
            matches = by_name.get(norm(official_name), [])
            if len(matches) != 1:
                continue
            fund = matches[0]
            rows = [{
                "fund_id": fund["id"],
                "report_month": report_month,
                **holding,
                "source_url": url,
                "parser_version": PARSER_VERSION,
            } for holding in holdings]
            sb.table("portfolio_snapshots").delete().eq("fund_id", fund["id"]).eq("report_month", report_month).execute()
            for offset in range(0, len(rows), 500):
                sb.table("portfolio_snapshots").insert(rows[offset:offset+500]).execute()
            month_schemes += 1
            month_rows += len(rows)
        print("MONTH_RESULT:", {"report_month": report_month, "matched_schemes": month_schemes, "holding_rows": month_rows})
        total_schemes += month_schemes
        total_rows += month_rows

    print("BACKFILL_RESULT:", {"months": len(prepared), "month_scheme_imports": total_schemes, "holding_rows": total_rows, "ranked_sbi_schemes": [f["scheme_name"] for f in sbi_funds]})
    if total_rows == 0:
        raise RuntimeError("No SBI holdings were imported.")
    change_result = sb.rpc("refresh_fund_holding_changes").execute()
    print("HOLDING_CHANGES_REFRESHED:", change_result.data)

if __name__ == "__main__":
    main()
