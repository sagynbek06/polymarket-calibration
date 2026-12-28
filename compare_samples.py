"""Compare the two market samples: most-traded ("top") vs random.

Run after `python analyze.py` and `python analyze.py random`.
Output: results/7_sampling_check.png
"""

import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

for path in ("results/stability_by_year.csv", "results_random/stability_by_year.csv"):
    if not os.path.exists(path):
        sys.exit(f"Missing {path}. Run `python analyze.py` and `python analyze.py random` first.")

top = pd.read_csv("results/stability_by_year.csv").assign(sample="Most-traded markets")
rnd = pd.read_csv("results_random/stability_by_year.csv").assign(sample="Random markets")
both = pd.concat([top, rnd])

fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
for ax, zone in zip(axes, both["zone"].unique()):
    d = both[both["zone"] == zone]
    years = sorted(d["year"].unique())
    for off, (name, color) in zip([-0.1, 0.1], [("Most-traded markets", "#EF6C00"), ("Random markets", "#1565C0")]):
        s = d[d["sample"] == name].set_index("year").reindex(years)
        x = np.arange(len(years)) + off
        ax.errorbar(x, s["edge"], yerr=[s["edge"] - s["edge_low"], s["edge_high"] - s["edge"]],
                    fmt="o-", color=color, capsize=4, lw=1.5, ms=6, label=name)
    ax.axhline(0, color="#212121", lw=0.8)
    ax.set_xticks(np.arange(len(years)), years)
    ax.set_title(zone, loc="left", fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(alpha=0.25)
axes[0].set_ylabel("Avg profit per YES share, cents (before costs)")
axes[0].legend(frameon=False, loc="lower left")
fig.suptitle("Does the 2025–2026 trend depend on how markets were picked?", x=0.01, ha="left", fontweight="bold")
fig.text(0.01, -0.03, "Most-traded = top 300 markets per month by lifetime volume. Random = 150 markets per month drawn "
         "from all markets above $10k volume. Intervals: bootstrap over events.", fontsize=8, color="#616161")
fig.tight_layout()
fig.savefig("results/7_sampling_check.png", dpi=200, bbox_inches="tight")
print("Saved results/7_sampling_check.png")
