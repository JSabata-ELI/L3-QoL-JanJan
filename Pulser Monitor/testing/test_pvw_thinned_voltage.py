"""The PV-graph dialog reads a long window of dump-bus voltage as the archiver's own
min/max per minute — fast, complete, and still showing full power. Needs the archiver.

Run: python testing/test_pvw_thinned_voltage.py
"""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main  # noqa: E402

NS = 1_000_000_000


def run() -> int:
    tz = main.TZ_PRAGUE
    a = int(datetime(2026, 11, 9, 7, tzinfo=tz).timestamp()) * NS
    b = int(datetime(2026, 11, 13, 21, 59, 59, tzinfo=tz).timestamp()) * NS
    bad = 0
    for k in "1234":
        ch = main.DUMPBUS_CHANNEL.format(k=k)
        t0 = time.perf_counter()
        got = main._cpva_thinned(ch, a, b)
        dt = time.perf_counter() - t0
        if got is None:
            print(f"FAIL PC{k}: thinned answer rejected")
            bad += 1
            continue
        t, v = got
        full = int((v >= main.FULL_POWER_V).sum())
        ok = dt < 5.0 and full > 100 and t[0] >= a and t[-1] <= b
        print(f"{'ok  ' if ok else 'FAIL'} PC{k}: {t.size} points, {full} at full power, "
              f"{dt:.2f} s")
        bad += 0 if ok else 1
    print("done" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(run())
