-- Replace the blanket "any quantity change" flag with a narrowly defined
-- possible corporate-action review heuristic. Large quantity changes are only
-- flagged when the reported position value stayed broadly stable. This is a
-- review signal, not proof of a split or bonus.
create or replace function public.refresh_fund_holding_changes()
returns integer
language plpgsql
security definer
set search_path=public
set statement_timeout='300s'
as $function$
declare
  changed_rows integer := 0;
begin
  with month_pairs as (
    select report_month,
           lag(report_month) over(order by report_month) previous_report_month
    from (select distinct report_month from public.portfolio_snapshots) m
  ),
  valid_pairs as (
    select report_month,previous_report_month
    from month_pairs
    where previous_report_month is not null
      and (
        extract(year from report_month)*12+extract(month from report_month)
        -extract(year from previous_report_month)*12-extract(month from previous_report_month)
      )=1
  ),
  fund_pairs as (
    select vp.report_month,vp.previous_report_month,c.fund_id
    from valid_pairs vp
    join (select distinct report_month,fund_id from public.portfolio_snapshots) c
      on c.report_month=vp.report_month
    join (select distinct report_month,fund_id from public.portfolio_snapshots) p
      on p.report_month=vp.previous_report_month and p.fund_id=c.fund_id
  ),
  all_keys as (
    select fp.report_month,fp.previous_report_month,c.fund_id,c.isin,c.security_name_raw
    from fund_pairs fp
    join public.portfolio_snapshots c
      on c.report_month=fp.report_month and c.fund_id=fp.fund_id
    where c.isin is not null
    union
    select fp.report_month,fp.previous_report_month,p.fund_id,p.isin,p.security_name_raw
    from fund_pairs fp
    join public.portfolio_snapshots p
      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id
    where p.isin is not null
  ),
  compared as (
    select k.report_month,k.previous_report_month,k.fund_id,k.isin,k.security_name_raw,
      p.quantity previous_quantity,c.quantity current_quantity,
      p.market_value_inr previous_value_inr,c.market_value_inr current_value_inr,
      (p.fund_id is not null) has_previous,(c.fund_id is not null) has_current
    from all_keys k
    left join public.portfolio_snapshots p
      on p.report_month=k.previous_report_month
      and p.fund_id=k.fund_id and p.isin=k.isin
      and p.security_name_raw=k.security_name_raw
    left join public.portfolio_snapshots c
      on c.report_month=k.report_month
      and c.fund_id=k.fund_id and c.isin=k.isin
      and c.security_name_raw=k.security_name_raw
  )
  insert into public.fund_holding_changes (
    fund_id,report_month,previous_report_month,isin,security_name,
    previous_quantity,current_quantity,quantity_change,quantity_change_pct,
    previous_value_inr,current_value_inr,value_change_inr,
    change_type,corporate_action_review
  )
  select fund_id,report_month,previous_report_month,isin,security_name_raw,
    previous_quantity,current_quantity,
    case
      when has_previous and has_current
        and (previous_quantity is null or current_quantity is null) then null
      when not has_previous and current_quantity is null then null
      when not has_current and previous_quantity is null then null
      else coalesce(current_quantity,0)-coalesce(previous_quantity,0)
    end,
    case when previous_quantity>0 and current_quantity is not null
      then ((current_quantity/previous_quantity)-1)*100 else null end,
    previous_value_inr,current_value_inr,
    coalesce(current_value_inr,0)-coalesce(previous_value_inr,0),
    case
      when has_previous and has_current
        and (previous_quantity is null or current_quantity is null) then 'NOT_COMPARABLE'
      when not has_previous and current_quantity is null then 'NOT_COMPARABLE'
      when not has_previous then 'NEW_ENTRY'
      when not has_current and previous_quantity is null then 'NOT_COMPARABLE'
      when not has_current then 'EXIT'
      when current_quantity>previous_quantity then 'INCREASED'
      when current_quantity<previous_quantity then 'REDUCED'
      else 'UNCHANGED'
    end,
    false
  from compared
  on conflict (fund_id,report_month,isin,security_name)
  do update set
    previous_report_month=excluded.previous_report_month,
    previous_quantity=excluded.previous_quantity,
    current_quantity=excluded.current_quantity,
    quantity_change=excluded.quantity_change,
    quantity_change_pct=excluded.quantity_change_pct,
    previous_value_inr=excluded.previous_value_inr,
    current_value_inr=excluded.current_value_inr,
    value_change_inr=excluded.value_change_inr,
    change_type=excluded.change_type,
    corporate_action_review=false;

  -- Evaluate the whole fund/stock position across alternate security-name
  -- lines before marking a possible split/bonus. A 50%+ quantity move paired
  -- with a value movement of no more than +/-25% is flagged for manual review.
  with fund_stock as (
    select fund_id,report_month,isin,
      sum(previous_quantity)::numeric previous_quantity,
      sum(current_quantity)::numeric current_quantity,
      sum(previous_value_inr)::numeric previous_value_inr,
      sum(current_value_inr)::numeric current_value_inr,
      bool_or(change_type='NOT_COMPARABLE') not_comparable
    from public.fund_holding_changes
    group by fund_id,report_month,isin
  ),
  flags as (
    select fund_id,report_month,isin,
      case when not coalesce(not_comparable,false)
        and coalesce(previous_quantity>0,false)
        and coalesce(current_quantity>0,false)
        and coalesce(previous_value_inr>0,false)
        and coalesce(current_value_inr>0,false)
        and abs(current_quantity/nullif(previous_quantity,0)-1)>=0.50
        and current_value_inr/nullif(previous_value_inr,0) between 0.75 and 1.25
      then true else false end review
    from fund_stock
  )
  update public.fund_holding_changes c
  set corporate_action_review=f.review
  from flags f
  where c.fund_id=f.fund_id and c.report_month=f.report_month and c.isin=f.isin
    and c.corporate_action_review is distinct from f.review;

  get diagnostics changed_rows=row_count;
  return changed_rows;
