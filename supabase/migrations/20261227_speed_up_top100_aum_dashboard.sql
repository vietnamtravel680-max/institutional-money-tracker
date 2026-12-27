-- The Top 100 AUM pages join 100 current funds to 95k quarterly scheme-AUM rows.
-- Cover both join directions so the trend and latest-by-AMC queries can be index-only.

CREATE INDEX IF NOT EXISTS scheme_aum_history_top100_trend_cover_idx
  ON public.scheme_aum_history (scheme_code,report_period)
  INCLUDE (total_aum_crore,amc_name);

CREATE INDEX IF NOT EXISTS scheme_aum_history_latest_amc_cover_idx
  ON public.scheme_aum_history (report_period,scheme_code)
  INCLUDE (total_aum_crore,amc_name);

ALTER FUNCTION public.get_current_top100_aum_trend() SET statement_timeout = '30s';
ALTER FUNCTION public.get_current_top100_aum_by_amc() SET statement_timeout = '30s';

ANALYZE public.scheme_aum_history;
ANALYZE public.funds;
