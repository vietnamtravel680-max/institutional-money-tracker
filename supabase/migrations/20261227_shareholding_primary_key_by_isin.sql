-- Use the security ISIN as the stable identity for issuer-quarter shareholding facts.
-- Existing data has no null ISINs and no duplicate (ISIN, quarter, investor) keys.
alter table public.shareholding_disclosures
  drop constraint if exists shareholding_disclosures_pkey;
alter table public.shareholding_disclosures
  add constraint shareholding_disclosures_pkey
  primary key (issuer_isin, quarter_end, investor_type);
