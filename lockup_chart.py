import os
import pandas as pd, numpy as np, matplotlib
os.makedirs("results_lockup", exist_ok=True)
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"figure.dpi":130,"savefig.dpi":200,"font.size":10,
    "axes.spines.top":False,"axes.spines.right":False,"axes.titleweight":"bold",
    "axes.titlesize":12,"axes.titlelocation":"left","axes.grid":True,"grid.alpha":0.25,"axes.axisbelow":True})
t = pd.read_csv("results_lockup/lockup_by_group.csv")
t = t[t["group"] != "ALL"].reset_index(drop=True)
x = np.arange(len(t))
labels = [f"{r.group}\n{r.markets} markets" for r in t.itertuples()]
fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.8))

a = ax[0]
col = ["#2E7D32" if lo > 0 else "#9E9E9E" for lo in t["net_lo"]]
a.bar(x, t["net_c"], color=col, width=0.62)
a.errorbar(x, t["net_c"], yerr=[t["net_c"]-t["net_lo"], t["net_hi"]-t["net_c"]],
           fmt="none", ecolor="#212121", capsize=4, lw=1.3)
a.axhline(0, color="#212121", lw=1)
for xi, v in zip(x, t["net_c"]): a.text(xi, 17.2, f"{v:+.1f}¢", ha="center", fontsize=10, color="#212121", fontweight="bold")
a.set_xticks(x); a.set_xticklabels(labels)
a.set_ylim(-12, 19)
a.set_title("Edge in cents per share, after costs")
a.set_xlabel("Days until the market actually closed")
a.set_ylabel("Net profit per YES share, cents")

b = ax[1]
b.bar(x, t["ret30"], color=["#2E7D32" if lo > 0 else "#9E9E9E" for lo in t["ret30_lo"]], width=0.62)
b.errorbar(x, t["ret30"], yerr=[t["ret30"]-t["ret30_lo"], t["ret30_hi"]-t["ret30"]],
           fmt="none", ecolor="#212121", capsize=4, lw=1.3)
b.axhline(0, color="#212121", lw=1)
b.axhline(4/12, color="#C62828", lw=1.4, ls="--")
b.text(len(t)-0.5, -2.2, "dashed line: risk-free ≈ 4% a year", color="#C62828", fontsize=9, ha="right")
b.set_ylim(-12, 24)
b.set_xticks(x); b.set_xticklabels(labels)
b.set_title("Net return per 30 days of locked capital, %")
b.set_xlabel("Days until the market actually closed")
b.set_ylabel("% per 30 days")
for xi, r in zip(x, t.itertuples()):
    if r.ret30 < -12:
        b.text(xi, -11, f"{r.ret30:.0f}%", ha="center", fontsize=9, color="white", fontweight="bold", zorder=7,
               bbox=dict(fc="#9E9E9E", ec="none", pad=1.5))
    if r.ret30_lo < -12 or r.ret30_hi > 24:
        b.text(xi+0.05, 22, "interval off scale", ha="left", fontsize=8, color="#616161", bbox=dict(fc="white", ec="none", pad=1.5), zorder=6)
fig.suptitle("Is the 80–90¢ favorite edge just capital lockup?", x=0.01, ha="left", fontweight="bold", fontsize=14)
fig.text(0.01, -0.03, "Random market sample, weekly snapshots, price 80–90¢. Green: 95% interval excludes zero. "
         "Intervals: bootstrap over events. Days to close = realized close date, not known at snapshot time.",
         fontsize=8, color="#616161")
fig.tight_layout(rect=[0, 0, 1, 0.94])
fig.savefig("results_lockup/lockup_edge.png", bbox_inches="tight")
