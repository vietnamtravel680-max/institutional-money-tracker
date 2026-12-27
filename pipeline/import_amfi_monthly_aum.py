"""Backfill AMFI monthly category-level AUM, AAUM and flows.

AMFI's monthly Excel report is category-level, not per-scheme. The importer
keeps this data separate from quarterly scheme-wise Average AUM history.
"""
from __future__ import annotations

import calendar
import os
from io import BytesIO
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
from openpyxl import load_workbook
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


def workbook_sheets(content: bytes):
    """Read both legacy BIFF .xls and OOXML .xlsx AMFI publications."""
    if content[:4] == b"PK\x03\x04":
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        sheets = {
            name: [list(row) for row in workbook[name].iter_rows(values_only=True)]
            for name in workbook.sheetnames
        }
        workbook.close()
        fmt = "xlsx"
    else:
        workbook = xlrd.open_workbook(file_contents=content)
        sheets = {}
        for name in workbook.sheet_names():
            sheet = workbook.sheet_by_name(name)
            sheets[name] = [sheet.row_values(i) for i in range(sheet.nrows)]
        fmt = "xls"
    return sheets, fmt


def find_header_row(rows):
    for row_index in range(min(len(rows), 25)):
        labels = [as_text(value).lower() for value in rows[row_index]]
        joined = " | ".join(labels)
        if "scheme name" in joined and "average" in joined and "asset" in joined:
            return row_index, labels
    raise RuntimeError("No report header with scheme name and average assets found")


def workbook_category_rows(content: bytes, report_month: date, source_url: str):
    sheets, file_format = workbook_sheets(content)
    candidates = []
    for candidate_sheet, rows in sheets.items():
        try:
            header_index, labels = find_header_row(rows)
            name_score = 10 if "mcr" in candidate_sheet.lower() else 0
            candidates.append((name_score, candidate_sheet, rows, header_index, labels))
        except RuntimeError:
            continue
    if not candidates:
        raise RuntimeError(
            f"No sheet with AMFI scheme/category AUM headers in {list(sheets)} "
            f"({file_format}) for {source_url}"
        )
    _, sheet_name, sheet_rows, header_index, labels = sorted(
        candidates, key=lambda item: item[0], reverse=True
    )[0]
    print("MONTHLY_AUM_WORKBOOK", report_month.isoformat(),
          "format", file_format, "sheets", list(sheets), "selected", sheet_name)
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

    for row_index in range(header_index + 1, len(sheet_rows)):
        row = sheet_rows[row_index] + [None] * max(0, 11 - len(sheet_rows[row_index]))
        raw_code = as_text(row[c_code])
        label = as_text(row[c_label])
        if not label:
            continue
        code = raw_code.strip()
        if code in SECTION_CODES:
            section = label
            group = "Unclassified"
            continue
        if code in UPPER_GROUPS:
            group = label
            continue
        if not LOWER_ROMAN.fullmatch(code.lower()):
            continue

        scheme_count = as_decimal(row[c_schemes])
        folio_count = as_decimal(row[c_folios])
        mobilized = as_decimal(row[c_mobilized])
        redemptions = as_decimal(row[c_redemptions])
        net_flows = as_decimal(row[c_net])
        net_aum = as_decimal(row[c_aum])
        monthly_aaum = as_decimal(row[c_aaum])
        if scheme_count <= 0 and net_aum == 0 and monthly_aaum == 0:
            continue

        if section == "Open ended Schemes":
            group = {
                "Growth/Equity Oriented Schemes": "Equity Schemes",
                "Income/Debt Oriented Schemes": "Debt Schemes",
                "Solution Oriented Schemes **": "Solution Oriented Schemes",
            }.get(group, group)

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
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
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
