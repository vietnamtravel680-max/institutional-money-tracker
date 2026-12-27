"""Import broad AMC portfolio history using a public, source-linked India MF disclosure dataset.

The upstream project maintains AMC-specific discovery/download/parsing adapters for
monthly files published by AMCs. We use its release only as a transport/parser layer;
each imported row retains the original AMC file URL where available.
"""
from __future__ import annotations
import csv, io, os, re, shutil, sqlite3, tempfile
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher
from urllib.parse import quote
import requests, zstandard
from supabase import create_client

UPSTREAM_API="https://api.github.com/repos/captn3m0/india-mutual-funds-info/releases/latest"
RAW_BASE="https://raw.githubusercontent.com/captn3m0/india-mutual-funds-info/{tag}/"
HEADERS={"User-Agent":"InstitutionalMoneyTracker/1.0","Accept":"application/vnd.github+json"}
BATCH=500
PARSER="amc-all-source-linked-v1"

def norm(s):
    s=(s or "").lower()
    s=re.sub(r"\([^)]*\)"," ",s)
    s=re.sub(r"\b(direct|regular|growth|option|plan|idcw|dividend|payout|reinvestment|bonus|and|formerly|erstwhile|the)\b"," ",s)
    return re.sub(r"[^a-z0-9]+","",s)

def fetch_csv(session, tag, name):
    url=RAW_BASE.format(tag=quote(tag,safe=""))+name
    r=session.get(url,timeout=90); r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))

def latest_release(session):
    api_headers={**HEADERS}
    github_token=os.getenv("GITHUB_TOKEN")
    if github_token:
        api_headers["Authorization"]=f"Bearer {github_token}"
    r=session.get(UPSTREAM_API,headers=api_headers,timeout=60); r.raise_for_status()
    data=r.json(); tag=data["tag_name"]
    asset=next((a for a in data.get("assets",[]) if a["name"]=="portfolio.db.zst"),None)
    if not asset: raise RuntimeError("Upstream latest release has no portfolio.db.zst asset.")
    return tag,asset["browser_download_url"],asset["size"],data.get("html_url")

def download_database(session,url,path):
    with session.get(url,stream=True,timeout=(60,600),headers={"User-Agent":"InstitutionalMoneyTracker/1.0"}) as r:
        r.raise_for_status()
        r.raw.decode_content=True
        dctx=zstandard.ZstdDecompressor()
        with open(path,"wb") as out, dctx.stream_reader(r.raw) as reader:
            shutil.copyfileobj(reader,out,length=1024*1024)

