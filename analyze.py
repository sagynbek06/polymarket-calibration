"""Calibration analysis: market price vs realized frequency of YES.

Main data: weekly calendar snapshots (data/grid_snapshots.csv).
Comparison: close-anchored snapshots (data/snapshots.csv), which leak the outcome.

Confidence intervals come from a bootstrap that resamples whole events, because
snapshots of the same market, and markets of the same event, are not independent.

Outputs (results/):
  1_naive_vs_correct.png  the timing bias: close-anchored vs calendar snapshots
  2_edge_after_costs.png  gross and net edge per price bin
  3_out_of_sample.png     edge before vs after OOS_START
  4_liquidity_topic.png   forecast error by volume tier and by topic
  5_stability_by_year.png edge of each price zone, year by year
  report.md               tables and headline numbers
"""

import os
import sys
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# ---------- settings ----------
MODE = sys.argv[1] if len(sys.argv) > 1 else "top"      # "top" or "random" market sample
DATA_DIR = "data" if MODE == "top" else f"data_{MODE}"
OUT = "results" if MODE == "top" else f"results_{MODE}"
BINS = [0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0]
COST_CENTS = 2.0                  # fallback cost per share if spreads were not measured
SPREADS_FILE = "data/spreads_by_bin.csv"   # from measure_spreads.py: measured half-spread per bin
FEE_RATE = 0.05                   # taker fee = FEE_RATE * p * (1 - p) per share, on markets with fees enabled
COST_GRID = [0, 1, 2, 3, 5]
OOS_START = "2025-01-01"          # snapshots from this date on are the test period
BOOT_REPS = 1000
MIN_BIN_N = 50
SEED = 7
ZONES = {"Longshots (10–30¢)": (0.10, 0.30),      # price ranges tracked year by year
         "Favorites (70–95¢)": (0.70, 0.95)}
MIN_YEAR_N = 300                  # skip a year if a zone has fewer snapshots

COLORS = {"pos": "#2E7D32", "neg": "#C62828", "grey": "#9E9E9E",
          "a": "#1565C0", "b": "#EF6C00", "ink": "#212121"}

plt.rcParams.update({
    "figure.dpi": 130, "savefig.dpi": 200, "font.size": 10,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.titleweight": "bold", "axes.titlesize": 12, "axes.titlelocation": "left",
    "axes.grid": True, "grid.alpha": 0.25, "axes.axisbelow": True,
})

TOPIC_KEYWORDS = {
    "Crypto": ["bitcoin", "btc", "ethereum", "eth ", "solana", "crypto", "xrp", "doge", "microstrategy"],
    "Sports": [" vs", " vs.", "nba", "nfl", "nhl", "mlb", "premier league", "champions league",
               "super bowl", "world cup", " fc ", "fc win", "ufc", "tennis", "open?", "f1 ",
               "grand prix", "finals", "win on 20"],
    "Politics": ["election", "president", "trump", "biden", "harris", "senate", "governor",
                 "congress", "republican", "democrat", "prime minister", "parliament", "primary",
                 "nominee", "vote"],
    "Economy": ["fed ", "interest rate", "inflation", "cpi", "gdp", "recession", "tariff",
                "unemployment", "s&p", "nasdaq"],
}


# ---------- helpers ----------
def topic(row):
    """API category when present, otherwise a keyword guess from the question."""
    if isinstance(row.get("category"), str) and row["category"] not in ("", "unknown"):
        return row["category"]
    q = f" {str(row.get('question', '')).lower()} "
    for name, words in TOPIC_KEYWORDS.items():
        if any(w in q for w in words):
            return name
    return "Other"


