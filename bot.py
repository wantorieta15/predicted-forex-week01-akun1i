#!/usr/bin/env python3
"""Walta Forex Reversion: fade10_20 mean-reversion bot for predicted-forex-week-01.

Signal: for each MASSIVE_FX pair, 10-trading-day return of daily closes
(Yahoo Finance public chart API). Weight is proportional to the negative
return (fade the move), normalised so gross exposure is 10x equity, with a
per-pair cap of 2.2x equity. Rebalance daily; intraday guard flattens when
the trading day is down 2% from its start equity (checked every 30 min).
Orders are sliced to
$10,000 notional and tagged mf1.<commit8>.<seq> with a persistent seq.

Modes (MODE env): rebalance | resize | guard | flatten
  resize = flatten everything (sliced), then open targets (sliced). Used
           after a resubmit so >=80% of fills carry the new commit tag.
DRY_RUN=1 prints the plan and sends no orders.
State (seq, day start equity) lives in STATE_FILE (default ./state.json,
override with FOREX_STATE). API key via CT_API_KEY env only.
"""
import json
import math
import os
import time
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "dev00000")
STATE_FILE = os.environ.get("FOREX_STATE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json"))
DRY = os.environ.get("DRY_RUN") == "1"
GROSS = float(os.environ.get("GROSS", "10"))
CAP = float(os.environ.get("PAIR_CAP", "2.2"))
SLICE = float(os.environ.get("SLICE_USD", "10000"))
GUARD_DD = float(os.environ.get("GUARD_DD", "0.02"))
LOOKBACK = 10

PAIRS = {  # predicted.gg symbol -> Yahoo ticker
    "AUD-USD.MASSIVE_FX": "AUDUSD=X",
    "EUR-GBP.MASSIVE_FX": "EURGBP=X",
    "EUR-JPY.MASSIVE_FX": "EURJPY=X",
    "EUR-USD.MASSIVE_FX": "EURUSD=X",
    "GBP-USD.MASSIVE_FX": "GBPUSD=X",
    "USD-CAD.MASSIVE_FX": "USDCAD=X",
    "USD-CHF.MASSIVE_FX": "USDCHF=X",
    "USD-JPY.MASSIVE_FX": "USDJPY=X",
    "USD-MXN.MASSIVE_FX": "USDMXN=X",
}
# USD value of one unit of base currency needs the pair price except when
# base is USD (then 1 unit = $1) or quote is USD (price itself).
USD_BASE = {"USD-CAD.MASSIVE_FX", "USD-CHF.MASSIVE_FX", "USD-JPY.MASSIVE_FX", "USD-MXN.MASSIVE_FX"}


def api(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        API + path, data=data,
        headers={"Authorization": "Bearer " + KEY, "User-Agent": "walta-forex-reversion",
                 "Content-Type": "application/json", "Accept": "application/json"},
        method="GET" if payload is None else "POST")
    last = None
    for _ in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # positions endpoint drops chunked reads sometimes
            last = e
            time.sleep(2)
    raise last


