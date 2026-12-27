"""Check whether tracked fallback-AMC funds lack either of the latest two portfolio snapshots."""
from __future__ import annotations
import os
import re
from supabase import create_client

def norm(value):
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())

def latest_periods(client, count=2):
    """Read only enough ordered rows to discover the two latest distinct report months."""
    months=set()
    offset=0
    while len(months)<count:
        page=(client.table("portfolio_snapshots")
            .select("report_month")
            .order("report_month",desc=True)
            .range(offset,offset+999)
            .execute().data or [])
        months.update(x["report_month"] for x in page if x.get("report_month"))
        if len(page)<1000:
            break
        offset+=1000
    return sorted(months,reverse=True)[:count]

def main():
    client=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    force=os.environ.get("FORCE_FALLBACK","").lower() in {"1","true","yes"}
    funds=client.rpc("get_holdings_import_funds").execute().data or []
    targets=[f for f in funds if any(t in norm(f.get("scheme_name")) for t in ("360one","bandhan","hsbc"))]
    periods=latest_periods(client,2)
    missing_pairs=[]
    if targets and periods:
        target_ids=[f["id"] for f in targets]
        by_id={f["id"]:f.get("scheme_name") for f in targets}
        for period in periods:
            present_rows=(client.table("portfolio_snapshots")
                .select("fund_id")
                .eq("report_month",period)
                .in_("fund_id",target_ids)
                .execute().data or [])
            present={x["fund_id"] for x in present_rows}
            missing_pairs.extend(
                {"scheme_name":by_id[fid],"report_month":period}
                for fid in target_ids if fid not in present
            )
    needed=bool(missing_pairs) or force
    print("FALLBACK_PREFLIGHT",{
        "latest_two_report_months":periods,
        "tracked_target_funds":len(targets),
        "missing_fund_month_pairs":missing_pairs,
        "missing_pair_count":len(missing_pairs),
        "force":force,
        "fallback_required":needed,
    })
    output=os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output,"a",encoding="utf-8") as f:
            f.write(f"needed={'true' if needed else 'false'}\n")
            f.write(f"latest_month={periods[0] if periods else ''}\n")
            f.write(f"missing_count={len(missing_pairs)}\n")
    if not needed:
        print("Fallback skipped: all tracked fallback-AMC funds have both latest portfolio months.")

if __name__=="__main__":
    main()