def brier(p, y):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def bin_table(df, bins=BINS, reps=BOOT_REPS, seed=SEED):
    """Per price bin: counts, avg price, realized YES frequency, edge in cents,
    and a 95% interval for the edge from an event-level bootstrap."""
    df = df.copy()
    df["bin"] = pd.cut(df["price"], bins, include_lowest=True)
    df = df.dropna(subset=["bin"])
    df["b"] = df["bin"].cat.codes
    labels = [f"{iv.left:.2f}–{iv.right:.2f}".replace("-0.00", "0.00") for iv in df["bin"].cat.categories]

    # cluster x bin matrices: snapshot count, sum of prices, sum of outcomes
    g = df.groupby(["cluster", "b"]).agg(n=("price", "size"), sp=("price", "sum"), sw=("yes_won", "sum"))
    mats = {k: g[k].unstack(fill_value=0).reindex(columns=range(len(labels)), fill_value=0).to_numpy(float)
            for k in ("n", "sp", "sw")}

    rng = np.random.default_rng(seed)
    w = rng.poisson(1.0, size=(reps, mats["n"].shape[0]))   # Poisson bootstrap over clusters
    n_b, sp_b, sw_b = w @ mats["n"], w @ mats["sp"], w @ mats["sw"]
    with np.errstate(invalid="ignore", divide="ignore"):
        edge_b = (sw_b - sp_b) / n_b * 100
    with warnings.catch_warnings():          # bins that are empty in some resamples give NaN, that's fine
        warnings.simplefilter("ignore", RuntimeWarning)
        edge_lo, edge_hi = np.nanpercentile(edge_b, 2.5, axis=0), np.nanpercentile(edge_b, 97.5, axis=0)

    n, sp, sw = mats["n"].sum(0), mats["sp"].sum(0), mats["sw"].sum(0)
    markets = df.groupby("b")["market_id"].nunique().reindex(range(len(labels)), fill_value=0)
    with np.errstate(invalid="ignore", divide="ignore"):   # empty bins are dropped just below
        t = pd.DataFrame({
            "bin": labels, "n": n.astype(int), "markets": markets.to_numpy(),
            "avg_price": sp / n, "freq": sw / n, "edge": (sw - sp) / n * 100,
            "edge_low": edge_lo,
            "edge_high": edge_hi,
        })
    t = t[t["n"] > 0].reset_index(drop=True)
    t["freq_low"] = t["avg_price"] + t["edge_low"] / 100
    t["freq_high"] = t["avg_price"] + t["edge_high"] / 100
    t["significant"] = (t["edge_low"] > 0) | (t["edge_high"] < 0)
    return t


def footer(fig, text):
    fig.text(0.01, -0.02, text, fontsize=8, color="#616161", ha="left", va="top")


def bin_costs(df, labels):
    """Cost per share for each price bin, in cents.

    Spread part: measured half-spread for the bin (measure_spreads.py), else COST_CENTS.
    Fee part: Polymarket's taker fee FEE_RATE * p * (1 - p), averaged over the bin's snapshots,
    counted only for markets that have fees enabled.
    """
    if os.path.exists(SPREADS_FILE):
        s = pd.read_csv(SPREADS_FILE).set_index("bin")["half_spread_c"]
        spread = pd.Series([s.get(b, np.nan) for b in labels], index=labels).fillna(s.max())
        label = "measured half-spread + taker fee"
    else:
        spread = pd.Series(COST_CENTS, index=labels)
        label = f"assumed {COST_CENTS:.0f}¢ + taker fee"
    d = df.assign(bin=pd.cut(df["price"], BINS, include_lowest=True))
    d["bin"] = [f"{iv.left:.2f}–{iv.right:.2f}".replace("-0.00", "0.00") for iv in d["bin"]]
    d["fee_c"] = FEE_RATE * d["price"] * (1 - d["price"]) * 100 * d["fees_enabled"]
    fee = d.groupby("bin")["fee_c"].mean().reindex(labels).fillna(0)
    return spread + fee, label


