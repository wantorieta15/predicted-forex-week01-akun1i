"""Walta Forex Reversion.

Bot live untuk bounty predicted-forex-week-01 dengan strategi
fade10_20 mean-reversion: sinyalnya adalah return 10 hari terakhir
dari tiap pair, dan posisinya melawan arah gerakan itu (pair yang
naik dijual, pair yang turun dibeli).

Sizing: gross exposure 10x equity, dibatasi cap 2,2x per pair.
Guard intraday: bila equity hari berjalan turun 2% dari equity awal
hari, semua posisi di-flatten. Order dikirim dalam slice $10.000
dengan client_order_id berformat mf1.<commit8>.<seq>.

Mode dipilih lewat env MODE=rebalance|resize|guard|flatten.
State (nomor urut order dan equity awal hari) disimpan di
STATE_FILE. API key hanya dibaca dari env CT_API_KEY, tidak pernah
ditulis di repo.
"""

import json
import os
import time
import urllib.request
from datetime import datetime, timezone

API_URL = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")
API_KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "dev00000")
STATE_FILE = os.environ.get(
    "FOREX_STATE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json"),
)
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
GROSS = float(os.environ.get("GROSS", "10"))
PAIR_CAP = float(os.environ.get("PAIR_CAP", "2.2"))
SLICE_USD = float(os.environ.get("SLICE_USD", "10000"))
GUARD_DD = float(os.environ.get("GUARD_DD", "0.02"))
LOOKBACK = int(os.environ.get("LOOKBACK", "10"))

