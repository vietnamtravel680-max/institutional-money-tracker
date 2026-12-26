import pandas as pd

WEIGHTS = {'aum': 0.50, 'return_3y': 0.30, 'return_1y': 0.20}

def rank_funds(df: pd.DataFrame) -> pd.DataFrame:
    required = {'scheme_code','aum_inr','return_3y_cagr_pct','return_1y_pct'}
    missing = required - set(df.columns)
    if missing: raise ValueError(f'Missing columns: {sorted(missing)}')
    out = df.copy()
    for col in required - {'scheme_code'}: out[col] = pd.to_numeric(out[col], errors='coerce')
    out = out.dropna(subset=list(required - {'scheme_code'})).copy()
    if out.scheme_code.duplicated().any(): raise ValueError('scheme_code must be unique')
    out['aum_percentile'] = out.aum_inr.rank(pct=True)*100
    out['return_3y_percentile'] = out.return_3y_cagr_pct.rank(pct=True)*100
    out['return_1y_percentile'] = out.return_1y_pct.rank(pct=True)*100
    out['composite_score'] = .50*out.aum_percentile + .30*out.return_3y_percentile + .20*out.return_1y_percentile
    out = out.sort_values(['composite_score','aum_inr'], ascending=False).reset_index(drop=True)
    out['rank'] = out.index + 1
    out['is_in_top_100'] = out['rank'] <= 100
    return out
