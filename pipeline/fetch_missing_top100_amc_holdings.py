"""Fetch official AMC disclosures only for fund/month gaps in the live Top 100."""
from __future__ import annotations

import csv
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
from collections import defaultdict
from datetime import date

from supabase import create_client
from portfolio.amcs import registry
from portfolio.base import session, month_end, Disclosure
from portfolio.parse import FIELDS, parse_file
from portfolio.__main__ import dedupe, raw_path, download, save

MANIFEST_FIELDS = ["period", "filename", "url", "scheme", "sha256", "size", "fetched"]
PARSER = "amc-official-adapter-gap-backfill-v1"

SCHEME_ALIASES = {
    "360onefocusedfund": ["360 ONE Focused Equity Fund", "IIFL Focused Equity Fund"],
    "axisfocusedfund": ["Axis Focused 25 Fund"],
    "axislargemidcapfund": ["Axis Growth Opportunities Fund"],
    "axislargecapfund": ["Axis Bluechip Fund"],
    "bandhanlargemidcapfund": ["Bandhan Core Equity Fund", "IDFC Core Equity Fund"],
    "canararobecolargemidcapfund": ["Canara Robeco Emerging Equities", "Canara Robeco Emerging Equities Fund"],
    "canararobecolargecapfund": ["Canara Robeco Bluechip Equity Fund"],
    "hdfcfocusedfund": ["HDFC Focused 30 Fund"],
    "hdfcmidcapfund": ["HDFC Mid-Cap Opportunities Fund"],
    "hdfcvaluefund": ["HDFC Capital Builder Value Fund"],
    "iciciprudentialfocusedfund": ["ICICI Prudential Focused Equity Fund"],
    "invescoindiafocusedfund": ["Invesco India Focused 20 Equity Fund"],
    "invescoindialargemidcapfund": ["Invesco India Growth Opportunities Fund", "Invesco India Largecap & Midcap Fund"],
    "kotakfocusedfund": ["Kotak Focused Equity Fund"],
    "kotaklargemidcapfund": ["Kotak Equity Opportunities Fund"],
    "kotakmidcapfund": ["Kotak Emerging Equity Fund"],
    "miraeassetlargemidcapfund": ["Mirae Asset Emerging Bluechip Fund"],
    "motilaloswalflexicapfund": ["Motilal Oswal Multicap 35 Fund"],
    "nipponindiagrowthmidcapfund": ["Nippon India Growth Fund", "Reliance Growth Fund"],
    "nipponindiamidcapfund": ["Nippon India Growth Fund", "Reliance Growth Fund"],
    "nipponindiamulticapfund": ["Reliance Multi Cap Fund"],
    "pgimindiamidcapfund": ["PGIM India Midcap Opportunities Fund"],
    "sbifocusedfund": ["SBI Focused Equity Fund", "SBI Emerging Business Fund", "SBI Emerging Businesses Fund"],
}


def norm(value):
    value = (value or "").lower()
    value = re.sub(r"\([^)]*\)", " ", value)
    value = re.sub(
        r"\b(direct|regular|growth|option|plan|idcw|dividend|payout|reinvestment|bonus|and|formerly|erstwhile|the|monthly|portfolio)\b",
        " ", value,
    )
    return re.sub(r"[^a-z0-9]+", "", value)


def missing_funds_and_periods(client):
    funds = client.rpc("get_holdings_import_funds").execute().data or []
    periods = client.rpc("get_top100_holdings_periods").execute().data or []
    missing_by_code = defaultdict(set)
    for item in periods:
        report_month = str(item["report_month"])
        rows = client.rpc(
            "get_top100_funds_missing_holdings",
            {"p_report_month": report_month},
        ).execute().data or []
        for row in rows:
            missing_by_code[str(row["scheme_code"])].add(report_month[:7])

    fund_ids = [f["id"] for f in funds]
    amc_by_id = {}
    for start in range(0, len(fund_ids), 100):
        page = client.table("funds").select("id,amc_name").in_(
            "id", fund_ids[start:start + 100]
        ).execute().data or []
        amc_by_id.update({x["id"]: x.get("amc_name") or "" for x in page})

    targets = []
    for fund in funds:
        code = str(fund["scheme_code"])
        if code not in missing_by_code:
            continue
        item = dict(fund)
        item["amc_name"] = amc_by_id.get(fund["id"], "")
        item["missing_periods"] = sorted(missing_by_code[code])
        targets.append(item)
    return targets


