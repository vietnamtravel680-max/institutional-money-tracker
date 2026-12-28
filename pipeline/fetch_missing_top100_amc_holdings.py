"""Fetch official AMC disclosures only for fund/month gaps in the live Top 100."""
from __future__ import annotations

import csv
import hashlib
import html as html_lib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
from collections import defaultdict
from datetime import date
from urllib.parse import urljoin, urlparse

from supabase import create_client
from portfolio.amcs import registry
from portfolio.base import session, month_end, parse_date, Disclosure
from portfolio.parse import FIELDS, Holding, parse_file
from portfolio.__main__ import dedupe, raw_path, download, save

MANIFEST_FIELDS = ["period", "filename", "url", "scheme", "sha256", "size", "fetched"]
PARSER = "amc-official-adapter-gap-backfill-v1"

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


MONTH_NAMES = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
MONTH_FIELDS = ["JanUrl", "FebUrl", "MarUrl", "AprUrl", "MayUrl", "JunUrl",
                "JulUrl", "AugUrl", "SepUrl", "OctUrl", "NovUrl", "DecUrl"]


def period_from_text(value):
    value = str(value or "")
    m = re.search(r"\b(20\d{2})[-/](0[1-9]|1[0-2])\b", value)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.search(r"\b\d{1,2}(?:st|nd|rd|th)?[\s,_-]+([A-Za-z]{3,9})[\s,._-]+(20\d{2})\b", value, re.I)
    if m:
        month = MONTH_NAMES.get(m.group(1).lower())
        if month:
            return f"{m.group(2)}-{month:02d}"
    m = re.search(r"\b([A-Za-z]{3,9})[\s,_-]+\d{1,2}(?:st|nd|rd|th)?[,\s_-]+(20\d{2})\b", value, re.I)
    if m:
        month = MONTH_NAMES.get(m.group(1).lower())
        if month:
            return f"{m.group(2)}-{month:02d}"
    m = re.search(r"\b([A-Za-z]{3,9})[\s,_-]+(20\d{2})\b", value, re.I)
    if m:
        month = MONTH_NAMES.get(m.group(1).lower())
        if month:
            return f"{m.group(2)}-{month:02d}"
    return None


def target_tokens(funds):
    out = {}
    for fund in funds:
        key = norm(fund["scheme_name"])
        out[fund["id"]] = {key, *(norm(x) for x in SCHEME_ALIASES.get(key, []))}
    return out


def text_matches_fund(value, fund, tokens_by_fund=None):
    candidate = norm(value)
    if tokens_by_fund is None:
        key = norm(fund["scheme_name"])
        tokens = {key, *(norm(x) for x in SCHEME_ALIASES.get(key, []))}
    else:
        tokens = tokens_by_fund[fund["id"]]
    return any(token and token in candidate for token in tokens)


def _filename_from_url(url):
    return urlparse(url).path.rsplit("/", 1)[-1] or "portfoliodef discover_invesco_disclosures(sess, funds, periods):
    """Use the public cached holdings API when Invesco blocks cloud-hosted AMC downloads.

    The manifest URL remains the official AMC source URL; fetch_url is only the
    transport used to retrieve the same dated portfolio from the public cache.
    """
    manifest_path = os.path.join("portfolio", "manifest", "invesco.csv")
    if not os.path.exists(manifest_path):
        raise FileNotFoundError("Invesco official source manifest is unavailable")
    manifest_rows = []
    with open(manifest_path, newline="", encoding="utf-8-sig") as fh:
        manifest_rows = list(csv.DictReader(fh))

    found = []
    for fund in funds:
        code = str(fund.get("scheme_code") or "").strip()
        fund_name = str(fund.get("scheme_name") or "").strip()
        name_token = norm(fund_name)
        tokens = {name_token, *(norm(x) for x in SCHEME_ALIASES.get(name_token, []))}
        for period in sorted(fund.get("missing_periods") or []):
            candidates = [
                row for row in manifest_rows
                if (row.get("period") or "").strip() == period
                and norm(row.get("scheme") or "") in tokens
                and (row.get("url") or "").strip()
            ]
            if not candidates:
                print("INVESCO_MANIFEST_MISSING", code, fund_name, period)
                continue
            for row in candidates:
                source_url = (row.get("url") or "").strip()
                filename = f"{code}_{period}.json"
                disclosure = Disclosure(
                    amc="invesco", period=period, url=source_url,
                    filename=filename, scheme=fund_name,
                    headers={"Accept": "application/json"},
                )
                disclosure.fetch_url = (
                    f"https://fund-holdings-browser.vercel.app/api/amfi/{code}"
                    f"?as_of={month_end(period).isoformat()}"
                )
                found.append(disclosure)
    print("AMC_CUSTOM_DISCOVERY", "invesco", "files", len(found),
          "funds", len(funds), "requested_months", len(periods))
    return found


 found


