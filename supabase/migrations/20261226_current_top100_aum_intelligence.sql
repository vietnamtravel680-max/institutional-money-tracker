create or replace function public.get_current_top100_aum_trend()
returns table(report_period date,total_aum_crore numeric,funds_reported integer)
language sql security definer set search_path=public
as $$
  select h.report_period,sum(h.total_aum_crore)::numeric,count(distinct f.id)::integer
  from public.funds f
  join public.scheme_aum_history h on h.scheme_code=f.scheme_code
  where f.is_in_top_100=true
  group by h.report_period
  order by h.report_period;
$$;
create or replace function public.get_current_top100_aum_by_amc()
returns table(report_period date,amc_name text,total_aum_crore numeric,funds_reported integer)
language sql security definer set search_path=public
as $$
  with latest as (select max(report_period) d from public.scheme_aum_history)
  select h.report_period,coalesce(nullif(h.amc_name,''),'Unknown AMC')::text,
         sum(h.total_aum_crore)::numeric,count(distinct f.id)::integer
  from public.funds f
  join public.scheme_aum_history h on h.scheme_code=f.scheme_code
  where f.is_in_top_100=true and h.report_period=(select d from latest)
  group by h.report_period,coalesce(nullif(h.amc_name,''),'Unknown AMC')
  order by sum(h.total_aum_crore) desc;
$$;
grant execute on function public.get_current_top100_aum_trend() to anon,authenticated,service_role;
grant execute on function public.get_current_top100_aum_by_amc() to anon,authenticated,service_role;
