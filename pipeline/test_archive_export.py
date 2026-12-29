"""Offline unit tests for the read-only historical archive exporter."""
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

MODULE_PATH = Path(__file__).with_name("archive_export.py")
SPEC = importlib.util.spec_from_file_location("archive_export", MODULE_PATH)
archive_export = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(archive_export)


class FakeResponse:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        return None

    def json(self):
        return self.rows


class FakeSession:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, params, headers, timeout):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        return FakeResponse(self.pages.pop(0) if self.pages else [])


class ArchiveExporterTests(unittest.TestCase):
    def test_period_validation(self):
        self.assertEqual(archive_export.validate_period("scheme_nav_history", "2026"), "2026")
        self.assertEqual(archive_export.validate_period("portfolio_snapshots", "2026-11-30"), "2026-11-30")
        with self.assertRaises(ValueError):
            archive_export.validate_period("scheme_nav_history", "2026-11-30")
        with self.assertRaises(ValueError):
            archive_export.validate_period("portfolio_snapshots", "2026-11")

    def test_main_writes_verified_local_archive_without_source_mutation(self):
        rows = [
            {"fund_id": "fund-a", "report_month": "2026-11-30", "security_name_raw": "Alpha Ltd", "value_inr": 100.5},
            {"fund_id": "fund-b", "report_month": "2026-11-30", "security_name_raw": "Beta Ltd", "value_inr": 200.0},
        ]
        session = FakeSession([rows])
        with tempfile.TemporaryDirectory() as tmp:
            argv = [
                "archive_export.py", "--dataset", "portfolio_snapshots",
                "--period", "2026-11-30", "--output-dir", tmp,
            ]
            with patch.dict(os.environ, {
                "SUPABASE_URL": "https://example.supabase.co",
                "SUPABASE_SERVICE_ROLE_KEY": "unit-test-key",
            }), patch.object(sys, "argv", argv), patch.object(archive_export.requests, "Session", return_value=session):
                archive_export.main()

            partition_dir = Path(tmp) / "portfolio_snapshots" / "2026-11-30"
            manifest = json.loads((partition_dir / "manifest.json").read_text(encoding="utf-8"))
            archive_path = partition_dir / manifest["file"]
            self.assertTrue(archive_path.exists())
            self.assertEqual(manifest["row_count"], 2)
            self.assertEqual(manifest["distinct_entities"], 2)
            self.assertEqual(manifest["sha256"], hashlib.sha256(archive_path.read_bytes()).hexdigest())
            with gzip.open(archive_path, "rt", encoding="utf-8") as stream:
                self.assertEqual(len(list(__import__("csv").DictReader(stream))), 2)
            self.assertFalse(manifest["validation"]["source_rows_modified"])
            self.assertFalse(manifest["validation"]["source_rows_deleted"])
            self.assertEqual(len(session.calls), 1)
            self.assertEqual(session.calls[0]["params"]["report_month"], "eq.2026-11-30")

    def test_empty_partition_fails_closed(self):
        session = FakeSession([[]])
        with tempfile.TemporaryDirectory() as tmp:
            argv = [
                "archive_export.py", "--dataset", "portfolio_snapshots",
                "--period", "2026-11-30", "--output-dir", tmp,
            ]
            with patch.dict(os.environ, {
                "SUPABASE_URL": "https://example.supabase.co",
                "SUPABASE_SERVICE_ROLE_KEY": "unit-test-key",
            }), patch.object(sys, "argv", argv), patch.object(archive_export.requests, "Session", return_value=session):
                with self.assertRaisesRegex(RuntimeError, "partition is empty"):
                    archive_export.main()


if __name__ == "__main__":
    unittest.main()
