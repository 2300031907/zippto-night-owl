# The 12 answers (with the SQL that produced them)

| # | Question | Answer |
|---|---|---|
| 1 | Delivered orders after cleaning (16 weeks) | 316,981 |
| 2 | Net GMV by city since launch, ranked | 1. Bengaluru ₹32,123,772; 2. Mumbai ₹29,164,027; 3. Gurugram ₹17,017,373; 4. Hyderabad ₹16,815,853 |
| 3 | Night share of orders since launch | 16.89% |
| 4 | AOV night / day | ₹475.08 / ₹575.30 |
| 5 | On-time % night / day | 80.31% / 66.58% |
| 6 | Contribution margin per order night / day | ₹-21.52 / ₹97.17  (night before store cost: ₹48.71; with 55 nights: ₹-20.27) |
| 7 | City with most negative margin per night order | Hyderabad  ({'Bengaluru': -1.77, 'Gurugram': -50.65, 'Hyderabad': -52.14, 'Mumbai': -9.41}) |
| 8 | Night repeat rate | 85.72%  (7,687 of 8,968 night customers) |
| 9 | Refund rate night / day | 2.72% / 1.81% |
| 10 | Duplicate order rows removed | 3,702 |
| 11 | Raw rows with UTC timestamps | 102,224 |
| 12 | Night orders per assigned user: free delivery vs control, lift | 0.7467 vs 0.6501; lift 14.85% (95% CI 9.99% to 19.72%, p=1.66e-10) |

## Queries (DuckDB, `queries.sql`)

**Q1**
```sql
SELECT count(*) AS delivered_orders FROM clean_orders;
```
**Q2**
```sql
SELECT city, round(sum(gmv) - sum(refund_amt), 2) AS net_gmv FROM clean_orders WHERE since_launch = 1 GROUP BY city ORDER BY net_gmv DESC;
```
**Q3**
```sql
SELECT round(100.0 * avg(is_night), 2) AS night_share_pct FROM clean_orders WHERE since_launch = 1;
```
**Q4**
```sql
SELECT is_night, round(avg(gmv), 2) AS aov FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
```
**Q5**
```sql
SELECT is_night, round(100.0 * avg(on_time), 2) AS on_time_pct FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
```
**Q6**
```sql
SELECT is_night, round((sum(var_margin) - CASE WHEN is_night = 1 THEN (SELECT sum(cost) FROM store_cost) ELSE 0 END) / count(*), 2) AS margin_per_order
FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
```
**Q7**
```sql
SELECT c.city, round((sum(c.var_margin) - max(s.cost)) / count(*), 2) AS night_margin_per_order
FROM clean_orders c JOIN store_cost s USING (city) WHERE c.since_launch = 1 AND c.is_night = 1 GROUP BY c.city ORDER BY 2;
```
**Q8**
```sql
SELECT count(*) AS night_customers, count(*) FILTER (WHERE n >= 2) AS repeaters, round(100.0 * count(*) FILTER (WHERE n >= 2) / count(*), 2) AS repeat_rate_pct
FROM (SELECT customer_id, count(*) n FROM clean_orders WHERE since_launch = 1 AND is_night = 1 GROUP BY customer_id);
```
**Q9**
```sql
SELECT is_night, round(100.0 * sum(refund_amt) / sum(gmv), 2) AS refund_rate_pct FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
```
**Q10**
```sql
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;
```
**Q11**
```sql
SELECT count(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';
```
**Q12**
```sql
SELECT e.experiment_group, count(o.order_id) AS night_orders, count(DISTINCT e.customer_id) AS users,
       round(count(o.order_id) * 1.0 / count(DISTINCT e.customer_id), 5) AS night_orders_per_user
FROM exp e LEFT JOIN (SELECT * FROM clean_orders WHERE since_launch = 1 AND is_night = 1) o USING (customer_id) GROUP BY 1;
```