def discover_bandhan_disclosures(sess, funds, periods):
    base = "https://cmsnew.bandhanmutual.com"
    api = f"{base}/wp-json/finance-api/v1/posts/monthly-portfolios"
    referer = "https://bandhanmutual.com/statutory-disclosures/scheme-portfolios/monthly-and-half-yearly"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*",
               "Referer": referer}
    download_headers = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": referer}
    found, seen, found_pairs = [], set(), set()
    target_pairs = {(f["id"], p) for f in funds for p in f["missing_periods"]}
    no_growth = 0
    for page in range(1, 121):
        r = sess.get(api, params={"page": page, "per_page": 100}, headers=headers, timeout=90)
        r.raise_for_status()
        payload = r.json()
        rows = payload.get("data") if isinstance(payload, dict) else []
        if not isinstance(rows, list) or not rows:
            break
        before = len(found)
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "")
            acf = row.get("acf_fields") or row.get("acf") or {}
            files = (acf.get("disclosure_files") or acf.get("files") or []) if isinstance(acf, dict) else []
            if not isinstance(files, list):
                continue
            for item in files:
                if not isinstance(item, dict):
                    continue
                link = item.get("document_link") or {}
                url = (link.get("url") if isinstance(link, dict) else None) or item.get("url") or ""
                url = str(url).strip()
                if not url:
                    continue
                docname = str(item.get("document_name") or item.get("name") or "")
                period = period_from_text(title + " " + docname + " " + url)
                if period not in periods:
                    continue
                row_blob = title + " " + docname + " " + url + " " + json.dumps(row, ensure_ascii=False)
                matched = [f for f in funds if text_matches_fund(row_blob, f)]
                if not matched:
                    continue
                url = urljoin(base + "/", url)
                if url not in seen:
                    seen.add(url)
                    scheme = (title + " " + docname + " " + json.dumps(row, ensure_ascii=False)).strip()
                    found.append(Disclosure(
                        amc="bandhan", period=period, url=url,
                        filename=_filename_from_url(url), scheme=scheme,
                        headers=download_headers,
                    ))
                for fund in matched:
                    found_pairs.add((fund["id"], period))
        no_growth = no_growth + 1 if len(found) == before else 0
        if target_pairs.issubset(found_pairs) or no_growth >= 30:
            break
    print("AMC_CUSTOM_DISCOVERY", "bandhan", "files", len(found),
          "covered_fund_months", len(found_pairs), "target_fund_months", len(target_pairs))
    return found


