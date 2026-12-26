"""Backfill official HDFC monthly holdings (Jan-Nov 2026) for the current ranked HDFC schemes."""
from __future__ import annotations
from datetime import date
import os
from urllib.parse import quote
import requests
from supabase import create_client
from import_hdfc_holdings import parse_workbook, FILES
from import_sbi_holdings import norm

SCHEMES = list(FILES.keys())
MONTHS = [
    ("2026-01-31","2026-02","31 January 2026",""),
    ("2026-02-28","2026-03","28 February 2026",""),
    ("2026-03-31","2026-04","31 March 2026",""),
    ("2026-04-30","2026-05","30 April 2026",""),
    ("2026-05-31","2026-06","31 May 2026",""),
    ("2026-06-30","2026-07","30 June 2026",""),
    ("2026-07-31","2026-08","31 July 2026",""),
    ("2026-08-31","2026-09","31 August 2026",""),
    ("2026-09-30","2026-10","30 September 2026","_0"),
    ("2026-10-31","2026-11","31 October 2026",""),
    ("2026-11-30","2026-12","30 November 2026","_0"),
]
# Exact VersionId values captured from HDFC's official monthly-portfolio page.
VERSION_IDS = {
"2026-04-30": ["dCdTLUQfuAzXRJ_UQ_iBLgL1M.jhGgFC","8zdwALFZJmToY4eypACeuaz2mlxlMVGz","zkg7k3DXMrUG3AuNLFQWEz.sjJSFkmAv","oJCBSQXi_R7S6HdSg1J2UWsI.Ni4AMyl","8gyoD9ZhdyrwRl.NEP_aEUZtJSr2BzCN","fSNwHgqoVNii8ZT1E7m1qZttH6yNaANe","t5muXVQQxD8rB86pVamzezjWEYgeHTSo"],
"2026-05-31": ["zzJTPb_z3VvHj22tnfaFpNufb7EnzZIq","L2AaiueUK8.1WK_5YEOzRp9NsZgChQDA","7ZDbd4k.eId67Se3Y165GJHl9o4V3Rjb","XjL6KNLqJH4CHYOh8CVVGgJo.MD2hrpN","LOxfbEtmtt0jI8pOzE4gmfu9NB0pq1l0","mkE.rQCDvAtjG9Sn1x2nBWHKD3dIae.1","B580DzF9jwd6HplfLk5QAnPr.PBLcsAp"],
"2026-06-30": ["dNGxZHA500PpLwYm1QJfcFMsmtj22YVH","zoFIEtKntSp2Json_hzpTw9o32nIvRKm","DhlOkbLApweWag6HBmUdDgTCSAz.rmDM","Evr6ooHi1R7eSfXFlAegnNHyMddRnfnT","cLvnpibdsw562VmtHCXbCN.myEU0Z3be","eLPEnS0qOzrFSZSAMuh2lP8ZXmtXEohO","IHMzoRCcrFTAjboyFFAIAu03KDjxMeir"],
"2026-07-31": ["qGbwIPAO1OmMpOznsfG8grwP3pkfrhIp","hTJepnpvXX_o3Sr.onWfLLB8P5XptkB4","Ol2D8VJME5AYZu3XW_nc1uEHTJjQ66Z7","WkO6y7RYbzAJBRmhJi3RFSVFBERAPyOR","if28_2YlNPJVQkzYhJE6KVDR2Jlx5HsF","GEtbSosOrn09KEKD0PkuvT1hTAGWe9hX","kafoJNYO6yXJ6qWm3dEfzRV_R8oIhoLU"],
"2026-08-31": ["crE6sBvKcDqaafpDw5F8o6Ir5c0Ck4iM","uiLQ6_fSvY8B0150fLIx39g50v9.1guo","obXuQoMxxo7y41UO0scwuNaeLOuZagBI","mNOrqENdNdv_6muD8lkz_PUQdRhQ8Vvc","07f3IINN5TNoeOHdjtm56WaCB0PMU5Jt","vHpg.aV7hWbylZms6xpTyCFMiJs07aH0","rBivI1DM2TnyYHgNh9ndsDrZ3yOw4Cet"],
"2026-09-30": ["YVxw5qcqyCa0puVN.yNi.8oZdOQU.HPA","hZBquZwtxT0gkdhzSD680e07SLaMm4ny","7VM0yM_0x1.Sgjn.kPBd0GNTVJzokyH3","s4mzUxPPT0726Z8815Zvzky.E08IJk30","0R2_ER53NRRWPcwXn8zOatuw6CENNpPB","eZaw2.3sHYcTIh_RDd5w0HaUcW3rcfCx","F1r5kX7O8snF2is.3s.BNTs.atitTYiX"],
"2026-10-31": ["2isvLQ0OGD6ffEv9TzZyRs9rV6vLxzia","u0YgNGc9SdDmY.ayklwtHUQd2GOrWdp3","A8WfOHeripIREvdD_JZR6jprT6QJoP1F","UcMFjioyI1FDp.8t.Jnp3uCDGO56363h","V6nq2Jhs7W0LD9QRx78IFOY3y8CvtM2z","wpU0AxFvihPvVc3PHbsxtuIHuHYpIPs.","v1e.7sQq_Q2w7xyG._fgsXSISXtg81CQ"],
"2026-11-30": ["s1ApH8OBVF4LwYI2.MaTGpkiyc1jmuOL","OpbPrKm0L08C5oQW55TJ2NkfODnlXdKn","I6YQTisTyHOGyQ36yx4ffTW0ppv4qql9","2JU5JAode9EkbVyx3ZNkl6gBWCPdFTOc","XFlkDeO7nn6bPMcj2QV1zYpEleyhfVx.","VDVw7gP2jkg7.z5Vh71AngKOp81hgcmq","3RTkRvWh0mnQ9AhroUL7bywv7byPIms0"],
}
HEADERS = {"User-Agent":"InstitutionalMoneyTracker/1.0 (public portfolio disclosure ingestion)"}

