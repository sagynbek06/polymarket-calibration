# Are Polymarket prices calibrated?

If a contract trades at 30¢, the market implies a 30% chance. This project checks whether
events priced like that actually happen that often, using resolved Yes/No markets from
2023–2026, and whether any mispricing survives real trading costs.

**Short answer:** Polymarket shows the classic **favorite–longshot bias**: contracts priced
at 80–95¢ win more often than their price implies, and cheap 5–10¢ contracts win less often.
After costs measured from real trades, favorites at 80–90¢ still returned about +7¢ per share.
Getting there required fixing two hidden look-ahead biases, each of which produced a
convincing but fake result.

![Sampling check](results/7_sampling_check.png)

## Data

- **Random sample (main):** 150 markets per month drawn at random from all resolved Yes/No
  markets above $10k volume, Jan 2023 – Nov 2026. 4,397 markets with usable prices, 3,592 events.
- **Most-traded sample (comparison):** the 300 highest-volume markets of each month, 6,723 markets.
- Full YES price history (12-hour buckets) from the Polymarket Data API.
- About 460,000 public trades from 600 random markets to measure real spreads
  (490 of them had 10-minute windows with both buyers and sellers at prices between 2¢ and 98¢).

## Method

- **Snapshots on a fixed calendar:** the YES price every Monday 00:00 UTC while a market is open.
- **Calibration and edge:** bucket snapshots by price; edge = how often YES happened minus the price,
  in cents per share.
- **Uncertainty:** 95% intervals from a bootstrap that resamples whole events, since snapshots of one
  market, and markets of one event, are not independent.
- **Costs measured, not assumed:**
  - *Spread:* in each 10-minute window with both taker buys and taker sells,
    spread ≈ median buy price − median sell price. Buying YES costs half of that.
    Check: buys were above sells in 86% of windows, as they should be if `side` is the taker's side.
  - *Fees:* Polymarket's taker fee, `rate × p × (1 − p)` per share (rate 0.05 used), on markets with fees enabled.
- **Stability:** edge before vs after Jan 2025 and year by year for two price zones.

## Two look-ahead biases this project found and fixed

**1. Anchoring snapshots to the close date.** Taking each market's price 1 day before it closed
leaks the outcome: "Will X happen by <date>?" closes early when X happens, so YES markets land in
the middle price buckets while NO markets are already near 0. Measured that way, contracts at
30–40¢ appeared to pay +11¢ per share. With calendar snapshots: +0.4¢.

**2. Choosing markets by lifetime volume.** Upsets draw heavy trading, so "most-traded" markets are
full of them. Favorites at 80–95¢ imply roughly a 13% chance of losing; in the most-traded sample
they lost 18% of the time, in the random sample 4.6%. This flipped the sign of the result and
created a fake "trend" in 2025–2026, when the number of markets grew from a few hundred to over
10,000 per month and the top 300 became a narrow, upset-heavy slice (chart above).

## Results (random sample)

![Edge after costs](results_random/2_edge_after_costs.png)

| Price bucket | Snapshots | Markets | Priced | Happened | Edge, ¢ (95% CI) | Cost, ¢ | Net, ¢ |
|---|---|---|---|---|---|---|---|
| 5–10¢ | 2,500 | 892 | 7.3% | 4.2% | −3.1 (−4.4, −1.5) | 0.5 | −3.6 |
| 40–50¢ | 1,301 | 748 | 46.1% | 39.3% | −6.9 (−11.2, −1.9) | 1.0 | −7.8 |
| 80–90¢ | 635 | 251 | 85.4% | 93.7% | +8.3 (+5.3, +10.6) | 0.9 | **+7.4** |
| 90–95¢ | 714 | 200 | 92.6% | 97.3% | +4.7 (+2.8, +6.2) | 0.6 | **+4.1** |

Other buckets are within their 95% intervals of zero.

![Measured spreads](results_random/6_spreads.png)

### Is the 80–90¢ edge just capital lockup?

