"""Import provisional daily NSE FII/FPI and DII cash-market flows from official CSV exports.
Permissions are provisioned separately by the Supabase schema migration.
"""
from __future__ import annotations
from datetime import datetime
from io import StringIO
import csv, os, re, requests
from zoneinfo import ZoneInfo
from dateutil import parser as dateparser
from supabase import create_client

BASE="https://www.nseindia.in"
PAGE=BASE+"/reports/fii-dii"
SOURCES={
    "NSE":BASE+"/api/fiidiiTradeNse?csv=true",
    "NSE+BSE+MSEI":BASE+"/api/fiidiiTradeReact?csv=true",
}
HEADERS={
 "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
 "Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
 "Accept-Language":"en-US,en;q=0.9",
 "Referer":PAGE,
}

def clean_num(value):
    value=(value or "").strip().replace(",","").replace("₹","")
    if value in {"","-","--","NA","N/A"}: return None
    return float(value)

def parse_csv(content, segment, url):
    text=content.decode("utf-8-sig",errors="replace")
    rows=list(csv.reader(StringIO(text)))
    parsed=[]
    for row in rows:
        if len(row)<5: continue
        category=re.sub(r"\s+"," ",row[0].strip().upper())
        if category not in {"FII/FPI","DII","FII","FPI"}: continue
        investor="DII" if category=="DII" else "FII"
        trade_date=dateparser.parse(row[1].strip(),dayfirst=True).date().isoformat()
        buy,sell,net=(clean_num(row[2]),clean_num(row[3]),clean_num(row[4]))
        if net is None: raise RuntimeError(f"Missing net value in official row: {row}")
        # Validate published net = buy - sell where both values are provided.
        if buy is not None and sell is not None and abs((buy-sell)-net)>0.02:
            raise RuntimeError(f"Published net does not reconcile for {row}: buy-sell={buy-sell}, net={net}")
        parsed.append({
          "flow_date":trade_date,"investor_type":investor,"market_segment":segment,
          "buy_value_inr_cr":buy,"sell_value_inr_cr":sell,"net_value_inr_cr":net,
          "source_url":url,
        })
    if len(parsed)!=2 or {x["investor_type"] for x in parsed}!={"FII","DII"}:
        raise RuntimeError(f"Expected one FII and one DII row for {segment}; got {parsed}")
    return parsed

def main():
    session=requests.Session()
    page=session.get(PAGE,headers=HEADERS,timeout=45)
    print("NSE_PAGE:",page.status_code,page.url,len(page.content))
    page.raise_for_status()
    all_rows=[]
    for segment,url in SOURCES.items():
        h={**HEADERS,"Accept":"text/csv,*/*","X-Requested-With":"XMLHttpRequest"}
        r=session.get(url,headers=h,timeout=45)
        print("CSV:",segment,r.status_code,r.headers.get("content-type"),len(r.content))
        r.raise_for_status()
        rows=parse_csv(r.content,segment,url)
        print("PARSED:",segment,rows)
        all_rows.extend(rows)
    dates={x["flow_date"] for x in all_rows}
    if len(dates)!=1: raise RuntimeError(f"NSE source exports disagree on dates: {dates}")
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    result=sb.table("institutional_flows").upsert(all_rows,on_conflict="flow_date,investor_type,market_segment").execute()
    print("UPSERTED:",len(all_rows),"trade_date:",next(iter(dates)))
    print("SOURCE_NOTE: NSE provisional capital-market cash activity; aggregate market-level flows, not stock-level trading.")
    print("RESULT_COUNT:",len(result.data or []))

if __name__=="__main__": main()
