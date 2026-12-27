"""Backfill three years of NSE quarterly shareholding-pattern disclosures for mapped NSE stocks.

The exchange's XBRL filings report ownership shares and percentage. This importer
keeps quarterly disclosures; it does not infer daily stock-level trade flows.
"""
from __future__ import annotations
import os, time, requests, xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from dateutil import parser as dateparser
from supabase import create_client
try:
    from curl_cffi import requests as curl_requests
except ImportError:
    curl_requests = None

BASE="https://www.nseindia.in"
PAGE=BASE+"/companies-listing/corporate-filings-shareholding-pattern"
API=BASE+"/api/corporate-share-holdings-master"
HEADERS={
 "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
 "Accept":"application/json, text/plain, */*",
 "Accept-Language":"en-US,en;q=0.9",
 "Referer":PAGE,
}
NS_XBRL="{http://www.xbrl.org/2003/instance}"
NS_DIM="{http://xbrl.org/2006/xbrldi}"
SHARES_TAG="NumberOfShares"
PCT_TAG="ShareholdingAsAPercentageOfTotalNumberOfShares"
MEMBERS={"InstitutionsForeignMember":"FII","InstitutionsDomesticMember":"DII","MutualFundsOrUTIMember":"MUTUAL_FUND"}
HISTORY_YEARS=3
WINDOW_DAYS=180
REQUIRED_TYPES={"FII","DII"}

def local(tag): return tag.rsplit("}",1)[-1]

def normalize_pct(value):
    """Handle XBRL percent scale changes across historical NSE taxonomies."""
    value=float(value)
    if abs(value)>1000: return value/100.0
    if abs(value)<=1.5: return value*100.0
    return value

def parse_xbrl(xml_bytes,fallback_period=None):
    root=ET.fromstring(xml_bytes)
    contexts={}
    quarter_ends={(3,31),(6,30),(9,30),(12,31)}
    for ctx in root.iter(NS_XBRL+"context"):
        cid=ctx.attrib.get("id")
        members=[(m.text or "").split(":")[-1] for m in ctx.iter(NS_DIM+"explicitMember")]
        period_end=None
        for node in ctx.iter():
            tag=local(node.tag)
            if tag in {"instant","endDate"} and node.text:
                try:
                    d=dateparser.parse(node.text.strip()).date()
                    if (d.month,d.day) in quarter_ends: period_end=d.isoformat()
                except Exception: pass
        # NSE XBRL V1.1 filings (introduced in late 2025) can carry a
        # filing-date instant instead of the quarter-end instant. The filing
        # date identifies the reporting quarter, so use it when the context
        # itself is not a standard quarter-end date.
        if period_end is None and fallback_period is not None:
            period_end=fallback_period.isoformat()
        if cid: contexts[cid]=(members,period_end)
    values=defaultdict(dict)
    for el in root.iter():
        tag=local(el.tag)
        if tag not in {SHARES_TAG,PCT_TAG}: continue
        members,period_end=contexts.get(el.attrib.get("contextRef"),([],None))
        investor_members=[member for member in members if member in MEMBERS]
        # Some issuer filings add a second explicit dimension (e.g. share class).
        # Keep the investor classification only when exactly one recognized
        # FII/DII/MF member is present; ignore unrelated dimensions.
        if not period_end or len(investor_members)!=1: continue
        try: value=float((el.text or "").strip())
        except (ValueError,TypeError): continue
        investor=MEMBERS[investor_members[0]]
        values[(investor,period_end)]["shares_held" if tag==SHARES_TAG else "holding_pct"]=value
    out=[]
    for (investor,period_end),vals in values.items():
        if "shares_held" not in vals or "holding_pct" not in vals: continue
        out.append({"investor_type":investor,"quarter_end":period_end,
                    "shares_held":vals["shares_held"],"holding_pct":normalize_pct(vals["holding_pct"])})
    return out

