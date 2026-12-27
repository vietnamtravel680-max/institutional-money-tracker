create or replace function public.get_top100_holdings_periods()
returns table(report_month date,fund_count bigint,row_count bigint)
language sql stable security definer set search_path=public
as $$
  select p.report_month,count(distinct p.fund_id)::bigint,count(*)::bigint
  from public.portfolio_snapshots p
  join public.funds f on f.id=p.fund_id
  where f.is_in_top_100=true
  group by p.report_month
  order by p.report_month desc;
$$;
grant execute on function public.get_top100_holdings_periods() to anon,authenticated,service_role;

create or replace function public.get_top100_changes_periods()
returns table(report_month date,fund_count bigint,row_count bigint)
language sql stable security definer set search_path=public
as $$
  select c.report_month,count(distinct c.fund_id)::bigint,count(*)::bigint
  from public.fund_holding_changes c
  join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id
  group by c.report_month
  order by c.report_month desc;
$$;
grant execute on function public.get_top100_changes_periods() to anon,authenticated,service_role;
