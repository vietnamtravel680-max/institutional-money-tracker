CREATE INDEX IF NOT EXISTS shareholding_latest_cover_idx
ON public.shareholding_disclosures (quarter_end DESC, issuer_isin, investor_type)
INCLUDE (issuer_name, holding_pct, shares_held);

ALTER FUNCTION public.get_latest_stock_ownership()
SET statement_timeout = '10s';
