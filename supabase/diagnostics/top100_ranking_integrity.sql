-- Read-only Top 100 ranking integrity checks.
-- Run in the Supabase SQL Editor. No data is changed.

-- 1) Latest ranking snapshot: candidate pool, rank range and Top 100 count.
with latest as (
  select max(ranking_date) as ranking_date from public.fund_rankings
)
select
  r.ranking_date,
  count(*) as scored_candidates,
  count(*) filter (where r.rank between 1 and 100) as top_100_count,
  count(distinct r.rank) as distinct_ranks,
  min(r.rank) as lowest_rank,
  max(r.rank) as highest_rank,
  count(distinct r.methodology_version) as methodology_versions
from public.fund_rankings r
join latest l using (ranking_date)
group by r.ranking_date;

-- 2) Confirm the funds table's live Top 100 flags match the latest snapshot.
with latest as (
  select max(ranking_date) as ranking_date from public.fund_rankings
)
select
  count(*) filter (
    where f.is_in_top_100 is distinct from coalesce(r.rank between 1 and 100, false)
  ) as flag_rank_mismatches,
  count(*) filter (where f.is_in_top_100 and r.fund_id is null) as flagged_without_rank,
  count(*) filter (where r.rank between 1 and 100 and not f.is_in_top_100) as ranked_but_flag_false,
  count(*) filter (
    where f.is_in_top_100
      and (f.plan <> 'Direct Plan' or f.category not ilike '%equity%')
  ) as outside_declared_universe
from public.funds f
left join public.fund_rankings r
  on r.fund_id = f.id
 and r.ranking_date = (select ranking_date from latest);

-- 3) Count the current candidate pool using the same core eligibility fields.
select
  count(*) as eligible_candidates
from public.funds
where plan = 'Direct Plan'
  and category ilike '%equity%'
  and latest_aum_inr is not null
  and return_1y_pct is not null
  and return_3y_cagr_pct is not null;

-- 4) Check that every current Top 100 fund has AUM in the latest
-- scheme-wise AMFI reporting period and a recent Direct Growth NAV.
with latest_aum as (
  select max(report_period) as report_period from public.scheme_aum_history
),
latest_nav as (
  select scheme_code, max(nav_date) as nav_date
  from public.scheme_nav_history
  where plan = 'Direct' and "option" = 'Growth'
  group by scheme_code
)
select
  (select report_period from latest_aum) as latest_aum_period,
  count(*) as top_100_funds,
  count(*) filter (where a.scheme_code is not null) as with_latest_period_aum,
  count(*) filter (
    where n.nav_date >= current_date - interval '30 days'
      and n.nav_date <= current_date
  ) as with_nav_within_30_days
from public.funds f
left join public.scheme_aum_history a
  on a.scheme_code = f.scheme_code
 and a.report_period = (select report_period from latest_aum)
left join latest_nav n using (scheme_code)
where f.is_in_top_100;
