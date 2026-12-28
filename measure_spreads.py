"""Estimate the real cost of buying YES from public trades.

Polymarket publishes no history of bid-ask spreads, but every trade says whether the
taker bought or sold. Within a short window, takers who buy pay the ask and takers who
sell receive the bid, so

    spread  ~ median(buy prices) - median(sell prices)     in the same 10-minute window
    cost of buying YES  ~ half of that spread               (you pay ask, fair value ~ mid)

Trades in the NO token are converted to YES terms: buying NO at q is selling YES at 1-q.

Output:
  data/spreads_by_window.csv   one row per (market, 10-minute window) with both sides
  data/spreads_by_bin.csv      median half-spread per price bin, used by analyze.py
  results/6_spreads.png

Usage: python measure_spreads.py [random]   (picks markets from data/ or data_random/)
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

sys.stdout.reconfigure(errors="replace")   # bin labels use "–"; never crash on an old Windows console

TRADES_URL = "https://data-api.polymarket.com/v2/trades"
MODE = sys.argv[1] if len(sys.argv) > 1 else "top"
DATA_DIR = "data" if MODE == "top" else f"data_{MODE}"
CACHE_DIR = "data/trades"
OUT = "results" if MODE == "top" else f"results_{MODE}"

N_MARKETS = 600          # markets sampled for the estimate
MAX_PAGES = 10           # up to 10,000 trades per market
WINDOW_S = 600           # 10-minute windows
MIN_END = "2024-01-01"   # the trades feed only covers about three years
BINS = [0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0]
SEED = 3


def get(params):
    for attempt in range(6):
        r = requests.get(TRADES_URL, params=params, timeout=40)
        if r.status_code in (429, 503):
            time.sleep(int(r.headers.get("Retry-After", 2 ** attempt)))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def download_trades(condition_id):
    path = os.path.join(CACHE_DIR, f"{condition_id}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    params = {"condition": condition_id, "limit": 1000}
    trades = []
    for _ in range(MAX_PAGES):
        body = get(params)
        for t in body.get("data") or []:
            trades.append({"ts": t["timestamp"], "p": float(t["price"]), "side": t["side"],
                           "o": t.get("outcome_index"), "size": float(t["size"])})
        cursor = (body.get("pagination") or {}).get("next_cursor")
        if not cursor:
            break
        params = {"condition": condition_id, "cursor": cursor}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(trades, f)
    return trades


def to_yes_terms(trades):
    """Express every trade as a buy or sell of YES at a YES price."""
    rows = []
    for t in trades:
        if t["o"] == 0:
            rows.append((t["ts"], t["p"], t["side"]))
        elif t["o"] == 1:
            rows.append((t["ts"], 1 - t["p"], "SELL" if t["side"] == "BUY" else "BUY"))
    return pd.DataFrame(rows, columns=["ts", "p", "side"])


def window_spreads(df, market_id):
    """Spread estimate for every 10-minute window that has both buyers and sellers."""
    if df.empty:
        return []
    df["w"] = df["ts"] // WINDOW_S
    out = []
    for w, g in df.groupby("w"):
        buys, sells = g.loc[g["side"] == "BUY", "p"], g.loc[g["side"] == "SELL", "p"]
        if len(buys) and len(sells):
            b, s = buys.median(), sells.median()
            out.append({"market_id": market_id, "window": int(w), "mid": (b + s) / 2,
                        "spread_c": (b - s) * 100, "n_trades": len(g)})
    return out


def main():
    os.makedirs(CACHE_DIR, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    m = pd.read_csv(f"{DATA_DIR}/markets.csv")
    m = m[m["condition_id"].notna() & (pd.to_datetime(m["end_time"], utc=True, format="mixed") >= MIN_END)]
    m = m.sample(min(N_MARKETS, len(m)), random_state=SEED)

    rows, failed = [], 0
    with ThreadPoolExecutor(6) as ex:
        futures = {ex.submit(download_trades, r.condition_id): r.market_id for r in m.itertuples()}
        for i, f in enumerate(as_completed(futures), start=1):
            try:
                rows += window_spreads(to_yes_terms(f.result()), futures[f])
            except requests.RequestException:
                failed += 1
            if i % 100 == 0:
                print(f"{i}/{len(m)} markets, windows so far: {len(rows)}")

    w = pd.DataFrame(rows)
    w = w[w["mid"].between(0.02, 0.98)]
    w.to_csv("data/spreads_by_window.csv", index=False)

    # sanity check: if 'side' really is the taker's side, buys should sit above sells
    print(f"windows: {len(w):,} from {w['market_id'].nunique()} markets, failed downloads: {failed}")
    print(f"share of windows with buy > sell: {(w['spread_c'] > 0).mean():.1%}")

    w["bin"] = pd.cut(w["mid"], BINS, include_lowest=True)
    by_bin = w.groupby("bin", observed=True).agg(
        windows=("spread_c", "size"), markets=("market_id", "nunique"),
        spread_median_c=("spread_c", "median"),
        spread_q25_c=("spread_c", lambda x: x.quantile(0.25)),
        spread_q75_c=("spread_c", lambda x: x.quantile(0.75)))
    by_bin["half_spread_c"] = (by_bin["spread_median_c"] / 2).clip(lower=0)
    by_bin.index = [f"{iv.left:.2f}–{iv.right:.2f}".replace("-0.00", "0.00") for iv in by_bin.index]
    by_bin.index.name = "bin"
    by_bin.round(3).to_csv("data/spreads_by_bin.csv")
    print(by_bin.round(2).to_string())

    fig, ax = plt.subplots(figsize=(10, 4.8))
    x = np.arange(len(by_bin))
    ax.bar(x, by_bin["half_spread_c"], color="#1565C0", alpha=0.85, label="Median half-spread (cost of buying)")
    ax.errorbar(x, by_bin["spread_median_c"] / 2,
                yerr=[(by_bin["spread_median_c"] - by_bin["spread_q25_c"]) / 2,
                      (by_bin["spread_q75_c"] - by_bin["spread_median_c"]) / 2],
                fmt="none", ecolor="#212121", capsize=3, lw=1, label="Middle 50% of windows")
    for xi, h, n in zip(x, by_bin["half_spread_c"], by_bin["windows"]):
        ax.text(xi, h, f"{h:.1f}¢\nn={n:,}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x, by_bin.index, fontsize=8)
    ax.set(xlabel="Price bin (YES)", ylabel="Cents per share")
    ax.set_title("What it actually costs to buy YES", loc="left", fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.text(0.01, -0.02, f"Estimated from {len(w):,} ten-minute windows in {w['market_id'].nunique()} markets "
             "where takers both bought and sold. Half-spread = (median buy - median sell) / 2.",
             fontsize=8, color="#616161", ha="left", va="top")
    fig.savefig(f"{OUT}/6_spreads.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
