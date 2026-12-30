"""Clean version of the lockup test.

Groups use the SCHEDULED end date (known when you buy), not the realized close date.
Capital lockup is still measured with the realized days, because that is how long the money was tied up.
Each trade is also compared with 3-month T-bills over the same days (FRED TB3MS, monthly).
"""
import json, os
import numpy as np, pandas as pd
os.makedirs("results_lockup", exist_ok=True)

DATA = "data_random"
LO, HI = 0.80, 0.90
HALF_SPREAD_C = 0.743          # measured, bin 0.80-0.90 (data/spreads_by_bin.csv)
FEE_RATE = 0.05
REPS, SEED = 2000, 7
EDGES = [-10_000, 0, 7, 30, 90, 180, 10_000]
LABELS = ["overdue", "0-7d", "7-30d", "30-90d", "90-180d", "180d+"]

g = pd.read_csv(f"{DATA}/grid_snapshots.csv")
m = pd.read_csv(f"{DATA}/markets.csv")
sched = json.load(open(f"{DATA}/scheduled_end_dates.json"))
tb = pd.read_csv("data/tbill_tb3ms.csv").set_index("month")["rate_pct"] / 100

g["fees_enabled"] = g["market_id"].map(m.set_index("market_id")["fees_enabled"]).fillna(False).astype(bool)
g["cluster"] = g["event_id"].fillna(g["market_id"]).astype(str)
g = g[(g["price"] >= LO) & (g["price"] < HI) & (g["days_to_close"] > 0)].copy()

snap = pd.to_datetime(g["snap_time"], utc=True)
end = pd.to_datetime(g["market_id"].astype(str).map(lambda k: sched[k]["endDate"]), utc=True)
g["sched_days"] = (end - snap).dt.total_seconds() / 86400
g["year"] = snap.dt.year
g["rf"] = snap.dt.strftime("%Y-%m").map(tb)                 # annual T-bill rate in that month

g["fee_c"] = FEE_RATE * g["price"] * (1 - g["price"]) * 100 * g["fees_enabled"]
g["gross"] = g["yes_won"] - g["price"]                      # dollars per share
g["net"] = g["gross"] - (HALF_SPREAD_C + g["fee_c"]) / 100
g["lock"] = g["price"] * g["days_to_close"]                 # dollar-days of capital (realized)
g["tbill"] = g["rf"] * g["lock"] / 365                      # what T-bills pay on the same dollar-days
g["excess"] = g["net"] - g["tbill"]
g["grp"] = pd.cut(g["sched_days"], EDGES, labels=LABELS, right=True)

COLS = ("gross", "net", "lock", "tbill", "excess")

def stats(df):
    cl = df["cluster"].astype("category").cat.codes.to_numpy()
    k = cl.max() + 1
    n = np.bincount(cl, minlength=k).astype(float)
    a = {c: np.bincount(cl, weights=df[c].to_numpy(float), minlength=k) for c in COLS}
    w = np.random.default_rng(SEED).poisson(1.0, size=(REPS, k))
    def ci(num, den):
        b = (w @ num) / (w @ den)
        return num.sum() / den.sum(), *np.percentile(b, [2.5, 97.5])
    out = {}
    out["net_c"] = [x * 100 for x in ci(a["net"], n)]
    out["ret30"] = [x * 3000 for x in ci(a["net"], a["lock"])]        # % per 30 days
    out["tbill30"] = [x * 3000 for x in ci(a["tbill"], a["lock"])][:1]
    out["excess30"] = [x * 3000 for x in ci(a["excess"], a["lock"])]  # % per 30 days above T-bills
    return out

def row(label, d):
    s = stats(d)
    return dict(group=label, n=len(d), markets=d["market_id"].nunique(),
                freq=d["yes_won"].mean(), avg_price=d["price"].mean(),
                net_c=s["net_c"][0], net_lo=s["net_c"][1], net_hi=s["net_c"][2],
                ret30=s["ret30"][0], ret30_lo=s["ret30"][1], ret30_hi=s["ret30"][2],
                tbill30=s["tbill30"][0],
                excess30=s["excess30"][0], excess30_lo=s["excess30"][1], excess30_hi=s["excess30"][2],
                excess_annual_simple=s["excess30"][0] * 365 / 30)

pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)

rows = [row(lab, g[g["grp"] == lab]) for lab in LABELS if (g["grp"] == lab).sum() >= 25]
rows.append(row("ALL", g))
t = pd.DataFrame(rows)
t.to_csv("results_lockup/lockup_scheduled.csv", index=False)
print(t.round(2).to_string(index=False))

# without the 'overdue' rows, which a buyer could not place in a group
clean = g[g["grp"] != "overdue"]
t_clean = pd.DataFrame([row("ALL excl. overdue", clean)])
t_clean.to_csv("results_lockup/lockup_scheduled_all_excl_overdue.csv", index=False)
print(t_clean.round(2).to_string(index=False))

years = [row(str(y), d) for y, d in g.groupby("year") if len(d) >= 25]
ty = pd.DataFrame(years)
ty.to_csv("results_lockup/lockup_by_year.csv", index=False)
print(ty.round(2).to_string(index=False))
