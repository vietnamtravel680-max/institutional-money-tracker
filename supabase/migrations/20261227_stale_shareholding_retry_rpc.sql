CREATE OR REPLACE FUNCTION public.get_stale_shareholding_symbols()
RETURNS TABLE(
  nse_symbol text,
  isin text,
  last_quarter date,
  latest_quarter date
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO 'public'
AS $function$
WITH latest AS (
  SELECT max(quarter_end) AS q FROM public.shareholding_disclosures
),
previous AS (
  SELECT max(quarter_end) AS q
  FROM public.shareholding_disclosures
  WHERE quarter_end < (SELECT q FROM latest)
),
last_seen AS (
  SELECT issuer_isin,max(quarter_end) AS q
  FROM public.shareholding_disclosures
  GROUP BY issuer_isin
)
SELECT s.nse_symbol,s.isin,l.q,(SELECT q FROM latest)
FROM public.securities s
JOIN last_seen l ON l.issuer_isin=s.isin
CROSS JOIN previous p
WHERE s.instrument_type='EQUITY'
  AND l.q=p.q
  AND s.nse_symbol IS NOT NULL
ORDER BY s.nse_symbol;
$function$;
REVOKE EXECUTE ON FUNCTION public.get_stale_shareholding_symbols() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_stale_shareholding_symbols() TO service_role;
