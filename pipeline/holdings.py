import pandas as pd
KEY = ['isin','security_name']

def compare_holdings(previous: pd.DataFrame, current: pd.DataFrame) -> pd.DataFrame:
    for label, frame in [('previous',previous),('current',current)]:
        missing = set(KEY+['quantity']) - set(frame.columns)
        if missing: raise ValueError(f'{label} missing columns: {sorted(missing)}')
    p = previous[KEY+['quantity']].rename(columns={'quantity':'previous_quantity'})
    c = current[KEY+['quantity']].rename(columns={'quantity':'current_quantity'})
    x = p.merge(c,on=KEY,how='outer')
    x[['previous_quantity','current_quantity']] = x[['previous_quantity','current_quantity']].fillna(0)
    x['quantity_change'] = x.current_quantity-x.previous_quantity
    x['quantity_change_pct'] = x.apply(lambda r: r.quantity_change/r.previous_quantity*100 if r.previous_quantity else None,axis=1)
    def kind(r):
        if r.previous_quantity == 0 and r.current_quantity > 0: return 'NEW_ENTRY'
        if r.previous_quantity > 0 and r.current_quantity == 0: return 'EXIT'
        if r.quantity_change > 0: return 'INCREASED'
        if r.quantity_change < 0: return 'REDUCED'
        return 'UNCHANGED'
    x['change_type'] = x.apply(kind,axis=1)
    x['corporate_action_review'] = True
    return x.sort_values('quantity_change',ascending=False)
