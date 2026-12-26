create index if not exists portfolio_snapshots_isin_month_idx
  on public.portfolio_snapshots (isin, report_month);
create index if not exists portfolio_snapshots_fund_month_idx
  on public.portfolio_snapshots (fund_id, report_month);

create or replace function public.get_stock_fund_exposure(p_isin text,p_from date default null)
returns table(report_month date,market_value_inr numeric,fund_count integer)
language sql security definer set search_path=public
as $$
  select p.report_month,sum(coalesce(p.market_value_inr,0))::numeric,
         count(distinct p.fund_id)::integer
  from public.portfolio_snapshots p
  join public.funds f on f.id=p.fund_id
  where p.isin=p_isin and f.is_in_top_100=true
    and (p_from is null or p.report_month>=p_from)
  group by p.report_month order by p.report_month;
$$;

create or replace function public.get_stock_fund_latest_holders(p_isin text)
returns table(report_month date,scheme_name text,amc_name text,portfolio_weight_pct numeric,market_value_inr numeric)
language sql security definer set search_path=public
as $$
  with latest as (
    select max(p.report_month) report_month
    from public.portfolio_snapshots p
    join public.funds f on f.id=p.fund_id
    where p.isin=p_isin and f.is_in_top_100=true
  )
  select p.report_month,f.scheme_name,f.amc_name,
         sum(coalesce(p.portfolio_weight_pct,0))::numeric,
         sum(coalesce(p.market_value_inr,0))::numeric
  from public.portfolio_snapshots p
  join public.funds f on f.id=p.fund_id
  where p.isin=p_isin and f.is_in_top_100=true
    and p.report_month=(select latest.report_month from latest)
  group by p.report_month,f.scheme_name,f.amc_name
  order by sum(coalesce(p.market_value_inr,0)) desc;
$$;

grant execute on function public.get_stock_fund_exposure(text,date) to anon,authenticated,service_role;
grant execute on function public.get_stock_fund_latest_holders(text) to anon,authenticated,service_role;
