drop function if exists public.get_top100_changes_summary(date);
create function public.get_top100_changes_summary(p_report_month date)
returns table(
  isin text,
  security_name text,
  increased_funds bigint,
  reduced_funds bigint,
  net_quantity numeric,
  net_value_inr numeric,
  review_funds bigint,
  active_funds bigint
)
language sql stable security definer set search_path=public
as $$
  with fund_stock as (
    select c.isin::text isin,c.fund_id,
      max(c.security_name)::text security_name,
      bool_and(c.previous_quantity is null) previous_is_null,
      bool_and(c.current_quantity is null) current_is_null,
      sum(coalesce(c.quantity_change,0))::numeric quantity_change,
      sum(coalesce(c.value_change_inr,0))::numeric value_change_inr,
      bool_or(coalesce(c.corporate_action_review,false)) review
    from public.fund_holding_changes c
    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id
    where c.report_month=p_report_month and c.isin like 'INE%'
    group by c.isin,c.fund_id
  ),
  classified as (
    select fs.*,
      case
        when fs.previous_is_null and not fs.current_is_null then 'NEW_ENTRY'
        when fs.current_is_null and not fs.previous_is_null then 'EXIT'
        when fs.quantity_change>0 then 'INCREASED'
        when fs.quantity_change<0 then 'REDUCED'
        else 'UNCHANGED'
      end::text movement
    from fund_stock fs
  )
  select c.isin,max(c.security_name)::text,
    count(*) filter(where c.movement in ('INCREASED','NEW_ENTRY'))::bigint,
    count(*) filter(where c.movement in ('REDUCED','EXIT'))::bigint,
    sum(c.quantity_change)::numeric,
    sum(c.value_change_inr)::numeric,
    count(*) filter(where c.review)::bigint,
    count(*) filter(where c.movement<>'UNCHANGED')::bigint
  from classified c
  group by c.isin
  having count(*) filter(where c.movement<>'UNCHANGED')>0
  order by abs(sum(c.value_change_inr)) desc nulls last;
$$;
grant execute on function public.get_top100_changes_summary(date) to anon,authenticated,service_role;
