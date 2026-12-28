CREATE OR REPLACE FUNCTION public.get_top100_changes_periods()
RETURNS TABLE(report_month date, fund_count bigint, row_count bigint)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO 'public'
SET statement_timeout TO '10s'
AS $function$
  SELECT c.report_month,
         count(DISTINCT c.fund_id)::bigint,
         count(*)::bigint
  FROM public.fund_holding_changes c
  WHERE c.fund_id = ANY (
    ARRAY(SELECT tracked.id FROM public.get_holdings_import_funds() tracked)
  )
  GROUP BY c.report_month
  ORDER BY c.report_month DESC;
$function$;
REVOKE EXECUTE ON FUNCTION public.get_top100_changes_periods() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.get_top100_changes_periods() TO anon, authenticated, service_role;
