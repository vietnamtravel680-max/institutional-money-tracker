# Institutional Lens — 40-feature implementation tracker

Last audited: 2026-12-30  
Branch: `main`  
Product acceptance rule: a feature is **Complete** only when it has a working user interface, real source-backed data, a documented calculation, an interaction/drill-down where specified, and automated coverage. A heading, static card, or mock number does not count.

## Current verified foundation

| Data / capability | Current implementation | Frequency / limitation |
|---|---|---|
| Direct Growth NAV and dynamic Top 100 | AMFI NAV ingestion, return calculation and ranking | NAV daily; ranking refreshed after ingestion |
| Fund AUM | AMFI scheme-wise AUM history | Quarterly source cadence |
| Top 100 monthly portfolios | `portfolio_snapshots` and AMC-specific ingestion | Monthly; latest known coverage 100 funds |
| Fund month-on-month changes | `fund_holding_changes` | Monthly; net disclosed holding change, not a transaction ledger |
| Stock-level FII/DII ownership | NSE shareholding-pattern XBRL and SQL RPC | Quarterly |
| Daily market-wide FII/DII flows | NSE category-wise cash-market data | Daily; not stock-specific |
| Quarter-end stock price mapping | NSE price history | Used for approximate marked-to-market position values |
| Public app | Dashboard, Stocks, Funds, Screeners, Portfolios, AUM, Flows, Methodology | Static frontend + Supabase read API |
| Archive pilot | Exporter and read-only R2 Worker code/tests | Not deployed; no production data moved |

## Feature-by-feature delivery status

Statuses reflect what is currently verified in the repository, not what is planned.

| # | Feature | Status | Required data / acceptance test |
|---:|---|---|---|
| 1 | Institutional Accumulation Radar | Partial | Unified monthly MF + quarterly FII/DII signals, separate cadence labels, evidence drill-down and sortable ranked results |
| 2 | Smart Money Conviction Score | Partial | Explainable weighted score with coverage/confidence, missing-data penalties and component breakdown |
| 3 | Institutional Rotation Tracker | Planned | Period-over-period sector/stock ownership and MF portfolio-weight rotation; monthly/quarterly series kept distinct |
| 4 | New Institutional Entry Detector | Partial | First observed position distinguished from true new entry; require prior history and source coverage |
| 5 | Institutional Exit Warning | Partial | Confirmed full exit versus missing/unmapped disclosure; show last observed date and confidence |
| 6 | Quiet Accumulation Detector | Planned | Multi-month MF position/weight increases before large price moves, with minimum coverage and liquidity controls |
| 7 | Multi-Institution Consensus | Partial | Count and breadth of independent funds/institutions accumulating; MF subset of DII not double-counted |
| 8 | Institutional Disagreement Monitor | Planned | Contrasting institution/fund-level direction, concentration and period alignment |
| 9 | FII vs DII Battle Monitor | Partial | Quarterly company ownership comparison plus daily market-wide flows in a separate panel |
| 10 | Institutional Buying Before Price Breakout | Planned | Time-aligned historical disclosures and daily prices; no look-ahead bias in event studies |
| 11 | Fund Manager Favourite Stocks | Partial | Current monthly fund breadth, weight and concentration, with fund drill-down |
| 12 | Emerging Favourite Detector | Planned | Multi-month breadth/weight acceleration and first-seen cohort logic |
| 13 | High-Conviction Position Builder | Planned | Position weight, change, number of funds, concentration and disclosure recency |
| 14 | Best Fund Ideas Consensus | Partial | Cross-fund consensus ranked by breadth, weight and change; avoid treating duplicate schemes as independent managers |
| 15 | Fund Manager Portfolio Changes | Partial | Monthly adds, exits, increases, decreases, corporate-action review and history |
| 16 | Fund House Intelligence | Planned | AMC-level portfolio breadth, flows/AUM, overlap and performance with consistent universe |
| 17 | Portfolio Concentration Alert | Planned | Top holdings, HHI, sector concentration and change over time |
| 18 | Hidden Small-Cap Discoveries | Planned | Market-cap classification, liquidity and institutional breadth; no unsupported size labels |
| 19 | Fund Overlap Opportunity Finder | Partial | Pairwise overlap, shared positions, unique holdings and weight differences |
| 20 | Fund Manager Conviction Changes | Planned | Month-on-month portfolio-weight changes, adjusted for corporate actions and fund size |
| 21 | Institutional + Fundamental Opportunity Screener | Planned | Verified fundamentals joined by security identifier with freshness and source citations |
| 22 | Accumulation vs Valuation Matrix | Planned | Institutional evidence versus current valuation metrics and historical bands |
| 23 | Institutional Ownership vs Earnings Growth | Planned | Time-aligned quarterly ownership and reported earnings growth |
| 24 | Price vs Institutional Buying Divergence | Planned | Price return versus observed disclosed stake/portfolio changes; no inferred trades |
| 25 | Earnings Surprise + Institutional Accumulation | Planned | Reported versus consensus earnings only where licensed/public data is available |
| 26 | Sector Leadership Predictor | Planned | Sector breadth, relative strength, flows and earnings; output as evidence not certainty |
| 27 | Valuation Re-rating Watchlist | Planned | Valuation change, earnings revisions and institutional breadth |
| 28 | Institutional Ownership Quality | Planned | Institution type, concentration, persistence, recency and disclosure completeness |
| 29 | Promoter vs Institutional Behaviour | Planned | Promoter and institutional shareholding categories from the same filing periods |
| 30 | Small-Cap to Mid-Cap Discovery | Planned | Verified market-cap history, liquidity, earnings and institutional progression |
| 31 | Investment Opportunity Ranking | Partial | Composite score with auditable components, coverage confidence, risk flags and filters |
| 32 | Buy Zone and Valuation Range | Planned | Fundamental valuation model with assumptions and sensitivity; never fabricated price targets |
| 33 | Risk-Reward Calculator | Planned | User inputs, scenario probabilities, downside/upside and break-even |
| 34 | Portfolio Allocation Optimiser | Planned | User holdings/constraints, covariance assumptions, concentration and stress tests |
| 35 | Position Sizing Calculator | Planned | Portfolio value, risk budget, stop distance and maximum position caps |
| 36 | Entry Timing Intelligence | Planned | Price/volume/volatility and institutional evidence with explicit timeframe |
| 37 | Institutional Signal Backtester | Planned | Point-in-time data, survivorship/look-ahead controls, costs and benchmark comparison |
| 38 | Stock Thesis Tracker | Planned | Saved thesis, evidence, invalidation conditions and dated change log |
| 39 | Opportunity Alert Engine | Planned | User-defined conditions, deduplication, freshness and delivery channel |
| 40 | What Changed Today? | Planned | Daily changes across NAV, rankings, market flows, new disclosures and source-health status |

