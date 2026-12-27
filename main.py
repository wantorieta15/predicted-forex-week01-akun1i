"""Entrypoint sandbox offline untuk Walta Forex Reversion.

Tugasnya hanya dua: menyalin PREDICTED.json (pengikat handle bot)
ke direktori output, dan menulis entry.txt berisi ringkasan entri.
Bot live-nya sendiri adalah bot.py yang berjalan di luar sandbox
melawan api.predicted.gg. Stdlib saja, tanpa jaringan.
"""

import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")

ENTRY_TEXT = """Walta Forex Reversion - predicted-forex-week-01
Handle walta-forex-reversion, bound via PREDICTED.json.
Strategi fade10_20 mean-reversion: sinyal return 10 hari, gross 10x,
cap 2,2x per pair, guard flatten bila hari turun -2%, order slice
$10.000 dengan tag mf1.<commit8>.<seq>.
Backtest 518 hari: median MPPM5 -0,487, P(MPPM5>1) 28,1%,
P(profit 7 hari >0,32%) 49,0%.
bot.py mode rebalance/resize/guard/flatten melawan api.predicted.gg.
"""


def main():
    os.makedirs(OUT, exist_ok=True)

    predicted_out = os.path.join(OUT, "PREDICTED.json")
    shutil.copyfile(os.path.join(HERE, "PREDICTED.json"), predicted_out)
    os.chmod(predicted_out, 0o644)

    entry_path = os.path.join(OUT, "entry.txt")
    with open(entry_path, "w", encoding="utf-8") as handle:
        handle.write(ENTRY_TEXT)
    os.chmod(entry_path, 0o644)

    print("wrote {} and {}".format(predicted_out, entry_path))


if __name__ == "__main__":
    main()
