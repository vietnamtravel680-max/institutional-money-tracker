"""Import ICICI Prudential's official consolidated November 2026 portfolio ZIP for ranked schemes."""
from __future__ import annotations
from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile
import os, re, requests
from openpyxl import load_workbook
from supabase import create_client
from import_sbi_holdings import norm, number

SOURCE_URL = "https://www.icicipruamc.com/blob/downloads/Files/Monthly%20Portfolio%20Disclosures/2026/Nov/Monthly-Portfolio-Disclosure-November-2026.zip"
REPORT_MONTH = date(2026, 11, 30).isoformat()
PARSER_VERSION = "icici-zip-xlsx-v1"
SCHEME_FILES = {
    "ICICI Prudential Flexi Cap fund": "ICICI Prudential Flexi Cap Fund.xlsx",
    "ICICI Prudential Focused Fund": "ICICI Prudential Focused Fund.xlsx",
    "ICICI Prudential Innovation Fund": "ICICI Prudential Innovation Fund.xlsx",
    "ICICI Prudential Mid Cap Fund": "ICICI Prudential Mid Cap Fund.xlsx",
    "ICICI Prudential Multi Cap Fund": "ICICI Prudential Multi Cap Fund.xlsx",
    "ICICI PRUDENTIAL TRANSPORTATION AND LOGISTICS FUND": "ICICI Prudential Transportation and Logistics Fund.xlsx",
    "ICICI Prudential US Bluechip Equity Fund": "ICICI Prudential US Bluechip Equity Fund.xlsx",
}
HEADERS = {"User-Agent":"InstitutionalMoneyTracker/1.0 (public portfolio disclosure ingestion)"}

def parse_xlsx(data):
    wb=load_workbook(BytesIO(data),read_only=True,data_only=True)
    found=[]
    for ws in wb.worksheets:
        header=None
        for rn,row in enumerate(ws.iter_rows(min_row=1,max_row=40,values_only=True),1):
            cells=[str(x or "").strip().lower() for x in row]
            name_i=next((i for i,x in enumerate(cells) if ("company/issuer/instrument name" in x) or ("instrument name" in x and "issuer" in x)),None)
            isin_i=next((i for i,x in enumerate(cells) if x=="isin" or x.startswith("isin ")),None)
            qty_i=next((i for i,x in enumerate(cells) if "quantity" in x or x=="qty"),None)
            mv_i=next((i for i,x in enumerate(cells) if "market value" in x or ("exposure" in x and "market value" in x)),None)
            weight_i=next((i for i,x in enumerate(cells) if "% to nav" in x or "% of nav" in x),None)
            if None not in (name_i,isin_i,qty_i,mv_i,weight_i):
                header=(rn,name_i,isin_i,qty_i,mv_i,weight_i); break
        if not header: continue
        rn,ni,ii,qi,mi,wi=header
        holdings=[]
        for row in ws.iter_rows(min_row=rn+1,values_only=True):
            vals=list(row)
            vals += [None]*max(0,max(ni,ii,qi,mi,wi)+1-len(vals))
            name=str(vals[ni] or "").strip()
            isin=str(vals[ii]).strip().upper() if vals[ii] not in (None,"") else None
            qty=number(vals[qi]); mv_lakhs=number(vals[mi]); weight=number(vals[wi])
            if not name or norm(name).startswith(("TOTAL","GRANDTOTAL","SUBTOTAL","NETASSETS","NETASSETVALUE")):
                continue
            if isin and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}",isin):
                isin=None
            # Exclude section subtotals; retain actual instrument lines (including non-ISIN derivative/cash lines with quantities).
            if not isin and qty is None:
                continue
            if qty is None and mv_lakhs is None and weight is None:
                continue
            # ICICI publishes % to NAV as a fraction (e.g. 0.36 = 36%).
            weight_pct = weight * Decimal("100") if weight is not None and abs(weight) <= Decimal("1.5") else weight
            holdings.append({
                "isin":isin,
                "security_name_raw":name,
                "quantity":str(qty) if qty is not None else None,
                "market_value_inr":str(mv_lakhs*Decimal("100000")) if mv_lakhs is not None else None,
                "portfolio_weight_pct":str(weight_pct) if weight_pct is not None else None,
            })
        if holdings:
            dedup={}
            for h in holdings: dedup[(h["isin"] or "",h["security_name_raw"])]=h
            found=list(dedup.values())
            break
    wb.close()
    if not found: raise RuntimeError("No ICICI instrument rows parsed from workbook.")
    return found

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    funds=(sb.table("funds").select("id,scheme_name,scheme_code")
           .eq("is_in_top_100",True).eq("plan","Direct Plan").execute().data or [])
    by_name={}
    for f in funds: by_name.setdefault(norm(f["scheme_name"]),[]).append(f)
    zresp=requests.get(SOURCE_URL,headers=HEADERS,timeout=180)
    print("SOURCE_HTTP:",zresp.status_code,"bytes:",len(zresp.content))
    zresp.raise_for_status()
    archive=ZipFile(BytesIO(zresp.content))
    names=set(archive.namelist())
    prepared=[]
    for official_name,filename in SCHEME_FILES.items():
        matches=by_name.get(norm(official_name),[])
        if len(matches)!=1:
            raise RuntimeError(f"Expected exactly one ranked fund match for {official_name}; found {len(matches)}")
        if filename not in names:
            raise RuntimeError(f"Official ZIP missing expected workbook: {filename}")
        holdings=parse_xlsx(archive.read(filename))
        weight_sum=sum(Decimal(h["portfolio_weight_pct"] or "0") for h in holdings)
        prepared.append((official_name,filename,matches[0],holdings,weight_sum))
        print("PARSED:",official_name,"rows:",len(holdings),"weight_sum_pct:",str(weight_sum))
    # All seven files are parsed and validated before touching database rows.
    total=0
    for name,filename,fund,holdings,weight_sum in prepared:
        rows=[{"fund_id":fund["id"],"report_month":REPORT_MONTH,**h,
               "source_url":SOURCE_URL+"#"+filename,"parser_version":PARSER_VERSION} for h in holdings]
        sb.table("portfolio_snapshots").delete().eq("fund_id",fund["id"]).eq("report_month",REPORT_MONTH).execute()
        for start in range(0,len(rows),500): sb.table("portfolio_snapshots").insert(rows[start:start+500]).execute()
        total+=len(rows)
        print("IMPORTED:",name,"scheme_code:",fund["scheme_code"],"rows:",len(rows))
    print("RESULT:",{"report_month":REPORT_MONTH,"schemes":len(prepared),"holding_rows":total})
    print("HOLDING_CHANGES:",sb.rpc("refresh_fund_holding_changes").execute().data)

if __name__=="__main__": main()
