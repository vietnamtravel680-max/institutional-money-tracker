-- Cover the fund_id foreign key lookup used by fund_rankings.
CREATE INDEX IF NOT EXISTS fund_rankings_fund_id_idx
  ON public.fund_rankings (fund_id);