def source_url(report_month, folder, day_label, suffix, scheme, idx):
    filename = f"Monthly HDFC {scheme} - {day_label}{suffix}.xlsx"
    url = "https://files.hdfcfund.com/s3fs-public/" + folder + "/" + quote(filename, safe="")
    versions = VERSION_IDS.get(report_month)
    if versions:
        url += "?VersionId=" + versions[idx]
    return url

def main():
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    funds = (sb.table("funds").select("id,scheme_name,scheme_code")
             .eq("is_in_top_100", True).eq("plan", "Direct Plan").execute().data or [])
    by_name = {}
    for f in funds:
        by_name.setdefault(norm(f["scheme_name"]), []).append(f)
    matches = {}
    for scheme in SCHEMES:
        found = by_name.get(norm(scheme), [])
        if len(found) != 1:
            raise RuntimeError(f"Expected one current ranked HDFC scheme for {scheme}, found {len(found)}")
        matches[scheme] = found[0]

    # Validate and parse all 77 official files before changing the database.
    prepared = []
    for report_month, folder, day_label, suffix in MONTHS:
        for idx, scheme in enumerate(SCHEMES):
            url = source_url(report_month, folder, day_label, suffix, scheme, idx)
            response = requests.get(url, headers=HEADERS, timeout=120)
            print("SOURCE:", report_month, scheme, response.status_code, len(response.content), url)
            response.raise_for_status()
            holdings = parse_workbook(response.content)
            prepared.append((report_month, scheme, url, matches[scheme], holdings))

    total_rows = 0
    for report_month, scheme, url, fund, holdings in prepared:
        rows = [{
            "fund_id": fund["id"],
            "report_month": report_month,
            **holding,
            "source_url": url,
            "parser_version": "hdfc-xlsx-v1",
        } for holding in holdings]
        sb.table("portfolio_snapshots").delete().eq("fund_id", fund["id"]).eq("report_month", report_month).execute()
        for offset in range(0, len(rows), 500):
            sb.table("portfolio_snapshots").insert(rows[offset:offset+500]).execute()
        total_rows += len(rows)
        print("IMPORTED:", report_month, scheme, "rows:", len(rows))
    print("BACKFILL_RESULT:", {"months": len(MONTHS), "schemes": len(SCHEMES), "holding_rows": total_rows})
    changes = sb.rpc("refresh_fund_holding_changes").execute()
    print("HOLDING_CHANGES_REFRESHED:", changes.data)

if __name__ == "__main__":
    main()
