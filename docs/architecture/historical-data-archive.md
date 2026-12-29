# Historical data archive architecture

Status: design and implementation specification only. No production rows are moved or deleted by this document.

## Objective

Keep Supabase as the operational PostgreSQL database while placing bulky, read-mostly historical series in Cloudflare R2. Preserve the full available history and keep the current public dashboard working throughout migration.

## Verified source tables

The following figures are from the live database's `pg_total_relation_size` audit (table heap plus indexes); they are approximate and will change as ingestion continues.

| Table | Approx. total size | Approx. heap | Approx. indexes | Rows (catalog estimate) |
|---|---:|---:|---:|---:|
| scheme_nav_history | 141.9 MB | 92.1 MB | 49.7 MB | 387,831 |
| portfolio_snapshots | 121.2 MB | 72.8 MB | 48.4 MB | 243,767 |
| fund_holding_changes | 120.1 MB | 68.8 MB | 51.3 MB | 220,557 |
| scheme_aum_history | 65.5 MB | 35.4 MB | 30.0 MB | 95,200 |
| shareholding_disclosures | 22.1 MB | 10.8 MB | 11.2 MB | 50,643 |

The four largest tables are approximately 448.6 MB combined using decimal MB. Catalog row estimates may differ from exact API counts. Re-run the audit immediately before any migration.

## Keep in Supabase

- funds and securities master records
- scheme_nav_latest
- current/latest portfolio and holding-change periods
- latest stock ownership and market-wide flows
- rankings, data-health cache and compact analytical aggregates
- any tables/functions required by existing public RPCs until their consumers are migrated

Live audit update (2026-12-29): the current foreign-key query returned no FK constraints involving these four candidate tables, and the current view scan returned no dependent public views. This does not rule out dependencies in SQL functions, policies, triggers, scheduled jobs or application code; those still require inventory before any read-path switch. The current pg_stat_user_indexes snapshot showed scans against every listed index, so no index has been proposed for removal.

## Archive candidates

1. `scheme_nav_history`: partition by scheme-code prefix and calendar year, or by year/month if file sizes require it.
2. `portfolio_snapshots`: partition by report month; preserve fund UUID, ISIN, raw security name, quantity, INR market value, portfolio weight, source URL, retrieval timestamp and parser version.
3. `fund_holding_changes`: partition by report month; preserve previous/current period, fund UUID, ISIN, quantities, values, change type and corporate-action review flag.
4. `scheme_aum_history`: partition by report year or report period; preserve all source and scheme metadata.

Use Parquet with Zstandard compression for bulk analytical partitions. Publish a small JSON manifest and, where browser access requires it, compact JSON lookup indexes for common stock/fund/month queries. Do not load whole Parquet files into the browser.

## Object layout

```
archive/v1/nav/year=YYYY/part-....parquet
archive/v1/portfolio_snapshots/report_month=YYYY-MM/part-....parquet
archive/v1/fund_holding_changes/report_month=YYYY-MM/part-....parquet
archive/v1/scheme_aum/report_year=YYYY/part-....parquet
archive/v1/manifests/<dataset>.json
archive/v1/checksums/<dataset>/<partition>.sha256
```

Object keys are immutable and versioned. A new export must never silently overwrite a previously verified object.

## Manifest contract

Each partition manifest must include:
- schema_version and archive_version
- dataset and partition key
- source table and source reporting period
- exported_at timestamp
- row_count and distinct entity count
- min/max business dates
- byte size, compression and content type
- SHA-256 checksum
- source database snapshot/export watermark
- validation status and validation timestamp

Never publish a partition as ready until its checksum and row-level validation pass.

## Retrieval architecture

- Keep current-period and common dashboard queries in Supabase.
- Add a server-side Cloudflare Worker read API for archive lookups.
- Worker accepts allow-listed dataset, entity identifier and period parameters only.
- Worker resolves those parameters through the manifest/index and returns only the requested entity/period slice.
- Cache immutable archive responses aggressively; cache manifests briefly.
- Never expose Supabase service-role credentials or R2 write credentials to the browser.
- Keep archive objects private unless a deliberate public-read design is reviewed; prefer Worker-mediated reads initially.

