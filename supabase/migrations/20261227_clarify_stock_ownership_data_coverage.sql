DO $$
DECLARE
  fn text;
BEGIN
  fn := pg_get_functiondef('public.calculate_data_health_summary()'::regprocedure);
  fn := replace(fn,
    'DII includes mutual funds; MF is displayed as a subset. A missing company filing is unknown, not zero.',
    'DII includes mutual funds; MF is displayed as a subset when separately disclosed. Missing company filings or absent investor-category rows are unknown, not zero.');
  EXECUTE fn;
END;
$$;
SELECT public.refresh_data_health_summary_cache();
