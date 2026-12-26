"""Backfill and refresh historical NSE category-wise FPI/DII cash-market net flows."""
from __future__ import annotations
from datetime import date
import os, requests
from supabase import create_client

API="https://fii.markets/api/v1/fii-dii/daily"
SEGMENT="NSE-CATEGORY-HISTORICAL"
SOURCE="https://fii.markets/api/v1/fii-dii/daily?from=2023-01-01&to="+date.today().isoformat()

def main():
    r=requests.get(API,params={"from":"2023-01-01","to":date.today().isoformat()},
                   headers={"User-Agent":"InstitutionalMoneyTracker/1.0","Accept":"application/json"},timeout=90)
    r.raise_for_status()
    data=r.json()
    if data.get("dataset")!="fii-dii/daily" or not data.get("rows"):
        raise RuntimeError(f"Unexpected FII Markets response: {str(data)[:1000]}")
    rows=[]; dates=set()
    for item in data["rows"]:
        d=item.get("date")
        if not d: continue
        dates.add(d)
        # Keep both series from the same NSE cash-market category dataset.
        for investor,key in (("FII","fpi_nse"),("DII","dii")):
            value=item.get(key)
            if value is None: continue
            rows.append({
              "flow_date":d,"investor_type":investor,"market_segment":SEGMENT,
              "buy_value_inr_cr":None,"sell_value_inr_cr":None,
              "net_value_inr_cr":float(value),"source_url":SOURCE,
            })
    if len(rows)<500:
        raise RuntimeError(f"Historical FPI/DII response unexpectedly small: {len(rows)} rows across {len(dates)} dates.")
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    for start in range(0,len(rows),500):
        sb.table("institutional_flows").upsert(
          rows[start:start+500],on_conflict="flow_date,investor_type,market_segment"
        ).execute()
    print("SOURCE_NOTES",data.get("notes"))
    print("RESULT",{"dataset":data.get("dataset"),"date_count":len(dates),
                    "row_count":len(rows),"first_date":min(dates),"last_date":max(dates),
                    "market_segment":SEGMENT,"source":SOURCE})

if __name__=="__main__": main()