# ---------- charts ----------
def chart_naive_vs_correct(t_naive, t_grid, b_naive, b_grid, path):
    fig, ax = plt.subplots(figsize=(7.5, 7))
    ax.plot([0, 1], [0, 1], ls="--", color=COLORS["grey"], lw=1, label="Perfectly calibrated")
    for t, color, name in [(t_naive, COLORS["b"], f"Naive: 1 day before close  ·  Brier {b_naive:.3f}"),
                           (t_grid, COLORS["a"], f"Correct: every Monday while open  ·  Brier {b_grid:.3f}")]:
        ax.errorbar(t["avg_price"], t["freq"], yerr=[t["freq"] - t["freq_low"], t["freq_high"] - t["freq"]],
                    fmt="none", ecolor=color, alpha=0.5, capsize=2)
        ax.scatter(t["avg_price"], t["freq"], s=25 + np.sqrt(t["n"] / t["n"].max()) * 160, color=color,
                   alpha=0.85, edgecolor="white", linewidth=0.8, zorder=3, label=name)
    ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="Market price of YES (implied probability)",
           ylabel="Share of snapshots where YES happened")
    ax.set_title("Anchoring to the close date fakes an edge")
    ax.legend(loc="upper left", frameon=False)
    footer(fig, "Markets that resolve YES early ('by <date>' questions) land in the middle bins when\n"
                "snapshots are taken relative to the close. Calendar snapshots remove that look-ahead.\n"
                "Bubble size = snapshots in bin. Bars = 95% event-level bootstrap intervals.")
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def chart_edge(t, path, costs, cost_label):
    fig, ax = plt.subplots(figsize=(10, 5.2))
    x = np.arange(len(t))
    for xi, r in zip(x, t.itertuples()):
        color = COLORS["grey"] if r.n < MIN_BIN_N else (COLORS["pos"] if r.edge > 0 else COLORS["neg"])
        ax.bar(xi, r.edge, color=color, alpha=1.0 if r.significant else 0.4, width=0.7)
    ax.errorbar(x, t["edge"], yerr=[t["edge"] - t["edge_low"], t["edge_high"] - t["edge"]],
                fmt="none", ecolor=COLORS["ink"], capsize=3, lw=1)
    net = t["edge"] - costs.to_numpy()
    ax.scatter(x, net, marker="D", s=28, color=COLORS["ink"], zorder=4, label=f"Net of cost ({cost_label})")
    ax.axhline(0, color=COLORS["ink"], lw=0.8)
    lo, hi = min(t["edge_low"].min(), net.min()), t["edge_high"].max()
    span = hi - lo
    ax.set_ylim(lo - 0.08 * span, hi + 0.30 * span)
    for xi, r in zip(x, t.itertuples()):
        ax.text(xi, hi + 0.10 * span, f"{r.edge:+.1f}¢\nn={r.n:,}", ha="center", va="bottom", fontsize=8,
                color=COLORS["pos"] if r.edge > 0 else COLORS["neg"])
    ax.set_xticks(x, t["bin"], fontsize=8)
    ax.set(xlabel="Price bin (YES)", ylabel="Avg profit per YES share, cents")
    ax.set_title("Where buying YES paid off (weekly snapshots)")
    ax.legend(loc="lower left", frameon=False)
    footer(fig, "Solid bars: 95% interval excludes zero. Faded: could be noise. "
                f"Grey: fewer than {MIN_BIN_N} snapshots. Intervals: bootstrap over events.")
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def chart_oos(train, test, path, label):
    tt = train.merge(test, on="bin", suffixes=("_train", "_test"), how="inner")
    fig, ax = plt.subplots(figsize=(10, 5.2))
    x = np.arange(len(tt))
    w = 0.38
    for off, sfx, color, name in [(-w / 2, "_train", COLORS["a"], f"Before {label}"),
                                  (w / 2, "_test", COLORS["b"], f"From {label}")]:
        ax.bar(x + off, tt["edge" + sfx], width=w, color=color, alpha=0.85, label=name)
        ax.errorbar(x + off, tt["edge" + sfx],
                    yerr=[tt["edge" + sfx] - tt["edge_low" + sfx], tt["edge_high" + sfx] - tt["edge" + sfx]],
                    fmt="none", ecolor=COLORS["ink"], capsize=2, lw=0.8)
    ax.axhline(0, color=COLORS["ink"], lw=0.8)
    ax.set_xticks(x, tt["bin"], fontsize=8)
    ax.set(xlabel="Price bin (YES)", ylabel="Avg profit per YES share, cents (before costs)")
    ax.set_title("Does the pattern survive on later data?")
    ax.legend(frameon=False)
    footer(fig, "An edge is only interesting if it has the same sign in both periods "
                "and its interval stays away from zero.")
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def chart_groups(by_vol, by_topic, path):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, data, title in [(axes[0], by_vol, "By market volume"), (axes[1], by_topic, "By topic")]:
        if data.empty:
            ax.set_axis_off()
            ax.set_title(f"{title}: not enough data")
            continue
        y = np.arange(len(data))
        ax.barh(y, data["brier"], color=COLORS["a"], alpha=0.85)
        for yi, b, n in zip(y, data["brier"], data["n"]):
            ax.text(b, yi, f"  {b:.3f}  (n={n:,})", va="center", fontsize=8)
        ax.set_yticks(y, data.index)
        ax.invert_yaxis()
        ax.set_xlim(0, max(data["brier"].max() * 1.4, 0.01))
        ax.set_xlabel("Brier score (lower = more accurate)")
        ax.set_title(title)
    fig.suptitle("Where the market forecasts best (weekly snapshots)", x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def zone_by_year(grid):
    """Edge and 95% interval for each price zone in each calendar year."""
    rows = []
    for year, g in grid.groupby(grid["snap_time"].dt.year):
        for zone, (lo, hi) in ZONES.items():
            t = bin_table(g, bins=[lo, hi])
            if t.empty or t.loc[0, "n"] < MIN_YEAR_N:
                continue
            r = t.loc[0]
            rows.append({"year": int(year), "zone": zone, "n": int(r["n"]),
                         "edge": r["edge"], "edge_low": r["edge_low"], "edge_high": r["edge_high"]})
    return pd.DataFrame(rows)


def chart_by_year(z, path, cost):
    fig, ax = plt.subplots(figsize=(9, 5))
    years = sorted(z["year"].unique())
    offsets = np.linspace(-0.12, 0.12, len(ZONES))
    for off, (zone, color) in zip(offsets, zip(ZONES, [COLORS["pos"], COLORS["neg"]])):
        d = z[z["zone"] == zone].set_index("year").reindex(years)
        x = np.arange(len(years)) + off
        ax.errorbar(x, d["edge"], yerr=[d["edge"] - d["edge_low"], d["edge_high"] - d["edge"]],
                    fmt="o-", color=color, capsize=4, lw=1.5, ms=7, label=zone)
        for xi, e, n in zip(x, d["edge"], d["n"]):
            if pd.notna(e):
                ax.annotate(f"{e:+.1f}¢\nn={int(n):,}", (xi, e), textcoords="offset points",
                            xytext=(12, -4), fontsize=8, color=color,
                            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))
    ax.axhline(0, color=COLORS["ink"], lw=0.8)
    ax.axhspan(-cost, cost, color=COLORS["grey"], alpha=0.15, label=f"Within ±{cost:.1f}¢ cost: not tradable")
    ax.set_xticks(np.arange(len(years)), years)
    ax.set(xlabel="Year of snapshot", ylabel="Avg profit per YES share, cents (before costs)")
    ax.set_title("Is the mispricing stable year to year?")
    ax.legend(frameon=False, loc="lower left")
    footer(fig, "A real, tradable edge should stay on the same side of zero every year and outside the grey band. "
                "Intervals: bootstrap over events.")
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


