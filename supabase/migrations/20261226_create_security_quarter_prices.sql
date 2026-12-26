create table if not exists public.security_quarter_prices (
  isin text not null references public.securities(isin),
  quarter_end date not null,
  price_date date not null,
  close_price numeric(20,6) not null check (close_price > 0),
  symbol text,
  series text,
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  primary key (isin, quarter_end)
);
create index if not exists security_quarter_prices_quarter_idx
  on public.security_quarter_prices(quarter_end);
alter table public.security_quarter_prices enable row level security;
grant select on public.security_quarter_prices to anon, authenticated;
grant select, insert, update on public.security_quarter_prices to service_role;
drop policy if exists security_quarter_prices_public_read on public.security_quarter_prices;
create policy security_quarter_prices_public_read
  on public.security_quarter_prices for select to anon, authenticated using (true);
