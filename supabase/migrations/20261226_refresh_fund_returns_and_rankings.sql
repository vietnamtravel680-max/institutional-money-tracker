-- Refresh 1Y/3Y Direct Growth NAV returns and publish the agreed composite ranking.
-- Universe: Direct Plan schemes in equity-labelled AMFI categories with all inputs present.
create or replace function public.refresh_fund_returns_and_rankings()
returns jsonb
language plpgsql
security invoker
as $$
declare
  updated_returns integer := 0;
  ranked_count integer := 0;
  run_date date := current_date;
begin
  with eligible as (
    select f.scheme_code
    from public.funds f
    where f.plan = 'Direct Plan' and f.category ilike '%equity%'
  ),
  latest as (
    select distinct on (h.scheme_code) h.scheme_code, h.nav_date, h.nav
    from public.scheme_nav_history h
    join eligible e using (scheme_code)
    where h.plan = 'Direct' and h."option" = 'Growth'
    order by h.scheme_code, h.nav_date desc
  ),
  calculated as (
    select l.scheme_code,
      case when y.nav is not null and y.nav > 0
        then ((l.nav / y.nav) - 1) * 100 end as return_1y_pct,
      case when t.nav is not null and t.nav > 0 and l.nav_date > t.nav_date
        then (power(l.nav / t.nav, 365.25 / (l.nav_date - t.nav_date)) - 1) * 100
      end as return_3y_cagr_pct
    from latest l
    left join lateral (
      select h.nav, h.nav_date from public.scheme_nav_history h
      where h.scheme_code=l.scheme_code and h.plan='Direct' and h."option"='Growth'
        and h.nav_date <= l.nav_date - interval '1 year'
      order by h.nav_date desc limit 1
    ) y on true
    left join lateral (
      select h.nav, h.nav_date from public.scheme_nav_history h
      where h.scheme_code=l.scheme_code and h.plan='Direct' and h."option"='Growth'
        and h.nav_date <= l.nav_date - interval '3 years'
      order by h.nav_date desc limit 1
    ) t on true
  )
  update public.funds f
  set return_1y_pct=c.return_1y_pct, return_3y_cagr_pct=c.return_3y_cagr_pct, updated_at=now()
  from calculated c
  where f.scheme_code=c.scheme_code
    and (f.return_1y_pct is distinct from c.return_1y_pct
      or f.return_3y_cagr_pct is distinct from c.return_3y_cagr_pct);
  get diagnostics updated_returns = row_count;

  with eligible as (
    select f.id, f.scheme_code, f.latest_aum_inr, f.return_1y_pct, f.return_3y_cagr_pct
    from public.funds f
    where f.plan='Direct Plan' and f.category ilike '%equity%'
      and f.latest_aum_inr is not null
      and f.return_1y_pct is not null and f.return_3y_cagr_pct is not null
  ),
  scored as (
    select e.*,
      percent_rank() over(order by latest_aum_inr)*100 as aum_pct,
      percent_rank() over(order by return_1y_pct)*100 as ret1_pct,
      percent_rank() over(order by return_3y_cagr_pct)*100 as ret3_pct
    from eligible e
  ),
  ranked as (
    select s.*,
      0.50*aum_pct + 0.30*ret3_pct + 0.20*ret1_pct as score,
      row_number() over(order by 0.50*aum_pct + 0.30*ret3_pct + 0.20*ret1_pct desc,
        latest_aum_inr desc, scheme_code) as fund_rank
    from scored s
  ),
  updated as (
    update public.funds f
    set ranking_score=r.score, ranking_date=run_date,
      is_in_top_100=(r.fund_rank<=100), updated_at=now()
    from ranked r where f.id=r.id
    returning f.id, r.aum_pct, r.ret1_pct, r.ret3_pct, r.score, r.fund_rank
  )
  insert into public.fund_rankings(
    ranking_date,fund_id,aum_percentile,return_1y_percentile,return_3y_percentile,
    composite_score,rank,methodology_version
  )
  select run_date,id,aum_pct,ret1_pct,ret3_pct,score,fund_rank,'v1' from updated
  on conflict(ranking_date,fund_id) do update set
    aum_percentile=excluded.aum_percentile,
    return_1y_percentile=excluded.return_1y_percentile,
    return_3y_percentile=excluded.return_3y_percentile,
    composite_score=excluded.composite_score,
    rank=excluded.rank,
    methodology_version=excluded.methodology_version;
  get diagnostics ranked_count = row_count;

  return jsonb_build_object(
    'returns_rows_updated',updated_returns,'ranked_funds',ranked_count,
    'ranking_date',run_date,
    'methodology','50% AUM percentile + 30% 3Y CAGR percentile + 20% 1Y return percentile',
    'universe','Direct-plan equity-category schemes with complete AUM, 1Y and 3Y data'
  );
end;
$$;

grant execute on function public.refresh_fund_returns_and_rankings() to service_role;
grant select, insert, update on table public.fund_rankings to service_role;
grant select on table public.fund_rankings to anon;