end;
$function$;

create or replace function public.get_top100_changes_summary(p_report_month date)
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
as $function$
  with fund_stock as (
    select c.isin::text isin,c.fund_id,
      max(c.security_name)::text security_name,
      bool_and(c.previous_quantity is null) previous_is_null,
      bool_and(c.current_quantity is null) current_is_null,
      bool_or(c.change_type='NOT_COMPARABLE') not_comparable,
      case when bool_or(c.change_type='NOT_COMPARABLE') then null
        else sum(c.quantity_change)::numeric end quantity_change,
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
        when fs.not_comparable then 'NOT_COMPARABLE'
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
    count(*) filter(where c.movement in ('NEW_ENTRY','INCREASED','REDUCED','EXIT'))::bigint
  from classified c
  group by c.isin
  having count(*) filter(where c.movement in ('NEW_ENTRY','INCREASED','REDUCED','EXIT'))>0
  order by abs(sum(c.value_change_inr)) desc nulls last;
$function$;

create or replace function public.get_stock_fund_latest_changes(p_isin text)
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
as $function$
  with latest as (
    select max(report_month) report_month from public.fund_holding_changes where isin=p_isin
  ),
  fund_month as (
    select c.report_month,c.fund_id,
      bool_and(c.previous_quantity is null) previous_is_null,
      bool_and(c.current_quantity is null) current_is_null,
      bool_or(c.change_type='NOT_COMPARABLE') not_comparable,
      sum(c.previous_quantity)::numeric previous_quantity_raw,
      sum(c.current_quantity)::numeric current_quantity_raw,
      sum(c.quantity_change)::numeric quantity_change_raw,
      sum(c.previous_value_inr)::numeric previous_value_inr,
      sum(c.current_value_inr)::numeric current_value_inr,
      sum(c.value_change_inr)::numeric value_change_inr,
      bool_or(c.corporate_action_review) corporate_action_review
    from public.fund_holding_changes c
    where c.isin=p_isin and c.report_month=(select latest.report_month from latest)
    group by c.report_month,c.fund_id
  ),
  classified as (
    select fm.*,
      case when not_comparable then null else previous_quantity_raw end previous_quantity,
      case when not_comparable then null else current_quantity_raw end current_quantity,
      case when not_comparable then null else quantity_change_raw end quantity_change,
      case
        when not_comparable then 'NOT_COMPARABLE'
        when previous_is_null and not current_is_null then 'NEW_ENTRY'
        when current_is_null and not previous_is_null then 'EXIT'
        when quantity_change_raw>0 then 'INCREASED'
        when quantity_change_raw<0 then 'REDUCED'
        else 'UNCHANGED'
      end::text change_type
    from fund_month fm
  )
  select c.report_month,f.id,f.scheme_code,f.scheme_name,f.amc_name,c.change_type,
    c.previous_quantity,c.current_quantity,c.quantity_change,
    case when c.previous_quantity>0 then c.quantity_change/c.previous_quantity*100 else null end,
    c.previous_value_inr,c.current_value_inr,c.value_change_inr,c.corporate_action_review
  from classified c join public.funds f on f.id=c.fund_id
  order by c.value_change_inr desc nulls last;
$function$;

create or replace function public.get_stock_fund_change_history(p_isin text,p_from date default null)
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
as $function$
  with fund_month as (
    select c.report_month,c.fund_id,
      bool_and(c.previous_quantity is null) previous_is_null,
      bool_and(c.current_quantity is null) current_is_null,
      bool_or(c.change_type='NOT_COMPARABLE') not_comparable,
      sum(c.previous_quantity)::numeric previous_quantity_raw,
      sum(c.current_quantity)::numeric current_quantity_raw,
      sum(c.quantity_change)::numeric quantity_change_raw,
      sum(c.value_change_inr)::numeric value_change_inr,
      sum(c.current_value_inr)::numeric current_value_inr,
      bool_or(c.corporate_action_review) corporate_action_review
    from public.fund_holding_changes c
    where c.isin=p_isin and (p_from is null or c.report_month>=p_from)
    group by c.report_month,c.fund_id
  ),
  classified as (
    select fm.*,
      case when not_comparable then 'NOT_COMPARABLE'
        when previous_is_null and not current_is_null then 'NEW_ENTRY'
        when current_is_null and not previous_is_null then 'EXIT'
        when quantity_change_raw>0 then 'INCREASED'
        when quantity_change_raw<0 then 'REDUCED'
        else 'UNCHANGED' end::text change_type,
      case when not_comparable then null else quantity_change_raw end quantity_change
    from fund_month fm
  )
  select c.report_month,
    count(*) filter(where c.change_type='NEW_ENTRY')::integer,
    count(*) filter(where c.change_type='INCREASED')::integer,
    count(*) filter(where c.change_type='REDUCED')::integer,
    count(*) filter(where c.change_type='EXIT')::integer,
    count(*) filter(where c.corporate_action_review or c.not_comparable)::integer,
    sum(c.quantity_change)::numeric,
    sum(coalesce(c.value_change_inr,0))::numeric,
    sum(greatest(coalesce(c.value_change_inr,0),0))::numeric,
    sum(least(coalesce(c.value_change_inr,0),0))::numeric,
    sum(coalesce(c.current_value_inr,0))::numeric
  from classified c
  group by c.report_month
  order by c.report_month;
$function$;

grant execute on function public.get_top100_changes_summary(date) to anon,authenticated,service_role;
grant execute on function public.get_stock_fund_latest_changes(text) to anon,authenticated,service_role;
grant execute on function public.get_stock_fund_change_history(text,date) to anon,authenticated,service_role;
