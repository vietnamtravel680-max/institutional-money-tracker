# Institutional Money Tracker

A public, free-tier-first research dashboard for Indian equity mutual-fund rankings, portfolio holdings and institutional ownership/flows.

## Automated data architecture

- **NAV and scheme universe:** official AMFI NAVAll daily feed. Scheme codes, plan, option and category are ingested; historical NAV is retained.
- **AUM:** official AMFI scheme-wise Average AUM report. This is a quarterly reporting series, not a daily AUM feed.
- **Returns and rankings:** NAV-derived 1-year return and 3-year CAGR are recalculated from Direct Growth NAV observations. The ranking is recalculated from the eligible universe, not from a hand-maintained fund list.
- **Top 100 methodology:** 50% AUM percentile + 30% 3-year CAGR percentile + 20% 1-year return percentile. Eligibility requires Direct Plan, an equity-labelled category, AUM, 1-year return and 3-year CAGR. A newly launched fund cannot qualify until it has the required history.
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

## Infrastructure

- GitHub Actions: scheduled ingestion and validation.
- Supabase: PostgreSQL database and read API.
- Cloudflare Pages: static public frontend.

The project is designed for free tiers. Provider quotas, source availability and terms apply. A custom domain, paid market-data feed, or usage beyond free quotas may cost money.

## Secrets

GitHub Actions uses `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. The service-role key must never be placed in browser code or committed to the repository. The frontend uses only the public publishable key.
