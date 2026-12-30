-- Extend monthly Top 100 stock consensus with separate entry and exit breadth.
-- Existing increased_funds / reduced_funds semantics are preserved for the current UI.
DROP FUNCTION IF EXISTS public.get_top100_changes_summary(date);

CREATE FUNCTION public.get_top100_changes_summary(p_report_month date)
RETURNS TABLE(
  isin text,
  security_name text,
  increased_funds bigint,
  reduced_funds bigint,
  net_quantity numeric,
  net_value_inr numeric,
  review_funds bigint,
  active_funds bigint,
  funds_added bigint,
  funds_exited bigint
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO 'public'
AS $function$
  WITH fund_stock AS (
    SELECT
      c.isin::text AS isin,
      c.fund_id,
      MAX(c.security_name)::text AS security_name,
      BOOL_AND(c.previous_quantity IS NULL) AS previous_is_null,
      BOOL_AND(c.current_quantity IS NULL) AS current_is_null,
      SUM(COALESCE(c.quantity_change, 0))::numeric AS quantity_change,
      SUM(COALESCE(c.value_change_inr, 0))::numeric AS value_change_inr,
      BOOL_OR(COALESCE(c.corporate_action_review, false)) AS review,
      BOOL_OR(c.change_type = 'NOT_COMPARABLE') AS not_comparable
    FROM public.fund_holding_changes c
    JOIN public.get_holdings_import_funds() tracked ON tracked.id = c.fund_id
    WHERE c.report_month = p_report_month
      AND c.isin LIKE 'INE%'
    GROUP BY c.isin, c.fund_id
  ),
  classified AS (
    SELECT fs.*,
      CASE
        WHEN fs.not_comparable THEN 'NOT_COMPARABLE'
        WHEN fs.previous_is_null AND NOT fs.current_is_null THEN 'NEW_ENTRY'
        WHEN fs.current_is_null AND NOT fs.previous_is_null THEN 'EXIT'
        WHEN fs.quantity_change > 0 THEN 'INCREASED'
        WHEN fs.quantity_change < 0 THEN 'REDUCED'
        ELSE 'UNCHANGED'
      END::text AS movement
    FROM fund_stock fs
  )
  SELECT
    c.isin,
    MAX(c.security_name)::text,
    COUNT(*) FILTER (WHERE c.movement IN ('INCREASED', 'NEW_ENTRY'))::bigint,
    COUNT(*) FILTER (WHERE c.movement IN ('REDUCED', 'EXIT'))::bigint,
    SUM(c.quantity_change)::numeric,
    SUM(c.value_change_inr)::numeric,
    COUNT(*) FILTER (WHERE c.review)::bigint,
    COUNT(*) FILTER (WHERE c.movement NOT IN ('UNCHANGED', 'NOT_COMPARABLE'))::bigint,
    COUNT(*) FILTER (WHERE c.movement = 'NEW_ENTRY')::bigint,
    COUNT(*) FILTER (WHERE c.movement = 'EXIT')::bigint
  FROM classified c
  GROUP BY c.isin
  HAVING COUNT(*) FILTER (WHERE c.movement NOT IN ('UNCHANGED', 'NOT_COMPARABLE')) > 0
  ORDER BY ABS(SUM(c.value_change_inr)) DESC NULLS LAST;
$function$;

GRANT EXECUTE ON FUNCTION public.get_top100_changes_summary(date)
TO anon, authenticated, service_role;
