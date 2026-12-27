"""Sketsa backtest offline untuk strategi fade10_20.

Mengambil close harian 2 tahun dari Yahoo Finance untuk 9 pair
MASSIVE_FX, menyelaraskan tanggalnya, lalu mensimulasikan return
harian portofolio mean-reversion: sinyal negatif return 10 hari,
gross 10x, cap 2,2x per pair dengan renormalisasi.

Dari deret return harian itu dihitung, apa adanya tanpa dipoles:
- median MPPM jendela 5 hari (gamma=10),
- P(MPPM5 > 1),
- P(profit 7 hari > 0,32%).

Stdlib saja. Ini alat pengukuran kasar, bukan janji hasil live:
tidak ada biaya transaksi, slippage, atau guard intraday di sini.
"""

import json
import math
import statistics
import urllib.request
from datetime import datetime, timezone

TICKERS = [
    "AUDUSD=X",
    "EURGBP=X",
    "EURJPY=X",
    "EURUSD=X",
    "GBPUSD=X",
    "USDCAD=X",
    "USDCHF=X",
    "USDJPY=X",
    "USDMXN=X",
]

LOOKBACK = 10
GROSS = 10.0
PAIR_CAP = 2.2
GAMMA = 10.0


def yahoo_series(ticker):
    """Close harian 2 tahun sebagai dict tanggal UTC -> harga."""
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + ticker
        + "?range=2y&interval=1d"
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    result = data["chart"]["result"][0]
    stamps = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    series = {}
    for stamp, close in zip(stamps, closes):
        if close:
            day = datetime.fromtimestamp(stamp, timezone.utc).date()
            series[day] = float(close)
    return series


def aligned_closes():
    """Matriks close per pair pada tanggal yang dimiliki semua pair."""
    per_ticker = [yahoo_series(ticker) for ticker in TICKERS]
    common = set(per_ticker[0])
    for series in per_ticker[1:]:
        common &= set(series)
    days = sorted(common)
    columns = [[series[day] for day in days] for series in per_ticker]
    return days, columns


def fade_weights(closes_by_pair, index):
    """Bobot fade10 pada hari index: lawan return LOOKBACK hari."""
    raw = []
    for closes in closes_by_pair:
        move = closes[index] / closes[index - LOOKBACK] - 1.0
        raw.append(-move)
    total = sum(abs(value) for value in raw)
    if total == 0:
        return [0.0] * len(raw)
    weights = [
        max(-PAIR_CAP, min(PAIR_CAP, GROSS * value / total))
        for value in raw
    ]
    gross_now = sum(abs(value) for value in weights)
    if gross_now > 0:
        scale = GROSS / gross_now
        weights = [
            max(-PAIR_CAP, min(PAIR_CAP, value * scale))
            for value in weights
        ]
    return weights


def daily_returns(days, closes_by_pair):
    """Return portofolio harian: bobot hari ini, gerak besok."""
    returns = []
    for index in range(LOOKBACK, len(days) - 1):
        weights = fade_weights(closes_by_pair, index)
        day_return = 0.0
        for weight, closes in zip(weights, closes_by_pair):
            day_return += weight * (closes[index + 1] / closes[index] - 1.0)
        returns.append(day_return)
    return returns


def mppm(window):
    """MPPM (gamma=10) satu jendela return harian, disetahunkan."""
    years = len(window) / 252.0
    mean_power = sum(
        (1.0 + value) ** (1.0 - GAMMA) for value in window
    ) / len(window)
    return math.log(mean_power) / ((1.0 - GAMMA) * years)


def compounded(window):
    wealth = 1.0
    for value in window:
        wealth *= 1.0 + value
    return wealth - 1.0


def main():
    days, closes_by_pair = aligned_closes()
    returns = daily_returns(days, closes_by_pair)
    print(
        "hari selaras={} return harian={}".format(len(days), len(returns))
    )

    mppm5 = [
        mppm(returns[start:start + 5])
        for start in range(len(returns) - 4)
    ]
    profit7 = [
        compounded(returns[start:start + 7])
        for start in range(len(returns) - 6)
    ]

    median_mppm5 = statistics.median(mppm5)
    p_mppm_above_1 = sum(1 for value in mppm5 if value > 1) / len(mppm5)
    p_profit7 = (
        sum(1 for value in profit7 if value > 0.0032) / len(profit7)
    )
    print("median MPPM5 = {:.3f}".format(median_mppm5))
    print("P(MPPM5>1) = {:.1%}".format(p_mppm_above_1))
    print("P(profit7>0,32%) = {:.1%}".format(p_profit7))


if __name__ == "__main__":
    main()
