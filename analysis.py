#!/usr/bin/env python3
"""Zippto Night Owl: cleaning, the 12 questions, unit economics, experiment readout.

Usage:  python analysis.py [data_dir] [out_dir]
        data_dir = folder with orders.csv, customers.csv, stores.csv, riders.csv,
                   experiment_assignment.csv, cost_sheet.json, cost_rider_by_hour.csv
Needs:  pandas, numpy, scipy
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.stdout.reconfigure(encoding="utf-8")   # Windows consoles default to cp1252 and cannot print the rupee sign

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("output")
(OUT / "tables").mkdir(parents=True, exist_ok=True)

LAUNCH = pd.Timestamp("2026-09-28 00:00:00")   # IST
START = pd.Timestamp("2026-08-03 00:00:00")    # IST, week 1
CANON = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
         "mumbai": "Mumbai", "bombay": "Mumbai",
         "gurugram": "Gurugram", "gurgaon": "Gurugram",
         "hyderabad": "Hyderabad", "hyd": "Hyderabad"}
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
rng = np.random.default_rng(42)

dq = []        # data-quality log lines
ANS = {}       # answers


def say(msg=""):
    print(msg)
    dq.append(msg)


# --------------------------------------------------------------------------- load
cost = json.load(open(DATA / "cost_sheet.json", encoding="utf-8"))
GM, PACK, STORE = (cost["gross_margin_on_goods"], cost["packaging_cost_per_order"],
                   cost["night_store_cost_per_store_per_night_inr"])
rider_cost = pd.read_csv(DATA / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
stores = pd.read_csv(DATA / "stores.csv")
stores["night_enabled"] = stores.night_enabled.astype(str).str.lower().eq("true")
enabled_by_city = stores[stores.night_enabled].groupby("city").size().reindex(CITIES).fillna(0).astype(int)
cust = pd.read_csv(DATA / "customers.csv")
exp = pd.read_csv(DATA / "experiment_assignment.csv")

raw = pd.read_csv(DATA / "orders.csv", dtype=str)
for c in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
    raw[c] = pd.to_numeric(raw[c])
raw["is_test"] = raw.is_test.astype(str).str.strip().str.lower().eq("true")
N_RAW = len(raw)

say("# M1. Data quality log\n")
say(f"Raw rows in orders.csv: **{N_RAW:,}**\n")

# --------------------------------------------------------------------------- 1. timestamps
is_utc = raw.created_at.str.endswith("Z")
ts = pd.to_datetime(raw.created_at.str.replace("T", " ", regex=False).str.rstrip("Z"),
                    format="%Y-%m-%d %H:%M:%S")
raw["ts_ist"] = ts + pd.to_timedelta(np.where(is_utc, 330, 0), unit="m")
n_utc = int(is_utc.sum())
n_utc_src = int((raw.source_system == "legacy_pos").sum())
ANS[11] = n_utc
say(f"## Issue 1. Mixed UTC and IST timestamps\n- Rows stamped UTC (trailing `Z`): **{n_utc:,}**; rows from `legacy_pos`: {n_utc_src:,} "
    f"({'same set' if n_utc == n_utc_src and (is_utc == (raw.source_system == 'legacy_pos')).all() else 'DIFFERENT sets, check'}).\n"
    "- Fix: parse each format, add 5h30m to the UTC rows, so every timestamp is IST **before** tagging night or applying the launch cutoff.\n"
    f"- Why it matters: {int(((raw.ts_ist.dt.hour < 4) != (ts.dt.hour < 4))[is_utc].sum()):,} UTC rows flip between night and day depending on whether you convert.\n")

# --------------------------------------------------------------------------- 2. cities
raw["city_raw"] = raw.city
raw["city"] = raw.city.str.strip().str.lower().map(CANON)
assert raw.city.notna().all(), raw.loc[raw.city.isna(), "city_raw"].unique()
n_bad_city = int((raw.city_raw != raw.city).sum())
store_city = raw.store_id.str[1:4].map({"BEN": "Bengaluru", "MUM": "Mumbai", "GUR": "Gurugram", "HYD": "Hyderabad"})
say(f"## Issue 2. City spellings\n- Rows with a non-canonical spelling: **{n_bad_city:,}** of {N_RAW:,}\n"
    f"- Variants found: {raw.city_raw.value_counts().to_dict()}\n"
    "- Fix: trim, lower-case, map to Bengaluru / Mumbai / Gurugram / Hyderabad.\n"
    f"- Check: cleaned city disagrees with the city encoded in `store_id` on {int((store_city != raw.city).sum()):,} rows.\n")

# --------------------------------------------------------------------------- 3. duplicates
exact_dups = int(raw.drop(columns=["ts_ist"]).duplicated().sum())
dup_mask = raw.duplicated("order_id", keep="first")
n_dup = int(dup_mask.sum())
ANS[10] = n_dup
dup_by_status = raw[dup_mask].status.value_counts().to_dict()
grp = raw[raw.order_id.isin(raw[dup_mask].order_id)]
cols = ["customer_id", "store_id", "rider_id", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "ts_ist"]
differ = (grp.groupby("order_id")[cols].nunique(dropna=False) > 1).sum()
say(f"## Issue 3. Duplicate order rows\n- Rows sharing an `order_id` with an earlier row: **{n_dup:,}** (by status: {dup_by_status}).\n"
    f"- Only {exact_dups:,} are byte-identical in the raw file. The rest are the same order re-sent by the other system "
    "(app and legacy_pos) with a different timestamp format or city spelling, so they only match after fixing issues 1 and 2.\n"
    f"- After normalising, columns that still differ within a duplicate group (groups): {differ[differ > 0].to_dict() or 'none'}.\n"
    "- Fix: keep one row per `order_id` (first seen); an order is one row whichever system logged it.\n")
d = raw[~dup_mask].copy()
say(f"Rows after de-duplication: {len(d):,}\n")

# --------------------------------------------------------------------------- 4. test orders
test_mask = d.is_test | d.order_id.str.startswith("T") | (d.customer_id == "C_TEST_QA")
n_test = int(test_mask.sum())
say(f"## Issue 4. Test orders\n- Rows flagged test (`is_test`, `T…` ids, `C_TEST_QA`): **{n_test:,}** "
    f"({d[test_mask].status.value_counts().to_dict()}); flags agree: {bool((d.is_test == test_mask).all())}.\n"
    "- Fix: dropped (they carry GMV of ₹1 and would distort night volume).\n")
d = d[~test_mask]
say(f"Rows after removing test orders: {len(d):,}\n")

# --------------------------------------------------------------------------- 5. status / refunds
ref = d[d.status == "REFUNDED"].copy()
canc = d[d.status == "CANCELLED"]
o = d[d.status == "DELIVERED"].copy()
ref["parent"] = ref.order_id.str.replace(r"-R$", "", regex=True)
parent_ok = ref.parent.isin(o.order_id)
ref["refund_amt"] = -ref.gmv
say(f"## Issue 5. Refunds stored as negative rows\n- Refund rows: **{len(ref):,}** (all gmv<0: {bool((ref.gmv < 0).all())}), ids end in `-R`, "
    f"parent = id without suffix.\n- Linked to a delivered parent: {int(parent_ok.sum()):,}; orphans: {int((~parent_ok).sum()):,}.\n"
    "- Fix: refund rows are **not** orders. Each is netted against its parent's GMV (refund_amt = -gmv) and attributed to the parent's "
    "city, hour band and date.\n")
ref = ref[parent_ok]
ref_sum = ref.groupby("parent").refund_amt.sum()
o["refund_amt"] = o.order_id.map(ref_sum).fillna(0.0)
pm = ref.merge(o[["order_id", "gmv", "ts_ist"]], left_on="parent", right_on="order_id", suffixes=("", "_p"))
say(f"- Refunded share of parent GMV: mean {100 * (pm.refund_amt / pm.gmv_p).mean():.1f}% "
    f"(full refunds: {int(np.isclose(pm.refund_amt, pm.gmv_p).sum()):,} of {len(pm):,}); refund timestamp minus parent timestamp: "
    f"median {((pm.ts_ist - pm.ts_ist_p).dt.total_seconds() / 60).median():.0f} min.\n")
say(f"## Issue 6. Cancelled orders\n- {len(canc):,} cancelled rows (no delivered minutes) excluded; questions use DELIVERED only.\n")
ANS[1] = len(o)
say(f"## Result\n- **Delivered orders after cleaning: {len(o):,}** (raw {N_RAW:,} → de-dup {N_RAW - n_dup:,} → no tests "
    f"{N_RAW - n_dup - n_test:,} → delivered {len(o):,}).\n")
say(f"- Null `delivered_minutes` among delivered orders: {int(o.delivered_minutes.isna().sum())}; on-time uses delivered <= promised.\n")

# --------------------------------------------------------------------------- features
o["hour"] = o.ts_ist.dt.hour
o["is_night"] = (o.hour < 4).astype(int)
o["since_launch"] = (o.ts_ist >= LAUNCH).astype(int)
o["week_since_launch"] = np.where(o.since_launch == 1, (o.ts_ist.dt.normalize() - LAUNCH).dt.days // 7, -1)
o["band"] = pd.cut(o.hour, [-1, 3, 6, 11, 16, 21, 23],
                   labels=["Night 00-03", "Early 04-06", "Morning 07-11", "Afternoon 12-16", "Evening 17-21", "Late 22-23"]).astype(str)
o["on_time"] = (o.delivered_minutes <= o.promised_minutes).astype(int)
o["net_revenue"] = GM * (o.gmv - o.discount) + o.delivery_fee
o["rider_cost"] = o.hour.map(rider_cost)
o["packaging"] = PACK
o["var_margin"] = o.net_revenue - o.rider_cost - o.packaging
o = o.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
L = o[o.since_launch == 1]
NIGHTS = int((o.ts_ist.max().normalize() - LAUNCH).days + 1)
store_city_cost = enabled_by_city * STORE * NIGHTS
say(f"- Night store cost basis: {int(enabled_by_city.sum())} night-enabled stores × ₹{STORE:,.0f} × {NIGHTS} nights "
    f"(28 Sep to {o.ts_ist.max().date()}, last night complete) = ₹{store_city_cost.sum():,.0f}. "
    f"Sensitivity with {NIGHTS - 1} nights is in answers.md (Q6).\n")
n_ne = int(((o.is_night == 1) & (o.since_launch == 1) & o.store_id.isin(stores[~stores.night_enabled].store_id)).sum())
say(f"- Night orders since launch placed at stores flagged not night-enabled: {n_ne:,}.\n")

# --------------------------------------------------------------------------- Q2-Q9
q2 = (L.groupby("city").gmv.sum() - L.groupby("city").refund_amt.sum()).sort_values(ascending=False)
ANS[2] = q2.round(2).to_dict()
Ln, Ld = L[L.is_night == 1], L[L.is_night == 0]
ANS[3] = 100 * len(Ln) / len(L)
ANS[4] = {"night": Ln.gmv.mean(), "day": Ld.gmv.mean()}
ANS[5] = {"night": 100 * Ln.on_time.mean(), "day": 100 * Ld.on_time.mean()}


def margin_tbl(df, keys, nights=NIGHTS):
    g = df.groupby(keys, observed=True)
    t = g.agg(orders=("order_id", "size"), gmv=("gmv", "sum"), discount=("discount", "sum"),
              delivery_fee=("delivery_fee", "sum"), net_revenue=("net_revenue", "sum"),
              rider=("rider_cost", "sum"), packaging=("packaging", "sum"),
              var_margin=("var_margin", "sum"), refunds=("refund_amt", "sum")).reset_index()
    sc = enabled_by_city * STORE * nights
    night_row = (t["band"] == "Night 00-03") if "band" in keys else (t["is_night"] == 1)
    per_city = t["city"].map(sc) if "city" in keys else sc.sum()
    t["store_cost"] = np.where(night_row, per_city, 0.0)
    t["margin"] = t.var_margin - t.store_cost
    for c in ["gmv", "discount", "delivery_fee", "net_revenue", "rider", "packaging", "var_margin", "store_cost", "margin", "refunds"]:
        t[c + "_per_order"] = t[c] / t.orders
    t["margin_after_refund_leakage_per_order"] = (t.margin - GM * t.refunds) / t.orders
    return t


m_nd = margin_tbl(L, ["is_night"])
ANS[6] = {"night": float(m_nd.loc[m_nd.is_night == 1, "margin_per_order"].iloc[0]),
          "day": float(m_nd.loc[m_nd.is_night == 0, "margin_per_order"].iloc[0]),
          "night_before_store_cost": float(m_nd.loc[m_nd.is_night == 1, "var_margin_per_order"].iloc[0]),
          "night_with_one_fewer_night": float(margin_tbl(L, ["is_night"], NIGHTS - 1).query("is_night==1").margin_per_order.iloc[0])}
m_city = margin_tbl(L, ["band", "city"])
m_band = margin_tbl(L, ["band"])
m_hour = L.groupby("hour").agg(orders=("order_id", "size"), aov=("gmv", "mean"), net_rev=("net_revenue", "mean"),
                               rider=("rider_cost", "mean"), var_margin=("var_margin", "mean")).reset_index()
night_city = m_city[m_city.band == "Night 00-03"].set_index("city")
ANS[7] = {"worst_city": night_city.margin_per_order.idxmin(), "by_city": night_city.margin_per_order.round(2).to_dict()}
night_cust = Ln.groupby("customer_id").size()
ANS[8] = {"night_customers": len(night_cust), "repeaters": int((night_cust >= 2).sum()),
          "rate_pct": 100 * (night_cust >= 2).mean()}
ANS[9] = {k: 100 * g.refund_amt.sum() / g.gmv.sum() for k, g in (("night", Ln), ("day", Ld))}
nso = Ln.groupby(["store_id", Ln.ts_ist.dt.date]).size()
be = STORE / ANS[6]["night_before_store_cost"] if ANS[6]["night_before_store_cost"] > 0 else float("inf")
ANS["breakeven"] = {"orders_per_store_night_actual": len(Ln) / (enabled_by_city.sum() * NIGHTS),
                    "orders_per_store_night_needed": be}

# --------------------------------------------------------------------------- experiment
E = exp.merge(cust[["customer_id", "city", "signup_date"]], on="customer_id", how="left")
E["treat"] = (E.experiment_group == "free_delivery").astype(int)
uidx = pd.Series(np.arange(len(E)), index=E.customer_id)
T = E.treat.values == 1
nT, nC = int(T.sum()), int((~T).sum())


def per_user(df, col=None):
    i = df.customer_id.map(uidx).dropna().astype(int).values
    w = None if col is None else df.loc[df.customer_id.map(uidx).notna(), col].values
    return np.bincount(i, weights=w, minlength=len(E))


def welch(a, b):
    ma, mb, va, vb = a.mean(), b.mean(), a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    se, diff = np.sqrt(va + vb), a.mean() - b.mean()
    dof = se ** 4 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    tc = stats.t.ppf(.975, dof)
    sl = np.sqrt(va / mb ** 2 + ma ** 2 * vb / mb ** 4) if mb else np.nan
    return dict(treatment=ma, control=mb, diff=diff, diff_lo=diff - tc * se, diff_hi=diff + tc * se,
                p_value=2 * stats.t.sf(abs(diff / se), dof) if se else np.nan,
                lift_pct=100 * (ma / mb - 1) if mb else np.nan,
                lift_lo=100 * (ma / mb - 1 - 1.96 * sl) if mb else np.nan, lift_hi=100 * (ma / mb - 1 + 1.96 * sl) if mb else np.nan)


def two_prop(x1, n1, x2, n2):
    p1, p2, pp = x1 / n1, x2 / n2, (x1 + x2) / (n1 + n2)
    z = (p1 - p2) / np.sqrt(pp * (1 - pp) * (1 / n1 + 1 / n2))
    se = np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    sl = np.sqrt((1 - p1) / (p1 * n1) + (1 - p2) / (p2 * n2)) if p1 and p2 else np.nan   # SE of log(p1/p2)
    return dict(treatment=p1, control=p2, diff=p1 - p2, diff_lo=p1 - p2 - 1.96 * se, diff_hi=p1 - p2 + 1.96 * se,
                p_value=2 * stats.norm.sf(abs(z)), lift_pct=100 * (p1 / p2 - 1),
                lift_lo=100 * (p1 / p2 * np.exp(-1.96 * sl) - 1), lift_hi=100 * (p1 / p2 * np.exp(1.96 * sl) - 1))


def ratio_boot(xs, ns, B=1000):
    """Cluster (user-level) bootstrap of a ratio of sums, treatment vs control."""
    xt, nt_, xc, nc_ = xs[T], ns[T], xs[~T], ns[~T]
    r = lambda x, n: x.sum() / n.sum()
    est = r(xt, nt_) - r(xc, nc_)
    d_, l_ = np.empty(B), np.empty(B)
    for b in range(B):
        it, ic = rng.integers(0, len(xt), len(xt)), rng.integers(0, len(xc), len(xc))
        a_, c_ = r(xt[it], nt_[it]), r(xc[ic], nc_[ic])
        d_[b], l_[b] = a_ - c_, 100 * (a_ / c_ - 1) if c_ else np.nan
    sd_ = d_.std()
    return dict(treatment=r(xt, nt_), control=r(xc, nc_), diff=est, diff_lo=np.percentile(d_, 2.5), diff_hi=np.percentile(d_, 97.5),
                p_value=2 * stats.norm.sf(abs(est / sd_)) if sd_ > 0 else (1.0 if est == 0 else 0.0),
                lift_pct=100 * (r(xt, nt_) / r(xc, nc_) - 1) if r(xc, nc_) else np.nan,
                lift_lo=np.nanpercentile(l_, 2.5), lift_hi=np.nanpercentile(l_, 97.5))


cnt = per_user(Ln)
gmv_u = per_user(Ln, "gmv")
vm_u = per_user(Ln, "var_margin")
nr_u = per_user(Ln, "net_revenue")
fee_u = per_user(Ln, "delivery_fee")
rows = []
rows.append(("Night orders per assigned user (Q12)", welch(cnt[T], cnt[~T])))
rows.append(("Conversion: share of users with >=1 night order", two_prop(int((cnt[T] > 0).sum()), nT, int((cnt[~T] > 0).sum()), nC)))
rows.append(("Frequency: night orders per converting user", welch(cnt[T & (cnt > 0)], cnt[~T & (cnt > 0)])))
rows.append(("Night AOV (GMV per order, INR)", ratio_boot(gmv_u, cnt)))
rows.append(("Delivery fee per night order (INR)", ratio_boot(fee_u, cnt)))
rows.append(("Net revenue per night order (INR)", ratio_boot(nr_u, cnt)))
rows.append(("Variable margin per night order (INR, before store cost)", ratio_boot(vm_u, cnt)))
rows.append(("Variable margin per assigned user (INR)", welch(vm_u[T], vm_u[~T])))
exp_tbl = pd.DataFrame([{"metric": k, **v} for k, v in rows])
exp_tbl.to_csv(OUT / "tables" / "experiment_summary.csv", index=False)
q12 = rows[0][1]
ANS[12] = {"free_delivery_users": nT, "control_users": nC, "free_delivery_night_orders": int(cnt[T].sum()),
           "control_night_orders": int(cnt[~T].sum()), "per_user_free": q12["treatment"], "per_user_control": q12["control"],
           "lift_pct": q12["lift_pct"], "lift_ci": [q12["lift_lo"], q12["lift_hi"]], "p": q12["p_value"]}
inc_margin = rows[7][1]["diff"] * nT

# randomisation checks
pre = o[o.since_launch == 0]
pre_all, pre_night = per_user(pre), per_user(pre[pre.is_night == 1])
sd = (pd.to_datetime(E.signup_date) - pd.Timestamp("2026-01-01")).dt.days.values.astype(float)
ct = pd.crosstab(E.city, E.treat)
rand = pd.DataFrame([
    ("Sample ratio (50/50): users per arm", f"{nT:,} vs {nC:,}", stats.chisquare([nT, nC]).pvalue),
    ("City mix balance (chi-square, 4x2)", "see city table", stats.chi2_contingency(ct)[1]),
    ("Signup date (days, Welch t)", f"{sd[T].mean():.1f} vs {sd[~T].mean():.1f}", welch(sd[T], sd[~T])["p_value"]),
    ("Pre-launch orders per user (Welch t)", f"{pre_all[T].mean():.3f} vs {pre_all[~T].mean():.3f}", welch(pre_all[T], pre_all[~T])["p_value"]),
    ("Pre-launch night orders per user (Welch t)", f"{pre_night[T].mean():.4f} vs {pre_night[~T].mean():.4f}",
     welch(pre_night[T], pre_night[~T])["p_value"] if pre_night.var() > 0 else np.nan)],
    columns=["check", "values", "p_value"])
rand.to_csv(OUT / "tables" / "randomisation_checks.csv", index=False)

# covariate-adjusted effect (robustness): night orders ~ treat + signup days + pre-launch orders + city dummies, HC1 SE
Xa = np.column_stack([np.ones(len(E)), E.treat.values, sd, pre_all, pd.get_dummies(E.city, drop_first=True).values.astype(float)])
ba = np.linalg.lstsq(Xa, cnt, rcond=None)[0]
ra = cnt - Xa @ ba
cov = np.linalg.inv(Xa.T @ Xa) @ (Xa.T * ra ** 2) @ Xa @ np.linalg.inv(Xa.T @ Xa) * len(E) / (len(E) - Xa.shape[1])
se_a = np.sqrt(cov[1, 1])
ANS["adjusted"] = {"effect_orders_per_user": ba[1], "ci": [ba[1] - 1.96 * se_a, ba[1] + 1.96 * se_a], "p": 2 * stats.norm.sf(abs(ba[1] / se_a)),
                   "lift_pct_vs_control_mean": 100 * ba[1] / cnt[~T].mean()}
pd.DataFrame([ANS["adjusted"]]).to_csv(OUT / "tables" / "experiment_adjusted.csv", index=False)

# novelty: weekly lift
wk = []
for w in range(int(Ln.week_since_launch.max()) + 1):
    c_w = per_user(Ln[Ln.week_since_launch == w])
    r = welch(c_w[T], c_w[~T])
    wk.append({"week_since_launch": w + 1, "free_orders_per_user": r["treatment"], "control_orders_per_user": r["control"],
               "lift_pct": r["lift_pct"], "lift_lo": r["lift_lo"], "lift_hi": r["lift_hi"], "p_value": r["p_value"],
               "partial_week": bool(w == int((o.ts_ist.max().normalize() - LAUNCH).days // 7) and NIGHTS % 7 != 0)})
wk = pd.DataFrame(wk)
wk.to_csv(OUT / "tables" / "experiment_weekly_lift.csv", index=False)
full = wk[~wk.partial_week]
sl = stats.linregress(full.week_since_launch, full.lift_pct)
half = len(full) // 2
early, late = Ln[Ln.week_since_launch < half], Ln[(Ln.week_since_launch >= half) & (Ln.week_since_launch < len(full))]
ea, la = per_user(early), per_user(late)
ANS["novelty"] = {"slope_pct_points_per_week": sl.slope, "slope_p": sl.pvalue,
                  "first_half_lift_pct": welch(ea[T], ea[~T])["lift_pct"], "second_half_lift_pct": welch(la[T], la[~T])["lift_pct"]}

# bonus: do night users order more during the day?
post_days = (o.ts_ist.max() - LAUNCH).total_seconds() / 86400
pre_days = (LAUNCH - START).days
day = o[o.is_night == 0]
d_pre = per_user(day[day.since_launch == 0]) / pre_days * 7
d_post = per_user(day[day.since_launch == 1]) / post_days * 7
nu = per_user(Ln) > 0
bonus = pd.DataFrame([{"group": g, "users": int(m.sum()), "day_orders_per_week_pre": d_pre[m].mean(),
                       "day_orders_per_week_post": d_post[m].mean(), "change": d_post[m].mean() - d_pre[m].mean()}
                      for g, m in (("night users (>=1 night order)", nu), ("non-night users", ~nu),
                                   ("free_delivery arm", T), ("control arm", ~T))])
bonus.to_csv(OUT / "tables" / "bonus_day_ordering.csv", index=False)

# bonus: 4-week night demand forecast (linear trend + weekday effects)
dn = Ln.groupby(Ln.ts_ist.dt.normalize()).size().reindex(pd.date_range(LAUNCH, o.ts_ist.max().normalize()), fill_value=0)
X = lambda idx: np.column_stack([(idx - LAUNCH).days.values, *[(idx.day_of_week == k).astype(float) for k in range(7)]])
Xtr = X(dn.index)
beta = np.linalg.lstsq(Xtr, dn.values, rcond=None)[0]
resid_sd = np.std(dn.values - Xtr @ beta, ddof=8)
fidx = pd.date_range(dn.index[-1] + pd.Timedelta(days=1), periods=28)
fc = pd.Series(np.maximum(X(fidx) @ beta, 0), index=fidx)
fc_w = fc.groupby(np.arange(28) // 7).sum().to_frame("forecast_night_orders")
fc_w["lo_95"] = fc_w.forecast_night_orders - 1.96 * resid_sd * np.sqrt(7)
fc_w["hi_95"] = fc_w.forecast_night_orders + 1.96 * resid_sd * np.sqrt(7)
fc_w["week_starting"] = [fidx[i * 7].date() for i in range(4)]
fc_w.round(0).to_csv(OUT / "tables" / "bonus_forecast_4w.csv")

# --------------------------------------------------------------------------- tables out
m_city.to_csv(OUT / "tables" / "margin_by_band_city.csv", index=False)
m_band.to_csv(OUT / "tables" / "margin_by_band.csv", index=False)
m_nd.to_csv(OUT / "tables" / "margin_night_vs_day.csv", index=False)
m_hour.to_csv(OUT / "tables" / "margin_by_hour.csv", index=False)
q2.to_frame("net_gmv").to_csv(OUT / "tables" / "q2_net_gmv_by_city.csv")
clean_cols = ["order_id", "customer_id", "store_id", "city", "ts_ist", "hour", "is_night", "since_launch", "week_since_launch",
              "band", "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "on_time", "refund_amt",
              "net_revenue", "rider_cost", "packaging", "var_margin", "experiment_group"]
o[clean_cols].to_csv(OUT / "clean_orders.csv", index=False)


# compact file + metadata for the Streamlit dashboard
dash = o[["customer_id", "store_id", "city", "band", "hour", "is_night", "since_launch", "gmv", "discount", "delivery_fee",
          "net_revenue", "rider_cost", "packaging", "var_margin", "refund_amt", "on_time"]].copy()
dash["experiment_group"] = o.experiment_group.fillna("unassigned")
dash["week"] = ((o.ts_ist.dt.normalize() - START).dt.days // 7 + 1).astype("int16")
dash["date"] = o.ts_ist.dt.strftime("%Y-%m-%d")
dash = dash.round(2)
dash.to_csv(OUT / "dashboard_data.csv.gz", index=False, compression="gzip")
json.dump({"users": E.experiment_group.value_counts().to_dict(), "store_cost": STORE,
           "enabled_by_city": enabled_by_city.to_dict(), "launch_week": 9},
          open(OUT / "dashboard_meta.json", "w", encoding="utf-8"))

# --------------------------------------------------------------------------- queries.sql (DuckDB, run on clean_orders.csv)
sc_vals = ", ".join(f"('{c}', {float(v)})" for c, v in store_city_cost.items())
SQL = f"""-- DuckDB. Run from the output folder:  duckdb -c ".read queries.sql"
CREATE OR REPLACE VIEW clean_orders AS SELECT * FROM read_csv_auto('clean_orders.csv');
CREATE OR REPLACE VIEW raw_orders AS SELECT * FROM read_csv_auto('{DATA.as_posix()}/orders.csv', all_varchar=true);
CREATE OR REPLACE VIEW exp AS SELECT * FROM read_csv_auto('{DATA.as_posix()}/experiment_assignment.csv');
-- night store cost = {int(enabled_by_city.sum())} night-enabled stores x {STORE:.0f} x {NIGHTS} nights, by city
CREATE OR REPLACE VIEW store_cost AS SELECT * FROM (VALUES {sc_vals}) t(city, cost);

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
"""
(OUT / "queries.sql").write_text(SQL, encoding="utf-8")

# --------------------------------------------------------------------------- answers.md
f = lambda x, n=2: f"{x:,.{n}f}"
net_gmv_txt = "; ".join(f"{i + 1}. {c} ₹{f(v, 0)}" for i, (c, v) in enumerate(q2.items()))
a6 = ANS[6]
Q = [
    (1, "Delivered orders after cleaning (16 weeks)", f"{ANS[1]:,}"),
    (2, "Net GMV by city since launch, ranked", net_gmv_txt),
    (3, "Night share of orders since launch", f"{f(ANS[3])}%"),
    (4, "AOV night / day", f"₹{f(ANS[4]['night'])} / ₹{f(ANS[4]['day'])}"),
    (5, "On-time % night / day", f"{f(ANS[5]['night'])}% / {f(ANS[5]['day'])}%"),
    (6, "Contribution margin per order night / day", f"₹{f(a6['night'])} / ₹{f(a6['day'])}  (night before store cost: ₹{f(a6['night_before_store_cost'])}; "
                                                    f"with {NIGHTS - 1} nights: ₹{f(a6['night_with_one_fewer_night'])})"),
    (7, "City with most negative margin per night order", f"{ANS[7]['worst_city']}  ({ANS[7]['by_city']})"),
    (8, "Night repeat rate", f"{f(ANS[8]['rate_pct'])}%  ({ANS[8]['repeaters']:,} of {ANS[8]['night_customers']:,} night customers)"),
    (9, "Refund rate night / day", f"{f(ANS[9]['night'])}% / {f(ANS[9]['day'])}%"),
    (10, "Duplicate order rows removed", f"{ANS[10]:,}"),
    (11, "Raw rows with UTC timestamps", f"{ANS[11]:,}"),
    (12, "Night orders per assigned user: free delivery vs control, lift",
     f"{ANS[12]['per_user_free']:.4f} vs {ANS[12]['per_user_control']:.4f}; lift {f(ANS[12]['lift_pct'])}% "
     f"(95% CI {f(ANS[12]['lift_ci'][0])}% to {f(ANS[12]['lift_ci'][1])}%, p={ANS[12]['p']:.3g})"),
]
sql_blocks = {int(b.split("\n")[0]): b.split("\n", 1)[1].strip() for b in
              [x.strip() for x in SQL.split("-- Q")[1:]]}
md = ["# The 12 answers (with the SQL that produced them)\n", "| # | Question | Answer |", "|---|---|---|"]
md += [f"| {n} | {q} | {a} |" for n, q, a in Q]
md += ["\n## Queries (DuckDB, `queries.sql`)\n"] + [f"**Q{n}**\n```sql\n{sql_blocks[n]}\n```" for n in range(1, 13)]
(OUT / "answers.md").write_text("\n".join(md), encoding="utf-8")
json.dump(ANS, open(OUT / "answers.json", "w", encoding="utf-8"), indent=2, default=lambda x: float(x) if hasattr(x, "item") else str(x))

# --------------------------------------------------------------------------- report
say("\n# M2. Unit economics (since launch)\n")
say("Net revenue = 22% × (GMV − discount) + delivery fee. Margin = net revenue − rider cost (by order hour) − ₹7 packaging − night store cost "
    "(₹2,300 × night-enabled stores × every night, incl. store-nights with no orders, charged to night orders).\n")
say(m_nd[["is_night", "orders", "gmv_per_order", "net_revenue_per_order", "rider_per_order", "packaging_per_order",
          "store_cost_per_order", "margin_per_order", "margin_after_refund_leakage_per_order"]].round(2).to_string(index=False))
say("\nBy band × city (night rows):\n")
say(night_city[["orders", "net_revenue_per_order", "rider_per_order", "store_cost_per_order", "margin_per_order"]].round(2).to_string())
say(f"\nNight orders per store-night: actual {ANS['breakeven']['orders_per_store_night_actual']:.1f}; "
    f"needed to cover the store cost at this variable margin: {ANS['breakeven']['orders_per_store_night_needed']:.1f}.")
say("\n# M4. Experiment\n")
say(rand.to_string(index=False))
say("\n" + exp_tbl.round(4).to_string(index=False))
say(f"\nWeekly lift:\n{wk.round(3).to_string(index=False)}")
say(f"\nCovariate-adjusted effect: {ANS['adjusted']['effect_orders_per_user']:.5f} night orders/user "
    f"(95% CI {ANS['adjusted']['ci'][0]:.5f} to {ANS['adjusted']['ci'][1]:.5f}, p={ANS['adjusted']['p']:.3f}), "
    f"= {ANS['adjusted']['lift_pct_vs_control_mean']:.1f}% lift.")
say(f"\nNovelty: slope {sl.slope:.2f} pp/week (p={sl.pvalue:.3f}); first-half lift {ANS['novelty']['first_half_lift_pct']:.1f}%, "
    f"second-half {ANS['novelty']['second_half_lift_pct']:.1f}%.")
say(f"Incremental night variable margin from free delivery: ₹{inc_margin:,.0f} over the period (store cost is fixed and unaffected).")
say(f"\n# Bonus\n{bonus.round(3).to_string(index=False)}\n\nForecast:\n{fc_w.round(0).to_string()}")
(OUT / "data_quality_log.md").write_text("\n".join(dq), encoding="utf-8")

print("\n\n===== ANSWERS =====")
for n, q, a in Q:
    print(f"Q{n}. {q}: {a}")
print(f"\nFiles written to {OUT.resolve()}")