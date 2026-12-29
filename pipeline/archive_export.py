"""Create a validated, read-only Supabase historical archive export.

The exporter never updates or deletes source rows. It defaults to a dry run.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

DATASETS = {
    "portfolio_snapshots": {
        "filter": "report_month",
        "order": "fund_id,report_month,security_name_raw",
        "entity": "fund_id",
    },
    "fund_holding_changes": {
        "filter": "report_month",
        "order": "fund_id,report_month,isin,security_name",
        "entity": "fund_id",
    },
    "scheme_aum_history": {
        "filter": "report_period",
        "order": "scheme_code,report_period",
        "entity": "scheme_code",
    },
    "scheme_nav_history": {
        "filter": "nav_date",
        "order": "scheme_code,nav_date",
        "entity": "scheme_code",
    },
}
PAGE_SIZE = 1000


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(DATASETS), required=True)
    parser.add_argument(
        "--period", required=True,
        help="Exact YYYY-MM-DD reporting date for holdings/AUM; YYYY for NAV.",
    )
    parser.add_argument("--output-dir", default="archive-export")
    parser.add_argument("--dry-run", action="store_true", default=True,
                        help="Validate and write local files only (default).")
    return parser.parse_args()


def period_filter(dataset: str, period: str) -> tuple[str, str]:
    column = DATASETS[dataset]["filter"]
    if dataset == "scheme_nav_history":
        if len(period) != 4 or not period.isdigit():
            raise ValueError("NAV period must be a four-digit year, e.g. 2026.")
        return f"{column}=gte.{period}-01-01&{column}=lt.{int(period) + 1}-01-01", period
    datetime.strptime(period, "%Y-%m-%d")
    return f"{column}=eq.{period}", period


def fetch_rows(base_url: str, key: str, dataset: str, filter_query: str):
    url = f"{base_url.rstrip('/')}/rest/v1/{dataset}"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    }
    rows = []
    offset = 0
    with requests.Session() as session:
        while True:
            response = session.get(
                url,
                params={
                    "select": "*",
                    "order": DATASETS[dataset]["order"],
                },
                headers={**headers, "Range": f"{offset}-{offset + PAGE_SIZE - 1}"},
                timeout=90,
                # PostgREST filters are appended as raw query parameters below.
            )
            # Reissue with filter parameters encoded by requests, avoiding raw URL concatenation.
            response.raise_for_status()
            page = response.json()
            if not isinstance(page, list):
                raise RuntimeError(f"Unexpected REST response for {dataset}: expected a row list.")
            rows.extend(page)
            if len(page) < PAGE_SIZE:
                break
            offset += PAGE_SIZE
    return rows


def main():
    args = parse_args()
    base_url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not base_url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the workflow secrets.")

    # Use an explicit filter in the request URL. Keep the filter expression separate
    # from the order/range parameters so dates are URL-encoded safely.
    filter_expr, partition = period_filter(args.dataset, args.period)
    column = DATASETS[args.dataset]["filter"]
    if args.dataset == "scheme_nav_history":
        filter_params = {f"{column}": f"gte.{partition}-01-01"}
        upper_params = {f"{column}": f"lt.{int(partition) + 1}-01-01"}
    else:
        filter_params = {column: f"eq.{partition}"}
        upper_params = {}

    url = f"{base_url.rstrip('/')}/rest/v1/{args.dataset}"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    }
    rows = []
    offset = 0
    with requests.Session() as session:
        while True:
            params = {
                "select": "*",
                "order": DATASETS[args.dataset]["order"],
                **filter_params,
                **upper_params,
            }
            response = session.get(
                url, params=params,
                headers={**headers, "Range": f"{offset}-{offset + PAGE_SIZE - 1}"},
                timeout=90,
            )
            response.raise_for_status()
            page = response.json()
            if not isinstance(page, list):
                raise RuntimeError("Supabase REST returned a non-list payload.")
            rows.extend(page)
            print(f"Fetched {len(rows)} rows from {args.dataset}.")
            if len(page) < PAGE_SIZE:
                break
            offset += PAGE_SIZE

    if not rows:
        raise RuntimeError("Selected partition is empty; refusing to create an archive manifest.")

    columns = list(rows[0].keys())
    if any(list(row.keys()) != columns for row in rows):
        raise RuntimeError("Row schema changed during export; refusing to write inconsistent CSV.")

    output_dir = Path(args.output_dir) / args.dataset / partition
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=columns, extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    csv_bytes = csv_buffer.getvalue().encode("utf-8")
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0, filename="") as gz:
        gz.write(csv_bytes)
    archive_bytes = compressed.getvalue()
    checksum = hashlib.sha256(archive_bytes).hexdigest()

    archive_name = f"part-{checksum[:16]}.csv.gz"
    archive_path = output_dir / archive_name
    archive_path.write_bytes(archive_bytes)

    # Verify the written gzip can be decoded and contains the expected data rows.
    with gzip.open(archive_path, "rt", encoding="utf-8", newline="") as stream:
        verified_count = sum(1 for _ in csv.DictReader(stream))
    if verified_count != len(rows):
        raise RuntimeError(f"Row validation failed: expected {len(rows)}, decoded {verified_count}.")

    entity_field = DATASETS[args.dataset]["entity"]
    manifest = {
        "archive_version": "v1-pilot",
        "schema_version": 1,
        "dataset": args.dataset,
        "partition": partition,
        "source_table": f"public.{args.dataset}",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "row_count": len(rows),
        "distinct_entities": len({str(row.get(entity_field)) for row in rows}),
        "columns": columns,
        "file": archive_name,
        "file_bytes": len(archive_bytes),
        "compression": "gzip",
        "content_type": "text/csv",
        "sha256": checksum,
        "validation": {
            "gzip_decode": "passed",
            "decoded_row_count": verified_count,
            "source_rows_modified": False,
            "source_rows_deleted": False,
        },
        "mode": "dry-run-local-export",
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output_dir / "sha256.txt").write_text(f"{checksum}  {archive_name}\n", encoding="utf-8")

    print(json.dumps({
        "dataset": args.dataset,
        "partition": partition,
        "rows": len(rows),
        "distinct_entities": manifest["distinct_entities"],
        "archive": str(archive_path),
        "manifest": str(manifest_path),
        "sha256": checksum,
        "source_rows_modified": False,
        "source_rows_deleted": False,
    }, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ARCHIVE EXPORT FAILED: {exc}", file=sys.stderr)
        raise