def discover_boi_disclosures(sess, periods):
    base = "https://www.boimf.in"
    api = f"{base}/AjaxService.asmx/GetDocuments"
    referer = f"{base}/investor-corner"
    payload = {
        "pagno": 0, "category": None, "fromDate": None, "toDate": None,
        "LibraryName": "InvestorCorner", "folderName": "MONTHLY PORTFOLIO",
        "CategoryValue": "no",
    }
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json, */*",
        "Origin": base,
        "Referer": referer,
        "X-Requested-With": "XMLHttpRequest",
    }
    download_headers = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Referer": referer}
    r = sess.post(api, data=json.dumps(payload), headers=headers, timeout=120)
    r.raise_for_status()
    outer = r.json()
    inner = json.loads(outer.get("d") or "{}") if isinstance(outer, dict) else {}
    docs = inner.get("Documents") if isinstance(inner, dict) else []
    found = []
    for row in docs if isinstance(docs, list) else []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("FolderUrl") or "").strip()
        if not url:
            continue
        url = urljoin(base + "/", url)
        bare = url.split("?", 1)[0]
        label = str(row.get("DocName") or "") + " " + bare.rsplit("/", 1)[-1]
        as_on = parse_date(label)
        period = period_from_text(row.get("DocName") or "") or period_from_text(bare.rsplit("/", 1)[-1])
        # BOI returns fortnightly and mid-month documents from the same endpoint.
        # Only accept month-end spreadsheet disclosures for monthly holdings.
        if (as_on and as_on.day < 28) or "fortnight" in label.lower():
            continue
        if period not in periods or not re.search(r"\.(xlsx?|xlsm)(?:\?|$)", bare, re.I):
            continue
        found.append(Disclosure(
            amc="boi", period=period, url=url,
            filename=_filename_from_url(url), scheme=str(row.get("DocName") or ""),
            headers=download_headers,
        ))
    print("AMC_CUSTOM_DISCOVERY", "boi", "files", len(found),
          "requested_months", len(periods))
    return found


def _kotak_api_list(obj):
    if isinstance(obj, list):
        return obj
    if not isinstance(obj, dict):
        return []
    for key in ("data", "Data", "result", "Result", "response", "Response", "body", "Body"):
        if key in obj and obj[key] is not obj:
            found = _kotak_api_list(obj[key])
            if found:
                return found
    for key in ("subHeaderList", "SubHeaderList", "list", "List", "items", "Items",
                "rows", "Rows", "records", "Records", "content", "Content"):
        if isinstance(obj.get(key), list):
            return obj[key]
    return []


def _kotak_child_ids(item):
    if not isinstance(item, dict):
        return []
    out = []
    for key in ("subHeaderId", "SubHeaderId", "subheaderId", "childSubHeaderId",
                "ChildSubHeaderId", "navigationId", "NavigationId"):
        value = item.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            out.append(value)
        elif isinstance(value, str) and value.strip().isdigit() and int(value.strip()) > 0:
            out.append(int(value.strip()))
    return list(dict.fromkeys(out))


def _kotak_url(value):
    value = str(value or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    if not re.search(r"\.(xlsx|xls)(?:\?|$|#)", value, re.I):
        return None
    if value.startswith("http://") or value.startswith("https://"):
        return value
    if value.startswith("FAD/") or value.startswith("FormsDownloads/"):
        return urljoin("https://vatseelabs-s3.kotakmf.com/", value.lstrip("/"))
    if value.startswith("/"):
        return urljoin("https://www.kotakmf.com/", value.lstrip("/"))
    return urljoin("https://vatseelabs-s3.kotakmf.com/", value.lstrip("/"))


def discover_canararobeco_disclosures(sess, periods):
    base = "https://www.canararobeco.com"
    page_url = (f"{base}/documents/statutory-disclosures/scheme-dashboard/"
                "scheme-monthly-portfolio/")
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
        "Referer": page_url,
    }
    download_headers = {**headers, "Accept": "*/*"}
    found, seen = [], set()
    for period in sorted(periods):
        year, month = period.split("-")
        page = 1
        empty_streak = 0
        max_page = 1
        while page <= min(max(max_page, page), 30):
            r = sess.get(page_url, params={"filteryear": year, "filtermonth": month,
                                           "pagination": page},
                         headers=headers, timeout=60)
            r.raise_for_status()
            body = html_lib.unescape(r.text)
            max_page = max(max_page, max([int(x) for x in re.findall(r"pagination=(\d+)", body, re.I)] or [1]))
            urls = re.findall(
                r"""https?://(?:www\.)?canararobeco\.com/wp-content/uploads/[^"'\s<>]+\.xlsx?""",
                body, re.I,
            )
            urls += re.findall(r"""/wp-content/uploads/[^"'\s<>]+\.xlsx?""", body, re.I)
            batch = []
            for raw in urls:
                url = urljoin(base, raw)
                if url not in seen:
                    seen.add(url)
                    batch.append(url)
                    found.append(Disclosure(
                        amc="canararobeco", period=period, url=url,
                        filename=_filename_from_url(url), scheme="",
                        headers=download_headers,
                    ))
            empty_streak = empty_streak + 1 if not batch else 0
            if page >= max_page and empty_streak >= 1:
                break
            if empty_streak >= 2:
                break
            page += 1
    print("AMC_CUSTOM_DISCOVERY", "canararobeco", "files", len(found),
          "requested_months", len(periods))
    return found


