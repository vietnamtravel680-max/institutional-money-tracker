-- Keep holdings coverage and backfill aligned to the current Top 100 plus
-- the prior month-end Top 100 snapshot. This preserves funds that recently exited.
CREATE OR REPLACE FUNCTION public.get_top100_funds_missing_holdings(p_report_month date)
RETURNS TABLE(scheme_name text, scheme_code text)
LANGUAGE sql
STABLE
SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT tracked.scheme_name, tracked.scheme_code
  FROM public.get_holdings_import_funds() tracked
  WHERE NOT EXISTS (
    SELECT 1
    FROM public.portfolio_snapshots p
    WHERE p.fund_id = tracked.id
      AND p.report_month = p_report_month
  )
  ORDER BY tracked.scheme_name;
$function$;

CREATE OR REPLACE FUNCTION public.get_top100_holdings_coverage(p_report_month date)
RETURNS TABLE(fund_count bigint, row_count bigint)
LANGUAGE sql
STABLE
SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT COUNT(DISTINCT p.fund_id)::bigint, COUNT(*)::bigint
  FROM public.portfolio_snapshots p
  JOIN public.get_holdings_import_funds() tracked ON tracked.id = p.fund_id
  WHERE p.report_month = p_report_month;
$function$;

CREATE OR REPLACE FUNCTION public.get_top100_holdings_periods()
RETURNS TABLE(report_month date, fund_count bigint, row_count bigint)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
SET statement_timeout TO '10s'
AS $function$
  SELECT p.report_month,
         COUNT(DISTINCT p.fund_id)::bigint,
         COUNT(*)::bigint
  FROM public.portfolio_snapshots p
  JOIN public.get_holdings_import_funds() tracked ON tracked.id = p.fund_id
  GROUP BY p.report_month
  ORDER BY p.report_month DESC;
$function$;

CREATE OR REPLACE FUNCTION public.get_top100_holdings_summary(p_report_month date)
RETURNS TABLE(
  isin text,
  security_name text,
  fund_count bigint,
  market_value_inr numeric,
  fund_names text[]
)
LANGUAGE sql
STABLE
SET search_path TO 'public', 'pg_temp'
AS $function$
  SELECT p.isin::text,
         COALESCE(MAX(s.security_name), MAX(p.security_name_raw))::text,
         COUNT(DISTINCT p.fund_id)::bigint,
         SUM(COALESCE(p.market_value_inr, 0))::numeric,
         ARRAY_AGG(DISTINCT tracked.scheme_name ORDER BY tracked.scheme_name)
  FROM public.portfolio_snapshots p
  JOIN public.get_holdings_import_funds() tracked ON tracked.id = p.fund_id
  JOIN public.securities s ON s.isin = p.isin AND s.instrument_type = 'EQUITY'
  WHERE p.report_month = p_report_month
    AND p.isin IS NOT NULL
    AND NOT public.is_derivative_position(p.security_name_raw)
  GROUP BY p.isin
  ORDER BY SUM(COALESCE(p.market_value_inr, 0)) DESC;
$function$;
