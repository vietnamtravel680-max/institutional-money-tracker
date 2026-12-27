"""Fill remaining 360 ONE and Bandhan Top-100 portfolios using their AMC-specific open-source adapters."""
from __future__ import annotations
import csv, os, re, calendar
from collections import defaultdict
from difflib import SequenceMatcher
from datetime import date
from supabase import create_client

UPSTREAM=os.environ.get("UPSTREAM_DIR","/tmp/india-mf")
HOLDINGS=os.path.join(UPSTREAM,"portfolio","holdings")
MANIFEST=os.path.join(UPSTREAM,"portfolio","manifest")
TARGET_TOKENS=("360one","bandhan","hsbc")
PARSER="amc-adapter-fallback-v1"

def norm(s):
    s=(s or "").lower()
    s=re.sub(r"\([^)]*\)"," ",s)
    s=re.sub(r"\b(direct|regular|growth|option|plan|idcw|dividend|payout|reinvestment|bonus|and|formerly|erstwhile|the)\b"," ",s)
    return re.sub(r"[^a-z0-9]+","",s)

def month_end(period):
    y,m=map(int,period.split("-"))
    return date(y,m,calendar.monthrange(y,m)[1]).isoformat()

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    top=sb.rpc("get_holdings_import_funds").execute().data or []
    targets=[f for f in top if any(t in norm(f["scheme_name"]) for t in ("360one","bandhan","hsbc"))]
    if not targets:
        print("NO_CURRENT_TOP100_360ONE_BANDHAN_FUNDS")
        return
    print("TARGET_FUNDS",[(x["scheme_name"],x["scheme_code"]) for x in targets])
    target_norm={f["id"]:norm(f["scheme_name"]) for f in targets}
    by_norm=defaultdict(list)
    source_urls={}
    for slug in TARGET_TOKENS:
        hdir=os.path.join(HOLDINGS,slug)
        mpath=os.path.join(MANIFEST,slug+".csv")
        if os.path.isdir(hdir):
            for name in os.listdir(hdir):
                if not name.endswith(".csv"): continue
                period=name[:-4]
                with open(os.path.join(hdir,name),newline="",encoding="utf-8-sig") as fh:
                    for row in csv.DictReader(fh):
                        scheme=row.get("scheme") or ""
                        sheet=row.get("sheet") or ""
                        # Consolidated HSBC dashboards often put a generic AMC
                        # label in the scheme column and the actual fund in the
                        # worksheet name. Index both to preserve the true scheme key.
                        keys={norm(scheme),norm(sheet)}
                        keys.discard("")
                        for key in keys:
                            by_norm[(slug,period,key)].append(row)
                        if slug=="hsbc" and period=="2026-10":
                            print("HSBC_OCT_ROW_KEYS",{"scheme":scheme,"sheet":sheet,"keys":sorted(keys)})
        if os.path.exists(mpath):
            with open(mpath,newline="",encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    source_urls[(slug,row["period"],row["filename"])]=row.get("url")
    existing=set()
    offset=0
    while True:
        page=sb.table("portfolio_snapshots").select("fund_id,report_month").range(offset,offset+999).execute().data or []
        existing.update((x["fund_id"],x["report_month"]) for x in page)
        if len(page)<1000: break
        offset+=1000

    inserted=0; pairs=0; matched_funds=set(); unmatched=[]
    for fund in targets:
        fname=target_norm[fund["id"]]
        short_name=fname.replace("360one","").replace("bandhan","").replace("hsbc","")
        candidate_scores={}
        exact_keys=set()
        for slug,period,key in by_norm:
            if period<"2023-12" or period>"2026-11": continue
            if slug=="360one" and "360one" not in fname: continue
            if slug=="bandhan" and "bandhan" not in fname: continue
            if slug=="hsbc" and "hsbc" not in fname: continue
            if fname in key or (slug!="hsbc" and short_name and short_name in key):
                exact_keys.add((slug,key))
                candidate_scores[(slug,key)]=1.0
            else:
                score=(SequenceMatcher(None,fname,key).ratio() if slug=="hsbc"
                       else max(SequenceMatcher(None,fname,key).ratio(),SequenceMatcher(None,short_name,key).ratio()))
                if score>=0.72:
                    candidate_scores[(slug,key)]=max(score,candidate_scores.get((slug,key),0))
        if exact_keys:
            matching_keys=exact_keys
            score=1.0
        else:
            best=sorted([(score,slug,key) for (slug,key),score in candidate_scores.items()],reverse=True)
            if not best or (len(best)>1 and best[0][0]<best[1][0]+0.08 and best[0][2]!=best[1][2]):
                unmatched.append(fund["scheme_name"])
                continue
            score,slug,key=best[0]
            matching_keys={(slug,key)}
        matched_funds.add(fund["id"])
        matched_periods=sorted({period for row_slug,period,row_key in by_norm
                                if row_slug in {"360one","bandhan","hsbc"}
                                and (row_slug,row_key) in matching_keys})
        missing_periods=[p for p in ("2026-10","2026-11") if p not in matched_periods]
        if fname in ("hsbclargemidcapfund","hsbcmidcapfund"):
            print("FUND_SOURCE_PERIODS",fund["scheme_name"],{
                "matched_periods":matched_periods,"missing_latest_periods":missing_periods,
                "matching_keys":sorted(matching_keys)})
        for (row_slug,period,row_key),items in sorted(by_norm.items(),key=lambda x:x[0][1]):
            if (row_slug,row_key) not in matching_keys: continue
            report_month=month_end(period)
            if (fund["id"],report_month) in existing: continue
            dedup={}
            for x in items:
                name=(x.get("name") or "").strip()
                isin=(x.get("isin") or "").strip().upper() or None
                if not name: continue
                dedup[(isin or "",name)]=x
            clean=list(dedup.values())
            if len(clean)<10: continue
            out=[]
            for x in clean:
                mv=x.get("market_value_lakh")
                qty=x.get("quantity")
                pct=x.get("pct_nav")
                source=os.path.basename((x.get("source") or "").split("!",1)[0])
                out.append({
                  "fund_id":fund["id"],"report_month":report_month,
                  "isin":(x.get("isin") or "").strip().upper() or None,
                  "security_name_raw":(x.get("name") or "").strip(),
                  "quantity":float(qty) if qty not in (None,"") else None,
                  "market_value_inr":float(mv)*100000 if mv not in (None,"") else None,
                  "portfolio_weight_pct":float(pct) if pct not in (None,"") else None,
                  "source_url":source_urls.get((row_slug,period,source)),
                  "parser_version":PARSER,
                })
            if not out: continue
            for batch_start in range(0,len(out),500):
                sb.table("portfolio_snapshots").insert(out[batch_start:batch_start+500]).execute()
            existing.add((fund["id"],report_month))
            inserted+=len(out); pairs+=1
            print("IMPORTED",fund["scheme_name"],period,"rows",len(out),"match_score",round(score,3))
    print("UNMATCHED_TOP100",unmatched)
    changes=sb.rpc("refresh_fund_holding_changes").execute().data
    print("RESULT",{"targets":len(targets),"matched_funds":len(matched_funds),
                   "fund_months_inserted":pairs,"rows_inserted":inserted,
                   "holding_changes_refresh":changes})

if __name__=="__main__": main()
