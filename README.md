# Institutional Money Tracker

A public, free-tier-first research dashboard for Indian equity mutual-fund rankings, portfolio holdings and institutional ownership/flows.

## Automated data architecture

- **NAV and scheme universe:** official AMFI NAVAll daily feed. Scheme codes, plan, option and category are ingested; historical NAV is retained.
- **AUM:** official AMFI scheme-wise Average AUM report. This is a quarterly reporting series, not a daily AUM feed.
- **Returns and rankings:** NAV-derived 1-year return and 3-year CAGR are recalculated from Direct Growth NAV observations. The ranking is recalculated from the eligible universe, not from a hand-maintained fund list.
- **Top 100 methodology:** the universe includes all eligible Direct Plan equity mutual-fund schemes across AMFI equity-labelled categories (not Flexi Cap alone), including equity index-fund categories where AMFI labels them as equity. Debt, hybrid and non-equity categories are excluded. Ranking score = 50% AUM percentile + 30% 3-year CAGR percentile + 20% 1-year return percentile. Eligibility requires reported scheme-level AUM, a Direct Growth NAV no older than 30 days, and enough NAV history to calculate both 1-year return and 3-year CAGR. The eligible universe and ranking are recalculated after source refreshes, so membership can change; a newly launched fund cannot qualify until it has the required history.
- **Monthly portfolio holdings:** each AMC publishes its own downloadable portfolio file; there is no single universal workbook with identical columns for every AMC. The all-AMC ingestion job uses AMC-specific discovery/parsing adapters from the MIT-licensed [india-mutual-funds-info project](https://github.com/captn3m0/india-mutual-funds-info) as a collection/parser layer. Imported holdings retain the original AMC disclosure URL when available. The job maps AMFI scheme codes to the parsed AMC scheme records and imports the latest 36 months for the dynamically ranked Top 100.
- **Daily FII/DII flows:** NSE provisional cash-market CSV exports, including NSE-only and combined NSE+BSE+MSEI figures. Historical NSE category-wise FPI/DII cash-market observations are backfilled from NSE-published category data via the FII Markets API; the daily DII series covers banks, insurers and mutual funds, not every DII category.
- **Quarterly stock ownership:** shareholding-pattern XBRL filings retrieved through NSE's corporate shareholding data endpoint. Aggregate foreign and domestic institutional categories are stored separately.

## Update schedules

- NAV, latest AMFI AUM and ranking refresh: daily GitHub Actions workflow.
- Portfolio holdings: monthly, after the statutory disclosure window.
- NSE FII/DII cash-market flows: weekdays after market close.
- Stock-level shareholding disclosures: quarterly, after filing deadlines.
- NSE symbol mapping: refreshed from the official NSE equity master.

## Important data definitions

A month-on-month change between two disclosed mutual-fund portfolios is a **net holding change**, not a transaction ledger. It can reflect purchases, sales, corporate actions, mergers, lending, or classification changes. Corporate actions must be reviewed before interpreting quantity changes as accumulation/distribution.

Daily NSE FII/DII figures are aggregate market-wide cash-market flows, not stock-specific trades. Stock-level institutional ownership is measured from quarterly shareholding disclosures. These are different datasets and must not be conflated.

NAV is daily, AUM is quarterly, mutual-fund portfolios are monthly (debt schemes may disclose more frequently), and company shareholding is quarterly. The dashboard displays each dataset's own reporting date.

## Public research interface

- Eight linked views: dashboard, stocks, mutual funds, screeners, portfolio consensus, AUM, market flows and methodology/data health.
- Global stock and Top 100 fund search is available in the shared header; Ctrl/Command+K focuses it. Results open shareable stock/fund deep links.
- Stock research separates quarterly FII/FPI and total DII disclosures from monthly mutual-fund portfolio changes. Mutual funds are a subset of DII and are not added twice.
- Holdings/value changes are shown as monthly bars; reported disclosure frequencies are preserved rather than interpolated into artificial monthly observations.
- Daily Top 100 ranking snapshots are retained in `fund_rankings`. The public membership comparison shows entries, exits and rank movement between the latest snapshots. Historical snapshots begin on 26 December 2026; older Top 100 membership is not reconstructed.
- The fund research page includes a two-fund portfolio-overlap analyser using the latest common monthly holdings, mapped ISINs and disclosed portfolio weights. Missing weights remain unavailable rather than being treated as zero.

## Archive migration status

A manual, read-only historical archive exporter is available at `pipeline/archive_export.py`. It exports one selected partition to compressed CSV, validates row count and SHA-256, and writes a manifest. Its GitHub Actions workflow does not upload to R2 unless explicitly enabled. A read-only R2 Worker is implemented under `workers/archive-api/`; it validates pointers/manifests and streams immutable archive objects. No production rows are deleted or moved, the Worker is not yet deployed, and the frontend does not yet depend on R2. Offline tests cover the exporter and Worker. An R2 bucket plus R2 S3 credentials and Cloudflare deployment credentials are still required before the upload/retrieval pilot can be validated. The exact setup steps are documented in [the R2 pilot checklist](docs/architecture/r2-setup-checklist.md).

## Quality checks

The live browser smoke test exercises all eight public routes, stock/fund search and deep links, charts, CSV exports, data-health explanations, daily Top 100 history, and tablet/mobile navigation. It fails on JavaScript exceptions, Supabase REST errors or failed site requests. Offline tests cover the archive exporter's validation and fail-closed behavior.

## Infrastructure

- GitHub Actions: scheduled ingestion and validation.
- Supabase: PostgreSQL database and read API.
- Cloudflare Pages: static public frontend.

The project is designed for free tiers. Provider quotas, source availability and terms apply. A custom domain, paid market-data feed, or usage beyond free quotas may cost money.

## Secrets

GitHub Actions uses `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. The service-role key must never be placed in browser code or committed to the repository. The frontend uses only the public publishable key.
