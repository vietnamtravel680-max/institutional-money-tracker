-- Pin the lookup path for public helper functions to trusted schemas.
ALTER FUNCTION public.get_top100_changes_coverage(date) SET search_path = public, pg_temp;
ALTER FUNCTION public.refresh_latest_fund_aum() SET search_path = public, pg_temp;
ALTER FUNCTION public.get_top100_holdings_summary(date) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_top100_holdings_coverage(date) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_holdings_import_funds() SET search_path = public, pg_temp;
ALTER FUNCTION public.get_latest_nav_directory() SET search_path = public, pg_temp;
ALTER FUNCTION public.get_latest_stock_ownership() SET search_path = public, pg_temp;
ALTER FUNCTION public.get_top100_funds_missing_holdings(date) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_current_top100_aum_history() SET search_path = public, pg_temp;
ALTER FUNCTION public.refresh_fund_returns_and_rankings() SET search_path = public, pg_temp;
ALTER FUNCTION public.get_latest_aum_coverage() SET search_path = public, pg_temp;
ALTER FUNCTION public.is_derivative_position(text) SET search_path = public, pg_temp;
