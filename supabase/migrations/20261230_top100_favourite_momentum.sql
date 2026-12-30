CREATE OR REPLACE FUNCTION public.get_top100_favourite_momentum()
RETURNS TABLE(
  isin text,
  security_name text,
  report_months integer,
  positive_breadth_months integer,
  latest_up_funds bigint,
  latest_down_funds bigint,
  total_new_entries bigint,
  total_exits bigint,
  total_increases bigint,
  total_reductions bigint,
  net_reported_value_change_inr numeric,
  latest_report_month date
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path TO 'public'
AS $function$
  WITH latest_months AS (
    SELECT DISTINCT c.report_month
    FROM public.fund_holding_changes c
    JOIN public.get_holdings_import_funds() tracked ON tracked.id = c.fund_id
    WHERE c.isin LIKE 'INE%'
    ORDER BY c.report_month DESC
    LIMIT 3
  ),
  per_fund_stock_month AS (
    SELECT c.report_month, c.isin, c.fund_id,
      MAX(c.security_name)::text AS security_name,
      BOOL_OR(c.change_type = 'NEW_ENTRY') AS is_new,
      BOOL_OR(c.change_type = 'EXIT') AS is_exit,
      BOOL_OR(c.change_type = 'INCREASED') AS is_increased,
      BOOL_OR(c.change_type = 'REDUCED') AS is_reduced,
      BOOL_OR(c.change_type = 'NOT_COMPARABLE') AS not_comparable,
      SUM(COALESCE(c.value_change_inr,0))::numeric AS value_change_inr
    FROM public.fund_holding_changes c
    JOIN public.get_holdings_import_funds() tracked ON tracked.id = c.fund_id
    JOIN latest_months lm ON lm.report_month = c.report_month
    WHERE c.isin LIKE 'INE%'
    GROUP BY c.report_month, c.isin, c.fund_id
  ),
  monthly_stock AS (
    SELECT p.report_month, p.isin, MAX(p.security_name)::text AS security_name,
      COUNT(*) FILTER (WHERE NOT p.not_comparable AND (p.is_new OR p.is_increased))::bigint AS up_funds,
      COUNT(*) FILTER (WHERE NOT p.not_comparable AND (p.is_exit OR p.is_reduced))::bigint AS down_funds,
      COUNT(*) FILTER (WHERE p.is_new)::bigint AS new_entries,
      COUNT(*) FILTER (WHERE p.is_exit)::bigint AS exits,
      COUNT(*) FILTER (WHERE p.is_increased)::bigint AS increases,
      COUNT(*) FILTER (WHERE p.is_reduced)::bigint AS reductions,
      SUM(p.value_change_inr)::numeric AS value_change_inr
    FROM per_fund_stock_month p
    GROUP BY p.report_month, p.isin
  )
  SELECT m.isin, MAX(m.security_name)::text,
    COUNT(*)::integer,
    COUNT(*) FILTER (WHERE m.up_funds > m.down_funds)::integer,
    (ARRAY_AGG(m.up_funds ORDER BY m.report_month DESC))[1],
    (ARRAY_AGG(m.down_funds ORDER BY m.report_month DESC))[1],
    SUM(m.new_entries)::bigint, SUM(m.exits)::bigint,
    SUM(m.increases)::bigint, SUM(m.reductions)::bigint,
    SUM(m.value_change_inr)::numeric,
    MAX(m.report_month)::date
  FROM monthly_stock m
  GROUP BY m.isin
  HAVING COUNT(*) >= 2
  ORDER BY COUNT(*) FILTER (WHERE m.up_funds > m.down_funds) DESC,
           SUM(m.value_change_inr) DESC NULLS LAST;
$function$;

GRANT EXECUTE ON FUNCTION public.get_top100_favourite_momentum()
TO anon, authenticated, service_role;