## Delivery sequence

### Phase 1 — Reliable institutional evidence
1. Stabilise live smoke tests and deployment verification.
2. Build monthly MF stock-accumulation intelligence from `portfolio_snapshots` and `fund_holding_changes`: number of funds increasing/decreasing, net disclosed value change, weight change, new/exited positions and fund drill-down.
3. Build fund consensus and emerging-favourite views from the same monthly source.
4. Add explicit coverage, reporting month, corporate-action caveats and missing-data states.

### Phase 2 — Ownership, rotation and quality
5. Improve quarterly FII/DII accumulation, entry/exit and disagreement logic.
6. Add sector rotation and institutional ownership quality.
7. Join price history for divergence and event studies without interpolating quarterly ownership into monthly observations.

### Phase 3 — Fundamental and valuation research
8. Add fundamentals only from auditable public sources and stable identifiers.
9. Build valuation, earnings, promoter behaviour and re-rating screens with freshness labels.

### Phase 4 — Portfolio decision tools
10. Build calculators, allocation/risk controls, timing and backtesting.
11. Add thesis tracking, alerts and daily change digest.

## Non-negotiable data and UX rules

- Never turn missing observations into zero.
- Never describe disclosed position-value changes as actual purchases/sales.
- Never infer stock-specific FII/DII flow from aggregate market-wide daily flow.
- Mutual funds are a component of DII; do not add them on top of DII.
- Preserve source reporting cadence: NAV daily, fund portfolios monthly, stock ownership quarterly, market-wide cash flows daily.
- Label every chart with unit, date range, reporting cadence and source/definition.
- Use monthly bars for monthly holdings/value changes; do not interpolate quarterly ownership into monthly points.
- Every score must show its component weights, evidence, coverage and limitations.
- Every company/fund row should drill into its underlying evidence.
- Premium terminal styling must remain consistent across all eight routes, responsive layouts and accessible controls.

## Release gate

Do not call the product finished until all 40 rows have been moved to Complete with evidence, the live site has passed browser smoke tests, and the actual deployed pages have been checked. Features dependent on unavailable or non-free source data must be marked as blocked with the exact missing source—not simulated.
