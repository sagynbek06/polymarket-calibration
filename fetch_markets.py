"""Download resolved binary (Yes/No) Polymarket markets from the Gamma API.

Two ways to choose markets within each month (by scheduled end date):

  python fetch_markets.py           -> "top": the most-traded markets  (data/markets.csv)
  python fetch_markets.py random    -> "random": a random sample of ALL markets
                                       above MIN_VOLUME                 (data_random/markets.csv)

Why both: "most-traded" uses lifetime volume, which includes trading after news that
moved the outcome. A random sample does not depend on that, so comparing the two
shows whether the way markets were picked drives the results.
"""

import json
import os
import random
import sys
import time

import pandas as pd
import requests

GAMMA_URL = "https://gamma-api.polymarket.com/markets"
KEYSET_URL = "https://gamma-api.polymarket.com/markets/keyset"   # cursor paging, no offset cap

MODE = sys.argv[1] if len(sys.argv) > 1 else "top"
DATA_DIR = "data" if MODE == "top" else f"data_{MODE}"

FIRST_MONTH = "2023-01"
LAST_MONTH = "2026-11"
MIN_VOLUME = 10000      # USD, drops illiquid markets
PAGE_SIZE = 100
TOP_PAGES = 3           # "top" mode: first 300 markets by volume each month
RANDOM_PER_MONTH = 150  # "random" mode: markets drawn per month
MAX_PAGES = 400         # safety cap when listing a whole month
SEED = 42


def to_list(value):
    """Gamma returns some list fields as JSON-encoded strings."""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value:
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return []
    return []


def parse_market(m):
    """Return a flat row for a resolved Yes/No market, or None to skip it."""
    outcomes = to_list(m.get("outcomes"))
    prices = to_list(m.get("outcomePrices"))
    tokens = to_list(m.get("clobTokenIds"))

    if [str(o).lower() for o in outcomes] != ["yes", "no"]:
        return None
    if len(prices) != 2 or len(tokens) != 2:
        return None

    # resolved markets settle at 1 / 0
    try:
        yes_final = float(prices[0])
    except (TypeError, ValueError):
        return None
    if yes_final >= 0.99:
        yes_won = 1
    elif yes_final <= 0.01:
        yes_won = 0
    else:
        return None  # unresolved or 50/50

    volume = float(m.get("volumeNum") or m.get("volume") or 0)
    if volume < MIN_VOLUME:
        return None

    # closedTime is when the market actually resolved; endDate is only the scheduled date
    end_time = m.get("closedTime") or m.get("endDate")
    if not end_time:
        return None

    events = m.get("events") or []
    event = events[0] if events and isinstance(events[0], dict) else {}

    return {
        "market_id": m.get("id"),
        "condition_id": m.get("conditionId"),
        "question": m.get("question"),
        "yes_token": tokens[0],
        "yes_won": yes_won,
        "volume": volume,
        "end_time": end_time,
        "category": m.get("category") or event.get("category") or "unknown",
        "event_id": event.get("id"),
        "neg_risk": bool(m.get("negRisk")),
        "fees_enabled": bool(m.get("feesEnabled")),
    }


def get(url, params):
    for attempt in range(5):
        r = requests.get(url, params=params, timeout=40)
        if r.status_code in (429, 503):
            time.sleep(int(r.headers.get("Retry-After", 2 ** attempt)))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def top_markets(start, end):
    """Most-traded markets of the month."""
    out = []
    for page in range(TOP_PAGES):
        batch = get(GAMMA_URL, {"closed": "true", "limit": PAGE_SIZE, "offset": page * PAGE_SIZE,
                                "end_date_min": start, "end_date_max": end,
                                "volume_num_min": MIN_VOLUME, "order": "volumeNum", "ascending": "false"})
        out += batch
        if len(batch) < PAGE_SIZE:
            break
        time.sleep(0.3)
    return out


def all_markets(start, end):
    """Every closed market of the month above MIN_VOLUME, via cursor paging."""
    out, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {"closed": "true", "limit": PAGE_SIZE, "end_date_min": start, "end_date_max": end,
                  "volume_num_min": MIN_VOLUME}
        if cursor:
            params["after_cursor"] = cursor
        body = get(KEYSET_URL, params)
        out += body.get("markets") or []
        cursor = body.get("next_cursor")
        if not cursor:
            break
    return out


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    rng = random.Random(SEED)
    rows = []

    for month in pd.period_range(FIRST_MONTH, LAST_MONTH, freq="M"):
        start = month.start_time.strftime("%Y-%m-%dT00:00:00Z")
        end = (month + 1).start_time.strftime("%Y-%m-%dT00:00:00Z")
        try:
            raw = top_markets(start, end) if MODE == "top" else all_markets(start, end)
        except requests.RequestException as e:
            print(f"{month}: request failed ({e}), moving on")
            continue
        parsed = [r for r in (parse_market(m) for m in raw) if r]
        if MODE != "top" and len(parsed) > RANDOM_PER_MONTH:
            pool = len(parsed)
            parsed = rng.sample(parsed, RANDOM_PER_MONTH)
            print(f"{month}: {pool} eligible, sampled {len(parsed)}")
        else:
            print(f"{month}: kept {len(parsed)}")
        rows += parsed

    df = pd.DataFrame(rows).drop_duplicates("market_id")
    df.to_csv(f"{DATA_DIR}/markets.csv", index=False)
    print(f"Saved {len(df)} markets to {DATA_DIR}/markets.csv")
    print(f"YES won in {df['yes_won'].mean():.1%} of them")


if __name__ == "__main__":
    main()
