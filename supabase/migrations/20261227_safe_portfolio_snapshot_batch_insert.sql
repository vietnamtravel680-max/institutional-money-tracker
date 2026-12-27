CREATE OR REPLACE FUNCTION public.insert_portfolio_snapshots_batch(p_rows jsonb)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
SET statement_timeout TO '60s'
AS $function$
DECLARE
  inserted_rows integer := 0;
BEGIN
  IF p_rows IS NULL OR jsonb_typeof(p_rows) <> 'array' THEN
    RAISE EXCEPTION 'p_rows must be a JSON array';
  END IF;
  INSERT INTO public.portfolio_snapshots (
    fund_id,report_month,isin,security_name_raw,quantity,
    market_value_inr,portfolio_weight_pct,source_url,parser_version
  )
  SELECT x.fund_id,x.report_month,x.isin,x.security_name_raw,x.quantity,
         x.market_value_inr,x.portfolio_weight_pct,x.source_url,x.parser_version
  FROM jsonb_to_recordset(p_rows) AS x(
    fund_id uuid,
    report_month date,
    isin text,
    security_name_raw text,
    quantity numeric,
    market_value_inr numeric,
    portfolio_weight_pct numeric,
    source_url text,
    parser_version text
  )
  ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS inserted_rows = ROW_COUNT;
  RETURN inserted_rows;
END;
$function$;
REVOKE EXECUTE ON FUNCTION public.insert_portfolio_snapshots_batch(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.insert_portfolio_snapshots_batch(jsonb) TO service_role;