# Simbol di predicted.gg -> ticker Yahoo Finance untuk data harga.
PAIRS = {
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

# Pair dengan USD sebagai base: satu unitnya bernilai satu dolar
# dalam konvensi sizing bot ini.
USD_BASE = {
    "USD-CAD.MASSIVE_FX",
    "USD-CHF.MASSIVE_FX",
    "USD-JPY.MASSIVE_FX",
    "USD-MXN.MASSIVE_FX",
}


def api(path, payload=None):
    """Panggil API predicted.gg, GET bila payload kosong, POST bila ada.

    Dicoba sampai 4 kali dengan jeda 2 detik antar percobaan.
    """
    body = None
    method = "GET"
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        method = "POST"
    last_error = None
    for attempt in range(4):
        request = urllib.request.Request(
            API_URL + path,
            data=body,
            method=method,
            headers={
                "Authorization": "Bearer " + API_KEY,
                "User-Agent": "walta-forex-reversion",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code in (400, 409, 422):
                raise
            last_error = error
            if attempt < 3:
                time.sleep(2)
        except Exception as error:  # jaringan sementara
            last_error = error
            if attempt < 3:
                time.sleep(2)
    raise last_error


def yahoo_closes(ticker):
    """Ambil deret harga close harian 3 bulan dari Yahoo Finance."""
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + ticker
        + "?range=3mo&interval=1d"
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    result = data["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [float(close) for close in closes if close]


def load_state():
    """Baca state dari STATE_FILE, atau mulai dari nilai awal."""
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        state = {}
    state.setdefault("seq", 1000)
    state.setdefault("day", None)
    state.setdefault("day_start_equity", None)
    return state


def save_state(state):
    """Tulis state secara atomik lewat file sementara + os.replace."""
    tmp_path = STATE_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(tmp_path, STATE_FILE)


def account_equity():
    """Equity domain fx dari /v1/account, fallback ke cash."""
    account = api("/v1/account")
    for domain in account.get("domains", []):
        if domain.get("domain") == "fx":
            return float(domain["domain_equity"])
    return float(account["cash"])


def positions():
    """Posisi fx saat ini sebagai dict berdasarkan simbol."""
    data = api("/v1/positions")
    held = {}
    for item in data.get("items", []):
        if item.get("asset_class") == "fx":
            held[item["symbol"]] = item
    return held


def target_weights():
    """Bobot target fade10_20 dan harga terakhir tiap pair.

    Sinyal mentah tiap pair adalah negatif return LOOKBACK hari.
    Bobot diskalakan agar total gross sama dengan GROSS, dicap
    +-PAIR_CAP per pair, lalu direnormalisasi ke GROSS dan dicap
    sekali lagi supaya tidak ada pair yang melewati cap.
    """
    raw = {}
    prices = {}
    for symbol, ticker in PAIRS.items():
        closes = yahoo_closes(ticker)
        prices[symbol] = closes[-1]
        raw[symbol] = -(closes[-1] / closes[-1 - LOOKBACK] - 1.0)
    total = sum(abs(value) for value in raw.values())
    if total == 0:
        return {symbol: 0.0 for symbol in PAIRS}, prices
    weights = {
        symbol: max(-PAIR_CAP, min(PAIR_CAP, GROSS * value / total))
        for symbol, value in raw.items()
    }
    gross_now = sum(abs(value) for value in weights.values())
    if gross_now > 0:
        scale = GROSS / gross_now
        weights = {
            symbol: max(-PAIR_CAP, min(PAIR_CAP, value * scale))
            for symbol, value in weights.items()
        }
    return weights, prices


def usd_per_unit(symbol, price, prices):
    """Nilai USD dari satu unit pair pada harga yang diberikan."""
    if symbol in USD_BASE:
        return 1.0
    if symbol.endswith("-USD.MASSIVE_FX"):
        return price
    if symbol == "EUR-JPY.MASSIVE_FX":
        return price / prices["USD-JPY.MASSIVE_FX"]
    if symbol == "EUR-GBP.MASSIVE_FX":
        return price * prices["GBP-USD.MASSIVE_FX"]
    return price


def place(symbol, side, qty, notional_usd, state):
    """Kirim satu order market notional GTC, kembalikan qty terisi.

    HTTP 422 volume_cap: tunggu 65 detik, penanda retry supaya
    trade_delta mengulang slice yang sama.
    """
    state["seq"] += 1
    tag = "mf1.{}.{}".format(COMMIT8, state["seq"])
    if DRY_RUN:
        print("DRY {} {} {} qty={:.2f}".format(tag, side, symbol, qty))
        return {"filled": qty}
    payload = {
        "client_order_id": tag,
        "symbol": symbol,
        "asset_class": "fx",
        "side": side,
        "type": "market",
        "notional": "{:.2f}".format(notional_usd),
        "time_in_force": "gtc",
    }
    try:
        response = api("/v1/orders", payload)
    except urllib.error.HTTPError as error:
        save_state(state)
        if error.code == 422:
            print("{} {} {} volume_cap, tunggu 65s".format(tag, side, symbol))
            time.sleep(65)
            return {"filled": 0, "retry": True}
        raise
    order = response.get("order", response)
    filled = float(order.get("filled_qty") or 0)
    print(
        "{} {} {} qty={} filled={}".format(
            tag, side, symbol, int(qty), filled
        )
    )
    save_state(state)
    return {"filled": filled}


def trade_delta(symbol, delta_usd, price, state, prices):
    """Gerakkan posisi satu pair sebesar delta_usd, per slice.

    Delta di bawah $500 diabaikan supaya tidak menghabiskan order
    untuk penyesuaian receh. Mengembalikan jumlah slice terisi.
    """
    if abs(delta_usd) < 500:
        return 0
    side = "buy" if delta_usd > 0 else "sell"
    unit = usd_per_unit(symbol, price, prices)
    remaining = abs(delta_usd)
    fills = 0
    retries = 0
    while remaining >= 500:
        chunk = min(SLICE_USD, remaining)
        qty = chunk / unit
        if qty < 1:
            break
        result = place(symbol, side, qty, chunk, state)
        if result.get("retry"):
            retries += 1
            if retries > 30:
                break
            continue
        filled = result["filled"]
        if filled > 0:
            fills += 1
            remaining -= filled * unit
        else:
            remaining -= chunk
        if not DRY_RUN:
            time.sleep(0.3)
    return fills


def flatten(state, equity):
    """Tutup semua posisi fx yang terbuka. Kembalikan jumlah fill."""
    _, prices = target_weights()
    fills = 0
    for symbol, position in positions().items():
        qty = float(position.get("qty") or 0)
        if qty == 0:
            continue
        mark = float(position.get("mark_price") or prices[symbol])
        delta = -qty * usd_per_unit(symbol, mark, prices)
        fills += trade_delta(symbol, delta, mark, state, prices)
    print("flatten equity={:.2f} fills={}".format(equity, fills))
    return fills


def rebalance(state, resize=False):
    """Sesuaikan posisi ke bobot target fade10_20.

    Dengan resize=True posisi ditutup dulu lalu dibangun ulang dari
    nol, berguna bila ukuran posisi lama sudah jauh dari target.
    """
    equity = account_equity()
    weights, prices = target_weights()
    print("equity={:.2f} gross={}x".format(equity, GROSS))
    for symbol in sorted(weights):
        print("  {} weight={:+.4f}".format(symbol, weights[symbol]))
    if resize:
        flatten(state, equity)
        time.sleep(2)
        equity = account_equity()
        print("resize equity={:.2f}".format(equity))
    held = positions()
    fills_this_run = 0
    for symbol, weight in weights.items():
        current = 0.0
        position = held.get(symbol)
        if position is not None:
            qty = float(position.get("qty") or 0)
            mark = float(position.get("mark_price") or prices[symbol])
            current = qty * usd_per_unit(symbol, mark, prices)
        delta = weight * equity - current
        fills_this_run += trade_delta(
            symbol, delta, prices[symbol], state, prices
        )
    print(
        "fills_this_run={} seq={}".format(fills_this_run, state["seq"])
    )


def guard(state):
    """Flatten bila equity hari ini turun GUARD_DD dari awal hari."""
    equity = account_equity()
    today = datetime.now(timezone.utc).date().isoformat()
    if state.get("day") != today or not state.get("day_start_equity"):
        state["day"] = today
        state["day_start_equity"] = equity
        save_state(state)
        print(
            "guard day={} day_start_equity={:.2f}".format(today, equity)
        )
        return
    drawdown = equity / float(state["day_start_equity"]) - 1.0
    print(
        "guard equity={:.2f} day_start={:.2f} dd={:+.4%}".format(
            equity, float(state["day_start_equity"]), drawdown
        )
    )
    if drawdown <= -GUARD_DD:
        print("GUARD TRIGGERED dd={:+.4%}".format(drawdown))
        flatten(state, equity)


def main():
    mode = os.environ.get("MODE", "rebalance")
    state = load_state()
    if state["seq"] < 1000:
        state["seq"] = 1000
    print("mode={} dry_run={}".format(mode, DRY_RUN))
    if mode == "guard":
        guard(state)
    elif mode == "flatten":
        flatten(state, account_equity())
    elif mode == "resize":
        rebalance(state, resize=True)
    else:
        rebalance(state)
    save_state(state)


if __name__ == "__main__":
    main()