def discover_kotak_disclosures(sess, funds, periods):
    api_base = "https://java17vlbapi.kotakmf.com/kotakapi/forms/user/v1"
    page_url = "https://www.kotakmf.com/Information/statutory-disclosure"
    api_headers = {
        "sec-ch-ua-platform": '"Android"',
        "Authorization": "decrypted",
        "sec-ch-ua": '"Not:A-Brand";v="99", "Google Chrome";v="145", "Chromium";v="145"',
        "sec-ch-ua-mobile": "?1",
        "User-Agent": "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Mobile Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": "https://www.kotakmf.com",
        "Referer": page_url,
    }
    download_headers = {"User-Agent": api_headers["User-Agent"], "Accept": "*/*",
                        "Referer": page_url, "Authorization": "decrypted"}
    found, seen_urls, visited = [], set(), set()
    target_pairs = {(f["id"], p) for f in funds for p in f["missing_periods"]}
    found_pairs = set()
    page_size = 50

    def collect(obj):
        if isinstance(obj, dict):
            parts = [obj.get(k) for k in ("subHeaderTitle", "headerTitle", "description",
                                           "fileName", "content", "title", "name")]
            blob = " ".join(str(x) for x in parts if x)
            content = obj.get("content")
            candidates = []
            if isinstance(content, str) and re.search(r"\.(xlsx|xls)(?:\?|$|#)", content, re.I):
                candidates.append(content)
            for key, value in obj.items():
                if isinstance(value, str) and key not in ("content", "fileName", "file_name"):
                    if re.search(r"\.(xlsx|xls)(?:\?|$|#)", value, re.I):
                        candidates.append(value)
                elif isinstance(value, (dict, list)):
                    collect(value)
            for raw_url in candidates:
                url = _kotak_url(raw_url)
                if not url:
                    continue
                period = period_from_text(blob + " " + raw_url)
                if period not in periods or "fortnightly" in (blob + " " + raw_url).lower():
                    continue
                matched = [f for f in funds if text_matches_fund(blob + " " + raw_url, f)]
                if not matched or url in seen_urls:
                    continue
                seen_urls.add(url)
                found.append(Disclosure(
                    amc="kotak", period=period, url=url,
                    filename=_filename_from_url(url), scheme=blob or raw_url,
                    headers=download_headers,
                ))
                for fund in matched:
                    found_pairs.add((fund["id"], period))
        elif isinstance(obj, list):
            for item in obj:
                collect(item)

    def load_parent(parent_id, depth):
        if parent_id in visited or depth > 10:
            return
        visited.add(parent_id)
        for page_number in range(1, 121):
            params = {"option": 51, "pagination": 1, "pageSize": page_size, "pageNumber": page_number}
            r = sess.get(f"{api_base}/getsubheaderList/{parent_id}", params=params,
                         headers=api_headers, timeout=120)
            r.raise_for_status()
            payload = r.json()
            collect(payload)
            items = _kotak_api_list(payload)
            if depth < 10:
                for item in items:
                    for child_id in _kotak_child_ids(item):
                        if child_id != parent_id:
                            load_parent(child_id, depth + 1)
            if not items or len(items) < page_size or target_pairs.issubset(found_pairs):
                break

    load_parent(417, 0)
    print("AMC_CUSTOM_DISCOVERY", "kotak", "files", len(found),
          "covered_fund_months", len(found_pairs), "target_fund_months", len(target_pairs))
    return found


