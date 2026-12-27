"""Check if any tracked 360 ONE, Bandhan or HSBC fund lacks latest-month holdings."""
from __future__ import annotations
import os
import re
from supabase import create_client

def norm(value):
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())

def main():
    url=os.environ["SUPABASE_URL"]
    key=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    client=create_client(url,key)
    force=os.environ.get("FORCE_FALLBACK","").lower() in {"1","true","yes"}
    funds=client.rpc("get_holdings_import_funds").execute().data or []
    targets=[f for f in funds if any(t in norm(f.get("scheme_name")) for t in ("360one","bandhan","hsbc"))]
    if not targets:
        print("FALLBACK_PREFLIGHT no tracked 360 ONE/Bandhan/HSBC funds.")
        needed=False
        latest=None
        missing=[]
    else:
        latest_rows=(client.table("portfolio_snapshots")
            .select("report_month")
            .order("report_month",desc=True)
            .limit(1)
            .execute().data or [])
        latest=latest_rows[0]["report_month"] if latest_rows else None
        if not latest:
            missing=targets
        else:
            target_ids=[f["id"] for f in targets]
            present_rows=(client.table("portfolio_snapshots")
                .select("fund_id")
                .eq("report_month",latest)
                .in_("fund_id",target_ids)
                .execute().data or [])
            present={x["fund_id"] for x in present_rows}
            missing=[f for f in targets if f["id"] not in present]
        needed=bool(missing) or force
        print("FALLBACK_PREFLIGHT",{
            "latest_report_month":latest,
            "tracked_target_funds":len(targets),
            "covered_target_funds":len(targets)-len(missing),
            "missing_target_funds":[f.get("scheme_name") for f in missing],
            "force":force,
            "fallback_required":needed,
        })
    output=os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output,"a",encoding="utf-8") as f:
            f.write(f"needed={'true' if needed else 'false'}\n")
            f.write(f"latest_month={latest or ''}\n")
            f.write(f"missing_count={len(missing)}\n")
    if not needed:
        print("Fallback skipped: all tracked fallback-AMC funds have latest-month holdings.")

if __name__=="__main__":
    main()
