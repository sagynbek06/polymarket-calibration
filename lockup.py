"""Does the 80-90c favorite edge depend on how long capital is locked up?"""
import os
import numpy as np, pandas as pd
os.makedirs("results_lockup", exist_ok=True)

DATA = "data_random"
LO, HI = 0.80, 0.90
HALF_SPREAD_C = 0.743          # measured, bin 0.80-0.90 (data/spreads_by_bin.csv)
FEE_RATE = 0.05
REPS, SEED = 2000, 7
EDGES = [0, 7, 30, 90, 180, 10_000]
LABELS = ["0-7d", "7-30d", "30-90d", "90-180d", "180d+"]

g = pd.read_csv(f"{DATA}/grid_snapshots.csv")
m = pd.read_csv(f"{DATA}/markets.csv")
g["fees_enabled"] = g["market_id"].map(m.set_index("market_id")["fees_enabled"]).fillna(False).astype(bool)
g["cluster"] = g["event_id"].fillna(g["market_id"]).astype(str)
g = g[(g["price"] >= LO) & (g["price"] < HI) & (g["days_to_close"] > 0)].copy()
g["fee_c"] = FEE_RATE * g["price"] * (1 - g["price"]) * 100 * g["fees_enabled"]
g["cost_c"] = HALF_SPREAD_C + g["fee_c"]
g["gross"] = g["yes_won"] - g["price"]                      # dollars per share
g["net"] = g["gross"] - g["cost_c"] / 100
g["lock"] = g["price"] * g["days_to_close"]                 # dollar-days of capital
g["grp"] = pd.cut(g["days_to_close"], EDGES, labels=LABELS, right=False)

def stats(df, reps=REPS, seed=SEED):
    cl = df["cluster"].astype("category").cat.codes.to_numpy()
    k = cl.max() + 1
    agg = {c: np.bincount(cl, weights=df[c].to_numpy(float), minlength=k)
           for c in ("gross", "net", "lock")}
    n = np.bincount(cl, minlength=k).astype(float)
    rng = np.random.default_rng(seed)
    w = rng.poisson(1.0, size=(reps, k))
    N = w @ n
    out = {}
    for name, num in (("gross", agg["gross"]), ("net", agg["net"])):
        b = (w @ num) / N * 100
        out[name] = (num.sum() / n.sum() * 100, *np.percentile(b, [2.5, 97.5]))
    b = (w @ agg["net"]) / (w @ agg["lock"]) * 30 * 100        # % per 30 days of lockup
    out["ret30"] = (agg["net"].sum() / agg["lock"].sum() * 30 * 100, *np.percentile(b, [2.5, 97.5]))
    return out

rows = []
for lab in LABELS + ["ALL"]:
    d = g if lab == "ALL" else g[g["grp"] == lab]
    if len(d) < 30: continue
    s = stats(d)
    rows.append(dict(group=lab, n=len(d), markets=d["market_id"].nunique(), events=d["cluster"].nunique(),
                     avg_price=d["price"].mean(), freq=d["yes_won"].mean(), avg_days=d["days_to_close"].mean(),
                     gross_c=s["gross"][0], gross_lo=s["gross"][1], gross_hi=s["gross"][2],
                     net_c=s["net"][0], net_lo=s["net"][1], net_hi=s["net"][2],
                     ret30=s["ret30"][0], ret30_lo=s["ret30"][1], ret30_hi=s["ret30"][2]))
t = pd.DataFrame(rows)
t.to_csv("results_lockup/lockup_by_group.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(t.round(2).to_string(index=False))
