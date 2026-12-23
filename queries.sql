-- DuckDB. Run from the output folder:  duckdb -c ".read queries.sql"
CREATE OR REPLACE VIEW clean_orders AS SELECT * FROM read_csv_auto('clean_orders.csv');
CREATE OR REPLACE VIEW raw_orders AS SELECT * FROM read_csv_auto('./orders.csv', all_varchar=true);
CREATE OR REPLACE VIEW exp AS SELECT * FROM read_csv_auto('./experiment_assignment.csv');
-- night store cost = 16 night-enabled stores x 2300 x 56 nights, by city
CREATE OR REPLACE VIEW store_cost AS SELECT * FROM (VALUES ('Bengaluru', 515200.0), ('Mumbai', 515200.0), ('Gurugram', 515200.0), ('Hyderabad', 515200.0)) t(city, cost);

-- Q1
SELECT count(*) AS delivered_orders FROM clean_orders;
-- Q2
SELECT city, round(sum(gmv) - sum(refund_amt), 2) AS net_gmv FROM clean_orders WHERE since_launch = 1 GROUP BY city ORDER BY net_gmv DESC;
-- Q3
SELECT round(100.0 * avg(is_night), 2) AS night_share_pct FROM clean_orders WHERE since_launch = 1;
-- Q4
SELECT is_night, round(avg(gmv), 2) AS aov FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
-- Q5
SELECT is_night, round(100.0 * avg(on_time), 2) AS on_time_pct FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
-- Q6
SELECT is_night, round((sum(var_margin) - CASE WHEN is_night = 1 THEN (SELECT sum(cost) FROM store_cost) ELSE 0 END) / count(*), 2) AS margin_per_order
FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
-- Q7
SELECT c.city, round((sum(c.var_margin) - max(s.cost)) / count(*), 2) AS night_margin_per_order
FROM clean_orders c JOIN store_cost s USING (city) WHERE c.since_launch = 1 AND c.is_night = 1 GROUP BY c.city ORDER BY 2;
-- Q8
SELECT count(*) AS night_customers, count(*) FILTER (WHERE n >= 2) AS repeaters, round(100.0 * count(*) FILTER (WHERE n >= 2) / count(*), 2) AS repeat_rate_pct
FROM (SELECT customer_id, count(*) n FROM clean_orders WHERE since_launch = 1 AND is_night = 1 GROUP BY customer_id);
-- Q9
SELECT is_night, round(100.0 * sum(refund_amt) / sum(gmv), 2) AS refund_rate_pct FROM clean_orders WHERE since_launch = 1 GROUP BY is_night ORDER BY is_night;
-- Q10
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;
-- Q11
SELECT count(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';
-- Q12
SELECT e.experiment_group, count(o.order_id) AS night_orders, count(DISTINCT e.customer_id) AS users,
       round(count(o.order_id) * 1.0 / count(DISTINCT e.customer_id), 5) AS night_orders_per_user
FROM exp e LEFT JOIN (SELECT * FROM clean_orders WHERE since_launch = 1 AND is_night = 1) o USING (customer_id) GROUP BY 1;