def main():
    client = create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_ROLE_KEY"],
    )
    targets = missing_funds_and_periods(client)
    if not targets:
        print("NO_HISTORICAL_TOP100_GAPS")
        return

    mods = registry()
    modules_by_amc = {norm(getattr(mod, "AMC", "")): (slug, mod) for slug, mod in mods.items()}
    grouped = defaultdict(list)
    unmapped = []
    for fund in targets:
        found = modules_by_amc.get(norm(fund["amc_name"]))
        if not found:
            unmapped.append((fund["scheme_name"], fund["amc_name"]))
            continue
        slug, mod = found
        grouped[slug].append(fund)

    print("HISTORICAL_GAP_TARGETS", len(targets), "AMC_ADAPTERS", len(grouped))
    print("UNMAPPED_AMC", unmapped)

    upstream_dir = os.environ.get("UPSTREAM_DIR", "/tmp/india-mf")
    os.chdir(upstream_dir)
    cutoff = min((p for f in targets for p in f["missing_periods"]), default="2023-12")
    until = max((p for f in targets for p in f["missing_periods"]), default=date.today().strftime("%Y-%m"))

    for slug, funds in sorted(grouped.items()):
        mod = mods[slug]
        tokens_by_fund = {}
        for fund in funds:
            name_token = norm(fund["scheme_name"])
            tokens_by_fund[fund["id"]] = {
                name_token,
                *(norm(alias) for alias in SCHEME_ALIASES.get(name_token, [])),
            }
        needed_periods = {p for f in funds for p in f["missing_periods"]}
        sess = session(getattr(mod, "IMPERSONATE", None))
        alt = session("chrome") if not getattr(mod, "IMPERSONATE", None) else None

        manifest_path = os.path.join(upstream_dir, "portfolio", "manifest", slug + ".csv")
        disclosures = []
        if os.path.exists(manifest_path):
            with open(manifest_path, newline="", encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    period = (row.get("period") or "").strip()
                    url = (row.get("url") or "").strip()
                    if period in needed_periods and url:
                        filename = (row.get("filename") or "").strip() or os.path.basename(url.split("?", 1)[0])
                        disclosures.append(Disclosure(
                            amc=slug, period=period, url=url, filename=filename,
                            scheme=(row.get("scheme") or "").strip(),
                        ))

        def is_category_file(disclosure):
            descriptor = norm((getattr(disclosure, "scheme", "") or "") + " " + (getattr(disclosure, "filename", "") or ""))
            return (
                (slug == "hdfc" and "equity" in descriptor and "debt" not in descriptor and "fmp" not in descriptor)
                or (slug == "canararobeco" and ("equity" in descriptor or "equities" in descriptor) and "debt" not in descriptor)
                or (slug == "sbi" and "equitydebt" in descriptor)
                # Bandhan's consolidated equity/hybrid files can contain several schemes.
                or (slug == "bandhan" and ("equity" in descriptor or "hybrid" in descriptor))
            )

        def covers_fund(disclosure, fund):
            scheme = (getattr(disclosure, "scheme", "") or "").strip()
            if not scheme or is_category_file(disclosure) or slug == "boi":
                return True
            descriptor = norm(
                scheme + " " + (getattr(disclosure, "filename", "") or "")
                + " " + (getattr(disclosure, "url", "") or "")
            )
            return any(token and token in descriptor for token in tokens_by_fund[fund["id"]])

        def covered_pairs(items):
            return {
                (fund["id"], period)
                for fund in funds
                for period in fund["missing_periods"]
                if any(d.period == period and covers_fund(d, fund) for d in items)
            }

        # Use the committed source manifest first. If it lacks a specific
        # fund/month, ask the AMC's live adapter only for those uncovered gaps.
        uncovered_pairs = {
            (fund["id"], period)
            for fund in funds
            for period in fund["missing_periods"]
        } - covered_pairs(disclosures)

        force_live = slug in {"bandhan", "boi", "kotak"}
        if uncovered_pairs or force_live:
            try:
                live_periods = (
                    {period for fund in funds for period in fund["missing_periods"]}
                    if force_live else {period for _, period in uncovered_pairs}
                )
                live = [d for d in mod.list_disclosures(sess) if d.period in live_periods]
                if slug in {"bandhan", "boi", "kotak"}:
                    # These adapters expose archive entries not fully represented
                    # in the committed manifest; parse all files for missing months.
                    disclosures.extend(live)
                else:
                    disclosures.extend(
                        d for d in live
                        if any(d.period == period and covers_fund(d, fund)
                               for fund in funds for period in fund["missing_periods"])
                    )
                print("AMC_LIVE_FALLBACK", slug, "files", len(live), "periods", len(live_periods))
            except Exception as exc:
                print("AMC_DISCOVERY_FAILED", slug, str(exc)[:300])

        eligible = [
            d for d in disclosures
            if d.period in needed_periods and cutoff <= d.period <= until
        ]
        selected = [
            d for d in eligible
            if any(d.period == period and covers_fund(d, fund)
                   for fund in funds for period in fund["missing_periods"])
        ]

        # Keep one download per source URL and reporting period.
        seen = set()
        selected = [
            d for d in sorted(selected, key=lambda x: (x.period, getattr(x, "filename", "") or ""))
            if not (getattr(d, "url", ""), d.period) in seen
            and not seen.add((getattr(d, "url", ""), d.period))
        ]
        print(
            "AMC_DISCLOSURES", slug,
            "funds", len(funds),
            "missing_months", len(needed_periods),
            "available_files", len(eligible),
            "selected_files", len(selected),
        )
        if not selected:
            continue

        by_period = defaultdict(list)
        manifest_rows = []
        parser = getattr(mod, "parse", parse_file)

        def fetch_and_parse(disclosure):
            local_session = session(getattr(mod, "IMPERSONATE", None))
            local_alt = session("chrome")
            headers = dict(getattr(disclosure, "headers", None) or {})
            if slug == "invesco":
                site = "https://www.invescomutualfund.com/"
                headers.setdefault("Referer", site)
                headers.setdefault("Origin", site.rstrip("/"))
                # Warm the AMC site first so document-host cookies are available.
                for client_session in (local_session, local_alt):
                    try:
                        client_session.get(site, timeout=30)
                    except Exception:
                        pass
            response = local_session.request(
                disclosure.method, disclosure.url,
                headers=headers, data=disclosure.data, timeout=45,
            )
            if response.status_code == 403:
                response = local_alt.request(
                    disclosure.method, disclosure.url,
                    headers=headers, data=disclosure.data, timeout=45,
                )
            response.raise_for_status()
            body = response.content
            follow = getattr(mod, "follow", None)
            if follow:
                body = follow(local_session, disclosure, body)
            if len(body) < 512 or (body.lstrip()[:1] == b"<" and b"<html" in body[:2048].lower()):
                raise ValueError(f"not a spreadsheet ({len(body)} bytes)")
            save(disclosure, body)
            parsed = parser(raw_path(disclosure), amc=slug, period=disclosure.period)
            for holding in parsed:
                holding.as_on = holding.as_on or month_end(disclosure.period).isoformat()
            return disclosure, body, parsed

        downloaded = 0
        failed = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(fetch_and_parse, d): d for d in selected}
            for idx, future in enumerate(as_completed(futures), 1):
                disclosure = futures[future]
                try:
                    disclosure, body, parsed = future.result()
                    by_period[disclosure.period].extend(parsed)
                    downloaded += 1
                    manifest_rows.append({
                        "period": disclosure.period,
                        "filename": getattr(disclosure, "filename", "") or os.path.basename(disclosure.url.split("?", 1)[0]),
                        "url": disclosure.url,
                        "scheme": getattr(disclosure, "scheme", "") or "",
                        "sha256": hashlib.sha256(body).hexdigest(),
                        "size": len(body),
                        "fetched": time.strftime("%Y-%m-%d"),
                    })
                except Exception as exc:
                    failed += 1
                    print("AMC_FILE_FAILED", slug, disclosure.period, getattr(disclosure, "filename", ""), str(exc)[:220])
                if idx % 10 == 0 or idx == len(selected):
                    print("AMC_PROGRESS", slug, idx, "/", len(selected), "downloaded", downloaded, "failed", failed)

        outdir = os.path.join("portfolio", "holdings", slug)
        os.makedirs(outdir, exist_ok=True)
        for period, parsed in sorted(by_period.items()):
            rows = dedupe(parsed, period)
            with open(os.path.join(outdir, period + ".csv"), "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh, lineterminator="\n")
                writer.writerow(FIELDS)
                writer.writerows(h.row() for h in rows)
            print("AMC_PARSED_PERIOD", slug, period, "rows", len(rows), "schemes", len({h.scheme for h in rows}))

        manifest_dir = os.path.join("portfolio", "manifest")
        os.makedirs(manifest_dir, exist_ok=True)
        with open(os.path.join(manifest_dir, slug + ".csv"), "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(manifest_rows)

        print("AMC_FETCH_RESULT", slug, {
            "funds": len(funds), "selected_files": len(selected),
            "downloaded": downloaded, "failed": failed,
            "periods_parsed": len(by_period),
            "rows_parsed": sum(len(v) for v in by_period.values()),
        })


if __name__ == "__main__":
    main()
