drop function if exists public.get_stock_ownership_changes();
create function public.get_stock_ownership_changes()
returns table(
  issuer_isin text, issuer_name text, latest_quarter date, previous_quarter date,
  fii_change_pp numeric, dii_change_pp numeric, mutual_fund_change_pp numeric,
  fii_change_shares numeric, dii_change_shares numeric, mutual_fund_change_shares numeric,
  price_date date, close_price numeric, fii_change_value_inr numeric,
  dii_change_value_inr numeric, mutual_fund_change_value_inr numeric, net_change_value_inr numeric
)
language sql stable security definer set search_path=public
as $$
  with periods as (
    select quarter_end from public.shareholding_disclosures
    group by quarter_end order by quarter_end desc limit 2
  ),
  dates as (select max(quarter_end) latest,min(quarter_end) previous from periods),
  pivoted as (
    select s.issuer_isin,max(s.issuer_name)::text issuer_name,s.quarter_end,
      max(s.holding_pct) filter(where s.investor_type='FII') fii_pct,
      max(s.holding_pct) filter(where s.investor_type='DII') dii_pct,
      max(s.holding_pct) filter(where s.investor_type='MUTUAL_FUND') mf_pct,
      max(s.shares_held) filter(where s.investor_type='FII') fii_shares,
      max(s.shares_held) filter(where s.investor_type='DII') dii_shares,
      max(s.shares_held) filter(where s.investor_type='MUTUAL_FUND') mf_shares
    from public.shareholding_disclosures s group by s.issuer_isin,s.quarter_end
  ),
  paired as (
    select l.issuer_isin,l.issuer_name,l.quarter_end latest_quarter,p.quarter_end previous_quarter,
      l.fii_pct-p.fii_pct fii_change_pp,l.dii_pct-p.dii_pct dii_change_pp,
      l.mf_pct-p.mf_pct mutual_fund_change_pp,
      l.fii_shares-p.fii_shares fii_change_shares,l.dii_shares-p.dii_shares dii_change_shares,
      l.mf_shares-p.mf_shares mutual_fund_change_shares
    from pivoted l join dates d on l.quarter_end=d.latest
    join pivoted p on p.issuer_isin=l.issuer_isin and p.quarter_end=d.previous
  )
  select p.issuer_isin,p.issuer_name,p.latest_quarter,p.previous_quarter,
    p.fii_change_pp,p.dii_change_pp,p.mutual_fund_change_pp,
    p.fii_change_shares,p.dii_change_shares,p.mutual_fund_change_shares,
    q.price_date,q.close_price,p.fii_change_shares*q.close_price,
    p.dii_change_shares*q.close_price,p.mutual_fund_change_shares*q.close_price,
    (p.fii_change_shares+p.dii_change_shares)*q.close_price
  from paired p left join public.security_quarter_prices q
    on q.isin=p.issuer_isin and q.quarter_end=p.latest_quarter
  order by abs(coalesce(p.fii_change_pp,0))+abs(coalesce(p.dii_change_pp,0)) desc;
$$;
grant execute on function public.get_stock_ownership_changes() to anon,authenticated,service_role;