## Safe migration sequence

1. Inventory every table, index, constraint, policy, view, RPC/function and frontend query touching a candidate table.
2. Capture a recoverable backup and record the source database snapshot/watermark.
3. Export one small pilot partition without changing production reads.
4. Verify schema, exact row count, distinct keys, null distributions, date bounds, numeric totals and SHA-256.
5. Read the same pilot partition through a staging Worker and compare results with Supabase.
6. Add dual-read comparison telemetry; keep Supabase as the source of truth.
7. Switch one historical endpoint at a time behind a feature flag, with immediate fallback to Supabase.
8. Observe production results and performance before expanding to additional partitions.
9. Only after every consumer is migrated and a restore test succeeds, consider deleting archived rows in small, bounded batches.
10. Keep a documented rollback window and do not remove the final verified backup.

## Critical constraints

- Do not delete or truncate production data as part of initial implementation.
- Do not remove foreign keys or change public RPC grants casually.
- Preserve all existing historical records, including gaps; do not zero-fill missing fund-months.
- Do not describe month-to-month portfolio changes as transaction-level buys/sells.
- Preserve source URLs and parser versions.
- Keep current API responses backward-compatible until each frontend consumer is deliberately migrated.

## Pilot exporter

`pipeline/archive_export.py` exports one explicitly selected date partition (or one NAV calendar year) through the Supabase REST API. It writes deterministic gzip-compressed CSV, validates decompression and row count, and creates a SHA-256 checksum plus JSON manifest. It writes only local workflow-run files and never updates or deletes source rows. The manual workflow `.github/workflows/archive-pilot.yml` defaults to no R2 upload; R2 upload must be explicitly enabled at dispatch and requires `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `CLOUDFLARE_ACCOUNT_ID` and `R2_BUCKET_NAME` secrets. Both archive object and manifest keys include the checksum to prevent silent replacement.

The selected initial pilot partition has been checked against live SQL counts: November 2026 `portfolio_snapshots` contains 7,530 rows across 100 funds; November 2026 `fund_holding_changes` contains 7,126 rows across 98 funds. September 2026 `scheme_aum_history` contains 8,583 rows across 8,583 scheme codes. These are source-side reconciliation baselines, not yet completed exports.

## Read-only archive API worker

The R2 pilot read path is implemented in `workers/archive-api/src/index.js`. It reads a per-partition `latest.json` pointer, validates the manifest and its SHA-256 metadata, checks object size and gzip/source-immutability declarations, then streams the private R2 object. Endpoints are:

- `GET /health`
- `GET /v1/pilot/{dataset}/{partition}` — returns the compressed archive object
- `GET /v1/pilot/{dataset}/{partition}/manifest` — returns the validated manifest

The upload workflow now writes immutable data and manifest objects with SHA-256 custom metadata, then updates the small `latest.json` pointer. The Worker bucket binding is named `ARCHIVE_BUCKET` and expects the R2 bucket `institutional-money-archive`. The manual deployment workflow requires GitHub secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`; the upload workflow separately requires the R2 S3 credentials. The API worker is not yet deployed and no frontend reads have been switched to it.

Offline worker tests cover archive retrieval, manifest retrieval, invalid datasets/partitions, missing pointers and path-escape rejection.

For the exact Cloudflare bucket, GitHub secret and manual workflow steps, see [the R2 pilot setup checklist](r2-setup-checklist.md). Credentials should be stored only as GitHub Actions secrets and must never be sent in chat or committed to the repository.

## Implementation prerequisites

- Cloudflare R2 bucket and credentials configured as GitHub Actions secrets and Worker secrets by the project owner.
- Cloudflare Worker deployment target and routing reviewed.
- Python Parquet tooling pinned in the pipeline lockfile.
- Backup and restore test completed.
- Pilot export and validation workflow passing.
- No storage cleanup until all prerequisites and rollback tests pass.
