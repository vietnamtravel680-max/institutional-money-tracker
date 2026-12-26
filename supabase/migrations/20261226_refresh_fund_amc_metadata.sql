create or replace function public.refresh_fund_amc_metadata()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  changed integer;
begin
  with latest as (
    select distinct on (scheme_code)
      scheme_code, amc_name, category
    from public.scheme_aum_history
    where amc_name is not null
    order by scheme_code, report_period desc
  )
  update public.funds f
  set amc_name = l.amc_name,
      category = coalesce(l.category, f.category),
      updated_at = now()
  from latest l
  where f.scheme_code = l.scheme_code
    and (f.amc_name is distinct from l.amc_name
         or (l.category is not null and f.category is distinct from l.category));
  get diagnostics changed = row_count;
  return changed;
end;
$$;
grant execute on function public.refresh_fund_amc_metadata() to service_role;
