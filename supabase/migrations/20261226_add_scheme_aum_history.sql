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
