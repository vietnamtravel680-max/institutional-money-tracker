"""Probe the November 2026 360 ONE workbook's parsed scheme names."""
import os
from portfolio.amcs import registry
from portfolio.base import session
from portfolio.__main__ import download, save, raw_path
from portfolio.parse import parse_file

def main():
    root=os.environ.get("UPSTREAM_DIR","/tmp/india-mf")
    os.chdir(root)
    mod=registry()["360one"]
    sess=session(getattr(mod,"IMPERSONATE",None))
    alt=session("chrome") if not getattr(mod,"IMPERSONATE",None) else None
    disclosures=list(mod.list_disclosures(sess))
    d=next((x for x in disclosures if x.period=="2026-11"),None)
    if not d: raise RuntimeError("No 360 ONE November 2026 workbook found.")
    print("FILE",d.filename,d.url)
    body=download(sess,d,alt); save(d,body)
    parser=getattr(mod,"parse",parse_file)
    rows=parser(raw_path(d),amc="360one",period="2026-11")
    counts={}
    for h in rows: counts[h.scheme]=counts.get(h.scheme,0)+1
    print("PARSED_ROWS",len(rows))
    print("SCHEME_COUNTS",sorted(counts.items()))
    print("SAMPLE_ROWS",[h.row() for h in rows[:5]])

if __name__=="__main__": main()
