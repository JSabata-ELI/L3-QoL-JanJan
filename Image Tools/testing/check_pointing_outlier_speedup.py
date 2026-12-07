"""The faster _pointing_kill_outliers must give exactly the old answers.

    python testing/check_pointing_outlier_speedup.py [--folder DIR] [-n 200]

Compares the old (every pixel, 8 neighbours) and the new (pre-pass) outlier filter
on random arrays with planted hot pixels, and the whole per-frame result of the
pointing analysis on real frames with both versions. Prints the speed of each.
"""
import argparse
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_common as B                                             # noqa: E402


def old_kill(a, ratio):
    if a.shape[0] < 3 or a.shape[1] < 3:
        return a
    p = np.pad(a, 1, mode="edge")
    h, w = a.shape
    nmax = np.maximum.reduce([p[dy:dy + h, dx:dx + w]
                              for dy in range(3) for dx in range(3)
                              if (dy, dx) != (1, 1)])
    bad = a > ratio * nmax
    if not bad.any():
        return a
    return np.where(bad, nmax, a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder")
    ap.add_argument("-n", type=int, default=200)
    a = ap.parse_args()
    m = B.load_slider()
    R = m.POINTING_OUTLIER_RATIO
    fails = 0

    rng = np.random.default_rng(3)
    for k in range(300):
        h, w = rng.integers(3, 80, size=2)
        arr = np.clip(rng.normal(50, 20, (h, w)), 0, None).astype(np.float32)
        for _ in range(rng.integers(0, 6)):
            arr[rng.integers(0, h), rng.integers(0, w)] = rng.uniform(500, 5000)
        if k % 7 == 0:
            arr[:] = 0
        if not np.array_equal(old_kill(arr, R), m._pointing_kill_outliers(arr)):
            fails += 1
    print(f"random arrays: {300 - fails}/300 identical")

    if a.folder:
        paths = sorted(Path(a.folder).glob("*.png"))[:a.n]
        items = [SimpleNamespace(path=p, ts_ns=i) for i, p in enumerate(paths)]
        new_fn = m._pointing_kill_outliers
        runs = {}
        for tag, fn in (("old", lambda x: old_kill(x, R)), ("new", new_fn)):
            m._pointing_kill_outliers = fn
            m.PointingAnalysisTask._process_one(items[0], 90.0, 1.0, "peak")
            t = time.perf_counter()
            runs[tag] = [m.PointingAnalysisTask._process_one(it, 90.0, 1.0, "peak")
                         for it in items]
            print(f"  {tag}: {(time.perf_counter() - t) / len(items) * 1000:.1f} ms/frame")
        m._pointing_kill_outliers = new_fn
        same = sum(1 for x, y in zip(runs["old"], runs["new"]) if x == y)
        print(f"real frames: {same}/{len(items)} identical results")
        fails += len(items) - same
    print("OK" if fails == 0 else f"FAIL ({fails})")


if __name__ == "__main__":
    main()
