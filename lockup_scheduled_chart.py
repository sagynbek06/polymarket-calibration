import os
import pandas as pd, numpy as np, matplotlib
os.makedirs("results_lockup", exist_ok=True)
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"figure.dpi":130,"savefig.dpi":200,"font.size":10,
    "axes.spines.top":False,"axes.spines.right":False,"axes.titleweight":"bold",
    "axes.titlesize":12,"axes.titlelocation":"left","axes.grid":True,"grid.alpha":0.25,"axes.axisbelow":True})
t = pd.read_csv("results_lockup/lockup_scheduled.csv")
t = t[~t["group"].isin(["ALL", "overdue"])].reset_index(drop=True)
x = np.arange(len(t))
labels = [f"{r.group}\n{r.markets} markets" for r in t.itertuples()]
GREEN, GREY, INK = "#2E7D32", "#9E9E9E", "#212121"
fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.8))

a = ax[0]
a.bar(x, t["net_c"], color=[GREEN if lo > 0 else GREY for lo in t["net_lo"]], width=0.62)
a.errorbar(x, t["net_c"], yerr=[t["net_c"]-t["net_lo"], t["net_hi"]-t["net_c"]],
           fmt="none", ecolor=INK, capsize=4, lw=1.3)
a.axhline(0, color=INK, lw=1)
for xi, v in zip(x, t["net_c"]): a.text(xi, 17.2, f"{v:+.1f}¢", ha="center", fontsize=10, color=INK, fontweight="bold")
a.set_xticks(x); a.set_xticklabels(labels); a.set_ylim(-12, 19)
a.set_title("Edge in cents per share, after costs")
a.set_xlabel("Days until the SCHEDULED end date, known when you buy")
a.set_ylabel("Net profit per YES share, cents")

b = ax[1]
b.bar(x, t["excess30"], color=[GREEN if lo > 0 else GREY for lo in t["excess30_lo"]], width=0.62)
b.errorbar(x, t["excess30"], yerr=[t["excess30"]-t["excess30_lo"], t["excess30_hi"]-t["excess30"]],
           fmt="none", ecolor=INK, capsize=4, lw=1.3)
b.axhline(0, color="#C62828", lw=1.6, ls="--")
b.text(len(t)-0.5, -2.4, "zero line = what 3-month T-bills paid over the same days", color="#C62828", fontsize=9, ha="right")
b.set_ylim(-12, 24)
b.set_xticks(x); b.set_xticklabels(labels)
b.set_title("Return above T-bills per 30 days of locked capital, %")
b.set_xlabel("Days until the SCHEDULED end date, known when you buy")
b.set_ylabel("% per 30 days, above T-bills")
for xi, r in zip(x, t.itertuples()):
    if r.excess30_lo < -12 or r.excess30_hi > 24:
        b.text(xi+0.05, 22, "interval off scale", ha="left", fontsize=8, color="#616161",
               bbox=dict(fc="white", ec="none", pad=1.5), zorder=6)
fig.suptitle("The 80–90¢ favorite edge, grouped by scheduled time to resolution", x=0.01, ha="left", fontweight="bold", fontsize=14)
fig.text(0.01, -0.03, "Random market sample, weekly snapshots, price 80–90¢, 27 snapshots past their scheduled date left out. "
         "Green: 95% interval excludes zero. Intervals: bootstrap over events. T-bills: FRED TB3MS, monthly.",
         fontsize=8, color="#616161")
fig.tight_layout(rect=[0, 0, 1, 0.94])
fig.savefig("results_lockup/lockup_scheduled.png", bbox_inches="tight")
