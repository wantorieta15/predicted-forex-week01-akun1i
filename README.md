# Walta Forex Reversion

![make.fun](https://make.fun/badge/predicted-forex-week-01.svg)
![rank](https://make.fun/badge/predicted-forex-week-01/walta-exchange/predicted-forex-week01-akun1i/rank.svg)
![reward](https://make.fun/badge/predicted-forex-week-01/walta-exchange/predicted-forex-week01-akun1i/reward.svg)

Live forex bot for **predicted-forex-week-01** on predicted.gg
(handle `walta-forex-reversion`, bound by receipt in `PREDICTED.json`).

## Strategy: fade10_20

- Universe: the nine MASSIVE_FX pairs (AUD-USD, EUR-GBP, EUR-JPY, EUR-USD,
  GBP-USD, USD-CAD, USD-CHF, USD-JPY, USD-MXN).
- Signal: each pair's 10-trading-day return from daily closes. Weight is
  proportional to the **negative** return: fade the move, expecting
  short-horizon mean reversion in major FX.
- Sizing: gross exposure 10x equity, per-pair cap 2.2x equity, renormalised
  after capping. One order opens at most 25% of equity; orders are sliced
  to $10,000 notional and tagged `mf1.<commit8>.<seq>` with a persistent
  sequence counter.
- Risk: intraday guard checks every 30 minutes and flattens everything if
  the trading day is down 2% from its start equity. Daily rebalance.
  Final flatten before the January 4, 5:00 pm New York cut.

## Measurement

518 aligned days, daily rebalance, five-day MPPM(gamma=10) windows:

| variant | median MPPM5 | P(MPPM5 > 1) | P(7d profit > 0.32%) |
|---|---|---|---|
| fade3_10, gross 8 | -0.368 | 24.2% | 47.4% |
| **fade10_20, gross 10** | **-0.487** | **28.1%** | **49.0%** |

The payline in this race is cash par (MPPM > 0); the chosen variant has
the fatter right tail, which is what a top-25 finish needs.

## Run

```
CT_API_KEY=... RACE_COMMIT8=<commit8> MODE=rebalance python3 bot.py
CT_API_KEY=... RACE_COMMIT8=<commit8> MODE=guard     python3 bot.py
CT_API_KEY=... RACE_COMMIT8=<commit8> MODE=flatten   python3 bot.py
DRY_RUN=1 MODE=rebalance python3 bot.py   # plan only, no orders
```

`main.py` is the sandbox entrypoint: it copies `PREDICTED.json` to the
output directory and writes `entry.txt`. No secrets in this repo; the API
key is read from the environment only.
