ALTER FUNCTION public.get_data_health_summary() RENAME TO calculate_data_health_summary;
ALTER FUNCTION public.calculate_data_health_summary() SET statement_timeout = '60s';
REVOKE EXECUTE ON FUNCTION public.calculate_data_health_summary() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calculate_data_health_summary() TO service_role;

CREATE TABLE IF NOT EXISTS public.data_health_summary_cache (
  sort_order integer PRIMARY KEY,
  dataset text NOT NULL,
  frequency text NOT NULL,
  latest_period date,
  record_count bigint,
  entity_count bigint,
  coverage_text text,
  detail text,
  source_url text,
  last_updated timestamptz,
  refreshed_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.data_health_summary_cache ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.data_health_summary_cache FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION public.refresh_data_health_summary_cache()
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
SET statement_timeout TO '60s'
AS $function$
DECLARE
  refreshed_rows integer := 0;
BEGIN
  INSERT INTO public.data_health_summary_cache (
    sort_order,dataset,frequency,latest_period,record_count,entity_count,
    coverage_text,detail,source_url,last_updated,refreshed_at
  )
  SELECT sort_order,dataset,frequency,latest_period,record_count,entity_count,
         coverage_text,detail,source_url,last_updated,now()
  FROM public.calculate_data_health_summary()
  ON CONFLICT (sort_order) DO UPDATE SET
    dataset=excluded.dataset,
    frequency=excluded.frequency,
    latest_period=excluded.latest_period,
    record_count=excluded.record_count,
    entity_count=excluded.entity_count,
    coverage_text=excluded.coverage_text,
    detail=excluded.detail,
    source_url=excluded.source_url,
    last_updated=excluded.last_updated,
    refreshed_at=now();
  GET DIAGNOSTICS refreshed_rows = ROW_COUNT;
  RETURN refreshed_rows;
END;
$function$;
REVOKE EXECUTE ON FUNCTION public.refresh_data_health_summary_cache() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.refresh_data_health_summary_cache() TO service_role;

CREATE OR REPLACE FUNCTION public.get_data_health_summary()
RETURNS TABLE(
  sort_order integer, dataset text, frequency text, latest_period date,
  record_count bigint, entity_count bigint, coverage_text text,
  detail text, source_url text, last_updated timestamp with time zone
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO 'public'
SET statement_timeout TO '3s'
AS $function$
  SELECT c.sort_order,c.dataset,c.frequency,c.latest_period,c.record_count,
         c.entity_count,c.coverage_text,c.detail,c.source_url,c.last_updated
  FROM public.data_health_summary_cache c
  ORDER BY c.sort_order;
$function$;
REVOKE EXECUTE ON FUNCTION public.get_data_health_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.get_data_health_summary() TO anon, authenticated, service_role;

SELECT public.refresh_data_health_summary_cache();
