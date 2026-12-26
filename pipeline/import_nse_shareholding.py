"""Import quarterly stock-level FII/DII ownership from NSE's shareholding XBRL filings."""
from __future__ import annotations
import os, re, time, xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from dateutil import parser as dateparser
import requests
from supabase import create_client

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
MEMBERS={"InstitutionsForeignMember":"FII","InstitutionsDomesticMember":"DII"}

def local(tag): return tag.rsplit("}",1)[-1]

def parse_xbrl(xml_bytes, quarter_end):
    root=ET.fromstring(xml_bytes)
    contexts={}
    for ctx in root.iter(NS_XBRL+"context"):
        cid=ctx.attrib.get("id")
        members=[(m.text or "").split(":")[-1] for m in ctx.iter(NS_DIM+"explicitMember")]
        if cid: contexts[cid]=members
    values=defaultdict(dict)
    for el in root.iter():
        tag=local(el.tag)
        if tag not in {SHARES_TAG,PCT_TAG}: continue
        cref=el.attrib.get("contextRef")
        members=contexts.get(cref,[])
        # Use only the aggregate category context, not overlapping sub-category rows.
        if len(members)!=1 or members[0] not in MEMBERS: continue
        try: value=float((el.text or "").strip())
        except (ValueError,TypeError): continue
        investor=MEMBERS[members[0]]
        key="shares_held" if tag==SHARES_TAG else "holding_pct"
        values[investor][key]=value
    out=[]
    for investor,vals in values.items():
        if "shares_held" not in vals or "holding_pct" not in vals: continue
        pct=vals["holding_pct"]*100 if abs(vals["holding_pct"])<=1.5 else vals["holding_pct"]
        out.append({"quarter_end":quarter_end,"investor_type":investor,
                    "shares_held":vals["shares_held"],"holding_pct":pct})
    return out

def latest_filing(session,symbol):
    params={"index":"equities","symbol":symbol}
    for attempt in range(4):
        r=session.get(API,params=params,headers=HEADERS,timeout=35)
        if r.status_code in (403,429,500,502,503,504):
            time.sleep(1.5*(attempt+1)); continue
        r.raise_for_status()
        data=r.json()
        if not isinstance(data,list): raise RuntimeError(f"Unexpected NSE response for {symbol}: {type(data)}")
        candidates=[]
        for item in data:
            raw=item.get("date") or item.get("broadcastDate") or ""
            try: d=dateparser.parse(raw,dayfirst=True).date()
            except Exception: continue
            if item.get("xbrl"): candidates.append((d,item))
        return max(candidates,key=lambda x:x[0]) if candidates else (None,None)
    raise RuntimeError(f"NSE rate/error response after retries for {symbol}")

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    securities=[]
    for start in range(0,10000,1000):
        batch=sb.table("securities").select("isin,security_name,nse_symbol").range(start,start+999).execute().data or []
        securities.extend(x for x in batch if x.get("nse_symbol") and x.get("isin"))
        if len(batch)<1000: break
    # Fetch once per symbol; retain every mapped ISIN for that symbol.
    by_symbol=defaultdict(list)
    for s in securities: by_symbol[s["nse_symbol"].strip().upper()].append(s)
    session=requests.Session()
    warm=session.get(PAGE,headers=HEADERS,timeout=45); warm.raise_for_status()
    all_rows=[]; success=0; empty=0; failed=[]
    symbols=sorted(by_symbol)
    print("NSE_SYMBOLS_TO_CHECK",len(symbols))
    for idx,symbol in enumerate(symbols,1):
        try:
            d,item=latest_filing(session,symbol)
            if not item:
                empty+=1
                continue
            xurl=item["xbrl"]
            xr=session.get(xurl,headers={**HEADERS,"Accept":"application/xml,text/xml,*/*"},timeout=60)
            xr.raise_for_status()
            rows=parse_xbrl(xr.content,d.isoformat())
            if not rows:
                empty+=1
                continue
            for security in by_symbol[symbol]:
                for row in rows:
                    all_rows.append({
                      "issuer_isin":security["isin"],
                      "issuer_name":security.get("security_name") or symbol,
                      **row,"source_url":xurl,
                    })
            success+=1
        except Exception as exc:
            failed.append((symbol,str(exc)[:250]))
        if idx%25==0:
            print("PROGRESS",idx,"/",len(symbols),"parsed",success,"empty",empty,"failed",len(failed))
        time.sleep(0.18)
    # Deduplicate the table's declared primary key before upsert.
    unique={}
    for row in all_rows:
        unique[(row["issuer_name"],row["quarter_end"],row["investor_type"])]=row
    rows=list(unique.values())
    if rows:
        for start in range(0,len(rows),500):
            sb.table("shareholding_disclosures").upsert(
              rows[start:start+500],on_conflict="issuer_name,quarter_end,investor_type"
            ).execute()
    print("RESULT",{"symbols_checked":len(symbols),"issuers_parsed":success,
                    "empty_or_no_aggregate":empty,"failed":len(failed),
                    "rows_upserted":len(rows),"failures_sample":failed[:30]})

if __name__=="__main__": main()
