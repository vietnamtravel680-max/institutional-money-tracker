create table if not exists public.amfi_monthly_category_aum (
  report_month date not null,
  row_type text not null check (row_type in ('GROUP','ALL_TOTAL')),
  section_name text not null,
  group_name text not null,
  scheme_count integer not null default 0,
  folio_count bigint not null default 0,
  funds_mobilized_inr_cr numeric,
  redemptions_inr_cr numeric,
  net_flows_inr_cr numeric,
  net_aum_inr_cr numeric,
  monthly_aaum_inr_cr numeric,
  source_url text,
  retrieved_at timestamptz not null default now(),
  primary key(report_month,row_type,section_name,group_name)
);
create index if not exists amfi_monthly_category_aum_period_idx
  on public.amfi_monthly_category_aum (report_month desc,row_type,group_name);
alter table public.amfi_monthly_category_aum enable row level security;
grant select on public.amfi_monthly_category_aum to anon,authenticated;
grant select,insert,update,delete on public.amfi_monthly_category_aum to service_role;
drop policy if exists amfi_monthly_category_aum_public_read on public.amfi_monthly_category_aum;
create policy amfi_monthly_category_aum_public_read
  on public.amfi_monthly_category_aum for select to anon,authenticated using (true);
