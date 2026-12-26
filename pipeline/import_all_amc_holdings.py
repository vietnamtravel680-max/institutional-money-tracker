"""Import broad AMC portfolio history using a public, source-linked India MF disclosure dataset.

The upstream project maintains AMC-specific discovery/download/parsing adapters for
monthly files published by AMCs. We use its release only as a transport/parser layer;
each imported row retains the original AMC file URL where available.
"""
from __future__ import annotations
import csv, io, os, re, shutil, sqlite3, tempfile
from collections import defaultdict
from datetime import date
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
    s=re.sub(r"\b(direct|regular|growth|option|plan|idcw|dividend|payout|reinvestment|bonus)\b"," ",s)
    return re.sub(r"[^a-z0-9]+","",s)

def fetch_csv(session, tag, name):
    url=RAW_BASE.format(tag=quote(tag,safe=""))+name
    r=session.get(url,timeout=90); r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))

def latest_release(session):
    r=session.get(UPSTREAM_API,headers=HEADERS,timeout=60); r.raise_for_status()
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

    # Infer upstream AMC slug -> AMFI AMC ID by the overlap of printed scheme names.
    amfi_name_amcs=defaultdict(set)
    for r in amfi_schemes:
        n=norm(r.get("name"))
        if n: amfi_name_amcs[n].add(str(r.get("amc_id","")).strip())
    votes=defaultdict(lambda:defaultdict(int))
    for sid,slug,name in ext:
        n=norm(name)
        for amc_id in amfi_name_amcs.get(n,()):
            votes[slug][amc_id]+=1
    slug_to_amc={}
    for slug,counts in votes.items():
        ranked=sorted(counts.items(),key=lambda x:x[1],reverse=True)
        if ranked and ranked[0][1]>=2 and (len(ranked)==1 or ranked[0][1]>=ranked[1][1]+2):
            slug_to_amc[slug]=ranked[0][0]

    ext_lookup=defaultdict(list)
    for sid,slug,name in ext:
        amc_id=slug_to_amc.get(slug)
        if amc_id: ext_lookup[(amc_id,norm(name))].append(sid)
    global_lookup=defaultdict(list)
    for sid,slug,name in ext:
        global_lookup[norm(name)].append(sid)

    return code_to_mfids,meta,ext,ext_lookup,global_lookup,slug_to_amc

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    funds=sb.table("funds").select("id,scheme_code,scheme_name").eq("is_in_top_100",True).eq("plan","Direct Plan").execute().data or []
    if len(funds)<90: raise RuntimeError(f"Expected a dynamic Top 100, found only {len(funds)}. Refusing portfolio import.")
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
        code_to_mfids,meta,ext,ext_lookup,global_lookup,slug_map=build_scheme_map(db,amfi_schemes,code_rows)
        con=sqlite3.connect(db)
        table_cols={r[1] for r in con.execute("PRAGMA table_info(holdings)").fetchall()}
        required={"scheme_id","period","as_on","name","isin","quantity","market_value_lakh","pct_nav","source"}
        if not required.issubset(table_cols): raise RuntimeError(f"Unexpected upstream holdings schema: {table_cols}")
        matched={}
        unmatched=[]
        for fund in funds:
            candidates=[]
            for mf_id in code_to_mfids.get(str(fund["scheme_code"]),()):
                info=meta.get(mf_id)
                if not info: continue
                amc_id=str(info.get("amc_id","")).strip()
                name=norm(info.get("name"))
                ids=ext_lookup.get((amc_id,name),[])
                if len(ids)==1: candidates.extend(ids)
            candidates=list(dict.fromkeys(candidates))
            if not candidates:
                # Safe fallback only when the printed name identifies one upstream scheme globally.
                candidates=global_lookup.get(norm(fund["scheme_name"]),[])
            candidates=list(dict.fromkeys(candidates))
            if len(candidates)==1: matched[fund["id"]]=(fund,candidates[0])
            else: unmatched.append((fund["scheme_name"],fund["scheme_code"],len(candidates)))
        print("MATCHED_TOP100",len(matched),"UNMATCHED",len(unmatched),"AMC_SLUGS_MAPPED",len(slug_map))
        for x in unmatched: print("UNMATCHED_FUND",x)
        if len(matched)<50:
            raise RuntimeError(f"Only {len(matched)} Top100 schemes mapped to the all-AMC dataset; refusing partial import.")

        # Existing snapshots are preserved. We fill missing fund/months only.
        existing=set()
        offset=0
        while True:
            page=sb.table("portfolio_snapshots").select("fund_id,report_month").gte("report_month",cutoff).range(offset,offset+999).execute().data or []
            existing.update((x["fund_id"],x["report_month"]) for x in page)
            if len(page)<1000: break
            offset+=1000

        imported_rows=0; imported_pairs=0; matched_periods=0
        for fund_id,(fund,scheme_id) in matched.items():
            query="""
              SELECT h.period,h.as_on,h.name,h.isin,h.quantity,h.market_value_lakh,
                     h.pct_nav,h.source,f.url
              FROM holdings h
              JOIN schemes s ON s.scheme_id=h.scheme_id
              LEFT JOIN files f
                ON f.amc=s.amc AND f.period=h.period
               AND f.filename=CASE WHEN instr(h.source,'!')>0
                                   THEN substr(h.source,1,instr(h.source,'!')-1)
                                   ELSE h.source END
              WHERE h.scheme_id=? AND h.period>=?
              ORDER BY h.period
            """
            rows=con.execute(query,(scheme_id,cutoff[:7])).fetchall()
            by_period=defaultdict(list)
            seen=defaultdict(set)
            for period,as_on,name,isin,qty,mv_lakh,pct,source,source_url in rows:
                key=(str(isin or "").strip().upper(),str(name or "").strip())
                if not key[1] or key in seen[period]: continue
                seen[period].add(key)
                by_period[period].append({
                    "fund_id":fund_id,"report_month":month_end(period),
                    "isin":key[0] or None,"security_name_raw":key[1],
                    "quantity":qty,
                    "market_value_inr":None if mv_lakh is None else float(mv_lakh)*100000,
                    "portfolio_weight_pct":pct,
                    "source_url":source_url or release_url,
                    "parser_version":f"{PARSER}:{tag}",
                })
            for period,items in sorted(by_period.items()):
                report_month=month_end(period)
                if (fund_id,report_month) in existing: continue
                if len(items)<10:
                    print("SKIP_SUSPICIOUS",fund["scheme_name"],period,"rows",len(items)); continue
                for start in range(0,len(items),BATCH):
                    sb.table("portfolio_snapshots").insert(items[start:start+BATCH]).execute()
                existing.add((fund_id,report_month))
                imported_rows+=len(items); imported_pairs+=1
                print("IMPORTED",fund["scheme_name"],period,"rows",len(items))
            matched_periods+=len(by_period)
        con.close()
    changes=sb.rpc("refresh_fund_holding_changes").execute().data
    print("RESULT",{"release":tag,"top100":len(funds),"matched":len(matched),
                   "unmatched":len(unmatched),"imported_fund_months":imported_pairs,
                   "rows_inserted":imported_rows,"cutoff":cutoff,
                   "holding_changes_refresh":changes})

if __name__=="__main__": main()