def quarter_end_for(filing_date):
    quarters=[(3,31),(6,30),(9,30),(12,31)]
    candidates=[]
    for year in (filing_date.year-1,filing_date.year):
        for month,day in quarters:
            try: q=date(year,month,day)
            except ValueError: continue
            if q<=filing_date: candidates.append(q)
    return max(candidates)

def parse_date_field(raw):
    try: return dateparser.parse(str(raw),dayfirst=True).date()
    except Exception: return None

def get_bulk_filings(session, from_date, to_date):
    params={"index":"equities","from_date":from_date.strftime("%d-%m-%Y"),"to_date":to_date.strftime("%d-%m-%Y")}
    r=session.get(API,params=params,headers=HEADERS,timeout=120)
    r.raise_for_status()
    data=r.json()
    if not isinstance(data,list): raise RuntimeError("Unexpected NSE bulk response: "+str(type(data)))
    return data,r.url

def download_xbrl(url):
    h={**HEADERS,"Accept":"application/xml,text/xml,*/*"}
    last=None
    for attempt in range(6):
        try:
            if curl_requests is not None:
                r=curl_requests.get(url,headers=h,timeout=90,impersonate="chrome")
            else:
                r=requests.get(url,headers=h,timeout=(30,90))
            if r.status_code in (403,429,500,502,503,504):
                last=RuntimeError("HTTP "+str(r.status_code));time.sleep(1.5*(attempt+1));continue
            r.raise_for_status();return r.content
        except Exception as exc:
            last=exc;time.sleep(1.0*(attempt+1))
    raise RuntimeError("XBRL download failed: "+str(last))

