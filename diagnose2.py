import pandas as pd

d = pd.read_csv('orders.csv', dtype=str)
for c in ['gmv', 'discount', 'delivery_fee', 'promised_minutes', 'delivered_minutes']:
    d[c] = pd.to_numeric(d[c])
leg = d.source_system == 'legacy_pos'
d['ts_ist'] = pd.to_datetime(d.created_at.str.replace('T', ' ').str.replace('Z', ''),
                             format='%Y-%m-%d %H:%M:%S')
d.loc[leg, 'ts_ist'] += pd.Timedelta(hours=5, minutes=30)

print('ts_ist range:', d.ts_ist.min(), d.ts_ist.max())
print(pd.crosstab(d.ts_ist.dt.hour, d.source_system))

ref = d[d.status == 'REFUNDED']
oth = d[d.status != 'REFUNDED']
print('\nREFUNDED rows:', len(ref), '| gmv<0:', (ref.gmv < 0).sum())
print('refund order_ids also present in non-refund rows:', ref.order_id.isin(oth.order_id).sum())
print('dup order_ids within refunds:', ref.order_id.duplicated().sum())
print(ref.head(6).to_string())

g = oth[oth.order_id.duplicated(keep=False)].sort_values(['order_id', 'created_at'])
print('\nnon-refund rows in dup groups:', len(g), '| distinct ids:', g.order_id.nunique())
cols = [c for c in d.columns if c not in ('order_id', 'ts_ist')]
diff = g.groupby('order_id')[cols].nunique(dropna=False)
print('columns that differ within dup groups (count of groups):')
print((diff > 1).sum())
print(g.head(14).to_string())

t = d[d.is_test == 'True']
print('\ntest rows by status:', t.status.value_counts().to_dict())
print(t.head(4).to_string())
print('\nnull delivered_minutes by status:')
print(d.groupby('status').delivered_minutes.apply(lambda s: s.isna().sum()))
print('delivery_fee values:', d.delivery_fee.value_counts(dropna=False).head(8).to_dict())
print('promised_minutes:', d.promised_minutes.value_counts().to_dict())