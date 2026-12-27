-- Keep raw mutual-fund portfolio disclosures intact, but limit stock consensus
-- and stock-level holding changes to NSE-listed cash-equity positions.

CREATE OR REPLACE FUNCTION public.is_derivative_position(p_security_name text)
RETURNS boolean
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
AS $function$
  SELECT coalesce(p_security_name,'') ~* '[-](JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)[ ]*20[0-9]{2}
$function$;
REVOKE EXECUTE ON FUNCTION public.is_derivative_position(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_derivative_position(text) TO anon, authenticated, service_role;

DO $$
DECLARE
  fn text;
BEGIN
  fn := pg_get_functiondef('public.get_top100_holdings_summary(date)'::regprocedure);
  fn := replace(fn,'and p.isin is not null',
    'and p.isin is not null' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_exposure(text,date)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin',
    'where p.isin=p_isin' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_latest_holders(text)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin and f.is_in_top_100=true',
    'where p.isin=p_isin and not public.is_derivative_position(p.security_name_raw) and f.is_in_top_100=true');
  EXECUTE fn;

  fn := pg_get_functiondef('public.refresh_fund_holding_changes()'::regprocedure);
  fn := replace(fn,
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' || E'\n    where c.isin is not null',
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' ||
    E'\n    join public.securities sc on sc.isin=c.isin and sc.instrument_type=''EQUITY''' ||
    E'\n    where c.isin is not null and not public.is_derivative_position(c.security_name_raw)');
  fn := replace(fn,
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' || E'\n    where p.isin is not null',
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' ||
    E'\n    join public.securities sp on sp.isin=p.isin and sp.instrument_type=''EQUITY''' ||
    E'\n    where p.isin is not null and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_top100_changes_summary(date)'::regprocedure);
  fn := replace(fn,'max(c.security_name)::text security_name','max(s.security_name)::text security_name');
  fn := replace(fn,
    'from public.fund_holding_changes c' || E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id',
    'from public.fund_holding_changes c' || E'\n    join public.securities s on s.isin=c.isin and s.instrument_type=''EQUITY''' ||
    E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id');
  fn := replace(fn,'where c.report_month=p_report_month and c.isin like ''INE%''',
    'where c.report_month=p_report_month and not public.is_derivative_position(c.security_name)');
  EXECUTE fn;
END;
$$;

DELETE FROM public.fund_holding_changes c
WHERE public.is_derivative_position(c.security_name)
   OR NOT EXISTS (
     SELECT 1 FROM public.securities s
     WHERE s.isin=c.isin AND s.instrument_type='EQUITY'
   );
SELECT public.refresh_fund_holding_changes();

      OR coalesce(p_security_name,'') ~* '[-](FUT|FUTURE|FUTURES|OPT|OPTION|OPTIONS|CALL|PUT)
$function$;
REVOKE EXECUTE ON FUNCTION public.is_derivative_position(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_derivative_position(text) TO anon, authenticated, service_role;

DO $$
DECLARE
  fn text;
BEGIN
  fn := pg_get_functiondef('public.get_top100_holdings_summary(date)'::regprocedure);
  fn := replace(fn,'and p.isin is not null',
    'and p.isin is not null' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_exposure(text,date)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin',
    'where p.isin=p_isin' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_latest_holders(text)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin and f.is_in_top_100=true',
    'where p.isin=p_isin and not public.is_derivative_position(p.security_name_raw) and f.is_in_top_100=true');
  EXECUTE fn;

  fn := pg_get_functiondef('public.refresh_fund_holding_changes()'::regprocedure);
  fn := replace(fn,
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' || E'\n    where c.isin is not null',
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' ||
    E'\n    join public.securities sc on sc.isin=c.isin and sc.instrument_type=''EQUITY''' ||
    E'\n    where c.isin is not null and not public.is_derivative_position(c.security_name_raw)');
  fn := replace(fn,
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' || E'\n    where p.isin is not null',
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' ||
    E'\n    join public.securities sp on sp.isin=p.isin and sp.instrument_type=''EQUITY''' ||
    E'\n    where p.isin is not null and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_top100_changes_summary(date)'::regprocedure);
  fn := replace(fn,'max(c.security_name)::text security_name','max(s.security_name)::text security_name');
  fn := replace(fn,
    'from public.fund_holding_changes c' || E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id',
    'from public.fund_holding_changes c' || E'\n    join public.securities s on s.isin=c.isin and s.instrument_type=''EQUITY''' ||
    E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id');
  fn := replace(fn,'where c.report_month=p_report_month and c.isin like ''INE%''',
    'where c.report_month=p_report_month and not public.is_derivative_position(c.security_name)');
  EXECUTE fn;
END;
$$;

DELETE FROM public.fund_holding_changes c
WHERE public.is_derivative_position(c.security_name)
   OR NOT EXISTS (
     SELECT 1 FROM public.securities s
     WHERE s.isin=c.isin AND s.instrument_type='EQUITY'
   );
SELECT public.refresh_fund_holding_changes();

      OR coalesce(p_security_name,'') ~* '[ ]+[0-9]+[ ]+(CE|PE)
$function$;
REVOKE EXECUTE ON FUNCTION public.is_derivative_position(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_derivative_position(text) TO anon, authenticated, service_role;

DO $$
DECLARE
  fn text;
BEGIN
  fn := pg_get_functiondef('public.get_top100_holdings_summary(date)'::regprocedure);
  fn := replace(fn,'and p.isin is not null',
    'and p.isin is not null' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_exposure(text,date)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin',
    'where p.isin=p_isin' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_latest_holders(text)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin and f.is_in_top_100=true',
    'where p.isin=p_isin and not public.is_derivative_position(p.security_name_raw) and f.is_in_top_100=true');
  EXECUTE fn;

  fn := pg_get_functiondef('public.refresh_fund_holding_changes()'::regprocedure);
  fn := replace(fn,
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' || E'\n    where c.isin is not null',
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' ||
    E'\n    join public.securities sc on sc.isin=c.isin and sc.instrument_type=''EQUITY''' ||
    E'\n    where c.isin is not null and not public.is_derivative_position(c.security_name_raw)');
  fn := replace(fn,
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' || E'\n    where p.isin is not null',
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' ||
    E'\n    join public.securities sp on sp.isin=p.isin and sp.instrument_type=''EQUITY''' ||
    E'\n    where p.isin is not null and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_top100_changes_summary(date)'::regprocedure);
  fn := replace(fn,'max(c.security_name)::text security_name','max(s.security_name)::text security_name');
  fn := replace(fn,
    'from public.fund_holding_changes c' || E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id',
    'from public.fund_holding_changes c' || E'\n    join public.securities s on s.isin=c.isin and s.instrument_type=''EQUITY''' ||
    E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id');
  fn := replace(fn,'where c.report_month=p_report_month and c.isin like ''INE%''',
    'where c.report_month=p_report_month and not public.is_derivative_position(c.security_name)');
  EXECUTE fn;
END;
$$;

DELETE FROM public.fund_holding_changes c
WHERE public.is_derivative_position(c.security_name)
   OR NOT EXISTS (
     SELECT 1 FROM public.securities s
     WHERE s.isin=c.isin AND s.instrument_type='EQUITY'
   );
SELECT public.refresh_fund_holding_changes();
;
$function$;
REVOKE EXECUTE ON FUNCTION public.is_derivative_position(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_derivative_position(text) TO anon, authenticated, service_role;

DO $$
DECLARE
  fn text;
BEGIN
  fn := pg_get_functiondef('public.get_top100_holdings_summary(date)'::regprocedure);
  fn := replace(fn,'and p.isin is not null',
    'and p.isin is not null' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_exposure(text,date)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin',
    'where p.isin=p_isin' || E'\n    and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_stock_fund_latest_holders(text)'::regprocedure);
  fn := replace(fn,'where p.isin=p_isin and f.is_in_top_100=true',
    'where p.isin=p_isin and not public.is_derivative_position(p.security_name_raw) and f.is_in_top_100=true');
  EXECUTE fn;

  fn := pg_get_functiondef('public.refresh_fund_holding_changes()'::regprocedure);
  fn := replace(fn,
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' || E'\n    where c.isin is not null',
    'join public.portfolio_snapshots c' || E'\n      on c.report_month=fp.report_month and c.fund_id=fp.fund_id' ||
    E'\n    join public.securities sc on sc.isin=c.isin and sc.instrument_type=''EQUITY''' ||
    E'\n    where c.isin is not null and not public.is_derivative_position(c.security_name_raw)');
  fn := replace(fn,
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' || E'\n    where p.isin is not null',
    'join public.portfolio_snapshots p' || E'\n      on p.report_month=fp.previous_report_month and p.fund_id=fp.fund_id' ||
    E'\n    join public.securities sp on sp.isin=p.isin and sp.instrument_type=''EQUITY''' ||
    E'\n    where p.isin is not null and not public.is_derivative_position(p.security_name_raw)');
  EXECUTE fn;

  fn := pg_get_functiondef('public.get_top100_changes_summary(date)'::regprocedure);
  fn := replace(fn,'max(c.security_name)::text security_name','max(s.security_name)::text security_name');
  fn := replace(fn,
    'from public.fund_holding_changes c' || E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id',
    'from public.fund_holding_changes c' || E'\n    join public.securities s on s.isin=c.isin and s.instrument_type=''EQUITY''' ||
    E'\n    join public.get_holdings_import_funds() tracked on tracked.id=c.fund_id');
  fn := replace(fn,'where c.report_month=p_report_month and c.isin like ''INE%''',
    'where c.report_month=p_report_month and not public.is_derivative_position(c.security_name)');
  EXECUTE fn;
END;
$$;

DELETE FROM public.fund_holding_changes c
WHERE public.is_derivative_position(c.security_name)
   OR NOT EXISTS (
     SELECT 1 FROM public.securities s
     WHERE s.isin=c.isin AND s.instrument_type='EQUITY'
   );
SELECT public.refresh_fund_holding_changes();
