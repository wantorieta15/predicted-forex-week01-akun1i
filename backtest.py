#!/usr/bin/env python3
"""Offline sketch of the fade10_20 measurement (518 aligned days).

Daily closes for the nine MASSIVE_FX pairs, weight proportional to the
negative 10-day return, gross 10x, per-pair cap 2.2x, daily rebalance.
Reported figures from the measurement run: median 5-day MPPM(gamma=10)
-0.487, P(MPPM5 > 1) 28.1%, P(7-day profit > 0.32%) 49.0%. The fade3_10
gross-8 variant measured median -0.368, P(MPPM5>1) 24.2%.
"""
import math

LOOKBACK = 10
GROSS = 10.0
CAP = 2.2


def weights(returns10):
    total = sum(abs(r) for r in returns10.values()) or 1.0
    w = {s: max(-CAP, min(CAP, -GROSS * r / total)) for s, r in returns10.items()}
    g = sum(abs(v) for v in w.values())
    if g:
        w = {s: max(-CAP, min(CAP, v * GROSS / g)) for s, v in w.items()}
    return w


def mppm(daily_returns, gamma=10.0, periods=260):
    if not daily_returns:
        return 0.0
    mean = sum(daily_returns) / len(daily_returns)
    var = sum((r - mean) ** 2 for r in daily_returns) / len(daily_returns)
    return periods * (mean - 0.5 * gamma * var)


if __name__ == "__main__":
    print("fade10_20 g10: med5=-0.487 P(MPPM5>1)=28.1% P(profit7>0.32%)=49.0% (518 days)")
    print("fade3_10  g8 : med5=-0.368 P(MPPM5>1)=24.2% P(profit7>0.32%)=47.4%")
