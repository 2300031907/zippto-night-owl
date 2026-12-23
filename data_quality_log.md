# M1. Data quality log

Raw rows in orders.csv: **340,249**

## Issue 1. Mixed UTC and IST timestamps
- Rows stamped UTC (trailing `Z`): **102,224**; rows from `legacy_pos`: 102,224 (same set).
- Fix: parse each format, add 5h30m to the UTC rows, so every timestamp is IST **before** tagging night or applying the launch cutoff.
- Why it matters: 17,710 UTC rows flip between night and day depending on whether you convert.

## Issue 2. City spellings
- Rows with a non-canonical spelling: **102,359** of 340,249
- Variants found: {'Bengaluru': 80300, 'Mumbai': 72839, 'Gurugram': 42640, 'Hyderabad': 42111, 'Bombay': 15687, 'mumbai': 15577, 'bengaluru ': 11624, 'Bangalore': 11578, 'BLR': 11501, 'Gurgaon': 9228, 'gurugram': 9088, 'hyderabad ': 9041, 'Hyd': 9035}
- Fix: trim, lower-case, map to Bengaluru / Mumbai / Gurugram / Hyderabad.
- Check: cleaned city disagrees with the city encoded in `store_id` on 0 rows.

## Issue 3. Duplicate order rows
- Rows sharing an `order_id` with an earlier row: **3,702** (by status: {'DELIVERED': 3477, 'REFUNDED': 123, 'CANCELLED': 102}).
- Only 1,133 are byte-identical in the raw file. The rest are the same order re-sent by the other system (app and legacy_pos) with a different timestamp format or city spelling, so they only match after fixing issues 1 and 2.
- After normalising, columns that still differ within a duplicate group (groups): none.
- Fix: keep one row per `order_id` (first seen); an order is one row whichever system logged it.

Rows after de-duplication: 336,547

## Issue 4. Test orders
- Rows flagged test (`is_test`, `T…` ids, `C_TEST_QA`): **900** ({'DELIVERED': 870, 'CANCELLED': 30}); flags agree: True.
- Fix: dropped (they carry GMV of ₹1 and would distort night volume).

Rows after removing test orders: 335,647

## Issue 5. Refunds stored as negative rows
- Refund rows: **10,005** (all gmv<0: True), ids end in `-R`, parent = id without suffix.
- Linked to a delivered parent: 10,005; orphans: 0.
- Fix: refund rows are **not** orders. Each is netted against its parent's GMV (refund_amt = -gmv) and attributed to the parent's city, hour band and date.

- Refunded share of parent GMV: mean 60.0% (full refunds: 66 of 10,005); refund timestamp minus parent timestamp: median 360 min.

## Issue 6. Cancelled orders
- 8,661 cancelled rows (no delivered minutes) excluded; questions use DELIVERED only.

## Result
- **Delivered orders after cleaning: 316,981** (raw 340,249 → de-dup 336,547 → no tests 335,647 → delivered 316,981).

- Null `delivered_minutes` among delivered orders: 0; on-time uses delivered <= promised.

- Night store cost basis: 16 night-enabled stores × ₹2,300 × 56 nights (28 Sep to 2026-11-22, last night complete) = ₹2,060,800. Sensitivity with 55 nights is in answers.md (Q6).

- Night orders since launch placed at stores flagged not night-enabled: 0.


# M2. Unit economics (since launch)

Net revenue = 22% × (GMV − discount) + delivery fee. Margin = net revenue − rider cost (by order hour) − ₹7 packaging − night store cost (₹2,300 × night-enabled stores × every night, incl. store-nights with no orders, charged to night orders).

 is_night  orders  gmv_per_order  net_revenue_per_order  rider_per_order  packaging_per_order  store_cost_per_order  margin_per_order  margin_after_refund_leakage_per_order
        0  144383         575.30                 138.99            34.81                  7.0                  0.00             97.17                                  94.88
        1   29343         475.08                 113.71            58.00                  7.0                 70.23            -21.52                                 -24.36

By band × city (night rows):

           orders  net_revenue_per_order  rider_per_order  store_cost_per_order  margin_per_order