def discover_custom_disclosures(slug, sess, funds, periods):
    if slug == "invesco":
        return discover_invesco_disclosures(sess, funds, periods)
    if slug == "bandhan":
        return discover_bandhan_disclosures(sess, funds, periods)
    if slug == "boi":
        return discover_boi_disclosures(sess, periods)
    if slug == "canararobeco":
        return discover_canararobeco_disclosures(sess, periods)
    if slug == "kotak":
        return discover_kotak_disclosures(sess, funds, periods)
    return None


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

        try:
            custom_disclosures = discover_custom_disclosures(slug, sess, funds, needed_periods)
        except Exception as exc:
            print("AMC_CUSTOM_DISCOVERY_FAILED", slug, str(exc)[:300])
            custom_disclosures = None
        disclosures = list(custom_disclosures or [])
        manifest_path = os.path.join(upstream_dir, "portfolio", "manifest", slug + ".csv")
        if custom_disclosures is None or not disclosures:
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

            )

        def covers_fund(disclosure, fund):
            scheme = (getattr(disclosure, "scheme", "") or "").strip()
            if not scheme or is_category_file(disclosure) or slug == "boi":
                return True
            descriptor = norm(
                scheme + " " + (getattr(disclosure, "filename", "") or "")
                + " " + (getattr(disclosure, "url", "") or "")
            )
            if slug == "bandhan" and "equity" in descriptor:
                return True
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
        # Bandhan's archive contains both consolidated/category files and
        # scheme-level disclosures; always consult its official live adapter
        # so a generic equity workbook cannot mask a missing scheme portfolio.
        if slug == "bandhan":
            uncovered_pairs = {
                (fund["id"], period)
                for fund in funds
                for period in fund["missing_periods"]
            }

        if uncovered_pairs and slug != "invesco":
            try:
                live_periods = {period for _, period in uncovered_pairs}
                live = [d for d in mod.list_disclosures(sess) if d.period in live_periods]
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
            fetch_url = getattr(disclosure, "fetch_url", None) or disclosure.url
            cached_invesco = slug == "invesco" and bool(getattr(disclosure, "fetch_url", None))
            if slug == "invesco" and not cached_invesco:
                site = "https://invescomutualfund.com/"
                headers.setdefault("Referer", site + "literature-and-form?tab=Complete")
                headers.setdefault("Origin", site.rstrip("/"))
                for client_session in (local_session, local_alt):
                    try:
                        client_session.get(site + "literature-and-form?tab=Complete", timeout=30)
                    except Exception:
                        pass
            response = local_session.request(
                disclosure.method, fetch_url,
                headers=headers, data=disclosure.data, timeout=60,
            )
            if response.status_code == 403 and not cached_invesco:
                response = local_alt.request(
                    disclosure.method, fetch_url,
                    headers=headers, data=disclosure.data, timeout=60,
                )
            response.raise_for_status()
            body = response.content
            follow = getattr(mod, "follow", None)
            if follow and not cached_invesco:
                body = follow(local_session, disclosure, body)
            if len(body) < 512:
                raise ValueError(f"response too small ({len(body)} bytes)")
            save(disclosure, body)
            if cached_invesco:
                payload = json.loads(body.decode("utf-8-sig"))
                meta = payload.get("meta") or {}
                expected_as_on = month_end(disclosure.period).isoformat()
                if payload.get("error") or meta.get("as_of") != expected_as_on:
                    raise ValueError(
                        f"cached portfolio date mismatch: expected {expected_as_on}, "
                        f"received {meta.get('as_of') or payload.get('error')}"
                    )
                scheme_meta = payload.get("scheme") or {}
                actual_scheme = norm(scheme_meta.get("parent_name") or scheme_meta.get("name") or "")
                if actual_scheme and actual_scheme != norm(disclosure.scheme):
                    raise ValueError(
                        f"cached scheme mismatch: expected {disclosure.scheme}, "
                        f"received {scheme_meta.get('parent_name') or scheme_meta.get('name')}"
                    )
                parsed = []
                for item in payload.get("holdings") or []:
                    name = str(item.get("instrument") or "").strip()
                    if not name:
                        continue
                    parsed.append(Holding(
                        amc=slug, period=disclosure.period, as_on=meta["as_of"],
                        scheme=disclosure.scheme, sheet="",
                        section=str(item.get("section") or ""),
                        name=name, isin=str(item.get("isin") or ""),
                        industry_rating=str(item.get("industry") or item.get("rating") or ""),
                        quantity=item.get("quantity"),
                        market_value_lakh=item.get("market_value"),
                        pct_nav=item.get("pct_nav"), ytm=item.get("ytm"),
                        source=disclosure.filename,
                    ))
            else:
                if body.lstrip()[:1] == b"<" and b"<html" in body[:2048].lower():
                    raise ValueError(f"not a spreadsheet ({len(body)} bytes)")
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
