DO $$
DECLARE
  fn text;
  old_portfolio text := 'portfolio AS MATERIALIZED (SELECT count(*) records,count(distinct fund_id) funds,max(retrieved_at) updated FROM public.portfolio_snapshots WHERE report_month=(SELECT latest_period FROM portfolio_period)),';
  new_portfolio text := 'portfolio AS MATERIALIZED (SELECT count(*) records,count(distinct fund_id) funds,max(retrieved_at) updated FROM public.portfolio_snapshots WHERE report_month=(SELECT latest_period FROM portfolio_period)),' || E'\n' ||
    'portfolio_history AS MATERIALIZED (SELECT count(*) periods,min(funds) min_funds,max(funds) max_funds,round(avg(funds))::integer avg_funds FROM (SELECT report_month,count(DISTINCT fund_id) funds FROM public.portfolio_snapshots GROUP BY report_month) h),';
  old_detail text := '''Month-end portfolio disclosures; fund coverage is reported for each month.''';
  new_detail text := '''Month-end portfolio disclosures across ''||(SELECT periods FROM portfolio_history)::text||'' months; coverage ranges from ''||(SELECT min_funds FROM portfolio_history)::text||'' to ''||(SELECT max_funds FROM portfolio_history)::text||'' funds (average ''||(SELECT avg_funds FROM portfolio_history)::text||''). Missing fund-months are not treated as zero.''';
BEGIN
  fn := pg_get_functiondef('public.calculate_data_health_summary()'::regprocedure);
  IF position(old_portfolio in fn)=0 THEN RAISE EXCEPTION 'Could not find portfolio CTE to extend'; END IF;
  fn := replace(fn,old_portfolio,new_portfolio);
  IF position(old_detail in fn)=0 THEN RAISE EXCEPTION 'Could not find portfolio detail text to replace'; END IF;
  fn := replace(fn,old_detail,new_detail);
  EXECUTE fn;
END;
$$;
SELECT public.refresh_data_health_summary_cache();