A reader suggested that the favorite edge might only pay for locking money up until the market
resolves. `lockup.py` splits the 80–90¢ bucket by days until the market actually closed and turns
the edge into net return per 30 days of locked capital.

![Lockup](results_lockup/lockup_edge.png)

| Days to close | Markets | Net edge, ¢ | Net return per 30 days (95% CI) |
|---|---|---|---|
| 0–7 | 98 | −1.8 | not measurable (−110%, +61%) |
| 7–30 | 117 | +5.0 | +10.5% (−0.9, +19.8) |
| 30–90 | 82 | +10.2 | +6.7% (+4.1, +8.6) |
| 90–180 | 35 | +10.2 | +2.8% (+1.1, +3.9) |
| 180+ | 13 | +13.7 | +2.1% (+1.7, +2.6) |

Edge per share grows with lockup time, while return per month of locked capital shrinks, as
expected. In the three groups where the interval excludes zero, the return stays above a
risk-free rate of about 4% a year (about 0.33% a month, an assumption), so lockup alone does not
explain the edge in this sample. This is weak evidence: the longest groups are small (the 180+
group has 13 markets, all resolved YES), and days to close is the realized close date, which is
not known at snapshot time. A clean test needs scheduled end dates.

## Findings

1. **Two plausible shortcuts produced fake edges.** Close-anchored snapshots created edges up to
   +11¢; picking markets by volume flipped the sign of the main result. Both are look-ahead biases.
2. **Polymarket has a favorite–longshot bias.** In the random sample, 80–90¢ contracts resolved YES
   93.7% of the time and 90–95¢ contracts 97.3%, above their prices. Cheap 5–10¢ contracts resolved
   YES 4.2% of the time against a 7.3% price. This matches what is known from sports betting.
3. **Real costs are small.** The median half-spread is 0.5–0.7¢ in most buckets, plus up to about
   1¢ in fees where enabled. Much lower than the 2¢ first assumed.
4. **The favorite bias survives costs** (+7.4¢ net at 80–90¢, lower bound +4.4¢) and appears in
   3 of 4 years (+7.2¢, +6.0¢, −2.7¢, +8.9¢ for 70–95¢), politics and sports alike.
5. **It is still not a proven strategy.** 251 markets in the key bucket, one negative year, and the
   remaining volume filter (see limitations) mean this needs a forward test before any money.

## Limitations

- **A $10k volume floor is still applied** to both samples. Lifetime volume is a mild look-ahead,
  since a surprise can push a market over the floor. A forward test avoids this entirely.
- **Spreads are estimated from trades**, not order-book snapshots, and only for small sizes.
  Larger orders would pay more. Trades come from the newest 10,000 per market.
- **Fees use one rate (0.05)** and are applied to every snapshot of a market that has fees enabled
  now, which overstates costs for periods before fees were introduced.
- **Price is a 12-hour bucket value**, not a guaranteed fill price.
- **Weekly snapshots weight long markets more.**
- **The lockup split uses the realized close date**, which is not known at snapshot time, so it
  is not a pure ex-ante test (same kind of leak as the first bias above).
- **Topics are partly keyword-based.**

## Next steps

- Forward test: from today, record prices of all open markets every Monday and check the favorite
  bias on markets that resolve later, with no selection by future volume.
- Measure spreads from live order books at the time of each snapshot.
- Redo the lockup split with the scheduled end date from the API instead of the realized close date.
- Compare with Kalshi.

## How to run

```
pip install -r requirements.txt

python fetch_markets.py random     # random sample, ~60 min (lists every market)
python fetch_prices.py random      # price histories, ~20 min, cached
python measure_spreads.py random   # spreads from trades, ~10 min, cached
python analyze.py random           # -> results_random/
python lockup.py                   # -> results_lockup/lockup_by_group.csv
python lockup_chart.py             # -> results_lockup/lockup_edge.png

python fetch_markets.py            # most-traded sample for comparison, ~5 min
python fetch_prices.py
python analyze.py                  # -> results/
python compare_samples.py          # -> results/7_sampling_check.png
```

Settings (fee rate, out-of-sample date, price zones, sample sizes) are at the top of each script.