def yahoo_closes(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=3mo&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        doc = json.loads(r.read().decode())
    closes = doc["chart"]["result"][0]["indicators"]["quote"][0]["close"]
    return [c for c in closes if c]


def load_state():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        return {"seq": 1000, "day": None, "day_start_equity": None}


def save_state(st):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.replace(tmp, STATE_FILE)


def account_equity():
    acc = api("/v1/account")
    for d in acc.get("domains", []):
        if d.get("domain") == "fx":
            return float(d["domain_equity"])
    return float(acc["cash"])


def positions():
    return {p["symbol"]: p for p in api("/v1/positions").get("items", []) if p["asset_class"] == "fx"}


def target_weights():
    raw = {}
    prices = {}
    for sym, tick in PAIRS.items():
        closes = yahoo_closes(tick)
        if len(closes) <= LOOKBACK:
            continue
        prices[sym] = closes[-1]
        raw[sym] = -(closes[-1] / closes[-1 - LOOKBACK] - 1.0)
    total = sum(abs(v) for v in raw.values()) or 1.0
    weights = {s: max(-CAP, min(CAP, GROSS * v / total)) for s, v in raw.items()}
    # renormalise after cap so gross stays near target
    g = sum(abs(w) for w in weights.values())
    if g > 0:
        weights = {s: w * GROSS / g for s, w in weights.items()}
        weights = {s: max(-CAP, min(CAP, w)) for s, w in weights.items()}
    return weights, prices


def usd_per_unit(sym, price, prices):
    if sym in USD_BASE:
        return 1.0
    if sym.endswith("-USD.MASSIVE_FX"):
        return price
    if sym == "EUR-JPY.MASSIVE_FX":
        return price / prices["USD-JPY.MASSIVE_FX"]
    if sym == "EUR-GBP.MASSIVE_FX":
        return price * prices["GBP-USD.MASSIVE_FX"]
    return price


def place(sym, side, qty, st):
    st["seq"] += 1
    tag = f"mf1.{COMMIT8}.{st['seq']}"
    if DRY:
        print(f"DRY {side} {sym} qty={qty:.0f} tag={tag}")
        return {"filled": qty}
    resp = api("/v1/orders", {"client_order_id": tag, "symbol": sym, "asset_class": "fx",
                              "side": side, "type": "market", "qty": str(int(qty)),
                              "time_in_force": "ioc"})
    order = resp.get("order", resp)
    filled = float(order.get("filled_qty") or 0)
    print(f"{side} {sym} qty={qty:.0f} filled={filled:.0f} tag={tag} status={order.get('status')}")
    save_state(st)
    return {"filled": filled}


def trade_delta(sym, delta_usd, price, st, prices):
    """Trade delta_usd of notional in $SLICE slices; returns fills count."""
    if abs(delta_usd) < 500:
        return 0
    side = "buy" if delta_usd > 0 else "sell"
    remaining = abs(delta_usd)
    fills = 0
    while remaining >= 500:
        chunk = min(SLICE, remaining)
        qty = chunk / usd_per_unit(sym, price, prices)
        if qty < 1:
            break
        got = place(sym, side, qty, st)
        if got["filled"] > 0:
            fills += 1
            remaining -= got["filled"] * usd_per_unit(sym, price, prices)
        else:
            remaining -= chunk  # refused/empty book: do not loop forever
        if not DRY:
            time.sleep(0.3)
    return fills


def flatten(st, equity):
    _, prices = target_weights()
    pos = positions()
    fills = 0
    for sym, p in pos.items():
        qty = float(p["qty"])
        if qty == 0:
            continue
        price = float(p["mark_price"])
        fills += trade_delta(sym, -qty * usd_per_unit(sym, price, prices), price, st, prices)
    return fills


def rebalance(st, resize=False):
    equity = account_equity()
    weights, prices = target_weights()
    print(f"equity={equity:.2f} gross_target={GROSS}x weights=" +
          json.dumps({s: round(w, 3) for s, w in sorted(weights.items())}))
    fills = 0
    if resize:
        fills += flatten(st, equity)
        time.sleep(2)
        equity = account_equity()
    pos = positions()
    for sym, w in weights.items():
        cur = float(pos[sym]["qty"]) * usd_per_unit(sym, float(pos[sym]["mark_price"]), prices) if sym in pos else 0.0
        fills += trade_delta(sym, w * equity - cur, prices[sym], st, prices)
    print(f"fills_this_run={fills} seq={st['seq']}")
    return fills


def guard(st):
    equity = account_equity()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if st.get("day") != today or not st.get("day_start_equity"):
        st["day"] = today
        st["day_start_equity"] = equity
        save_state(st)
    dd = equity / st["day_start_equity"] - 1.0
    print(f"guard equity={equity:.2f} day_start={st['day_start_equity']:.2f} dd={dd:.4%}")
    if dd <= -GUARD_DD:
        print("GUARD TRIGGERED: flattening")
        flatten(st, equity)
        st["day_start_equity"] = account_equity()
        save_state(st)


def main():
    mode = os.environ.get("MODE", "rebalance")
    st = load_state()
    if st["seq"] < 1000:
        st["seq"] = 1000
    if mode == "guard":
        guard(st)
    elif mode == "flatten":
        print("flatten fills=", flatten(st, account_equity()))
    elif mode == "resize":
        rebalance(st, resize=True)
    else:
        rebalance(st)
    save_state(st)


if __name__ == "__main__":
    main()
