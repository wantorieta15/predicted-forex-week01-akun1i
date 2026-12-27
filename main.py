#!/usr/bin/env python3
"""Sandbox entrypoint: copy PREDICTED.json to the output dir and write a
short entry.txt describing the live bot. Offline, stdlib only."""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"

ENTRY = """Walta Forex Reversion - predicted-forex-week-01
Handle: walta-forex-reversion (predicted.gg), bound via PREDICTED.json.
Strategy fade10_20: fade each MASSIVE_FX pair's 10-trading-day return,
weights proportional to the negative return, gross 10x equity, per-pair
cap 2.2x, daily rebalance, intraday guard flattens at -2% day drawdown,
orders sliced to $10,000 and tagged mf1.<commit8>.<seq>.
Backtest (518 aligned days): median MPPM5 -0.487, P(MPPM5>1) 28.1%,
P(7-day profit > 0.32%) 49.0%. Live bot: bot.py (rebalance/resize/guard/
flatten modes) against https://api.predicted.gg.
"""


def main():
    os.makedirs(OUT, exist_ok=True)
    src = os.path.join(HERE, "PREDICTED.json")
    dst = os.path.join(OUT, "PREDICTED.json")
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o644)
    entry = os.path.join(OUT, "entry.txt")
    with open(entry, "w", encoding="utf-8") as f:
        f.write(ENTRY)
    os.chmod(entry, 0o644)


if __name__ == "__main__":
    main()
