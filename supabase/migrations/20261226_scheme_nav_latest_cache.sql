create table if not exists public.scheme_nav_latest (
  scheme_code text primary key,
  scheme_name text not null,
  nav_date date not null,
  nav numeric not null,
  plan text,
  "option" text,
  updated_at timestamptz not null default now()
);
create index if not exists scheme_nav_latest_name_idx
  on public.scheme_nav_latest (scheme_name);

create or replace function public.refresh_scheme_nav_latest()
returns integer
language plpgsql
security definer
set search_path=public
as $$
declare
  v_rows integer;
begin
  truncate table public.scheme_nav_latest;
  insert into public.scheme_nav_latest
    (scheme_code,scheme_name,nav_date,nav,plan,"option",updated_at)
  select distinct on (h.scheme_code)
    h.scheme_code,
    coalesce(f.scheme_name,h.scheme_code)::text,
    h.nav_date,h.nav,h.plan,h."option",now()
  from public.scheme_nav_history h
  left join public.funds f on f.scheme_code=h.scheme_code
  where h.nav_date >= current_date - interval '30 days'
    and h.nav_date <= current_date
  order by h.scheme_code,h.nav_date desc;
  get diagnostics v_rows = row_count;
  return v_rows;
end;
$$;

alter table public.scheme_nav_latest enable row level security;
grant select on public.scheme_nav_latest to anon,authenticated;
grant select,insert,update,delete on public.scheme_nav_latest to service_role;
drop policy if exists scheme_nav_latest_public_read on public.scheme_nav_latest;
create policy scheme_nav_latest_public_read
  on public.scheme_nav_latest for select to anon,authenticated using (true);
revoke all on function public.refresh_scheme_nav_latest() from public,anon,authenticated;
grant execute on function public.refresh_scheme_nav_latest() to service_role;