def last_36_months_cutoff():
    today=date.today()
    month_index=today.year*12+today.month-1-36
    return date(month_index//12,month_index%12+1,1).isoformat()

def month_end(period):
    y,m=map(int,period.split("-"))
    import calendar
    return date(y,m,calendar.monthrange(y,m)[1]).isoformat()

def build_scheme_map(db, amfi_schemes, code_rows):
    code_to_mfids=defaultdict(set)
    for row in code_rows:
        code_to_mfids[str(row["amfi_code"]).strip()].add(str(row["mf_id"]).strip())
    meta={str(r["mf_id"]).strip():r for r in amfi_schemes}
    con=sqlite3.connect(db)
    ext=con.execute("SELECT scheme_id, amc, name FROM schemes").fetchall()
    con.close()

    # Infer upstream AMC slug -> AMFI AMC ID from exact scheme-name overlap.
    amfi_name_amcs=defaultdict(set)
    for r in amfi_schemes:
        n=norm(r.get("name"))
        if n: amfi_name_amcs[n].add(str(r.get("amc_id","")).strip())
    votes=defaultdict(lambda:defaultdict(int))
    for sid,slug,name in ext:
        for amc_id in amfi_name_amcs.get(norm(name),()):
            votes[slug][amc_id]+=1
    slug_to_amc={}
    for slug,counts in votes.items():
        ranked=sorted(counts.items(),key=lambda x:x[1],reverse=True)
        if ranked and ranked[0][1]>=1 and (len(ranked)==1 or ranked[0][1]>ranked[1][1]):
            slug_to_amc[slug]=ranked[0][0]

    ext_lookup=defaultdict(list)
    ext_by_amc=defaultdict(list)
    global_lookup=defaultdict(list)
    for sid,slug,name in ext:
        n=norm(name)
        global_lookup[n].append(sid)
        amc_id=slug_to_amc.get(slug)
        if amc_id:
            ext_lookup[(amc_id,n)].append(sid)
            ext_by_amc[amc_id].append((sid,n,name))
    return code_to_mfids,meta,ext,ext_lookup,global_lookup,slug_to_amc,ext_by_amc

def choose_candidate(con, candidates):
    candidates=list(dict.fromkeys(candidates))
    if len(candidates)<=1: return candidates[0] if candidates else None
    marks=",".join("?" for _ in candidates)
    stats=con.execute(
        f"SELECT scheme_id,MAX(period),COUNT(*) FROM holdings WHERE scheme_id IN ({marks}) GROUP BY scheme_id",
        candidates
    ).fetchall()
    stats_map={r[0]:(r[1] or "",r[2] or 0) for r in stats}
    ranked=sorted(candidates,key=lambda sid:stats_map.get(sid,("",0)),reverse=True)
    if not ranked: return None
    return ranked[0]

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    funds=sb.rpc("get_holdings_import_funds").execute().data or []
    if len(funds)<90: raise RuntimeError(f"Expected a dynamic Top 100, found only {len(funds)}. Refusing portfolio import.")

    # Normal scheduled runs only fetch when the latest month is incomplete.
    # A separate one-time workflow sets FORCE_HISTORICAL_BACKFILL=1 to bypass
    # this guard and fill every available missing fund/month pair in the 36-month window.
    force_history=os.getenv("FORCE_HISTORICAL_BACKFILL","0").strip().lower() in {"1","true","yes"}
    latest_rows=sb.table("portfolio_snapshots").select("report_month").order(
        "report_month",desc=True
    ).limit(1).execute().data or []
    if latest_rows and not force_history:
        latest_month=latest_rows[0]["report_month"]
        covered=set()
        offset=0
        while True:
            page=sb.table("portfolio_snapshots").select("fund_id").eq(
                "report_month",latest_month
            ).range(offset,offset+999).execute().data or []
            covered.update(x["fund_id"] for x in page)
            if len(page)<1000: break
            offset+=1000
        missing=[x for x in funds if x["id"] not in covered]
        print("LATEST_MONTH_COVERAGE",latest_month,
              "covered_current_top100",len(funds)-len(missing),
              "missing_current_top100",len(missing))
        if not missing:
            print("SKIP_IMPORT: all current Top100 funds already have the latest available monthly portfolio.")
            return
    elif force_history:
        print("FORCE_HISTORICAL_BACKFILL: scanning all available fund/month pairs in the 36-month window.")

    session=requests.Session()
    tag,url,size,release_url=latest_release(session)
    print("UPSTREAM_RELEASE",tag,"COMPRESSED_BYTES",size,"URL",release_url)
    amfi_schemes=fetch_csv(session,tag,"schemes.csv")
    code_rows=fetch_csv(session,tag,"scheme_amfi_codes.csv")
    cutoff=last_36_months_cutoff()
    with tempfile.TemporaryDirectory() as td:
        db=os.path.join(td,"portfolio.db")
        print("DOWNLOADING_AND_DECOMPRESSING_SOURCE_DATABASE")
        download_database(session,url,db)
        code_to_mfids,meta,ext,ext_lookup,global_lookup,slug_map,ext_by_amc=build_scheme_map(db,amfi_schemes,code_rows)
        con=sqlite3.connect(db)
        table_cols={r[1] for r in con.execute("PRAGMA table_info(holdings)").fetchall()}
        required={"scheme_id","period","as_on","name","isin","quantity","market_value_lakh","pct_nav"}
        if not required.issubset(table_cols): raise RuntimeError(f"Unexpected upstream holdings schema: {table_cols}")
        source_map={}
        for amc,period,source_url in con.execute("SELECT amc,period,url FROM files WHERE url IS NOT NULL ORDER BY filename").fetchall():
            source_map.setdefault((amc,period),source_url)
        matched={}
        unmatched=[]
        for fund in funds:
            candidates=[]
            amc_ids=set()
            expected_names=set()
            for mf_id in code_to_mfids.get(str(fund["scheme_code"]),()):
                info=meta.get(mf_id)
                if not info: continue
                amc_id=str(info.get("amc_id","")).strip()
                if amc_id: amc_ids.add(amc_id)
                if info.get("name"): expected_names.add(norm(info.get("name")))
                if info.get("name"):
                    candidates.extend(ext_lookup.get((amc_id,norm(info.get("name"))),[]))
            candidates=list(dict.fromkeys(candidates))
            if not candidates:
                exact=global_lookup.get(norm(fund["scheme_name"]),[])
                if len(exact)==1:
                    candidates.extend(exact)
                elif len(exact)>1:
                    # Same display name can represent Regular and Direct plans.
                    # Their holdings are the same portfolio; choose the candidate
                    # with the richest and most recent source history.
                    candidates.extend(exact)
                    print("AMBIGUOUS_GLOBAL_NAME_RESOLVED_BY_HISTORY",fund["scheme_name"],len(exact))
            candidates=list(dict.fromkeys(candidates))
            if not candidates:
                # Conservative fuzzy match only inside the same AMFI AMC where possible.
                fuzzy=[]
                pools=[(amc_id,ext_by_amc.get(amc_id,[])) for amc_id in amc_ids] if amc_ids else []
                if not pools:
                    pools=[("",[(sid,n,name) for sid,slug,name in ext])]
                for amc_id,pool in pools:
                    for sid,n,name in pool:
                        score=max([SequenceMatcher(None,expected,n).ratio() for expected in (expected_names or {norm(fund["scheme_name"])})] or [0])
                        if score>=0.93: fuzzy.append((score,sid,name))
                fuzzy.sort(reverse=True)
                if fuzzy and (len(fuzzy)==1 or fuzzy[0][0]>=fuzzy[1][0]+0.04):
                    candidates=[fuzzy[0][1]]
                elif fuzzy:
                    print("FUZZY_REVIEW",fund["scheme_name"],[(round(x[0],3),x[2]) for x in fuzzy[:3]])
            chosen=choose_candidate(con,candidates)
            if chosen is not None: matched[fund["id"]]=(fund,chosen)
            else: unmatched.append((fund["scheme_name"],fund["scheme_code"],len(candidates)))
        print("MATCHED_TOP100",len(matched),"UNMATCHED",len(unmatched),"AMC_SLUGS_MAPPED",len(slug_map))
        for x in unmatched: print("UNMATCHED_FUND",x)
        if len(matched)<50:
            raise RuntimeError(f"Only {len(matched)} Top100 schemes mapped to the all-AMC dataset; refusing partial import.")

        # Existing snapshots are preserved. We fill missing fund/months only.
        existing=set()
        offset=0
        while True:
            page=sb.table("portfolio_snapshots").select("fund_id,report_month").gte("report_month",cutoff).order("fund_id").order("report_month").range(offset,offset+999).execute().data or []
            existing.update((x["fund_id"],x["report_month"]) for x in page)
            if len(page)<1000: break
            offset+=1000

        imported_rows=0; imported_pairs=0; matched_periods=0
        for fund_id,(fund,scheme_id) in matched.items():
            query="""
              SELECT h.period,h.as_on,h.name,h.isin,h.quantity,h.market_value_lakh,
                     h.pct_nav,s.amc
              FROM holdings h JOIN schemes s ON s.scheme_id=h.scheme_id
              WHERE h.scheme_id=? AND h.period>=?
              ORDER BY h.period
            """
            rows=con.execute(query,(scheme_id,cutoff[:7])).fetchall()
            by_period=defaultdict(list)
            seen=defaultdict(set)
            for period,as_on,name,isin,qty,mv_lakh,pct,amc_slug in rows:
                key=(str(isin or "").strip().upper(),str(name or "").strip())
                if not key[1] or key in seen[period]: continue
                seen[period].add(key)
                by_period[period].append({
                    "fund_id":fund_id,"report_month":month_end(period),
                    "isin":key[0] or None,"security_name_raw":key[1],
                    "quantity":qty,
                    "market_value_inr":None if mv_lakh is None else float(mv_lakh)*100000,
                    "portfolio_weight_pct":pct,
                    "source_url":source_map.get((amc_slug,period),release_url),
                    "parser_version":f"{PARSER}:{tag}",
                })
            for period,items in sorted(by_period.items()):
                report_month=month_end(period)
                if (fund_id,report_month) in existing: continue
                if len(items)<10:
                    print("SKIP_SUSPICIOUS",fund["scheme_name"],period,"rows",len(items)); continue
                inserted_for_pair=0
                for start in range(0,len(items),BATCH):
                    batch_rows=items[start:start+BATCH]
                    inserted=sb.rpc("insert_portfolio_snapshots_batch",{"p_rows":batch_rows}).execute().data
                    inserted_for_pair+=int(inserted or 0)
                existing.add((fund_id,report_month))
                imported_rows+=inserted_for_pair; imported_pairs+=1
                print("IMPORTED",fund["scheme_name"],period,"rows",len(items))
            matched_periods+=len(by_period)
        con.close()
    changes=sb.rpc("refresh_fund_holding_changes").execute().data
    health=sb.rpc("refresh_data_health_summary_cache").execute().data
    print("RESULT",{"release":tag,"top100":len(funds),"matched":len(matched),
                   "unmatched":len(unmatched),"imported_fund_months":imported_pairs,
                   "rows_inserted":imported_rows,"cutoff":cutoff,
                   "holding_changes_refresh":changes,"data_health_rows_refreshed":health})

if __name__=="__main__": main()