def process_item(item,security):
    url=item.get("xbrl")
    if not url or url.endswith("/-"): return []
    filing_date=parse_date_field(item.get("date") or item.get("broadcastDate"))
    fallback_period=quarter_end_for(filing_date) if filing_date else None
    parsed=parse_xbrl(download_xbrl(url),fallback_period=fallback_period)
    return [{"issuer_isin":security["isin"],
             "issuer_name":security.get("security_name") or item.get("name") or item.get("symbol"),
             **row,"source_url":url} for row in parsed]

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    securities=[]
    for start in range(0,10000,1000):
        batch=sb.table("securities").select("isin,security_name,nse_symbol,instrument_type").range(start,start+999).execute().data or []
        securities.extend(x for x in batch if x.get("nse_symbol") and x.get("isin") and x.get("instrument_type")=="EQUITY")
        if len(batch)<1000: break
    by_symbol={x["nse_symbol"].strip().upper():x for x in securities}
    if len(by_symbol) < 1000:
        raise RuntimeError("NSE equity universe unexpectedly small; refusing a partial ownership backfill.")
    print("NSE_EQUITY_UNIVERSE_FOR_OWNERSHIP_BACKFILL", len(by_symbol))

    session=requests.Session()
    warm=session.get(PAGE,headers=HEADERS,timeout=45);warm.raise_for_status()
    today=date.today()
    history_start=today.replace(year=today.year-HISTORY_YEARS)
    # Include the filing window before the cutoff so that the first in-range
    # quarter-end (normally the Dec quarter) is not missed by submission timing.
    query_start=history_start-timedelta(days=110)
    raw_items=[];api_urls=[];window_failures=[]
    cursor=query_start
    while cursor<=today:
        end=min(cursor+timedelta(days=WINDOW_DAYS-1),today)
        try:
            data,url=get_bulk_filings(session,cursor,end)
            raw_items.extend(data);api_urls.append(url)
            print("BULK_WINDOW",cursor.isoformat(),end.isoformat(),"filings",len(data))
        except Exception as exc:
            window_failures.append((cursor.isoformat(),end.isoformat(),str(exc)[:180]))
            print("BULK_WINDOW_FAILED",cursor.isoformat(),end.isoformat(),str(exc)[:180])
        cursor=end+timedelta(days=1)
        time.sleep(0.25)
    if not raw_items: raise RuntimeError("NSE returned no historical shareholding filings. Window failures: "+str(window_failures[:5]))

    # Keep the latest broadcast revision per symbol and disclosed quarter.
    by_symbol_period={}
    for item in raw_items:
        symbol=(item.get("symbol") or "").strip().upper()
        if symbol not in by_symbol or not item.get("xbrl"): continue
        filing_date=parse_date_field(item.get("date",""))
        if not filing_date: continue
        period=quarter_end_for(filing_date)
        if period<history_start: continue
        key=(symbol,period)
        old=by_symbol_period.get(key)
        new_broadcast=parse_date_field(item.get("broadcastDate","")) or filing_date
        old_broadcast=(parse_date_field(old.get("broadcastDate","")) or parse_date_field(old.get("date","")) or date.min) if old else date.min
        if old is None or new_broadcast>=old_broadcast: by_symbol_period[key]=item
    selected=[(symbol,period,item,by_symbol[symbol]) for (symbol,period),item in sorted(by_symbol_period.items())]
    print("HISTORY_WINDOW",history_start.isoformat(),today.isoformat(),
          "mapped_equities",len(by_symbol),"distinct_issuer_quarters",len(selected),
          "source_filings",len(raw_items),"api_windows_failed",len(window_failures))
    if not selected: raise RuntimeError("No issuer-quarter filings mapped to the tracked NSE equity universe.")

    existing_types=defaultdict(set);offset=0
    while True:
        page=sb.table("shareholding_disclosures").select("issuer_isin,quarter_end,investor_type").range(offset,offset+999).execute().data or []
        for row in page: existing_types[(row["issuer_isin"],row["quarter_end"])].add(row["investor_type"])
        if len(page)<1000: break
        offset+=1000
    # Re-download only missing FII/DII pairs; keep existing rows for idempotency.
    before=len(selected)
    selected=[x for x in selected if not REQUIRED_TYPES.issubset(existing_types.get((x[3]["isin"],x[1]),set()))]
    print("EXISTING_SKIPPED",before-len(selected),"TO_FETCH",len(selected))
    failures=[]
    total_upserted=0
    completed_filings=0
    completed_quarters=set()
    chunk_size=100
    # Persist each small chunk immediately. If a later XBRL download fails,
    # earlier rows remain in Supabase and the next run skips complete pairs.
    for chunk_start in range(0,len(selected),chunk_size):
        chunk=selected[chunk_start:chunk_start+chunk_size]
        chunk_rows=[]
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures={pool.submit(process_item,item,security):(symbol,period) for symbol,period,item,security in chunk}
            for future in as_completed(futures):
                symbol,period=futures[future]
                try:
                    chunk_rows.extend(future.result())
                    completed_quarters.add(period.isoformat())
                except Exception as exc:
                    failures.append((symbol,period.isoformat(),str(exc)[:200]))
        unique={}
        for row in chunk_rows:
            unique[(row["issuer_isin"],row["quarter_end"],row["investor_type"])]=row
        values=list(unique.values())
        for start in range(0,len(values),500):
            batch=values[start:start+500]
            sb.table("shareholding_disclosures").upsert(
                batch,on_conflict="issuer_isin,quarter_end,investor_type"
            ).execute()
            total_upserted+=len(batch)
        completed_filings+=len(chunk)
        print("XBRL_PROGRESS",completed_filings,"/",len(selected),
              "rows_upserted_this_run",total_upserted,
              "quarters_seen",len(completed_quarters),
              "download_failures",len(failures),
              "last_chunk",chunk_start+1,"-",chunk_start+len(chunk))
    print("IMPORT_RESULT",{"mapped_equities":len(by_symbol),"selected_filings":len(selected),
      "rows_upserted":total_upserted,"quarters":sorted(completed_quarters),
      "download_failures":len(failures),"failure_sample":failures[:20],"api_window_failures":window_failures})

if __name__=="__main__": main()
