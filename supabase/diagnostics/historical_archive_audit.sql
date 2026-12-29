-- Read-only storage and dependency audit for the historical archive project.
-- Run in the Supabase SQL editor. This script does not modify production data.

-- 1) Physical table, heap and index usage.
select
  n.nspname as schema_name,
  c.relname as table_name,
  pg_total_relation_size(c.oid) as total_bytes,
  pg_relation_size(c.oid) as heap_bytes,
  pg_indexes_size(c.oid) as index_bytes,
  pg_size_pretty(pg_total_relation_size(c.oid)) as total_pretty,
  c.reltuples::bigint as estimated_rows
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where c.relkind = 'r'
  and n.nspname = 'public'
order by pg_total_relation_size(c.oid) desc;

-- 2) Foreign-key dependencies involving proposed archive candidates.
select
  conrelid::regclass as source_table,
  conname as constraint_name,
  confrelid::regclass as referenced_table,
  pg_get_constraintdef(oid) as definition
from pg_constraint
where contype = 'f'
  and (
    conrelid::regclass::text in (
      'public.scheme_nav_history',
      'public.portfolio_snapshots',
      'public.fund_holding_changes',
      'public.scheme_aum_history'
    )
    or confrelid::regclass::text in (
      'public.scheme_nav_history',
      'public.portfolio_snapshots',
      'public.fund_holding_changes',
      'public.scheme_aum_history'
    )
  )
order by 1, 2;

-- 3) Views and materialized views that reference candidate tables.
select schemaname, viewname, definition
from pg_views
where schemaname = 'public'
  and (
    definition ilike '%scheme_nav_history%'
    or definition ilike '%portfolio_snapshots%'
    or definition ilike '%fund_holding_changes%'
    or definition ilike '%scheme_aum_history%'
  );

-- 4) Index definitions on candidate tables. Review before proposing any index removal.
select schemaname, tablename, indexname, indexdef
from pg_indexes
where schemaname = 'public'
  and tablename in (
    'scheme_nav_history',
    'portfolio_snapshots',
    'fund_holding_changes',
    'scheme_aum_history'
  )
order by tablename, indexname;

-- 5) Exact counts and reporting-date ranges for export reconciliation.
select 'scheme_nav_history' as dataset, count(*) as rows,
       min(nav_date) as min_period, max(nav_date) as max_period
from public.scheme_nav_history
union all
select 'portfolio_snapshots', count(*), min(report_month), max(report_month)
from public.portfolio_snapshots
union all
select 'fund_holding_changes', count(*), min(report_month), max(report_month)
from public.fund_holding_changes
union all
select 'scheme_aum_history', count(*), min(report_period), max(report_period)
from public.scheme_aum_history;
