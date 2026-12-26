create table if not exists public.scheme_aum_history (
  scheme_code text not null,
  report_period date not null,
  report_label text not null,
  amc_name text,
  category text,
  scheme_name text not null,
  aum_excl_domestic_fof_crore numeric,
  domestic_fof_crore numeric,
  total_aum_crore numeric,
  aum_inr numeric,
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  primary key (scheme_code, report_period)
);

create index if not exists scheme_aum_history_report_period_idx
  on public.scheme_aum_history (report_period desc);

alter table public.scheme_aum_history enable row level security;
drop policy if exists "public read scheme_aum_history" on public.scheme_aum_history;
create policy "public read scheme_aum_history"
  on public.scheme_aum_history for select to anon using (true);

grant select, insert, update on table public.scheme_aum_history to service_role;
grant select on table public.scheme_aum_history to anon;
grant select, update on table public.funds to service_role;

create or replace function public.refresh_latest_fund_aum()
returns integer
language plpgsql
security invoker
as $$
declare
  updated_count integer;
begin
  update public.funds f
  set latest_aum_inr = latest.aum_inr,
      updated_at = now()
  from (
    select distinct on (scheme_code)
      scheme_code, aum_inr
    from public.scheme_aum_history
    order by scheme_code, report_period desc
  ) latest
  where f.scheme_code = latest.scheme_code
    and f.latest_aum_inr is distinct from latest.aum_inr;

  get diagnostics updated_count = row_count;
  return updated_count;
end;
$$;

grant execute on function public.refresh_latest_fund_aum() to service_role;
