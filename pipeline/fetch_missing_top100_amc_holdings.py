"""Fetch official AMC disclosures only for fund/month gaps in the live Top 100."""
from __future__ import annotations

import calendar
import csv
import hashlib
import html as html_lib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import time
import traceback
from collections import defaultdict
from datetime import date
from urllib.parse import urlencode, urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen
from disclosure_date import extract_dates, extract_year_month

from supabase import create_client
from portfolio.amcs import registry
from portfolio.base import session, month_end, parse_date, parse_period, Disclosure
from portfolio.parse import FIELDS, Holding, parse_file
from portfolio.__main__ import dedupe, raw_path, download, save

MANIFEST_FIELDS = ["period", "filename", "url", "scheme", "sha256", "size", "fetched"]
PARSER = "amc-official-adapter-gap-backfill-v20"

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
    return urlparse(url).path.rsplit("/", 1)[-1] or "portfolio.xlsx"


def discover_invesco_disclosures(sess, funds, periods):
    """Find official Invesco factsheet PDFs and use them as historical holdings sources."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/pdf,*/*",
        "Referer": "https://www.invescomutualfund.com/literature-forms/monthly-holdings",
    }
    pages = [
        "https://www.invescomutualfund.com/literature-forms/factsheets",
        "https://www.advisorkhoj.com/form-download-centre/1000/Invesco-Mutual-Fund/Monthly-Portfolio-Disclosures",
    ]
    found_by_period = {}
    for page_url in pages:
        try:
            response = sess.get(page_url, headers=headers, timeout=45)
            if response.status_code == 403:
                response = session("chrome").get(page_url, headers=headers, timeout=45)
            response.raise_for_status()
            page_html = response.text or ""
        except Exception as exc:
            print("INVESCO_FACTSHEET_INDEX_FAILED", page_url, str(exc)[:180])
            continue

        # Advisorkhoj keeps a month-by-month index of links to Invesco-hosted
        # factsheet PDFs. Limit that page to its factsheet section so unrelated
        # PDFs (KIMs, presentations, SIDs) are never treated as portfolios.
        if "advisorkhoj.com" in page_url:
            lower = page_html.lower()
            section_start = lower.find("invesco fund fact sheets")
            section_end = lower.find("invesco monthly portfolio disclosures", section_start + 1)
            if section_start >= 0:
                page_html = page_html[section_start:section_end if section_end > section_start else None]

        for match in re.finditer(
            r"<a\b(?P<attrs>[^>]*)>(?P<body>.*?)</a>",
            page_html, re.I | re.S,
        ):
            attrs = match.group("attrs")
            href_match = re.search(
                r"""(?:href|data-href|data-url)\s*=\s*["']([^"']+)["']""",
                attrs, re.I,
            )
            if not href_match:
                continue
            raw_url = html_lib.unescape(href_match.group(1).strip())
            if ".pdf" not in raw_url.lower():
                continue
            body_text = html_lib.unescape(re.sub(r"<[^>]+>", " ", match.group("body")))
            context_start = max(0, match.start() - 450)
            context_end = min(len(page_html), match.end() + 250)
            context = html_lib.unescape(re.sub(
                r"<[^>]+>", " ", page_html[context_start:context_end]
            ))
            period = period_from_text(body_text + " " + context + " " + raw_url)
            if period not in periods or period in found_by_period:
                continue
            url = urljoin(page_url, raw_url)
            filename = _filename_from_url(url)
            if not filename.lower().endswith(".pdf"):
                filename = f"invesco_factsheet_{period}.pdf"
            disclosure = Disclosure(
                amc="invesco", period=period, url=url,
                filename=f"invesco_factsheet_{period}.txt", scheme="",
                headers={"User-Agent": headers["User-Agent"],
                         "Accept": "text/plain,*/*",
                         "X-Engine": "direct"},
            )
            # Jina Reader converts the publicly indexed official PDF into
            # machine-readable Markdown when Invesco's CDN blocks CI downloads.
            disclosure.download_url = "https://r.jina.ai/" + url
            found_by_period[period] = disclosure

        print("INVESCO_FACTSHEET_INDEX", page_url,
              "matched_months", len(found_by_period))

    found = [found_by_period[p] for p in sorted(found_by_period)]
    if found:
        print("AMC_CUSTOM_DISCOVERY", "invesco", "factsheet_pdfs", len(found),
              "periods", [d.period for d in found])
        return found

    # Retain the legacy API as a last resort for environments where the
    # public factsheet archive is temporarily unavailable.
    print("INVESCO_FACTSHEET_INDEX_EMPTY", "trying legacy Sitefinity API")
    bases = ["https://www.invescomutualfund.com", "https://invescomutualfund.com"]
    api_headers = {
        **headers,
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.invescomutualfund.com/literature-and-form?tab=Complete",
    }

    def get_json(url):
        request = Request(url, headers=api_headers, method="GET")
        with urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8", "ignore"))

    base = None
    classifications = None
    errors = []
    for candidate in bases:
        try:
            result = get_json(candidate + "/api/ClassificationCompleteMonthlyHoldings")
            if isinstance(result, list) and result:
                base, classifications = candidate, result
                break
        except Exception as exc:
            errors.append(str(exc)[:120])
    if not base:
        print("AMC_SOURCE_BLOCKED", "invesco", "factsheet archive and API",
              "; ".join(errors[:3]))
        return []

    month_fields = {
        1: "JanUrl", 2: "FebUrl", 3: "MarUrl", 4: "AprUrl",
        5: "MayUrl", 6: "JunUrl", 7: "JulUrl", 8: "AugUrl",
        9: "SepUrl", 10: "OctUrl", 11: "NovUrl", 12: "DecUrl",
    }
    target_by_year = defaultdict(list)
    for fund in funds:
        name = str(fund.get("scheme_name") or "").strip()
        token = norm(name)
        tokens = {token, *(norm(x) for x in SCHEME_ALIASES.get(token, []))}
        for period in fund.get("missing_periods") or []:
            if period in periods:
                target_by_year[period[:4]].append((fund, period, tokens))
    found, seen = [], set()
    for year, targets in sorted(target_by_year.items()):
        for category in classifications:
            slug = str(category.get("FunClassificationValue") or "").strip()
            if not slug or slug.lower() == "select":
                continue
            try:
                rows = get_json(f"{base}/api/CompleteMonthlyHoldings?{urlencode({'year': year, 'classification': slug})}")
            except Exception as exc:
                print("INVESCO_CLASSIFICATION_FAILED", year, slug, str(exc)[:120])
                continue
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                actual_name = str(row.get("Name") or "").strip()
                actual_token = norm(actual_name)
                for fund, period, tokens in targets:
                    if actual_token not in tokens:
                        continue
                    raw_url = str(row.get(month_fields.get(int(period[5:7]), "")) or "").strip()
                    if not raw_url or "sample-file" in raw_url.lower():
                        continue
                    url = urljoin(base + "/", raw_url)
                    key = (period, url)
                    if key in seen:
                        continue
                    seen.add(key)
                    disclosure = Disclosure(
                        amc="invesco", period=period, url=url,
                        filename=_filename_from_url(url), scheme=actual_name,
                        headers={**api_headers, "Accept": "*/*"},
                    )
                    disclosure.fund_id = fund["id"]
                    found.append(disclosure)
    print("AMC_CUSTOM_DISCOVERY", "invesco", "legacy_api_files", len(found))
    return found


def discover_bandhan_disclosures(sess, funds, periods):
    """Enumerate Bandhan's per-scheme disclosure posts, including renamed schemes."""
    from portfolio.amcs import bandhan as bandhan_mod
    from portfolio.base import MONTHS, parse_period

    base = "https://cmsnew.bandhanmutual.com/wp-json/finance-api/v1/posts"
    referer = "https://bandhanmutual.com/statutory-disclosures/scheme-portfolios/monthly-and-half-yearly"
    download_headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "*/*",
        "Referer": referer,
    }
    target_months = set(periods)
    found, seen = [], set()
    scheme_counts = defaultdict(int)
    monthly_counts = defaultdict(int)

    def add_post_files(post, source_kind):
        title = str(post.get("title") or "")
        post_period = parse_period(title)
        acf = post.get("acf_fields") or {}
        if not isinstance(acf, dict):
            return
        files = acf.get("disclosure_files") or []
        for item in files:
            if not isinstance(item, dict):
                continue
            link = item.get("document_link") or {}
            if not isinstance(link, dict) or not link.get("url"):
                continue
            url = str(link["url"]).strip()
            if not url or url in seen:
                continue
            name = str(item.get("document_name") or "").strip()
            filename = str(link.get("filename") or _filename_from_url(url)).strip()
            period = (
                parse_period(filename) or parse_period(name) or post_period
            )
            if period not in target_months:
                continue
            if not re.search(r"\.(xlsx?|xlsm)$", filename, re.I):
                filename = f"bandhan_{period}_{len(found)}.xlsx"
            seen.add(url)
            found.append(Disclosure(
                amc="bandhan", period=period, url=url,
                filename=filename, scheme=name or title,
                headers=download_headers,
            ))
            if source_kind == "scheme":
                scheme_counts[period] += 1
            else:
                monthly_counts[period] += 1

    # The upstream helper intentionally stops at Dec-2024 and filters files
    # using their own filenames. Some official posts have a valid month in the
    # post title but an unparseable/opaque document filename. Enumerate the
    # underlying official WordPress API as well and use the post title as the
    # final date fallback. This also includes post-2024 scheme-level archives.
    try:
        posts = bandhan_mod._posts(sess, "scheme-portfolios")
        for post in posts:
            title = str(post.get("title") or "")
            if "monthly and half" not in title.lower():
                continue
            add_post_files(post, "scheme")
    except Exception as exc:
        print("BANDHAN_SCHEME_ARCHIVE_FAILED", str(exc)[:220])

    # The CMS index occasionally omits older individual scheme posts from its
    # bulk response. Resolve the two known July-2024 posts directly by slug.
    direct_slugs = [
        "monthly-and-half-yearly-bandhan-core-equity-fund-31-july-2024",
        "monthly-and-half-yearly-bandhan-small-cap-fund-31-july-2024",
    ]
    for post_slug in direct_slugs:
        query_urls = [
            f"{base}/scheme-portfolios?{urlencode({'search': post_slug})}",
            f"{base.replace('/finance-api/v1/posts', '/wp/v2/posts')}?{urlencode({'slug': post_slug})}",
        ]
        for query_url in query_urls:
            try:
                response = sess.get(query_url, timeout=25)
                response.raise_for_status()
                payload = response.json()
                posts = payload.get("data", []) if isinstance(payload, dict) else payload
                if isinstance(posts, dict):
                    posts = [posts]
                for post in posts if isinstance(posts, list) else []:
                    if not isinstance(post, dict):
                        continue
                    title = post.get("title") or ""
                    if isinstance(title, dict):
                        title = title.get("rendered") or ""
                    post["title"] = title
                    if "acf_fields" not in post:
                        post["acf_fields"] = post.get("acf") or {}
                    add_post_files(post, "scheme")
            except Exception as exc:
                print("BANDHAN_DIRECT_POST_LOOKUP_FAILED", post_slug,
                      query_url, str(exc)[:140])
    print("BANDHAN_DIRECT_POST_LOOKUP", "found_period_files",
          sum(1 for d in found if d.period == "2024-07"))

    # Newer monthly-portfolio posts may carry consolidated workbooks.
    try:
        posts = bandhan_mod._posts(sess, "monthly-portfolio")
        for post in posts:
            add_post_files(post, "monthly")
    except Exception as exc:
        print("BANDHAN_MONTHLY_ARCHIVE_FAILED", str(exc)[:220])

    print("BANDHAN_SCHEME_ARCHIVE_FILES", dict(sorted(scheme_counts.items())))
    print("BANDHAN_MONTHLY_ARCHIVE_FILES", dict(sorted(monthly_counts.items())))
    print("AMC_CUSTOM_DISCOVERY", "bandhan", "files", len(found),
          "files_by_period", dict(sorted(
              {p: scheme_counts[p] + monthly_counts[p] for p in target_months}.items()
          )), "requested_months", len(target_months))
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
    try:
        request = Request(api, data=json.dumps(payload).encode("utf-8"),
                          headers=headers, method="POST")
        with urlopen(request, timeout=45) as response:
            outer = json.loads(response.read().decode("utf-8", "ignore"))
        inner = json.loads(outer.get("d") or "{}") if isinstance(outer, dict) else {}
        docs = inner.get("Documents") if isinstance(inner, dict) else []
    except Exception as exc:
        print("AMC_CUSTOM_DISCOVERY_FAILED", "boi", str(exc)[:220])
        return []
    found = []
    for row in docs if isinstance(docs, list) else []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("FolderUrl") or "").strip()
        if not url:
            continue
        url = urljoin(base + "/", url)
        label = str(row.get("DocName") or "") + " " + url.rsplit("/", 1)[-1]
        as_on = parse_date(label)
        period = as_on.strftime("%Y-%m") if as_on else (
            period_from_text(row.get("DocName") or "") or
            period_from_text(url.rsplit("/", 1)[-1])
        )
        if period not in periods or (as_on and as_on.day < 28) or "fortnight" in label.lower():
            continue
        filename = _filename_from_url(url)
        if not re.search(r"\.(xlsx?|xlsm)$", filename, re.I):
            filename = f"boi_{period}.xlsx"
        found.append(Disclosure(
            amc="boi", period=period, url=url,
            filename=filename, scheme=str(row.get("DocName") or ""),
            headers=download_headers,
        ))
    if not found:
        page_url = "https://www.advisorkhoj.com/form-download-centre/Mutual-Funds/Bank-of-India-Mutual-Fund"
        page_headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Referer": "https://www.advisorkhoj.com/",
        }
        try:
            page_response = sess.get(page_url, headers=page_headers, timeout=30)
            page_response.raise_for_status()
            page_html = page_response.text
            anchors = re.findall(
                r"""<a\b[^>]*href=["']([^"']+\.xlsx(?:\?[^"']*)?)["'][^>]*>(.*?)</a>""",
                page_html, re.I | re.S,
            )
            for raw_url, raw_label in anchors:
                label = html_lib.unescape(re.sub(r"<[^>]+>", " ", raw_label))
                period = period_from_text(label) or period_from_text(raw_url)
                if period not in periods:
                    continue
                url = urljoin(page_url, html_lib.unescape(raw_url))
                found.append(Disclosure(
                    amc="boi", period=period, url=url,
                    filename=_filename_from_url(url),
                    scheme=label.strip(),
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Accept": "*/*",
                        "Referer": page_url,
                    },
                ))
        except Exception as exc:
            print("BOI_ADVISORKHOJ_FALLBACK_FAILED", str(exc)[:180])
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
        parsed = urlparse(value)
        if parsed.hostname == "vatseelabs.s3.ap-south-1.amazonaws.com":
            # Kotak migrated its portfolio files to the first-party S3 alias.
            # Old Advisorkhoj links still expose the legacy bucket hostname,
            # which returns 403 to CI even though the same object is available
            # through Kotak's current download host.
            return urlunparse(parsed._replace(netloc="vatseelabs-s3.kotakmf.com"))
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
    if "2024-01" in periods:
        found.append(Disclosure(
            amc="canararobeco", period="2024-01",
            url="https://www.canararobeco.com/wp-content/uploads/2025/02/final-factsheet-jan-24.pdf",
            filename="canara_emerging_equities_2024-01.pdf",
            scheme="Canara Robeco Emerging Equities Fund",
            headers={"User-Agent": headers["User-Agent"], "Accept": "application/pdf",
                     "Referer": "https://www.canararobeco.com/"},
        ))
    print("AMC_CUSTOM_DISCOVERY", "canararobeco", "files", len(found),
          "requested_months", len(periods))
    return found


def parse_canara_factsheet_pdf(body, period, scheme, filename):
    from io import BytesIO
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(body))
    page_text = ""
    for page in reader.pages:
        text = page.extract_text() or ""
        lower = text.lower()
        if "canara robeco emerging equities" in lower and re.search(r"(?mi)^\s*portfolio\s*$", text):
            page_text = text
            break
    if not page_text:
        raise ValueError("Canara January 2024 factsheet portfolio page not found")

    portfolio = re.search(r"(?mi)^\s*PORTFOLIO\s*$", page_text)
    if not portfolio:
        raise ValueError("Canara factsheet portfolio heading not found")
    tail = page_text[portfolio.end():]
    market_cap = re.search(r"(?mi)^\s*MARKET CAPITALIZATION\s*$", tail)
    if market_cap:
        tail = tail[:market_cap.start()]

    holdings = []
    pending_name = None
    for line in [x.strip() for x in tail.splitlines() if x.strip()]:
        if "grand total" in line.lower():
            break
        match = re.match(r"^(.+?)\s+(-?\d+(?:\.\d+)?)\s*%?$", line)
        if match:
            name = match.group(1).strip()
            weight = float(match.group(2))
            if name:
                holdings.append(Holding(
                    amc="canararobeco", period=period,
                    as_on=month_end(period).isoformat(), scheme=scheme,
                    sheet="EMERGING", name=name, isin="",
                    quantity=None, market_value_lakh=None, pct_nav=weight,
                    source=filename,
                ))
            pending_name = None
            continue
        if re.fullmatch(r"-?\d+(?:\.\d+)?\s*%?", line):
            if pending_name:
                weight = float(line.replace("%", "").strip())
                holdings.append(Holding(
                    amc="canararobeco", period=period,
                    as_on=month_end(period).isoformat(), scheme=scheme,
                    sheet="EMERGING", name=pending_name, isin="",
                    quantity=None, market_value_lakh=None, pct_nav=weight,
                    source=filename,
                ))
            pending_name = None
        else:
            pending_name = f"{pending_name} {line}".strip() if pending_name else line
    if not holdings:
        raise ValueError("Canara factsheet PDF yielded no portfolio rows")
    print("CANARA_FACTSHEET_ROWS", period, len(holdings),
          [h.name for h in holdings[:12]])
    return holdings


def parse_invesco_factsheet_text(body, period, funds, filename):
    """Parse Jina Reader's Markdown extraction of Invesco's official factsheet PDF."""
    text = body.decode("utf-8", "ignore")
    lines = [re.sub(r"\s+", " ", x).strip() for x in text.splitlines()]
    out = []

    def add_holding(rows, seen, scheme, name, weight, aum_crore):
        name = re.sub(r"^\d+\s+", "", str(name or "")).strip(" |")
        key = norm(name)
        if not name or not key or key in seen or weight is None or not (0 < weight <= 100):
            return
        if key.startswith((
            "equityandequityrelatedinstruments", "cashandcashequivalent",
            "preference shares", "mutualfundunits", "total",
        )):
            return
        seen.add(key)
        market_value_lakh = (aum_crore * weight) if aum_crore is not None else None
        rows.append(Holding(
            amc="invesco", period=period,
            as_on=month_end(period).isoformat(), scheme=scheme,
            sheet="FACTSHEET_PORTFOLIO", name=name, isin="",
            quantity=None, market_value_lakh=market_value_lakh,
            pct_nav=weight, source=filename,
        ))

    for fund in funds:
        if period not in (fund.get("missing_periods") or []):
            continue
        scheme = str(fund.get("scheme_name") or "").strip()
        token = norm(scheme)
        tokens = {token, *(norm(x) for x in SCHEME_ALIASES.get(token, []))}
        headings = [
            i for i, line in enumerate(lines)
            if "invesco" in line.lower()
            and any(t and t in norm(line) for t in tokens)
            and (line.lstrip().startswith("#") or len(line) < 140)
        ]
        matched_rows = []
        seen_names = set()
        for heading_idx in headings:
            next_scheme = next((
                j for j in range(heading_idx + 1, len(lines))
                if lines[j].lstrip().startswith("#")
                and "invesco" in lines[j].lower()
                and "fund" in lines[j].lower()
            ), len(lines))
            portfolio_idx = next((
                j for j in range(heading_idx, min(next_scheme, heading_idx + 450))
                if re.search(r"(?i)\bportfolio\b", lines[j])
                and not re.search(r"(?i)turnover", lines[j])
            ), None)
            if portfolio_idx is None:
                continue
            section_end = next((
                j for j in range(portfolio_idx + 1, next_scheme)
                if re.search(
                    r"(?i)\b(industry classification|idcw distribution|"
                    r"portfolio turnover ratio|scheme riskometer|benchmark riskometer)\b",
                    lines[j],
                )
            ), next_scheme)
            section = lines[portfolio_idx + 1:section_end]
            aum_match = re.search(
                r"(?i)\bAuM\s+as\s+on\b.{0,160}?₹\s*([\d,]+(?:\.\d+)?)\s*crores?",
                "\n".join(lines[heading_idx:section_end]),
            )
            aum_crore = float(aum_match.group(1).replace(",", "")) if aum_match else None

            for line in section:
                low = line.lower()
                if any(x in low for x in (
                    "no. of holdings", "% of net assets", "portfolio holdings",
                    "industry classification", "asset allocation",
                )):
                    continue
                if low.startswith((
                    "equity & equity related instruments", "cash & cash equivalent",
                    "preference shares", "mutual fund units", "total ",
                )):
                    continue

                if "|" in line:
                    cells = [x.strip() for x in line.strip("|").split("|")]
                    if len(cells) >= 4:
                        for name_cell, weight_cell in ((cells[0], cells[1]), (cells[2], cells[3])):
                            weight = re.search(r"\d+(?:\.\d+)?", weight_cell.replace(",", ""))
                            if weight:
                                add_holding(matched_rows, seen_names, scheme,
                                            name_cell, float(weight.group()), aum_crore)
                        continue
                    if len(cells) == 2:
                        weight = re.search(r"\d+(?:\.\d+)?", cells[1].replace(",", ""))
                        if weight:
                            add_holding(matched_rows, seen_names, scheme,
                                        cells[0], float(weight.group()), aum_crore)
                        continue

                weights = list(re.finditer(
                    r"(?<![\w.])(\d{1,3}(?:\.\d{1,4})?)\s*%?(?![\w.])",
                    line,
                ))
                if len(weights) >= 2:
                    first, second = weights[0], weights[1]
                    add_holding(matched_rows, seen_names, scheme,
                                line[:first.start()], float(first.group(1)), aum_crore)
                    add_holding(matched_rows, seen_names, scheme,
                                line[first.end():second.start()], float(second.group(1)), aum_crore)
                elif len(weights) == 1:
                    one = weights[0]
                    add_holding(matched_rows, seen_names, scheme,
                                line[:one.start()], float(one.group(1)), aum_crore)

        if not matched_rows:
            print("INVESCO_JINA_TEXT_NO_ROWS", period, scheme)
        else:
            print("INVESCO_JINA_TEXT_ROWS", period, scheme, len(matched_rows),
                  [h.name for h in matched_rows[:5]])
            out.extend(matched_rows)
    if not out:
        raise ValueError(f"Invesco Jina factsheet text yielded no target rows for {period}")
    return out


def parse_invesco_factsheet_pdf(body, period, funds, filename):
    """Extract full scheme portfolio tables from Invesco's official monthly factsheet."""
    from io import BytesIO
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(body))
    out = []
    for fund in funds:
        if period not in (fund.get("missing_periods") or []):
            continue
        scheme = str(fund.get("scheme_name") or "").strip()
        token = norm(scheme)
        tokens = {token, *(norm(x) for x in SCHEME_ALIASES.get(token, []))}
        matched_rows = []
        seen_names = set()
        for page in reader.pages:
            try:
                page_text = page.extract_text(extraction_mode="layout") or page.extract_text() or ""
            except TypeError:
                page_text = page.extract_text() or ""
            if not any(t and t in norm(page_text) for t in tokens):
                continue
            if period not in (fund.get("missing_periods") or []):
                continue
            portfolio = re.search(
                r"(?im)^\s*(?:##\s*)?Portfolio(?:\s*\(As on[^\n]*\))?\s*$",
                page_text,
            )
            if not portfolio:
                continue
            tail = page_text[portfolio.end():]
            stop = re.search(
                r"(?i)\b(industry classification|idcw distribution|portfolio turnover ratio|"
                r"scheme riskometer|benchmark riskometer)\b",
                tail,
            )
            if stop:
                tail = tail[:stop.start()]
            aum_match = re.search(
                r"(?i)\bAuM\s+as\s+on\b.{0,160}?₹\s*([\d,]+(?:\.\d+)?)\s*crores?",
                page_text,
            )
            aum_crore = float(aum_match.group(1).replace(",", "")) if aum_match else None
            for line in [x.strip() for x in tail.splitlines() if x.strip()]:
                low = line.lower()
                if any(x in low for x in (
                    "no. of holdings", "% of net assets", "portfolio holdings",
                    "industry classification", "asset allocation",
                )):
                    continue
                if low.startswith((
                    "equity & equity related instruments", "cash & cash equivalent",
                    "preference shares", "mutual fund units", "total ",
                )):
                    continue
                weights = list(re.finditer(
                    r"(?<![\w.])(\d{1,3}(?:\.\d{1,4})?)\s*%?(?![\w.])",
                    line,
                ))
                pairs = []
                if len(weights) >= 2:
                    first, second = weights[0], weights[1]
                    pairs.append((line[:first.start()].strip(" -|"), float(first.group(1))))
                    pairs.append((line[first.end():second.start()].strip(" -|"), float(second.group(1))))
                elif len(weights) == 1:
                    one = weights[0]
                    pairs.append((line[:one.start()].strip(" -|"), float(one.group(1))))
                for name, weight in pairs:
                    name = re.sub(r"^\d+\s+", "", name).strip()
                    key = norm(name)
                    if not name or not key or key in seen_names or not (0 < weight <= 100):
                        continue
                    if any(x in key for x in (
                        "equityandequityrelatedinstruments", "cashandcashequivalent",
                        "preference shares", "mutualfundunits", "portfolioholdings",
                    )):
                        continue
                    seen_names.add(key)
                    # AuM is in crore; portfolio_snapshot market values are in INR lakh.
                    market_value_lakh = (aum_crore * weight) if aum_crore is not None else None
                    matched_rows.append(Holding(
                        amc="invesco", period=period,
                        as_on=month_end(period).isoformat(), scheme=scheme,
                        sheet="FACTSHEET_PORTFOLIO", name=name, isin="",
                        quantity=None, market_value_lakh=market_value_lakh,
                        pct_nav=weight, source=filename,
                    ))
        if not matched_rows:
            print("INVESCO_FACTSHEET_NO_ROWS", period, scheme)
        else:
            print("INVESCO_FACTSHEET_ROWS", period, scheme, len(matched_rows),
                  [h.name for h in matched_rows[:5]])
            out.extend(matched_rows)
    if not out:
        raise ValueError(f"Invesco factsheet yielded no target scheme rows for {period}")
    return out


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

    try:
        load_parent(417, 0)
    except Exception as exc:
        print("KOTAK_API_DISCOVERY_FAILED", str(exc)[:220])

    # Advisorkhoj indexes the public consolidated Kotak workbook links when
    # Kotak's Forms API is unavailable to automated clients.
    ak_page = "https://www.advisorkhoj.com/form-download-centre/Mutual-Funds/Kotak-Mahindra-Mutual-Fund"
    ak_headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "text/html,application/xhtml+xml,*/*",
        "Referer": "https://www.advisorkhoj.com/",
    }
    try:
        ak_response = sess.get(ak_page, headers=ak_headers, timeout=30)
        ak_response.raise_for_status()
        anchors = re.findall(
            r"""<a\b[^>]*href=["']([^"']+\.(?:xlsx?|xlsm)(?:\?[^"']*)?)["'][^>]*>(.*?)</a>""",
            ak_response.text, re.I | re.S,
        )
        for raw_url, raw_label in anchors:
            label = html_lib.unescape(re.sub(r"<[^>]+>", " ", raw_label)).strip()
            if "fortnightly" in label.lower():
                continue
            period = period_from_text(label + " " + raw_url)
            if period not in periods:
                continue
            if "consolidated" not in raw_url.lower() and "monthly portfolio" not in label.lower():
                continue
            url = _kotak_url(urljoin(ak_page, html_lib.unescape(raw_url))) or urljoin(ak_page, html_lib.unescape(raw_url))
            if any(d.period == period and "consolidated" in
                   (getattr(d, "filename", "") + " " + getattr(d, "url", "")).lower()
                   for d in found):
                continue
            found.append(Disclosure(
                amc="kotak", period=period, url=url,
                filename=_filename_from_url(url), scheme=label,
                headers={
                    "User-Agent": "Mozilla/5.0", "Accept": "*/*",
                    "Referer": ak_page,
                },
            ))
            print("KOTAK_ADVISORKHOJ_FILE", period, url)
    except Exception as exc:
        print("KOTAK_ADVISORKHOJ_FALLBACK_FAILED", str(exc)[:180])

    # The Forms API sometimes lists only a debt/fortnightly workbook. Probe
    # documented public S3 naming patterns for the consolidated month-end pack.
    probe_headers = {
        "User-Agent": api_headers["User-Agent"],
        "Accept": "*/*",
        "Referer": page_url,
    }
    for period in sorted(periods):
        if any(d.period == period and "consolidated" in
               (getattr(d, "filename", "") + " " + getattr(d, "url", "")).lower()
               for d in found):
            continue
        year, month = map(int, period.split("-"))
        month_name = date(year, month, 1).strftime("%B")
        last_day = calendar.monthrange(year, month)[1]
        file_bases = [
            f"ConsolidatedSEBIPortfolio{month_name}{year}.xlsx",
            f"ConsolidatedSebiPortfolio{month_name}{year}.xlsx",
            f"ConsolidatedSEBIPortfolio{month_name}{last_day}{year}.xlsx",
        ]
        folder_bases = [
            f"Consolidated-SEBI-Portfolio-as-on-{month_name}-{last_day},-{year}",
            f"Consolidated-Portfolio-as-on-{month_name}-{last_day},-{year}",
            f"Consolidated-SEBI-Portfolio-as-on-{month_name}-{year}",
            f"Consolidated-Portfolio-as-on-{month_name}-{year}",
        ]
        roots = (
            "https://vatseelabs-s3.kotakmf.com/FAD/Portfolios",
            "https://vatseelabs-s3.kotakmf.com/FormsDownloads/Portfolios",
        )
        found_candidate = False
        for root in roots:
            for folder in folder_bases:
                for filename in file_bases:
                    url = f"{root}/{folder}/{filename}"
                    try:
                        response = sess.get(url, headers=probe_headers, timeout=15)
                        body = response.content or b""
                        valid_xls = body[:2] == b"PK" or body[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
                        if response.status_code == 200 and len(body) > 1000 and valid_xls:
                            found.append(Disclosure(
                                amc="kotak", period=period, url=url,
                                filename=_filename_from_url(url), scheme="",
                                headers=probe_headers,
                            ))
                            print("KOTAK_CONSOLIDATED_PROBED", period, url)
                            found_candidate = True
                            break
                    except Exception:
                        continue
                if found_candidate:
                    break
            if found_candidate:
                break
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
        if (custom_disclosures is None or not disclosures) and slug != "invesco":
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
            descriptor = norm(
                scheme + " " + (getattr(disclosure, "filename", "") or "")
                + " " + (getattr(disclosure, "url", "") or "")
            )
            if slug == "kotak" and "fortnightly" in descriptor and "consolidated" not in descriptor:
                return False
            if not scheme or is_category_file(disclosure) or slug in {"boi", "bandhan", "kotak"}:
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
            headers = dict(getattr(disclosure, "headers", None) or {})
            canara_pdf = slug == "canararobeco" and disclosure.filename.lower().endswith(".pdf")
            invesco_pdf = slug == "invesco" and disclosure.filename.lower().endswith(".pdf")
            invesco_text = slug == "invesco" and disclosure.filename.lower().endswith(".txt")
            cached_body = getattr(disclosure, "cached_body", None)
            if slug == "invesco" and not invesco_pdf and not invesco_text:
                if cached_body is not None:
                    body = cached_body
                else:
                    request = Request(disclosure.url, headers=headers, method=disclosure.method)
                    with urlopen(request, timeout=45) as response:
                        body = response.read()
            elif canara_pdf or invesco_pdf or invesco_text:
                request_url = (
                    getattr(disclosure, "download_url", disclosure.url)
                    if invesco_text else disclosure.url
                )
                if invesco_text:
                    timeout = 45
                    request = Request(request_url, headers=headers, method="GET")
                    try:
                        with urlopen(request, timeout=timeout) as response:
                            body = response.read()
                    except Exception:
                        # Retry through Jina's browser renderer over HTTP/1.1.
                        browser_headers = {**headers, "X-Engine": "cf-browser-rendering"}
                        request = Request(request_url, headers=browser_headers, method="GET")
                        with urlopen(request, timeout=timeout) as response:
                            body = response.read()
                    if len(body) < 512:
                        raise ValueError(f"Jina Reader returned too little text ({len(body)} bytes)")
                else:
                    local_session = session("chrome")
                    response = local_session.get(disclosure.url, headers=headers, timeout=60)
                    if response.status_code == 403:
                        response = sess.get(disclosure.url, headers=headers, timeout=60)
                    response.raise_for_status()
                    body = response.content
                    if (canara_pdf or invesco_pdf) and body[:5] != b"%PDF-":
                        raise ValueError(f"not a PDF disclosure ({len(body)} bytes)")
            else:
                local_session = sess if slug == "boi" else session(getattr(mod, "IMPERSONATE", None))
                local_alt = session("chrome")
                response = local_session.request(
                    disclosure.method, disclosure.url,
                    headers=headers, data=disclosure.data, timeout=60,
                )
                if response.status_code == 403:
                    response = local_alt.request(
                        disclosure.method, disclosure.url,
                        headers=headers, data=disclosure.data, timeout=60,
                    )
                response.raise_for_status()
                body = response.content
                follow = getattr(mod, "follow", None)
                if follow:
                    body = follow(local_session, disclosure, body)
                if slug == "boi" and body.lstrip()[:1] == b"<":
                    html_text = body.decode("utf-8", "ignore")
                    raw_links = re.findall(
                        r"""(?:href|src|data-url|downloadUrl)\s*=\s*["']([^"']+)["']""",
                        html_text, re.I,
                    )
                    raw_links += re.findall(
                        r"""https?://[^"'\s<>]+\.(?:xlsx?|xlsm)(?:\?[^"'\s<>]*)?""",
                        html_text, re.I,
                    )
                    resolved = False
                    for raw_link in dict.fromkeys(raw_links):
                        candidate = urljoin(disclosure.url, html_lib.unescape(raw_link))
                        try:
                            file_response = local_session.get(
                                candidate, headers=headers, timeout=45
                            )
                            file_body = file_response.content or b""
                            valid_file = file_body[:2] == b"PK" or file_body[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
                            if file_response.status_code == 200 and len(file_body) > 512 and valid_file:
                                body = file_body
                                print("BOI_RESOLVED_HTML_DOWNLOAD", disclosure.period, candidate)
                                resolved = True
                                break
                        except Exception:
                            continue
                    if not resolved:
                        print("BOI_HTML_DEBUG", disclosure.period, disclosure.url,
                              "links", raw_links[:12],
                              "preview", html_text[:500].replace("\\n", " "))
            if len(body) < 512:
                raise ValueError(f"response too small ({len(body)} bytes)")
            save(disclosure, body)
            if canara_pdf:
                parsed = parse_canara_factsheet_pdf(
                    body, disclosure.period, disclosure.scheme, disclosure.filename
                )
            elif invesco_pdf:
                parsed = parse_invesco_factsheet_pdf(
                    body, disclosure.period, funds, disclosure.filename
                )
            elif invesco_text:
                parsed = parse_invesco_factsheet_text(
                    body, disclosure.period, funds, disclosure.filename
                )
            else:
                if body.lstrip()[:1] == b"<" and b"<html" in body[:2048].lower():
                    raise ValueError(f"not a spreadsheet ({len(body)} bytes)")
                parsed = parser(raw_path(disclosure), amc=slug, period=disclosure.period)
            for holding in parsed:
                holding.as_on = holding.as_on or month_end(disclosure.period).isoformat()
            if slug == "bandhan":
                print("AMC_PARSED_SCHEMES", disclosure.period,
                      sorted({(h.scheme or "").strip() for h in parsed if (h.scheme or "").strip()}))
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
                    if slug == "canararobeco":
                        traceback.print_exc()
                if idx % 10 == 0 or idx == len(selected):
                    print("AMC_PROGRESS", slug, idx, "/", len(selected), "downloaded", downloaded, "failed", failed)

        # Last-resort recovery from a public mirror of AMC statutory filings.
        # The mirror exposes the exact AMFI code, filing date, ISINs, quantities,
        # market values and NAV weights; prefer it only when it yields more
        # holdings than the direct AMC file/parser for that exact fund-month.
        if slug in {"invesco", "kotak", "bandhan"}:
            def belongs_to_fund(holding, fund):
                token = norm(str(fund.get("scheme_name") or ""))
                tokens = {token, *(norm(x) for x in SCHEME_ALIASES.get(token, []))}
                scheme_token = norm(str(getattr(holding, "scheme", "") or ""))
                return bool(scheme_token) and any(
                    t and (t in scheme_token or scheme_token in t) for t in tokens
                )

            mirror_targets = []
            for fund in funds:
                for period in fund.get("missing_periods") or []:
                    current_rows = [
                        h for h in by_period.get(period, [])
                        if belongs_to_fund(h, fund)
                    ]
                    # Compare every unresolved fund-month against the mirror;
                    # keep the larger validated holdings set, never merge two snapshots.
                    mirror_targets.append((fund, period, len(current_rows)))

            def fetch_mirror_pair(item):
                fund, period, current_count = item
                code = str(fund.get("scheme_code") or "").strip()
                if not code:
                    return None
                as_of = month_end(period).isoformat()
                url = (
                    "https://fund-holdings-browser.vercel.app/api/amfi/"
                    + code + "?as_of=" + as_of
                )
                headers = {
                    "User-Agent": "Mozilla/5.0",
                    "Accept": "application/json",
                }
                try:
                    mirror_session = session("chrome")
                    response = mirror_session.get(url, headers=headers, timeout=18)
                    if response.status_code == 403:
                        response = sess.get(url, headers=headers, timeout=18)
                    if response.status_code == 404:
                        return None
                    response.raise_for_status()
                    payload = response.json()
                    meta = payload.get("meta") or {}
                    scheme_data = payload.get("scheme") or {}
                    holdings_data = payload.get("holdings") or []
                    if str(scheme_data.get("amfi_code") or payload.get("amfi_code") or "") != code:
                        raise ValueError("mirror AMFI code mismatch")
                    if str(meta.get("as_of") or payload.get("as_of") or "") != as_of:
                        raise ValueError("mirror filing date mismatch")
                    if not isinstance(holdings_data, list) or not holdings_data:
                        return None
                    api_name = norm(str(scheme_data.get("name") or ""))
                    target_name = norm(str(fund.get("scheme_name") or ""))
                    aliases = {target_name, *(norm(x) for x in SCHEME_ALIASES.get(target_name, []))}
                    if api_name and not any(t and (t in api_name or api_name in t) for t in aliases):
                        raise ValueError("mirror scheme name mismatch")

                    mv_unit = str(meta.get("market_value_unit") or "").upper()
                    pct_unit = str(meta.get("pct_nav_unit") or "percent").lower()

                    def number(value):
                        if value is None or value == "":
                            return None
                        if isinstance(value, (int, float)):
                            return float(value)
                        try:
                            return float(str(value).replace(",", "").replace("₹", "").replace("%", "").strip())
                        except (TypeError, ValueError):
                            return None

                    source_file = str(meta.get("source_file") or "")
                    source_base = os.path.basename(urlparse(source_file).path or source_file)
                    source_base = re.sub(r"[^A-Za-z0-9._-]+", "_", source_base)[:70]
                    filename = f"mirror_{code}_{period}_{source_base or 'amc-source'}.json"
                    parsed_rows = []
                    seen = set()
                    for row in holdings_data:
                        name = str(row.get("instrument") or row.get("name") or "").strip()
                        isin = str(row.get("isin") or "").strip().upper()
                        key = isin or norm(name)
                        if not name or not key or key in seen:
                            continue
                        seen.add(key)
                        market_value = number(row.get("market_value"))
                        if market_value is not None:
                            if mv_unit == "INR":
                                market_value /= 100000
                            elif mv_unit in {"INR_CRORE", "INR_CRORES"}:
                                market_value *= 100
                            elif mv_unit not in {"INR_LAKH", "INR_LAKHS", "LAKH", "INR_LAC"}:
                                market_value = None
                        pct_nav = number(row.get("pct_nav"))
                        if pct_nav is not None and pct_unit in {"fraction", "decimal", "ratio"}:
                            pct_nav *= 100
                        parsed_rows.append(Holding(
                            amc=slug, period=period, as_on=as_of,
                            scheme=str(fund.get("scheme_name") or ""),
                            sheet=str(row.get("section") or row.get("holding_type") or "MIRROR_API"),
                            name=name, isin=isin, quantity=number(row.get("quantity")),
                            market_value_lakh=market_value, pct_nav=pct_nav,
                            source=filename,
                        ))
                    pct_values = [h.pct_nav for h in parsed_rows if h.pct_nav is not None]
                    pct_total = sum(pct_values)
                    if len(parsed_rows) < 5 or not (40 <= pct_total <= 150):
                        print("AMC_MIRROR_API_REJECTED", slug, period,
                              fund.get("scheme_name"), "rows", len(parsed_rows),
                              "pct_nav_sum", round(pct_total, 3))
                        return None
                    return {
                        "fund": fund, "period": period, "current_count": current_count,
                        "rows": parsed_rows, "body": response.content, "url": url,
                        "filename": filename, "source_file": source_file,
                    }
                except Exception as exc:
                    print("AMC_MIRROR_API_FAILED", slug, period,
                          fund.get("scheme_name"), str(exc)[:160])
                    return None

            if mirror_targets:
                print("AMC_MIRROR_API_TARGETS", slug, len(mirror_targets))
                with ThreadPoolExecutor(max_workers=8) as mirror_pool:
                    mirror_futures = [
                        mirror_pool.submit(fetch_mirror_pair, item)
                        for item in mirror_targets
                    ]
                    for future in as_completed(mirror_futures):
                        result = future.result()
                        if not result:
                            continue
                        fund = result["fund"]
                        period = result["period"]
                        mirror_rows = result["rows"]
                        if len(mirror_rows) <= result["current_count"]:
                            print("AMC_MIRROR_API_NOT_BETTER", slug, period,
                                  fund.get("scheme_name"), result["current_count"],
                                  len(mirror_rows))
                            continue
                        by_period[period] = [
                            h for h in by_period.get(period, [])
                            if not belongs_to_fund(h, fund)
                        ]
                        by_period[period].extend(mirror_rows)
                        manifest_rows.append({
                            "period": period,
                            "filename": result["filename"],
                            "url": result["url"],
                            "scheme": fund.get("scheme_name") or "",
                            "sha256": hashlib.sha256(result["body"]).hexdigest(),
                            "size": len(result["body"]),
                            "fetched": time.strftime("%Y-%m-%d"),
                        })
                        downloaded += 1
                        print("AMC_MIRROR_API_IMPORTED", slug, period,
                              fund.get("scheme_name"), "replaced_rows",
                              result["current_count"], "mirror_rows", len(mirror_rows),
                              "amc_source_file", result["source_file"] or "not supplied")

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
