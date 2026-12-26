"""Bulk-import the latest two NSE shareholding-pattern periods for Top100-held NSE stocks."""
from __future__ import annotations
import os, time, requests, xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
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
MEMBERS={
 "InstitutionsForeignMember":"FII",
 "InstitutionsDomesticMember":"DII",
 "MutualFundsOrUTIMember":"MUTUAL_FUND",
}

def local(tag): return tag.rsplit("}",1)[-1]

def parse_xbrl(xml_bytes):
    """Read investor facts against the reporting-period end in each XBRL context.

    NSE filing/broadcast dates are not reporting dates. The XBRL context is the
    authoritative period; only quarter-end facts are imported.
    """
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
                    if (d.month,d.day) in quarter_ends:
                        period_end=d.isoformat()
                except Exception:
                    pass
        if cid:
            contexts[cid]=(members,period_end)

    values=defaultdict(dict)
    for el in root.iter():
        tag=local(el.tag)
        if tag not in {SHARES_TAG,PCT_TAG}: continue
        members,period_end=contexts.get(el.attrib.get("contextRef"),([],None))
        if not period_end or len(members)!=1 or members[0] not in MEMBERS: continue
        try: value=float((el.text or "").strip())
        except (ValueError,TypeError): continue
        investor=MEMBERS[members[0]]
        key=(investor,period_end)
        values[key]["shares_held" if tag==SHARES_TAG else "holding_pct"]=value

    out=[]
    for (investor,period_end),vals in values.items():
        if "shares_held" not in vals or "holding_pct" not in vals: continue
        pct=vals["holding_pct"]*100 if abs(vals["holding_pct"])<=1.5 else vals["holding_pct"]
        out.append({"investor_type":investor,"quarter_end":period_end,
                    "shares_held":vals["shares_held"],"holding_pct":pct})
    return out

def quarter_end_for(filing_date):
    # NSE's API date is the filing/reporting date, which can be a few days
    # after quarter-end. Normalize it to the most recent completed quarter.
    quarters=[(3,31),(6,30),(9,30),(12,31)]
    candidates=[]
    for year in (filing_date.year-1,filing_date.year):
        for month,day in quarters:
            try: q=date(year,month,day)
            except ValueError: continue
            if q<=filing_date: candidates.append(q)
    return max(candidates).isoformat()

def parse_date_field(raw):
    try: return dateparser.parse(raw,dayfirst=True).date()
    except Exception: return None

def get_bulk_filings(session, from_date, to_date):
    params={"index":"equities","from_date":from_date.strftime("%d-%m-%Y"),"to_date":to_date.strftime("%d-%m-%Y")}
    r=session.get(API,params=params,headers=HEADERS,timeout=120)
    r.raise_for_status()
    data=r.json()
    if not isinstance(data,list): raise RuntimeError(f"Unexpected NSE bulk response: {type(data)}")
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
                last=RuntimeError(f"HTTP {r.status_code}")
                time.sleep(1.5*(attempt+1)); continue
            r.raise_for_status()
            return r.content
        except Exception as exc:
            last=exc
            time.sleep(1.0*(attempt+1))
    raise RuntimeError(f"XBRL download failed: {last}")

def process_item(item, security):
    url=item.get("xbrl")
    if not url or url.endswith("/-"): return []
    content=download_xbrl(url)
    parsed=parse_xbrl(content)
    return [{
      "issuer_isin":security["isin"],
      "issuer_name":security.get("security_name") or item.get("name") or item.get("symbol"),
      **row,"source_url":url,
    } for row in parsed]

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    securities=[]
    for start in range(0,10000,1000):
        batch=sb.table("securities").select("isin,security_name,nse_symbol").range(start,start+999).execute().data or []
        securities.extend(x for x in batch if x.get("nse_symbol") and x.get("isin"))
        if len(batch)<1000: break
    by_symbol={x["nse_symbol"].strip().upper():x for x in securities}
    if not by_symbol: raise RuntimeError("No NSE-listed holdings securities are mapped yet.")
    session=requests.Session()
    warm=session.get(PAGE,headers=HEADERS,timeout=45); warm.raise_for_status()
    today=date.today()
    raw,source_url=get_bulk_filings(session,today-timedelta(days=210),today)
    by_symbol_date=defaultdict(dict)
    for item in raw:
        symbol=(item.get("symbol") or "").strip().upper()
        if symbol not in by_symbol or not item.get("xbrl"): continue
        d=parse_date_field(item.get("date",""))
        if not d: continue
        report_period=quarter_end_for(d)
        old=by_symbol_date[symbol].get(report_period)
        if old is None:
            by_symbol_date[symbol][report_period]=item
        else:
            old_date=parse_date_field(old.get("broadcastDate","")) or date.min
            new_date=parse_date_field(item.get("broadcastDate","")) or date.min
            if new_date>=old_date: by_symbol_date[symbol][report_period]=item
    selected=[]
    for symbol,records in by_symbol_date.items():
        for report_date,item in sorted(records.items(),reverse=True)[:2]:
            selected.append((symbol,report_date,item,by_symbol[symbol]))

    # Re-run only missing issuer/quarter pairs. Existing complete rows are retained.
    existing_types=defaultdict(set)
    offset=0
    while True:
        page=sb.table("shareholding_disclosures").select("issuer_isin,quarter_end,investor_type").range(offset,offset+999).execute().data or []
        for row in page:
            existing_types[(row["issuer_isin"],row["quarter_end"])].add(row["investor_type"])
        if len(page)<1000: break
        offset+=1000
    required_types={"FII","DII"}  # Mutual-fund facts can be absent for issuers with no disclosed MF holding.
    before=len(selected)
    selected=[x for x in selected if existing_types.get((x[3]["isin"],x[1]),set()) < required_types]
    print("BULK_API",source_url,"records",len(raw),"symbols_matched",len(by_symbol_date),
          "candidate_filings",before,"already_complete_skipped",before-len(selected),
          "filings_to_fetch",len(selected))
    rows=[]; failures=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(process_item,item,security):(symbol,report_date) for symbol,report_date,item,security in selected}
        for idx,future in enumerate(as_completed(futures),1):
            symbol,report_date=futures[future]
            try: rows.extend(future.result())
            except Exception as exc: failures.append((symbol,report_date,str(exc)[:200]))
            if idx%100==0: print("XBRL_PROGRESS",idx,"/",len(selected),"rows",len(rows),"failures",len(failures))
    unique={}
    for row in rows:
        unique[(row["issuer_isin"],row["quarter_end"],row["investor_type"])]=row
    values=list(unique.values())
    for start in range(0,len(values),500):
        sb.table("shareholding_disclosures").upsert(
          values[start:start+500],on_conflict="issuer_name,quarter_end,investor_type"
        ).execute()
    print("RESULT",{"mapped_symbols":len(by_symbol),"symbols_with_filings":len(by_symbol_date),
                    "filings_selected":len(selected),"rows_upserted":len(values),
                    "quarters":sorted({x["quarter_end"] for x in values}),
                    "failures":len(failures),"failure_sample":failures[:25]})

if __name__=="__main__": main()
