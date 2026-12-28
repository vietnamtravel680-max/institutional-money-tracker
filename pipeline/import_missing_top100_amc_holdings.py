"""Import only missing Top 100 fund/month pairs parsed from official AMC adapters."""
from __future__ import annotations

import csv
import os
import re
import time
from collections import defaultdict
from difflib import SequenceMatcher

from supabase import create_client
from portfolio.amcs import registry

BATCH = 500
PARSER = "amc-official-adapter-gap-backfill-v18"
# [historical-backfill] rerun remaining AMC gaps using locked dependencies and month-specific scheme matching

SCHEME_ALIASES = {
    "360onefocusedfund": ["360 ONE Focused Equity Fund", "IIFL Focused Equity Fund"],
    "axisfocusedfund": ["Axis Focused 25 Fund"],
    "axislargemidcapfund": ["Axis Growth Opportunities Fund"],
    "axislargecapfund": ["Axis Bluechip Fund"],
    "bandhanlargemidcapfund": ["Bandhan Core Equity Fund", "IDFC Core Equity Fund"],
    "bandhansmallcapfund": ["Bandhan Emerging Businesses Fund", "IDFC Emerging Businesses Fund"],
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


def missing_pairs(client):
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
            missing_by_code[str(row["scheme_code"])].add(report_month)

    ids = [f["id"] for f in funds]
    meta = {}
    for start in range(0, len(ids), 100):
        page = client.table("funds").select("id,amc_name").in_(
            "id", ids[start:start + 100]
        ).execute().data or []
        meta.update({x["id"]: x.get("amc_name") or "" for x in page})

    out = []
    for fund in funds:
        code = str(fund["scheme_code"])
        if code in missing_by_code:
            item = dict(fund)
            item["amc_name"] = meta.get(fund["id"], "")
            item["missing_periods"] = missing_by_code[code]
            out.append(item)
    return out


def security_key(value):
    key = norm(value)
    for suffix in ("corporationlimited", "companylimited", "companyltd",
                   "corpltd", "coltd", "limited", "ltd",
                   "corporation", "corp", "company", "co"):
        if key.endswith(suffix):
            key = key[:-len(suffix)]
            break
    return key


def main():
    client = create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_ROLE_KEY"],
    )
    targets = missing_pairs(client)
    if not targets:
        print("NO_HISTORICAL_TOP100_GAPS_TO_IMPORT")
        return

    mods = registry()
    amc_lookup = {norm(getattr(mod, "AMC", "")): slug for slug, mod in mods.items()}
    target_by_slug = defaultdict(list)
    unmapped = []
    for fund in targets:
        slug = amc_lookup.get(norm(fund["amc_name"]))
        if not slug:
            unmapped.append((fund["scheme_name"], fund["amc_name"]))
            continue
        target_by_slug[slug].append(fund)

    upstream_dir = os.environ.get("UPSTREAM_DIR", "/tmp/india-mf")
    holdings_dir = os.path.join(upstream_dir, "portfolio", "holdings")
    manifest_dir = os.path.join(upstream_dir, "portfolio", "manifest")
    by_key = defaultdict(list)
    source_urls = {}
    manifest_schemes = {}
    urls_by_period = defaultdict(list)

    for slug in target_by_slug:
        hdir = os.path.join(holdings_dir, slug)
        if not os.path.isdir(hdir):
            print("NO_PARSED_AMC_DIRECTORY", slug)
            continue
        mpath = os.path.join(manifest_dir, slug + ".csv")
        if os.path.exists(mpath):
            with open(mpath, newline="", encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    period = (row.get("period") or "").strip()
                    filename = (row.get("filename") or "").strip()
                    key = (slug, period, filename)
                    source_urls[key] = row.get("url")
                    manifest_schemes[key] = row.get("scheme") or ""
                    if row.get("url"):
                        urls_by_period[(slug, period)].append(row.get("url"))

        for filename in os.listdir(hdir):
            if not filename.endswith(".csv"):
                continue
            period = filename[:-4]
            with open(os.path.join(hdir, filename), newline="", encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    source = os.path.basename((row.get("source") or "").split("!", 1)[0])
                    manifest_scheme = manifest_schemes.get((slug, period, source), "")
                    # Some AMC parsers do not extract the scheme title from the
                    # workbook. The official manifest's scheme label is a valid
                    # additional key for every row originating from that file.
                    keys = {norm(row.get(field) or "") for field in ("scheme", "sheet", "source")}
                    if manifest_scheme:
                        keys.add(norm(manifest_scheme))
                    for key in keys:
                        if key:
                            by_key[(slug, period, key)].append(row)

    existing = set()
    offset = 0
    while True:
        page = client.table("portfolio_snapshots").select("fund_id,report_month").range(
            offset, offset + 999
        ).execute().data or []
        existing.update((x["fund_id"], x["report_month"]) for x in page)
        if len(page) < 1000:
            break
        offset += 1000

    inserted_rows = 0
    inserted_pairs = 0
    security_lookup = None

    def load_security_lookup():
        lookup = defaultdict(set)
        offset = 0
        while True:
            page = (
                client.table("securities")
                .select("isin,security_name,issuer_name")
                .eq("instrument_type", "EQUITY")
                .range(offset, offset + 999)
                .execute().data or []
            )
            if not page:
                break
            for security in page:
                isin = str(security.get("isin") or "").strip().upper()
                if not isin:
                    continue
                for label in (security.get("security_name"), security.get("issuer_name")):
                    key = security_key(label or "")
                    if key:
                        lookup[key].add(isin)
            if len(page) < 1000:
                break
            offset += 1000
        return lookup
    unmatched = []
    no_source = []
    for slug, funds in sorted(target_by_slug.items()):
        for fund in funds:
            fund_name = norm(fund["scheme_name"])
            name_tokens = {fund_name}
            name_tokens.update(norm(alias) for alias in SCHEME_ALIASES.get(fund_name, []))

            for report_month in sorted(fund["missing_periods"]):
                if (fund["id"], report_month) in existing:
                    continue
                period = report_month[:7]
                # Match against keys present in this exact reporting month.
                # Scheme labels often change over time; a global key set can
                # select a later name and then return zero rows for earlier months.
                available_keys = {
                    key[2] for key in by_key
                    if key[0] == slug and key[1] == period
                }
                exact_keys = [
                    key for key in available_keys
                    if any(key == token or (len(key) >= len(token) and token in key) for token in name_tokens)
                ]
                best_score = 1.0 if exact_keys else 0.0
                best_keys = exact_keys
                if not best_keys:
                    fuzzy = sorted(
                        ((max(SequenceMatcher(None, token, key).ratio() for token in name_tokens), key)
                         for key in available_keys),
                        reverse=True,
                    )
                    if fuzzy and fuzzy[0][0] >= 0.97 and (
                        len(fuzzy) == 1 or fuzzy[0][0] - fuzzy[1][0] >= 0.04
                    ):
                        best_score, best_key = fuzzy[0]
                        best_keys = [best_key]
                # Exact/contained names are preferred. Fuzzy matches are accepted only
                # at near-exact similarity with a clear lead, preventing sibling-fund mixups.
                if not best_keys:
                    unmatched.append((fund["scheme_name"], slug, period, sorted(available_keys)[:30]))
                    continue
                if len(best_keys) > 3:
                    unmatched.append((fund["scheme_name"], slug, period, best_keys[:10]))
                    continue

                raw_rows = []
                for key in best_keys:
                    raw_rows.extend(by_key.get((slug, period, key), []))
                dedup = {}
                for row in raw_rows:
                    name = (row.get("name") or "").strip()
                    isin = (row.get("isin") or "").strip().upper() or None
                    if not name:
                        continue
                    dedup[(isin or "", name)] = row
                clean = list(dedup.values())
                # Some legitimate funds-of-funds disclose only one or a few ETF
                # positions. Reject empty matches, not small but valid portfolios.
                if not clean:
                    no_source.append((fund["scheme_name"], report_month, 0))
                    continue

                out = []
                for row in clean:
                    source = os.path.basename((row.get("source") or "").split("!", 1)[0])
                    url = source_urls.get((slug, period, source))
                    if not url:
                        matches = urls_by_period.get((slug, period), [])
                        url = matches[0] if len(matches) == 1 else None
                    name = (row.get("name") or "").strip()
                    isin = (row.get("isin") or "").strip().upper() or None
                    if not isin and source.lower().endswith((".pdf", ".txt")):
                        if security_lookup is None:
                            security_lookup = load_security_lookup()
                        matches = security_lookup.get(security_key(name), set())
                        if len(matches) != 1:
                            continue
                        isin = next(iter(matches))
                    quantity = row.get("quantity")
                    market_value = row.get("market_value_lakh")
                    weight = row.get("pct_nav")
                    out.append({
                        "fund_id": fund["id"],
                        "report_month": report_month,
                        "isin": isin,
                        "security_name_raw": (row.get("name") or "").strip(),
                        "quantity": float(quantity) if quantity not in (None, "") else None,
                        "market_value_inr": float(market_value) * 100000 if market_value not in (None, "") else None,
                        "portfolio_weight_pct": float(weight) if weight not in (None, "") else None,
                        "source_url": url,
                        "parser_version": PARSER,
                    })

                inserted_for_pair = 0
                for start in range(0, len(out), BATCH):
                    inserted = client.rpc(
                        "insert_portfolio_snapshots_batch",
                        {"p_rows": out[start:start + BATCH]},
                    ).execute().data
                    inserted_for_pair += int(inserted or 0)
                if inserted_for_pair:
                    inserted_rows += inserted_for_pair
                    inserted_pairs += 1
                    existing.add((fund["id"], report_month))
                    print("IMPORTED_GAP", fund["scheme_name"], report_month,
                          "rows", inserted_for_pair, "match_score", round(best_score, 3))

    print("UNMAPPED_AMC_OR_SCHEME", unmapped)
    print("UNMATCHED_SCHEME_KEYS", unmatched)
    print("NO_SOURCE_ROWS", no_source[:100])
    def refresh_rpc(name):
        for attempt in range(2):
            try:
                return client.rpc(name).execute().data
            except Exception as exc:
                print("REFRESH_RPC_WARNING", name, "attempt", attempt + 1, str(exc)[:300])
                if attempt == 0:
                    time.sleep(3)
        return None

    if inserted_rows:
        changes = refresh_rpc("refresh_fund_holding_changes")
        health = refresh_rpc("refresh_data_health_summary_cache")
    else:
        changes = 0
        health = 0
        print("REFRESH_SKIPPED_NO_INSERTS")
    print("HISTORICAL_BACKFILL_RESULT", {
        "target_fund_count": len(targets),
        "amc_count": len(target_by_slug),
        "fund_months_inserted": inserted_pairs,
        "rows_inserted": inserted_rows,
        "unmapped": len(unmapped),
        "unmatched": len(unmatched),
        "no_source_pairs": len(no_source),
        "holding_changes_refresh": changes,
        "data_health_rows_refreshed": health,
    })


if __name__ == "__main__":
    main()