# ---------- main ----------
def load(path):
    df = pd.read_csv(path)
    df["cluster"] = df["event_id"].fillna(df["market_id"]).astype(str)
    return df


def main():
    os.makedirs(OUT, exist_ok=True)
    grid = load(f"{DATA_DIR}/grid_snapshots.csv")
    grid["snap_time"] = pd.to_datetime(grid["snap_time"], utc=True)
    grid["topic"] = grid.apply(topic, axis=1)
    markets = pd.read_csv(f"{DATA_DIR}/markets.csv")
    fees = markets.set_index("market_id")["fees_enabled"] if "fees_enabled" in markets else pd.Series(dtype=bool)
    grid["fees_enabled"] = grid["market_id"].map(fees).fillna(False).astype(bool)
    if len(grid) < MIN_BIN_N:
        sys.exit(f"Only {len(grid)} weekly snapshots in {DATA_DIR}/grid_snapshots.csv. "
                 "Run fetch_markets.py and fetch_prices.py first, or widen the date range.")
    naive = load(f"{DATA_DIR}/snapshots.csv")
    naive = naive[naive["horizon_h"] == 24]

    b_grid, b_naive = brier(grid["price"], grid["yes_won"]), brier(naive["price"], naive["yes_won"])
    lines = ["# Polymarket calibration report", "",
             f"Markets: {grid['market_id'].nunique():,} · events: {grid['cluster'].nunique():,} · "
             f"weekly snapshots: {len(grid):,}", ""]

    # 1. naive vs correct
    t_naive, t = bin_table(naive), bin_table(grid)
    chart_naive_vs_correct(t_naive, t, b_naive, b_grid, f"{OUT}/1_naive_vs_correct.png")
    cmp = t_naive[["bin", "n", "edge"]].merge(t[["bin", "n", "edge"]], on="bin", suffixes=("_naive", "_weekly"))
    lines += ["## Naive (1 day before close) vs weekly snapshots, edge in cents", "",
              cmp.round(1).to_markdown(index=False), "",
              f"Brier: naive {b_naive:.4f}, weekly {b_grid:.4f}", ""]

    # 2. edge after costs
    costs, cost_label = bin_costs(grid, list(t["bin"]))
    chart_edge(t, f"{OUT}/2_edge_after_costs.png", costs, cost_label)
    sens = t[["bin", "n", "markets", "edge", "edge_low", "edge_high"]].copy()
    sens["cost"] = costs.to_numpy()
    sens["net"] = t["edge"] - costs.to_numpy()
    sens["net_low"] = t["edge_low"] - costs.to_numpy()
    for c in COST_GRID:
        sens[f"net @ {c}¢"] = t["edge"] - c
    lines += [f"## Edge per price bin, cost = {cost_label}, plus fixed-cost sensitivity (cents per YES share)", "",
              sens.round(1).to_markdown(index=False), ""]
    t.round(4).to_csv(f"{OUT}/edge_by_bin.csv", index=False)

    # 3. out of sample
    split = pd.Timestamp(OOS_START, tz="UTC")
    train, test = grid[grid["snap_time"] < split], grid[grid["snap_time"] >= split]
    if min(len(train), len(test)) >= MIN_BIN_N:
        tr, te = bin_table(train), bin_table(test)
        chart_oos(tr, te, f"{OUT}/3_out_of_sample.png", OOS_START[:7])
        m = tr[["bin", "edge", "significant"]].merge(te[["bin", "edge", "significant"]], on="bin",
                                                      suffixes=("_before", "_after"))
        m["same_sign"] = np.sign(m["edge_before"]) == np.sign(m["edge_after"])
        lines += [f"## Out of sample (before vs from {OOS_START})", "",
                  f"Snapshots before: {len(train):,} · from: {len(test):,}", "",
                  m.round(1).to_markdown(index=False), ""]
    else:
        lines += [f"## Out of sample: skipped (before: {len(train)}, from: {len(test)} snapshots)", ""]

    # 4. liquidity and topic
    grid["volume_tier"] = pd.qcut(grid["volume"], 3, labels=["Low volume", "Mid volume", "High volume"])

    def summarize(g):
        return pd.Series({"n": len(g), "markets": g["market_id"].nunique(),
                          "brier": brier(g["price"], g["yes_won"]),
                          "avg_price": g["price"].mean(), "freq": g["yes_won"].mean()})
    by_vol = pd.DataFrame({k: summarize(g) for k, g in grid.groupby("volume_tier", observed=True)}).T
    by_topic = pd.DataFrame({k: summarize(g) for k, g in grid.groupby("topic")}).T
    by_topic = by_topic[by_topic["n"] >= MIN_BIN_N].sort_values("brier")
    for d in (by_vol, by_topic):
        d[["n", "markets"]] = d[["n", "markets"]].astype(int)
    chart_groups(by_vol, by_topic, f"{OUT}/4_liquidity_topic.png")
    lines += ["## By volume tier", "", by_vol.round(3).to_markdown(), "",
              "## By topic", "", by_topic.round(3).to_markdown(), ""]

    # 5. stability by year
    z = zone_by_year(grid)
    if z.empty:
        z = pd.DataFrame(columns=["year", "zone", "n", "edge", "edge_low", "edge_high"])
    z.to_csv(f"{OUT}/stability_by_year.csv", index=False)
    band = float(costs[[b for b in costs.index if b in ("0.10–0.20", "0.20–0.30", "0.70–0.80", "0.80–0.90", "0.90–0.95")]].median())
    if z.empty:
        lines += [f"## Stability by year: skipped (no year has {MIN_YEAR_N}+ snapshots in a zone)", ""]
    else:
        chart_by_year(z, f"{OUT}/5_stability_by_year.png", band)
        lines += ["## Stability by year (edge in cents, 95% interval)", "",
                  z.round(1).to_markdown(index=False), ""]

    # headline
    strong = t[t["significant"] & (t["n"] >= MIN_BIN_N)]
    lines += ["## Bins where the gross edge is statistically different from zero (weekly snapshots)", ""]
    if strong.empty:
        lines.append("None. Within the 95% intervals, prices match outcomes in every bin.")
    for r in strong.itertuples():
        lines.append(f"- {r.bin}: priced {r.avg_price:.1%}, happened {r.freq:.1%} (n={r.n:,}, "
                     f"{r.markets:,} markets), gross {r.edge:+.1f}¢ [{r.edge_low:+.1f}, {r.edge_high:+.1f}], "
                     f"net {r.edge - costs[r.bin]:+.1f}¢ after {costs[r.bin]:.1f}¢ cost "
                     f"(net lower bound {r.edge_low - costs[r.bin]:+.1f}¢)")
    lines.append("")

    with open(f"{OUT}/report.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"Done. See {OUT}/report.md and {OUT}/*.png")


if __name__ == "__main__":
    main()
