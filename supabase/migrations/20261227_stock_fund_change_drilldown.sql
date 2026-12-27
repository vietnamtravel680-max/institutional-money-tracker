create index if not exists fund_holding_changes_isin_month_idx
  on public.fund_holding_changes (isin,report_month);
create index if not exists fund_holding_changes_fund_month_idx
  on public.fund_holding_changes (fund_id,report_month);

drop function if exists public.get_stock_fund_latest_changes(text);
create function public.get_stock_fund_latest_changes(p_isin text)
returns table(
  report_month date,
  fund_id uuid,
  scheme_code text,
  scheme_name text,
  amc_name text,
  change_type text,
  previous_quantity numeric,
  current_quantity numeric,
  quantity_change numeric,
  quantity_change_pct numeric,
  previous_value_inr numeric,
  current_value_inr numeric,
  value_change_inr numeric,
  corporate_action_review boolean
)
language sql stable security definer set search_path=public
as $$
  with latest as (
    select max(report_month) report_month
    from public.fund_holding_changes
    where isin=p_isin
  )
  select c.report_month,f.id,f.scheme_code,f.scheme_name,f.amc_name,c.change_type,
    c.previous_quantity,c.current_quantity,c.quantity_change,c.quantity_change_pct,
    c.previous_value_inr,c.current_value_inr,c.value_change_inr,c.corporate_action_review
  from public.fund_holding_changes c
  join public.funds f on f.id=c.fund_id
  where c.isin=p_isin and c.report_month=(select latest.report_month from latest)
  order by c.value_change_inr desc nulls last;
$$;

drop function if exists public.get_stock_fund_change_history(text,date);
create function public.get_stock_fund_change_history(p_isin text,p_from date default null)
returns table(
  report_month date,
  funds_added integer,
  funds_increased integer,
  funds_reduced integer,
  funds_exited integer,
  review_rows integer,
  net_quantity_change numeric,
  net_value_change_inr numeric,
  positive_value_change_inr numeric,
  negative_value_change_inr numeric,
  current_value_inr numeric
)
language sql stable security definer set search_path=public
as $$
  select c.report_month,
    count(*) filter(where c.change_type='NEW_ENTRY')::integer,
    count(*) filter(where c.change_type='INCREASED')::integer,
    count(*) filter(where c.change_type='REDUCED')::integer,
    count(*) filter(where c.change_type='EXIT')::integer,
    count(*) filter(where c.corporate_action_review)::integer,
    sum(coalesce(c.quantity_change,0))::numeric,
    sum(coalesce(c.value_change_inr,0))::numeric,
    sum(greatest(coalesce(c.value_change_inr,0),0))::numeric,
    sum(least(coalesce(c.value_change_inr,0),0))::numeric,
    sum(coalesce(c.current_value_inr,0))::numeric
  from public.fund_holding_changes c
  where c.isin=p_isin and (p_from is null or c.report_month>=p_from)
  group by c.report_month
  order by c.report_month;
$$;

grant execute on function public.get_stock_fund_change_history(text,date) to anon,authenticated,service_role;
grant execute on function public.get_stock_fund_latest_changes(text) to anon,authenticated,service_role;
