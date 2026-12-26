create or replace function public.get_top100_holdings_summary(p_report_month date)
returns table(
  isin text,
  security_name text,
  fund_count bigint,
  market_value_inr numeric,
  fund_names text[]
)
language sql
stable
as $$
  select p.isin::text,
         coalesce(max(s.security_name),max(p.security_name_raw))::text,
         count(distinct p.fund_id),
         sum(coalesce(p.market_value_inr,0))::numeric,
         array_agg(distinct f.scheme_name order by f.scheme_name)
  from public.portfolio_snapshots p
  join public.funds f on f.id=p.fund_id
  join public.securities s on s.isin=p.isin and s.instrument_type='EQUITY'
  where p.report_month=p_report_month
    and f.is_in_top_100=true
    and p.isin is not null
  group by p.isin
  order by sum(coalesce(p.market_value_inr,0)) desc;
$$;

create or replace function public.get_top100_changes_summary(p_report_month date)
returns table(
  isin text,
  security_name text,
  increased_funds bigint,
  reduced_funds bigint,
  net_quantity numeric,
  net_value_inr numeric
)
language sql
stable
as $$
  select c.isin::text,
         coalesce(max(s.security_name),max(c.security_name))::text,
         count(distinct c.fund_id) filter (where c.change_type in ('INCREASED','NEW_ENTRY')),
         count(distinct c.fund_id) filter (where c.change_type in ('REDUCED','EXIT')),
         sum(coalesce(c.quantity_change,0))::numeric,
         sum(coalesce(c.value_change_inr,0))::numeric
  from public.fund_holding_changes c
  join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id
  join public.securities s on s.isin=c.isin and s.instrument_type='EQUITY'
  where c.report_month=p_report_month and c.isin is not null
  group by c.isin
  having sum(coalesce(c.quantity_change,0)) <> 0
  order by sum(coalesce(c.quantity_change,0)) desc;
$$;
