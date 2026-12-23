import pandas as pd

d = pd.read_csv('orders.csv', dtype=str)
print(d.shape)
print(list(d.columns))
print(d.head(6).to_string())

print(d.groupby('source_system').created_at.apply(
    lambda s: s.dropna().sample(5, random_state=1).tolist()))
print(d.groupby('source_system').created_at.apply(
    lambda s: s.str.len().value_counts().to_dict()))

for c in ['status', 'city', 'source_system', 'is_test', 'promo_code', 'promised_min']:
    if c in d:
        print(c, d[c].value_counts(dropna=False).to_dict())

print('dup order_id rows:', d.order_id.duplicated().sum(),
      '| fully identical rows:', d.duplicated().sum())

d['t'] = pd.to_datetime(d.created_at, errors='coerce')
print('unparsed timestamps:', d.t.isna().sum())
print(pd.crosstab(d.t.dt.hour, d.source_system))