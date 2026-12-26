create extension if not exists pgcrypto;

create table if not exists public.funds (
  id uuid primary key default gen_random_uuid(),
  scheme_code text unique,
  scheme_name text not null,
  amc_name text,
  category text,
  plan text,
  latest_aum_inr numeric,
  return_1y_pct numeric,
  return_3y_cagr_pct numeric,
  ranking_score numeric,
  ranking_date date,
  is_in_top_100 boolean not null default false,
  source_url text,
  updated_at timestamptz not null default now()
);

create table if not exists public.securities (
  id uuid primary key default gen_random_uuid(),
  isin text unique,
  security_name text not null,
  issuer_name text,
  nse_symbol text,
  bse_code text,
  instrument_type text,
  updated_at timestamptz not null default now()
);

create table if not exists public.fund_rankings (
  ranking_date date not null,
  fund_id uuid not null references public.funds(id) on delete cascade,
  aum_percentile numeric,
  return_1y_percentile numeric,
  return_3y_percentile numeric,
  composite_score numeric,
  rank integer,
  methodology_version text not null default 'v1',
  primary key (ranking_date, fund_id)
);

create table if not exists public.portfolio_snapshots (
  id bigserial primary key,
  fund_id uuid not null references public.funds(id) on delete cascade,
  report_month date not null,
  isin text,
  security_name_raw text not null,
  quantity numeric,
  market_value_inr numeric,
  portfolio_weight_pct numeric,
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  parser_version text not null default '0.1.0'
);
create unique index if not exists portfolio_snapshots_dedupe
on public.portfolio_snapshots (fund_id, report_month, coalesce(isin,''), security_name_raw);

create table if not exists public.fund_holding_changes (
  fund_id uuid not null references public.funds(id) on delete cascade,
  report_month date not null,
  previous_report_month date,
  isin text,
  security_name text not null,
  previous_quantity numeric,
  current_quantity numeric,
  quantity_change numeric,
  quantity_change_pct numeric,
  previous_value_inr numeric,
  current_value_inr numeric,
  value_change_inr numeric,
  change_type text check (change_type in ('NEW_ENTRY','EXIT','INCREASED','REDUCED','UNCHANGED','NOT_COMPARABLE')),
  corporate_action_review boolean not null default false,
  primary key (fund_id, report_month, isin, security_name)
);

create table if not exists public.institutional_flows (
  flow_date date not null,
  investor_type text not null check (investor_type in ('FII','DII')),
  market_segment text not null default 'cash',
  buy_value_inr_cr numeric,
  sell_value_inr_cr numeric,
  net_value_inr_cr numeric,
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  primary key (flow_date, investor_type, market_segment)
);

create table if not exists public.shareholding_disclosures (
  issuer_isin text,
  issuer_name text not null,
  quarter_end date not null,
  investor_type text not null check (investor_type in ('FII','DII','MUTUAL_FUND','OTHER_FPI')),
  shares_held numeric,
  holding_pct numeric,
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  primary key (issuer_name, quarter_end, investor_type)
);

create table if not exists public.data_runs (
  id bigserial primary key,
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  status text not null,
  source text,
  records_inserted integer default 0,
  message text
);

alter table public.funds enable row level security;
alter table public.securities enable row level security;
alter table public.fund_rankings enable row level security;
alter table public.portfolio_snapshots enable row level security;
alter table public.fund_holding_changes enable row level security;
alter table public.institutional_flows enable row level security;
alter table public.shareholding_disclosures enable row level security;
alter table public.data_runs enable row level security;

-- Public visitors can read published research data, but cannot write.
do $$
declare t text;
begin
  foreach t in array array['funds','securities','fund_rankings','portfolio_snapshots',
    'fund_holding_changes','institutional_flows','shareholding_disclosures','data_runs']
  loop
    execute format('drop policy if exists "public read %I" on public.%I', t, t);
    execute format('create policy "public read %I" on public.%I for select to anon using (true)', t, t);
  end loop;
end $$;
