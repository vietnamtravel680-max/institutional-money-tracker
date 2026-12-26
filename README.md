# Institutional Money Tracker

A public, free-tier-first research website for Indian equity mutual-fund holdings and institutional flows.

## Scope
- Equity: flexi-cap, mid-cap and small-cap schemes.
- Top 100 selection: 50% AUM percentile + 30% 3-year CAGR percentile + 20% 1-year return percentile.
- 36-month portfolio history, where source disclosures are available.
- Monthly mutual-fund portfolio snapshots and month-on-month holding changes.
- Daily aggregate FII/DII cash-market flows.
- Quarterly FII/DII shareholding changes where official disclosures permit.

## Important data definitions
A change between two monthly disclosed portfolios is a **net holding change**, not a transaction ledger. It can reflect buys, sells, corporate actions, mergers, lending, or classification changes. Corporate actions must be reviewed before interpreting quantity changes as accumulation/distribution.

Daily NSE FII/DII flows are aggregate market-level flows, not stock-level flows. Stock-level institutional ownership is generally observed through quarterly shareholding disclosures. The site keeps these measures separate.

## Deploy
1. Create a public GitHub repository and upload this project.
2. Create a Supabase project; run `supabase/schema.sql` in SQL Editor.
3. Create a Cloudflare Pages project connected to GitHub:
   - Framework: None
   - Build command: blank
   - Output directory: `frontend`
4. Add GitHub Actions secrets only after configuring the ingestion job:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY` (never expose this in browser code)

The first version is a working static dashboard shell with honest empty states. It does not pretend to contain live financial data until source adapters and credentials are configured and validated.

## Free-tier reality
The intended recurring infrastructure cost is ₹0 using free tiers and a `*.pages.dev` URL. Free quotas, source access rules, traffic limits and provider policies apply. A custom domain, paid market-data feed, or scaling beyond free quotas may cost money.
