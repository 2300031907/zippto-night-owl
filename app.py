"""Zippto Night Owl dashboard.  Run:  streamlit run app.py
Expects dashboard_data.csv.gz and dashboard_meta.json (written by analysis.py) next to this file or in ./output."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
HERE = Path(__file__).parent
NIGHT = "Night 00-03"
BAND_ORDER = [NIGHT, "Early 04-06", "Morning 07-11", "Afternoon 12-16", "Evening 17-21", "Late 22-23"]


@st.cache_data
def load():
    for base in (HERE, HERE / "output", HERE / "data"):
        if (base / "dashboard_data.csv.gz").exists():
            df = pd.read_csv(base / "dashboard_data.csv.gz")
            meta = json.load(open(base / "dashboard_meta.json", encoding="utf-8"))
            return df, meta
    st.error("dashboard_data.csv.gz not found. Run analysis.py first.")
    st.stop()


df, meta = load()
STORE, ENABLED, LW = meta["store_cost"], meta["enabled_by_city"], meta["launch_week"]
USERS = meta["users"]
nights_by_week = df[df.week >= LW].groupby("week").date.nunique()

st.title("Zippto Night Owl: are late-night orders making money?")
with st.sidebar:
    st.header("Filters")
    cities = st.multiselect("City", sorted(df.city.unique()), default=sorted(df.city.unique()))
    bands = st.multiselect("Hour band", BAND_ORDER, default=BAND_ORDER)
    wmin, wmax = int(df.week.min()), int(df.week.max())
    weeks = st.slider("Week (1 = 3 Aug; night launched in week 9)", wmin, wmax, (LW, wmax))
    groups_all = sorted(df.experiment_group.unique())
    groups = st.multiselect("Experiment group", groups_all, default=groups_all)

f = df[df.city.isin(cities) & df.band.isin(bands) & df.week.between(*weeks) & df.experiment_group.isin(groups)]
all_groups = set(groups) == set(groups_all)


def store_cost(cities_, weeks_, bands_, by=None):
    """Night store cost for the selected cities/weeks (only when the night band is selected and the group filter is off)."""
    if NIGHT not in bands_ or not all_groups:
        return 0.0
    lo, hi = max(weeks_[0], LW), weeks_[1]
    return float(sum(STORE * ENABLED[c] * nights_by_week.get(w, 0) for c in cities_ for w in range(lo, hi + 1)))


def kpis(d, cost):
    n = len(d)
    if n == 0:
        return dict(orders=0, gmv=0, net=0, aov=np.nan, margin=np.nan, repeat=np.nan, ontime=np.nan)
    per = d.groupby("customer_id").size()
    return dict(orders=n, gmv=d.gmv.sum(), net=d.gmv.sum() - d.refund_amt.sum(), aov=d.gmv.mean(),
                margin=(d.var_margin.sum() - cost) / n, repeat=100 * (per >= 2).mean(), ontime=100 * d.on_time.mean())


cost = store_cost(cities, weeks, bands)
k = kpis(f, cost)
c = st.columns(6)
c[0].metric("Orders", f"{k['orders']:,}")
c[1].metric("GMV", f"₹{k['gmv']/1e6:,.2f}M", help=f"Net of refunds: ₹{k['net']/1e6:,.2f}M")
c[2].metric("AOV", f"₹{k['aov']:,.0f}")
c[3].metric("Margin / order", f"₹{k['margin']:,.1f}",
            help="Net revenue − rider − packaging − night store cost (store cost applies when the night band is selected; "
                 "it is not split by experiment group, so it is left out when a group filter is on).")
c[4].metric("Repeat rate", f"{k['repeat']:.1f}%", help="Share of customers with 2+ orders inside the current filters")
c[5].metric("On-time", f"{k['ontime']:.1f}%")
if not all_groups:
    st.caption("Experiment-group filter is on: margin is before night store cost (a fixed cost that cannot be split by group).")

t1, t2, t3, t4, t5 = st.tabs(["Weekly trend", "By hour", "City × band", "Drill-down", "Experiment"])

with t1:
    wk = []
    for w, d in f.groupby("week"):
        for is_n, dd in d.groupby("is_night"):
            cst = store_cost(cities, (w, w), [NIGHT] if is_n else bands) if is_n else 0.0
            kk = kpis(dd, cst)
            wk.append(dict(week=w, segment="Night" if is_n else "Day", orders=kk["orders"], margin=kk["margin"], ontime=kk["ontime"]))
    wk = pd.DataFrame(wk)
    if len(wk):
        a, b = st.columns(2)
        a.subheader("Orders per week")
        a.line_chart(wk.pivot(index="week", columns="segment", values="orders"))
        b.subheader("Margin per order (₹)")
        b.line_chart(wk.pivot(index="week", columns="segment", values="margin"))
        st.subheader("On-time % per week")
        st.line_chart(wk.pivot(index="week", columns="segment", values="ontime"))

with t2:
    h = f.groupby("hour").agg(orders=("gmv", "size"), aov=("gmv", "mean"), margin_before_store_cost=("var_margin", "mean"),
                              on_time_pct=("on_time", lambda x: 100 * x.mean())).round(2)
    st.bar_chart(h.orders)
    st.dataframe(h, width="stretch")

with t3:
    rows = []
    for (cty, band), d in f.groupby(["city", "band"]):
        cst = store_cost([cty], weeks, [band]) if band == NIGHT else 0.0
        kk = kpis(d, cst)
        rows.append(dict(city=cty, band=band, orders=kk["orders"], aov=kk["aov"], margin_per_order=kk["margin"],
                         on_time_pct=kk["ontime"]))
    t = pd.DataFrame(rows)
    if len(t):
        t["band"] = pd.Categorical(t.band, BAND_ORDER, ordered=True)
        st.dataframe(t.sort_values(["band", "city"]).round(2), width="stretch", hide_index=True)
        st.caption("Night rows include the city's night store cost (₹2,300 × night-enabled stores × nights in the selected weeks).")

with t4:
    st.write("Drill from city to store to hour using the selectors below (filters from the sidebar still apply).")
    cs = st.selectbox("City", ["All"] + sorted(f.city.unique()))
    d = f if cs == "All" else f[f.city == cs]
    ss = st.selectbox("Store", ["All"] + sorted(d.store_id.unique()))
    d = d if ss == "All" else d[d.store_id == ss]
    g = d.groupby(["store_id", "hour"]).agg(orders=("gmv", "size"), gmv=("gmv", "sum"), aov=("gmv", "mean"),
                                           margin_before_store_cost=("var_margin", "mean"),
                                           on_time_pct=("on_time", lambda x: 100 * x.mean())).round(2).reset_index()
    st.dataframe(g, width="stretch", hide_index=True)

with t5:
    st.write("Night orders per assigned user by experiment arm (city filter ignored: users are counted per arm overall).")
    n = df[(df.is_night == 1) & df.week.between(*weeks) & df.experiment_group.isin(["free_delivery", "control"])]
    w = n.groupby(["week", "experiment_group"]).size().unstack(fill_value=0)
    per = w.div(pd.Series({g_: USERS[g_] for g_ in w.columns}))
    if len(per) and {"free_delivery", "control"} <= set(per.columns):
        per["lift_pct"] = 100 * (per.free_delivery / per.control - 1)
        st.line_chart(per[["free_delivery", "control"]])
        st.dataframe(per.round(4), width="stretch")
        tot = n.groupby("experiment_group").size()
        lift = 100 * ((tot["free_delivery"] / USERS["free_delivery"]) / (tot["control"] / USERS["control"]) - 1)
        st.metric("Lift in night orders per user over the selected weeks", f"{lift:.1f}%")