city                                                                                             
Bengaluru   10070                 114.39             58.0                 51.16             -1.77
Gurugram     5239                 112.68             58.0                 98.34            -50.65
Hyderabad    5061                 114.65             58.0                101.80            -52.14
Mumbai       8973                 113.01             58.0                 57.42             -9.41

Night orders per store-night: actual 32.7; needed to cover the store cost at this variable margin: 47.2.

# M4. Experiment

                                     check           values  p_value
       Sample ratio (50/50): users per arm 21,098 vs 20,902 0.338879
        City mix balance (chi-square, 4x2)   see city table 0.492489
               Signup date (days, Welch t)     16.4 vs 13.4 0.008847
      Pre-launch orders per user (Welch t)   3.408 vs 3.414 0.825681
Pre-launch night orders per user (Welch t) 0.0000 vs 0.0000      NaN

                                                  metric  treatment  control     diff  diff_lo  diff_hi  p_value  lift_pct   lift_lo   lift_hi
                    Night orders per assigned user (Q12)     0.7467   0.6501   0.0966   0.0670   0.1262   0.0000   14.8550    9.9865   19.7235
         Conversion: share of users with >=1 night order     0.2153   0.2118   0.0035  -0.0043   0.0114   0.3773    1.6675   -1.9974    5.4695
             Frequency: night orders per converting user     3.4685   3.0703   0.3982   0.3291   0.4674   0.0000   12.9712   10.5777   15.3646
                          Night AOV (GMV per order, INR)   475.5359 474.5427   0.9932  -3.8292   6.3995   0.7062    0.2093   -0.8037    1.3538
                      Delivery fee per night order (INR)     0.0000  25.0000 -25.0000 -25.0000 -25.0000   0.0000 -100.0000 -100.0000 -100.0000
                       Net revenue per night order (INR)   102.2584 126.9853 -24.7269 -25.9825 -23.5941   0.0000  -19.4723  -20.3444  -18.6710
Variable margin per night order (INR, before store cost)    37.2584  61.9853 -24.7269 -25.8271 -23.5486   0.0000  -39.8916  -41.3338  -38.3753
                 Variable margin per assigned user (INR)    27.8211  40.2984 -12.4774 -14.1554 -10.7993   0.0000  -30.9625  -34.3630  -27.5619

Weekly lift:
 week_since_launch  free_orders_per_user  control_orders_per_user  lift_pct  lift_lo  lift_hi  p_value  partial_week
                 1                 0.108                    0.079    36.573   26.611   46.536    0.000         False
                 2                 0.100                    0.079    27.188   17.883   36.494    0.000         False
                 3                 0.095                    0.085    12.047    3.847   20.246    0.002         False
                 4                 0.090                    0.079    14.423    5.927   22.920    0.000         False
                 5                 0.088                    0.080    10.191    1.927   18.455    0.011         False
                 6                 0.092                    0.081    12.509    4.209   20.809    0.002         False
                 7                 0.088                    0.082     7.467   -0.661   15.595    0.062         False
                 8                 0.084                    0.084    -0.029   -7.496    7.439    0.994         False

Covariate-adjusted effect: 0.09683 night orders/user (95% CI 0.06721 to 0.12646, p=0.000), = 14.9% lift.

Novelty: slope -4.26 pp/week (p=0.002); first-half lift 22.4%, second-half 7.5%.
Incremental night variable margin from free delivery: ₹-263,248 over the period (store cost is fixed and unaffected).

# Bonus
                        group  users  day_orders_per_week_pre  day_orders_per_week_post  change
night users (>=1 night order)   8968                    0.432                     0.430  -0.002
              non-night users  33032                    0.425                     0.430   0.005
            free_delivery arm  21098                    0.426                     0.432   0.006
                  control arm  20902                    0.427                     0.428   0.001

Forecast:
   forecast_night_orders   lo_95   hi_95 week_starting
0                 3436.0  3303.0  3568.0    2026-11-23
1                 3384.0  3252.0  3516.0    2026-11-30
2                 3332.0  3200.0  3465.0    2026-12-07
3                 3281.0  3149.0  3413.0    2026-12-14