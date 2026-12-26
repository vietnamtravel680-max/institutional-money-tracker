"""Backfill AMFI scheme-wise quarterly AAUM history from Dec-2023 onward."""
from __future__ import annotations
import os, time
from datetime import date
import requests
from supabase import create_client
from aum import (
    BASE_URL, SOURCE_URL, FINANCIAL_YEARS_URL, SCHEMEWISE_URL, HEADERS,
    api_json, report_period_end, parse_scheme_rows, chunks, BATCH_SIZE,
)

START_DATE=date(2023,12,1)

def main():
    supabase_url=os.environ.get("SUPABASE_URL")
    supabase_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError("Missing Supabase credentials.")

    with requests.Session() as session:
        session.headers.update(HEADERS)
        years_payload=api_json(session,FINANCIAL_YEARS_URL)
        years=years_payload.get("data",years_payload) if isinstance(years_payload,dict) else years_payload
        if not isinstance(years,list) or not years:
            raise RuntimeError("AMFI returned no financial years.")

        periods_to_fetch=[]
        for fy in years:
            fy_id=fy.get("id")
            fy_label=fy.get("financial_year")
            if fy_id is None or not fy_label: continue
            payload=api_json(session,FINANCIAL_YEARS_URL,{"fyId":fy_id})
            data=payload.get("data",payload) if isinstance(payload,dict) else payload
            periods=data.get("periods",[]) if isinstance(data,dict) else []
            for period in periods:
                period_id=period.get("id")
                period_label=period.get("period")
                if period_id is None or not period_label: continue
                try:
                    report_date=report_period_end(period_label,fy_label)
                except ValueError:
                    # Older AMFI financial years can expose only an annual
                    # "March YYYY" summary. The tracker backfills quarterly AAUM.
                    print("SKIP_NON_QUARTER_PERIOD",fy_label,period_label)
                    continue
                if report_date>=START_DATE:
                    periods_to_fetch.append((report_date,fy_id,fy_label,period_id,period_label))

        periods_to_fetch.sort(key=lambda x:x[0])
        if not periods_to_fetch:
            raise RuntimeError("No AMFI quarterly periods found from Dec-2023 onward.")
        print("AMFI_PERIODS_DISCOVERED",len(periods_to_fetch),
              "from",periods_to_fetch[0][0],"to",periods_to_fetch[-1][0])

        client=create_client(supabase_url,supabase_key)
        total_rows=0
        for idx,(report_date,fy_id,fy_label,period_id,period_label) in enumerate(periods_to_fetch,1):
            payload=api_json(session,SCHEMEWISE_URL,{
                "strType":"Categorywise","fyId":fy_id,"periodId":period_id,"MF_ID":"0"
            })
            rows=parse_scheme_rows(payload,report_date,f"{fy_label} | {period_label}")
            if len(rows)<500:
                raise RuntimeError(f"Only {len(rows)} rows parsed for {period_label} ({report_date}); refusing partial write.")
            codes={r["scheme_code"] for r in rows}
            if len(codes)!=len(rows):
                raise RuntimeError(f"Duplicate scheme codes in {period_label} ({report_date}).")
            for batch in chunks(rows,BATCH_SIZE):
                client.table("scheme_aum_history").upsert(
                    batch,on_conflict="scheme_code,report_period"
                ).execute()
            total_rows+=len(rows)
            print("AUM_PERIOD",idx,"/",len(periods_to_fetch),report_date,
                  "schemes",len(rows),"total_rows",total_rows)
            time.sleep(0.2)

    refresh=client.rpc("refresh_latest_fund_aum").execute()
    print("LATEST_AUM_REFRESH",refresh.data)
    metadata=client.rpc("refresh_fund_amc_metadata").execute()
    print("AMC_METADATA_REFRESH",metadata.data)
    print("AUM_BACKFILL_COMPLETE",{"periods":len(periods_to_fetch),"rows_processed":total_rows,
                                    "start":periods_to_fetch[0][0].isoformat(),
                                    "end":periods_to_fetch[-1][0].isoformat()})

if __name__=="__main__": main()
