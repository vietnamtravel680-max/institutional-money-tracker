create or replace function public.get_data_health_summary()
returns table(
  sort_order integer,dataset text,frequency text,latest_period date,
  record_count bigint,entity_count bigint,coverage_text text,
  detail text,source_url text,last_updated timestamptz
)
language sql stable security definer set search_path=public
as $$
with
nav as (select max(nav_date) latest_period,count(*) records,count(distinct scheme_code) entities,max(retrieved_at) updated from public.scheme_nav_history),
nav_cache as (select count(*) records,count(distinct scheme_code) entities,max(nav_date) latest_period,max(updated_at) updated from public.scheme_nav_latest),
aum_period as (select max(report_period) latest_period from public.scheme_aum_history),
aum as (select count(*) records,count(distinct scheme_code) entities,max(retrieved_at) updated from public.scheme_aum_history where report_period=(select latest_period from aum_period)),
monthly_period as (select max(report_month) latest_period from public.amfi_monthly_category_aum),
monthly as (
 select count(*) records,count(*) filter(where row_type='GROUP') groups,max(retrieved_at) updated,
 max(net_aum_inr_cr) filter(where row_type='ALL_TOTAL') total_aum,
 max(net_flows_inr_cr) filter(where row_type='ALL_TOTAL') net_flows
 from public.amfi_monthly_category_aum where report_month=(select latest_period from monthly_period)
),
portfolio_period as (select max(report_month) latest_period from public.portfolio_snapshots),
portfolio as (select count(*) records,count(distinct fund_id) funds,max(retrieved_at) updated from public.portfolio_snapshots where report_month=(select latest_period from portfolio_period)),
change_period as (select max(report_month) latest_period from public.fund_holding_changes),
changes as (select count(*) records,count(distinct fund_id) funds from public.fund_holding_changes where report_month=(select latest_period from change_period)),
change_coverage as (select * from public.get_top100_changes_coverage((select latest_period from change_period))),
ownership_period as (select max(quarter_end) latest_period from public.shareholding_disclosures),
ownership as (
 select count(*) records,count(distinct issuer_isin) issuers,
 count(*) filter(where investor_type='FII') fii,count(*) filter(where investor_type='DII') dii,
 count(*) filter(where investor_type='MUTUAL_FUND') mf,max(retrieved_at) updated
 from public.shareholding_disclosures where quarter_end=(select latest_period from ownership_period)
),
equity_universe as (select count(*) total from public.securities where instrument_type='EQUITY'),
price_period as (select max(quarter_end) latest_period from public.security_quarter_prices),
prices as (select count(*) records,count(distinct isin) securities,max(retrieved_at) updated from public.security_quarter_prices where quarter_end=(select latest_period from price_period)),
flow as (select max(flow_date) latest_period,count(*) records,count(distinct flow_date) sessions,max(retrieved_at) updated from public.institutional_flows where market_segment='NSE-CATEGORY-HISTORICAL'),
ranking as (select max(ranking_date) latest_period,count(*) filter(where is_in_top_100) top100,count(*) filter(where ranking_score is not null) eligible from public.funds where ranking_date=(select max(ranking_date) from public.funds))
select 1,'Mutual fund NAV','Daily',(select latest_period from nav),(select records from nav),(select entities from nav_cache),
 (select entities from nav_cache)::text||' schemes in latest-NAV directory',
 'Historical NAV observations are retained; the directory cache is refreshed after the daily AMFI import.',
 'https://www.amfiindia.com/spages/NAVAll.txt',(select updated from nav_cache)
union all
select 2,'Scheme-wise AUM','Quarterly',(select latest_period from aum_period),(select records from aum),(select entities from aum),
 (select entities from aum)::text||' schemes in latest quarterly report',
 'Official scheme-level Average AUM. The monthly AMFI report is category-level, not scheme-level.',
 'https://www.amfiindia.com/research-information/amfi-data',(select updated from aum)
union all
select 3,'Industry/category AUM and flows','Monthly',(select latest_period from monthly_period),(select records from monthly),(select groups from monthly),
 (select count(distinct report_month) from public.amfi_monthly_category_aum)::text||' monthly periods · '||(select groups from monthly)::text||' groups in latest report',
 'Latest total net AUM ₹'||round(coalesce((select total_aum from monthly),0))::text||' Cr; latest net flows ₹'||round(coalesce((select net_flows from monthly),0))::text||' Cr.',
 'https://www.amfiindia.com/research-information/amfi-monthly',(select updated from monthly)
union all
select 4,'Mutual-fund portfolio snapshots','Monthly',(select latest_period from portfolio_period),(select records from portfolio),(select funds from portfolio),
 (select funds from portfolio)::text||'/100 tracked Top 100 funds · '||(select records from portfolio)::text||' holding rows',
 'Month-end portfolio disclosures; fund coverage is reported for each month.',
 'https://www.amfiindia.com/online-center/portfolio-disclosure',(select updated from portfolio)
union all
select 5,'Monthly fund holding changes','Monthly',(select latest_period from change_period),(select records from changes),(select funds from changes),
 coalesce((select fund_count from change_coverage),0)::text||'/100 funds with adjacent-month comparison',
 'Quantity changes are calculated from consecutive monthly holdings; rupee-value changes also include market-price movement.',
 'https://www.amfiindia.com/online-center/portfolio-disclosure',
 (select max(retrieved_at) from public.portfolio_snapshots where report_month=(select latest_period from portfolio_period))
union all
select 6,'Stock-level FII / DII ownership','Quarterly',(select latest_period from ownership_period),(select records from ownership),(select issuers from ownership),
 (select issuers from ownership)::text||' / '||(select total from equity_universe)::text||' mapped NSE equities with latest filing',
 'DII includes mutual funds; MF is displayed as a subset. A missing company filing is unknown, not zero.',
 'https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern',(select updated from ownership)
union all
select 7,'Quarter-end NSE closing prices','Quarterly',(select latest_period from price_period),(select records from prices),(select securities from prices),
 (select securities from prices)::text||' / '||(select total from equity_universe)::text||' mapped NSE equities priced',
 'Used to calculate estimated position values from disclosed shares; not actual cash trades.',
 'https://www.nseindia.com',(select updated from prices)
union all
select 8,'Daily market-wide FII / DII flows','Daily',(select latest_period from flow),(select records from flow),(select sessions from flow),
 (select sessions from flow)::text||' historical exchange sessions',
 'Aggregate market cash-market totals, not stock-specific transaction data.',
 'https://www.nseindia.com/reports/fii-dii',(select updated from flow)
union all
select 9,'Dynamic Top 100 ranking','Daily',(select latest_period from ranking),(select eligible from ranking),(select top100 from ranking),
 (select top100 from ranking)::text||' ranked funds from '||(select eligible from ranking)::text||' eligible funds',
 'Score: 50% AUM percentile + 30% 3-year CAGR percentile + 20% 1-year return percentile.',
 'https://www.amfiindia.com',(select max(updated_at) from public.funds where is_in_top_100);
$$;
grant execute on function public.get_data_health_summary() to anon,authenticated,service_role;
