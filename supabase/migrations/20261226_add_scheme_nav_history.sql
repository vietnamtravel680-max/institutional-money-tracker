-- Add daily NAV history without changing existing dashboard tables.
create table if not exists public.scheme_nav_history (
  scheme_code text not null,
  nav_date date not null,
  nav numeric not null,
  plan text,
  option text,
  isin_growth text,
  isin_reinvestment text,
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  primary key (scheme_code, nav_date)
);

alter table public.scheme_nav_history enable row level security;
drop policy if exists "public read scheme_nav_history" on public.scheme_nav_history;
create policy "public read scheme_nav_history"
  on public.scheme_nav_history for select to anon using (true);
