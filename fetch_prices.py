"""Download each market's full YES price history and build two snapshot tables.

data/grid_snapshots.csv  (main analysis)
    Price every Monday 00:00 UTC while the market is open. Snapshot times are fixed
    in the calendar, so they do not depend on how or when the market resolved.

data/snapshots.csv  (naive method, kept for comparison)
    Price 1, 3 and 7 days before the market closed. This looks natural but leaks the
    outcome: "Will X happen by <date>?" closes early when X happens, so a YES market's
    "1 day before close" is often mid-range, while a NO market's is already near 0.
    That pushes YES outcomes into the middle price bins and fakes an edge.

Histories are cached in data/prices_full/, so the script can be stopped and resumed.

Usage: python fetch_prices.py          (markets from data/)
       python fetch_prices.py random   (markets from data_random/, same price cache)
"""

import json
import os
import sys
import time

import pandas as pd
import requests

PRICES_URL = "https://data-api.polymarket.com/v2/prices-history"
CACHE_DIR = "data/prices_full"   # shared by both samples
MODE = sys.argv[1] if len(sys.argv) > 1 else "top"
DATA_DIR = "data" if MODE == "top" else f"data_{MODE}"
HORIZONS_HOURS = [24, 72, 168]
MAX_STALENESS_H = 48     # skip a snapshot if the last known price is older than this


def get_with_retry(params, tries=6):
    """GET that waits and retries on rate limits (429) and temporary errors (503)."""
    for attempt in range(tries):
        r = requests.get(PRICES_URL, params=params, timeout=40)
        if r.status_code in (429, 503):
            time.sleep(int(r.headers.get("Retry-After", 2 ** attempt)))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def download_history(token_id):
    """Whole-life YES price history (12h buckets), cached on disk."""
    path = os.path.join(CACHE_DIR, f"{token_id}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    params = {"token_id": token_id, "interval": "max"}
    history = []
    while True:
        body = get_with_retry(params)
        for p in body.get("data") or []:
            history.append({"t": p["timestamp"], "p": p["price"], "r": p.get("resolution_seconds")})
        cursor = (body.get("pagination") or {}).get("next_cursor")
        if not cursor:
            break
        params = {"token_id": token_id, "cursor": cursor}

    with open(path, "w", encoding="utf-8") as f:
        json.dump(history, f)
    time.sleep(0.1)
    return history


def traded_points(history):
    """Drop the on-chain settlement point (exact 0 or 1 payout), keep traded prices, oldest first."""
    pts = [h for h in history if not (h.get("r") == 0 and h["p"] in (0, 1))]
    return sorted(pts, key=lambda h: h["t"])


def price_at(points, ts):
    """Last price at or before ts, or None if there is none or it is stale."""
    best = None
    for p in points:
        if p["t"] <= ts:
            best = p
        else:
            break
    if best is None or ts - best["t"] > MAX_STALENESS_H * 3600:
        return None
    return float(best["p"])


def main():
    os.makedirs(CACHE_DIR, exist_ok=True)
    markets = pd.read_csv(f"{DATA_DIR}/markets.csv", dtype={"yes_token": str})
    grid_rows, naive_rows = [], []

    for i, m in enumerate(markets.itertuples(), start=1):
        try:
            points = traded_points(download_history(m.yes_token))
        except requests.RequestException as e:
            print(f"[{i}] market {m.market_id}: failed ({e}), skipping")
            continue
        if not points:
            continue

        close = pd.Timestamp(m.end_time)
        close_ts = int(close.timestamp())
        base = {"market_id": m.market_id, "event_id": m.event_id, "yes_won": m.yes_won,
                "volume": m.volume, "category": m.category, "question": m.question,
                "end_time": m.end_time}

        # calendar grid: every Monday 00:00 UTC strictly before close
        first = pd.Timestamp(points[0]["t"], unit="s", tz="UTC")
        for t in pd.date_range(first.ceil("D"), close, freq="W-MON", inclusive="left"):
            ts = int(t.timestamp())
            p = price_at(points, ts)
            if p is not None:
                grid_rows.append({**base, "snap_time": t.isoformat(),
                                  "days_to_close": round((close_ts - ts) / 86400, 1), "price": p})

        # naive: fixed hours before close (biased, see module docstring)
        for h in HORIZONS_HOURS:
            p = price_at(points, close_ts - h * 3600)
            if p is not None:
                naive_rows.append({**base, "horizon_h": h, "price": p})

        if i % 500 == 0:
            print(f"processed {i}/{len(markets)} markets")

    pd.DataFrame(grid_rows).to_csv(f"{DATA_DIR}/grid_snapshots.csv", index=False)
    pd.DataFrame(naive_rows).to_csv(f"{DATA_DIR}/snapshots.csv", index=False)
    print(f"Saved {len(grid_rows)} weekly snapshots to {DATA_DIR}/grid_snapshots.csv")
    print(f"Saved {len(naive_rows)} close-anchored snapshots to {DATA_DIR}/snapshots.csv")


if __name__ == "__main__":
    main()
