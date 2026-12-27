"""Fetch and parse only the 360 ONE / Bandhan disclosures needed by current Top100 funds."""
from __future__ import annotations
import csv, os, time, hashlib
from collections import defaultdict
from difflib import SequenceMatcher
from portfolio.amcs import registry
from portfolio.base import session, month_end, Disclosure, parse_period
from portfolio.parse import FIELDS, parse_file
from portfolio.__main__ import dedupe, raw_path, download, save

TARGETS={
 "360one": ["360oneflexicapfund","360onefocusedfund"],
 "bandhan": ["bandhanlargemidcapfund","bandhansmallcapfund"],
 "hsbc": ["hsbclargeandmidcapfund","hsbcmidcapfund"],
}
SINCE={"360one":"2023-12","bandhan":"2023-12","hsbc":"2023-12"}
UNTIL="2026-11"
MANIFEST_FIELDS=["period","filename","url","scheme","sha256","size","fetched"]

def norm(s):
    import re
    s=(s or "").lower()
    s=re.sub(r"\([^)]*\)"," ",s)
    s=re.sub(r"\b(direct|regular|growth|option|plan|idcw|dividend|payout|reinvestment|bonus|and|formerly|erstwhile|the|portfolio|monthly|half|yearly|as|on)\b"," ",s)
    return re.sub(r"[^a-z0-9]+","",s)

def main():
    os.chdir(os.environ.get("UPSTREAM_DIR","/tmp/india-mf"))
    mods=registry()
    for slug, tokens in TARGETS.items():
        mod=mods[slug]
        sess=session(getattr(mod,"IMPERSONATE",None))
        alt=session("chrome") if not getattr(mod,"IMPERSONATE",None) else None
        if slug=="bandhan":
            # One CMS request covers detailed per-scheme files from legacy and current periods.
            posts=mod._posts(sess,"scheme-portfolios")
            print("BANDHAN_CMS_POSTS",len(posts))
            disclosures=[]
            for post in posts:
                title=post.get("title") or ""
                if not title.lower().startswith("monthly and half"):
                    continue
                for file in post.get("acf_fields",{}).get("disclosure_files") or []:
                    link=file.get("document_link")
                    if not link or not link.get("url"):
                        continue
                    name=file.get("document_name") or ""
                    filename=link.get("filename") or ""
                    period=parse_period(name) or parse_period(filename) or parse_period(title)
                    if not period or not (SINCE[slug] <= period <= UNTIL):
                        continue
                    disclosures.append(Disclosure(amc=slug,period=period,url=link["url"],scheme=title+" "+name))
            eligible=disclosures
            selected=[d for d in eligible if any(t in norm(d.scheme+" "+d.filename) for t in tokens)]
        elif slug=="hsbc":
            disclosures=list(mod.list_disclosures(sess))
            # HSBC's official information library also publishes a consolidated
            # monthly Fund Dashboard workbook. Its October 2026 file covers all
            # scheme sheets and fills the one month absent from the adapter's
            # per-scheme portfolio links for HSBC Large & Mid Cap.
            disclosures.append(Disclosure(
                amc=slug,
                period="2026-10",
                url="https://www.assetmanagement.hsbc.co.in/-/media/Files/attachments/india/mutual-funds/fund-dashboard/fund-dashboard-october-2026.xlsx",
                filename="fund-dashboard-october-2026.xlsx",
                scheme="",
            ))
            eligible=[d for d in disclosures if SINCE[slug] <= d.period <= UNTIL]
            # Include monthly consolidated files and scheme-specific files for target funds.
            selected=[d for d in eligible if not d.scheme or any(t in norm(d.scheme+" "+d.filename) for t in tokens)]
        else:
            disclosures=list(mod.list_disclosures(sess))
            eligible=[d for d in disclosures if SINCE[slug] <= d.period <= UNTIL]
            # 360 ONE publishes one consolidated workbook per month.
            selected=eligible
        print("DISCLOSURES",slug,"all",len(disclosures),"eligible",len(eligible),"selected",len(selected))
        if not selected:
            print("NO_TARGET_DISCLOSURES",slug,"sample",[(d.period,d.filename,d.scheme) for d in eligible[:5]])
            continue
        manifest_rows=[]
        by_period=defaultdict(list)
        parser=getattr(mod,"parse",parse_file)
        downloaded=0; parsed_total=0
        for idx,d in enumerate(sorted(selected,key=lambda x:(x.period,x.filename)),1):
            try:
                body=download(sess,d,alt)
                save(d,body)
                downloaded+=1
                path=raw_path(d)
                parsed=parser(path,amc=slug,period=d.period)
                for holding in parsed:
                    holding.as_on=holding.as_on or month_end(d.period).isoformat()
                by_period[d.period].extend(parsed)
                parsed_total+=len(parsed)
                manifest_rows.append({
                    "period":d.period,"filename":d.filename,"url":d.url,
                    "scheme":d.scheme,"sha256":hashlib.sha256(body).hexdigest(),
                    "size":len(body),"fetched":time.strftime("%Y-%m-%d"),
                })
                if idx%10==0: print("PROGRESS",slug,idx,"/",len(selected),"downloaded",downloaded,"parsed_rows",parsed_total)
                time.sleep(0.12)
            except Exception as exc:
                print("FILE_FAILED",slug,d.period,d.filename,str(exc)[:180])
        outdir=os.path.join("portfolio","holdings",slug)
        os.makedirs(outdir,exist_ok=True)
        for period,parsed in sorted(by_period.items()):
            rows=dedupe(parsed,period)
            if slug=="hsbc" and period=="2026-10":
                print("HSBC_OCT_SCHEME_SHEET_MAP",sorted({
                    (h.scheme,h.sheet) for h in rows
                }))
            with open(os.path.join(outdir,period+".csv"),"w",newline="",encoding="utf-8") as fh:
                w=csv.writer(fh,lineterminator="\n")
                w.writerow(FIELDS)
                w.writerows(h.row() for h in rows)
            print("PARSED_MONTH",slug,period,"rows",len(rows),"schemes",len({h.scheme for h in rows}))
        mdir=os.path.join("portfolio","manifest")
        os.makedirs(mdir,exist_ok=True)
        with open(os.path.join(mdir,slug+".csv"),"w",newline="",encoding="utf-8") as fh:
            w=csv.DictWriter(fh,fieldnames=MANIFEST_FIELDS,lineterminator="\n")
            w.writeheader(); w.writerows(manifest_rows)
        print("AMC_RESULT",slug,{"selected_files":len(selected),"downloaded":downloaded,
                                  "parsed_rows":parsed_total,"months":len(by_period),
                                  "output_files":sum(1 for _ in os.scandir(outdir))})

if __name__=="__main__": main()
