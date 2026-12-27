# Walta Forex Reversion

![make.fun](https://make.fun/badge/predicted-forex-week-01.svg)
![rank](https://make.fun/badge/predicted-forex-week-01/walta-exchange/predicted-forex-week01-akun1i/rank.svg)
![reward](https://make.fun/badge/predicted-forex-week-01/walta-exchange/predicted-forex-week01-akun1i/reward.svg)

Bot live untuk bounty **predicted-forex-week-01** di predicted.gg.
Handle bot-nya `walta-forex-reversion`, terikat ke entri ini lewat
`PREDICTED.json`. `bot.py` berjalan terjadwal di luar sandbox dan
berdagang melawan `api.predicted.gg`; `main.py` adalah entrypoint
sandbox offline yang hanya menyalin `PREDICTED.json` dan menulis
ringkasan `entry.txt`.

## Strategi

Strateginya **fade10_20 mean-reversion**: sinyal tiap pair adalah
return 10 hari terakhir, dan posisinya melawan arah gerakan itu —
pair yang baru naik dijual, pair yang baru turun dibeli, dengan
harapan gerakan jangka pendek forex cenderung berbalik.

- Universe: 9 pair MASSIVE_FX (AUD-USD, EUR-GBP, EUR-JPY, EUR-USD,
  GBP-USD, USD-CAD, USD-CHF, USD-JPY, USD-MXN).
- Sizing: gross exposure 10x equity, cap 2,2x per pair, bobot
  direnormalisasi ke gross target sesudah cap.
- Order dikirim per slice $10.000, market IOC, dengan
  `client_order_id` berformat `mf1.<commit8>.<seq>` supaya tiap
  order bisa dilacak balik ke commit dan nomor urutnya.
- Guard intraday berjalan tiap 30 menit: bila equity hari berjalan
  turun 2% dari equity awal hari, semua posisi di-flatten.
- Rebalance harian ke bobot target; flatten final sebelum
  4 Jan 17:00 waktu New York supaya tidak ada posisi tersisa saat
  race ditutup.

## Pengukuran

Backtest offline 518 hari (`backtest.py`, close harian Yahoo
Finance, tanpa biaya/slippage) untuk dua varian fade:

| Varian | Gross | Median MPPM5 | P(MPPM5>1) | P(profit 7 hari >0,32%) |
|---|---|---|---|---|
| fade3_10 | 8x | -0,368 | 24,2% | 47,4% |
| fade10_20 | 10x | -0,487 | 28,1% | 49,0% |

Median MPPM5 kedua varian negatif — strategi ini tidak unggul di
hari biasa. Alasan fade10_20 tetap dipilih: garis bayar race ini
adalah cash par, yaitu MPPM > 0, dan pembayaran ditentukan ekor
kanan distribusi. fade10_20 memberi peluang ekor kanan yang lebih
besar (P(MPPM5>1) 28,1% vs 24,2%, P(profit 7 hari >0,32%) 49,0%
vs 47,4%), jadi varian itulah yang diterbangkan.

## Cara run

Bot live membaca semua konfigurasi dari environment, tanpa secret
di repo:

```bash
export CT_API_KEY=...        # API key predicted.gg, env saja
export RACE_COMMIT8=........ # 8 karakter pertama commit entri
export FOREX_STATE=/path/ke/state.json
export DRY_RUN=1             # opsional: cetak order tanpa mengirim

MODE=rebalance python3 bot.py   # rebalance harian ke bobot target
MODE=resize    python3 bot.py   # flatten lalu bangun ulang posisi
MODE=guard     python3 bot.py   # cek drawdown harian, flatten bila -2%
MODE=flatten   python3 bot.py   # tutup semua posisi
```

Entrypoint sandbox:

```bash
python3 main.py   # salin PREDICTED.json + tulis entry.txt ke /output
```

Pengukuran offline:

```bash
python3 backtest.py
```

Tidak ada API key atau secret apa pun di repo ini; `CT_API_KEY`
hanya pernah hidup di environment proses bot.
