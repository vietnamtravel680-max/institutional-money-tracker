"""Backfill AMFI monthly category-level AUM, AAUM and flows.

AMFI's monthly Excel report is category-level, not per-scheme. The importer
keeps this data separate from quarterly scheme-wise Average AUM history.
"""
from __future__ import annotations

import calendar
import re
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests
import xlrd
from supabase import create_client

INDEX_URL = "https://www.amfiindia.com/research-information/amfi-monthly"
HISTORY_START = date(2023, 12, 1)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; InstitutionalMoneyTracker/1.0)",
    "Accept": "text/html,application/vnd.ms-excel,application/octet-stream,*/*",
    "Referer": INDEX_URL,
}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
LOWER_ROMAN = re.compile(r"^(?=[ivxlcdm]+$)[ivxlcdm]+$")
UPPER_GROUPS = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII"}
SECTION_CODES = {"A", "B", "C"}


class ExcelLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href")
        if href and re.search(r"am[a-z]{3}\d{4}repo\.xls(?:$|\?)", href, re.I):
            self.links.append(urljoin(INDEX_URL, href))


def as_text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def as_decimal(value):
    if value in (None, ""):
        return Decimal("0")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not value.is_integer():
            return Decimal(str(value))
        return Decimal(str(int(value)))
    raw = str(value).strip().replace(",", "")
    if raw in ("-", "—", "–", "NA", "N/A"):
        return Decimal("0")
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        return Decimal("0")
    return result if result.is_finite() else Decimal("0")


def month_from_url(url):
    filename = urlparse(url).path.rsplit("/", 1)[-1]
    match = re.fullmatch(r"am([a-z]{3})(\d{4})repo\.xls", filename, re.I)
    if not match:
        raise ValueError(f"Unrecognised AMFI monthly report URL: {url}")
    month = MONTHS.get(match.group(1).lower())
    year = int(match.group(2))
    if not month:
        raise ValueError(f"Unknown month code in {filename}")
    return date(year, month, calendar.monthrange(year, month)[1])


def find_header_row(sheet):
    for row_index in range(min(sheet.nrows, 20)):
        labels = [as_text(sheet.cell_value(row_index, col)).lower() for col in range(sheet.ncols)]
        joined = " | ".join(labels)
        if "scheme name" in joined and "average" in joined and "asset" in joined:
            return row_index, labels
    raise RuntimeError(f"Could not find MCR_Report header in {sheet.name}")


def workbook_category_rows(content: bytes, report_month: date, source_url: str):
    book = xlrd.open_workbook(file_contents=content)
    if "MCR_Report" not in book.sheet_names():
        raise RuntimeError(f"No MCR_Report sheet in {source_url}")
    sheet = book.sheet_by_name("MCR_Report")
    header_index, labels = find_header_row(sheet)
    header_map = {name: i for i, name in enumerate(labels) if name}

    def col_contains(term, fallback):
        for name, idx in header_map.items():
            if term in name:
                return idx
        return fallback

    c_code = 0
    c_label = col_contains("scheme name", 1)
    c_schemes = col_contains("no. of schemes", 2)
    c_folios = col_contains("no. of folios", 3)
    c_mobilized = col_contains("funds mobilized", 4)
    c_redemptions = col_contains("repurchase", 5)
    c_net = col_contains("net inflow", 6)
    c_aum = col_contains("net assets under management as", 7)
    c_aaum = col_contains("average net assets", 8)

    groups = defaultdict(lambda: {
        "scheme_count": Decimal(0), "folio_count": Decimal(0),
        "mobilized": Decimal(0), "redemptions": Decimal(0),
        "net_flows": Decimal(0), "net_aum": Decimal(0), "monthly_aaum": Decimal(0),
    })
    section = "Unclassified"
    group = "Unclassified"
    leaf_count = 0

    for row_index in range(header_index + 1, sheet.nrows):
        raw_code = as_text(sheet.cell_value(row_index, c_code))
        label = as_text(sheet.cell_value(row_index, c_label))
        if not label:
            continue
        code = raw_code.strip()
        if code in SECTION_CODES:
            section = label
            group = "Unclassified"
            continue
        if code.upper() in UPPER_GROUPS:
            group = label
            continue
        if not LOWER_ROMAN.fullmatch(code.lower()):
            continue

        scheme_count = as_decimal(sheet.cell_value(row_index, c_schemes))
        folio_count = as_decimal(sheet.cell_value(row_index, c_folios))
        mobilized = as_decimal(sheet.cell_value(row_index, c_mobilized))
        redemptions = as_decimal(sheet.cell_value(row_index, c_redemptions))
        net_flows = as_decimal(sheet.cell_value(row_index, c_net))
        net_aum = as_decimal(sheet.cell_value(row_index, c_aum))
        monthly_aaum = as_decimal(sheet.cell_value(row_index, c_aaum))
        if scheme_count <= 0 and net_aum == 0 and monthly_aaum == 0:
            continue

        acc = groups[(section, group)]
        acc["scheme_count"] += scheme_count
        acc["folio_count"] += folio_count
        acc["mobilized"] += mobilized
        acc["redemptions"] += redemptions
        acc["net_flows"] += net_flows
        acc["net_aum"] += net_aum
        acc["monthly_aaum"] += monthly_aaum
        leaf_count += 1

    if not groups or leaf_count == 0:
        raise RuntimeError(f"No category-level rows parsed from {source_url}")

    now = datetime.now(timezone.utc).isoformat()
    records = []
    total = {k: Decimal(0) for k in (
        "scheme_count", "folio_count", "mobilized", "redemptions",
        "net_flows", "net_aum", "monthly_aaum"
    )}
    for (section_name, group_name), values in sorted(groups.items()):
        for key in total:
            total[key] += values[key]
        records.append({
            "report_month": report_month.isoformat(),
            "row_type": "GROUP",
            "section_name": section_name,
            "group_name": group_name,
            "scheme_count": int(values["scheme_count"]),
            "folio_count": int(values["folio_count"]),
            "funds_mobilized_inr_cr": str(values["mobilized"]),
            "redemptions_inr_cr": str(values["redemptions"]),
            "net_flows_inr_cr": str(values["net_flows"]),
            "net_aum_inr_cr": str(values["net_aum"]),
            "monthly_aaum_inr_cr": str(values["monthly_aaum"]),
            "source_url": source_url,
            "retrieved_at": now,
        })
    records.append({
        "report_month": report_month.isoformat(),
        "row_type": "ALL_TOTAL",
        "section_name": "ALL",
        "group_name": "All schemes",
        "scheme_count": int(total["scheme_count"]),
        "folio_count": int(total["folio_count"]),
        "funds_mobilized_inr_cr": str(total["mobilized"]),
        "redemptions_inr_cr": str(total["redemptions"]),
        "net_flows_inr_cr": str(total["net_flows"]),
        "net_aum_inr_cr": str(total["net_aum"]),
        "monthly_aaum_inr_cr": str(total["monthly_aaum"]),
        "source_url": source_url,
        "retrieved_at": now,
    })
    return records, leaf_count


def main():
    supabase_url = __import__("os").environ.get("SUPABASE_URL")
    supabase_key = __import__("os").environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_url or not supabase_key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY")
    client = create_client(supabase_url, supabase_key)
    session = requests.Session()
    session.headers.update(HEADERS)

    response = session.get(INDEX_URL, timeout=60)
    response.raise_for_status()
    parser = ExcelLinkParser()
    parser.feed(response.text)
    links = sorted(set(parser.links), key=month_from_url)
    links = [u for u in links if month_from_url(u) >= HISTORY_START]
    if not links:
        raise RuntimeError("No monthly AMFI Excel links found on the official index.")

    existing_rows = client.table("amfi_monthly_category_aum").select("report_month").execute().data or []
    existing = {x["report_month"] for x in existing_rows}
    latest_month = max(month_from_url(u) for u in links)
    imported_months = []
    failures = []

    for file_url in links:
        period = month_from_url(file_url)
        age_months = (latest_month.year - period.year) * 12 + latest_month.month - period.month
        if period.isoformat() in existing and age_months > 2:
            continue
        try:
            file_response = session.get(file_url, timeout=90)
            file_response.raise_for_status()
            records, category_rows = workbook_category_rows(file_response.content, period, file_url)
            all_total = next((r for r in records if r["row_type"] == "ALL_TOTAL"), None)
            if not all_total or int(all_total["scheme_count"]) < 100:
                raise RuntimeError(f"Unexpected monthly scheme count for {period}: {all_total}")
            for start in range(0, len(records), 500):
                client.table("amfi_monthly_category_aum").upsert(
                    records[start:start+500],
                    on_conflict="report_month,row_type,section_name,group_name"
                ).execute()
            imported_months.append(period.isoformat())
            print("MONTHLY_AUM_IMPORTED", period.isoformat(),
                  "leaf_categories", category_rows, "rows_written", len(records),
                  "schemes", all_total["scheme_count"],
                  "net_aum_cr", all_total["net_aum_inr_cr"],
                  "monthly_aaum_cr", all_total["monthly_aaum_inr_cr"])
        except Exception as exc:
            failures.append((period.isoformat(), str(exc)[:300]))
            print("MONTHLY_AUM_FAILED", period.isoformat(), str(exc)[:300])
        time.sleep(0.15)

    if latest_month.isoformat() not in imported_months:
        raise RuntimeError(
            f"Latest official monthly workbook {latest_month} was not imported. "
            f"Failures: {failures[-5:]}"
        )
    print("MONTHLY_AUM_RESULT", {
        "months_imported": imported_months,
        "latest_month": latest_month.isoformat(),
        "failed_months": failures,
    })


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"MONTHLY AUM IMPORT FAILED: {exc}", file=sys.stderr)
        raise
