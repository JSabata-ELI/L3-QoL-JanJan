"""`_time_pieces_now` gives the same pieces as before its stops were found by search
(9 Dec 2026: a mask over every piece per stop froze the window for minutes on a year),
including overlapping stops (a later one wins) and stops reaching past the window.

    python testing/test_time_pieces_fast.py
"""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

import main as pm  # noqa: E402


def _old_cats(a0, stops, warms, cat):
    """The category step as it was: one mask over every piece per stop."""
    cat = cat.copy()
    for s, e, k in stops:
        cat[(a0 >= s) & (a0 < e)] = k
    for s, e in warms:
        cat[(a0 >= s) & (a0 < e)] = 2
    return cat


def _fake(rng, n_frames, n_stops):
    t = np.sort(rng.choice(np.arange(10**6, 10**6 + n_frames * 50), n_frames,
                           replace=False)).astype(np.int64)
    trips = []
    for _ in range(n_stops):
        s = int(rng.integers(t[0] - 500, t[-1] + 500))
        e = s + int(rng.integers(0, 4000))
        kind = rng.choice([pm.GAP_SHORT, pm.GAP_LONG, pm.GAP_TRIP, "manual"])
        trips.append(SimpleNamespace(start_ns=s, end_ns=e if rng.random() > 0.05 else s - 3,
                                     is_outage=bool(rng.random() < 0.4), kind=str(kind)))
    warms = [(int(s), int(s) + int(rng.integers(0, 3000)))
             for s in rng.integers(t[0], t[-1], max(1, n_stops // 5))]
    a = SimpleNamespace(times_ns=t, trips=trips, warmup_windows=warms, excluded=None,
                        frame_judge=rng.random(n_frames) < 0.7,
                        frame_below_full=rng.random(n_frames) < 0.1)
    return a


def main():
    rng = np.random.default_rng(9)
    fails = 0
    for case in range(30):
        # Some cases over 4096 frames, so the sorted search path is taken too.
        a = _fake(rng, int(rng.integers(5, 3000 if case % 2 else 30000)),
                  int(rng.integers(0, 60)))
        t = a.times_ns
        lo = int(t[0]) - int(rng.integers(0, 2000))
        hi = int(t[-1]) + int(rng.integers(1, 2000))
        if case % 3 == 0:                   # a window inside the frames
            lo, hi = int(t[len(t) // 4]), int(t[3 * len(t) // 4]) + 1
        new = pm._time_pieces_now(a, lo, hi)
        if new is None:
            continue
        a0, cat, dt = new
        # Rebuild the categories before the stops, then the old way, and compare.
        stops = [(int(tr.start_ns), int(max(tr.end_ns, tr.start_ns)),
                  3 if tr.is_outage else (4 if pm._gap_kind(tr.kind) == pm.GAP_SHORT else 5))
                 for tr in a.trips]
        warms = [(int(s), int(e)) for s, e in a.warmup_windows]
        n = t.size
        fi = np.searchsorted(t, a0, side="right") - 1
        ok = fi >= 0
        fic = np.clip(fi, 0, None)
        base = np.full(a0.size, 6, dtype=np.int64)
        base[ok & np.asarray(a.frame_judge)[:n][fic]] = 0
        base[ok & np.asarray(a.frame_below_full)[:n][fic]] = 1
        old = _old_cats(a0, stops, warms, base)
        if not np.array_equal(old, cat):
            fails += 1
            print(f"case {case}: {int((old != cat).sum())} pieces differ")
    # `_searchsorted_right` (sorted x: counted forward) = np.searchsorted(..., "right"),
    # repeats and values outside included; unsorted x falls back.
    for case in range(20):
        a_s = np.sort(rng.integers(0, 10**6, int(rng.integers(0, 3000))))
        x = np.sort(rng.integers(-1000, 10**6 + 1000, int(rng.integers(4096, 200_000))))
        if case % 4 == 0 and a_s.size:
            x[: x.size // 3] = a_s[0]                       # many repeats of a start
            x.sort()
        if case % 5 == 0:
            x = rng.permutation(x)                          # unsorted
        if not np.array_equal(pm._searchsorted_right(a_s, x),
                              np.searchsorted(a_s, x, side="right")):
            fails += 1
            print(f"_searchsorted_right case {case} differs")
    # `_OpTime.secs_in` = restrict(spans).total_s; `_Shots.by_rate_without` /
    # `total_without` = without(...).by_rate() / .total — a dead pulser's shots.
    for case in range(25):
        n = int(rng.integers(1, 5000))
        st = np.cumsum(rng.integers(1, 5000, n)).astype(np.int64) + 10**6
        lens = rng.integers(0, 4000, n).astype(np.float64)
        lens = np.minimum(lens, np.append(np.diff(st), 4000).astype(np.float64))
        secs = lens / pm._NS_PER_S * rng.random(n)          # gated time taken out
        op = pm._OpTime(st, secs, lens)
        lo, hi = int(st[0]), int(st[-1] + lens[-1]) + 1
        sp = [(int(a), int(a) + int(rng.integers(1, 40000)))
              for a in rng.integers(lo - 5000, hi + 5000, int(rng.integers(0, 12)))]
        want = op.restrict(sp).total_s
        got = op.secs_in(sp)
        if not np.isclose(want, got, rtol=1e-9, atol=1e-12):
            fails += 1
            print(f"secs_in case {case}: {got} != {want}")
        table = {"0.2 Hz": [(lo, (lo + hi) // 2)], "3.3 Hz": [((lo + hi) // 2, hi)]}
        sh = pm._Shots(op, table)
        w = sh.without(sp, lo, hi)
        for r, v in sh.by_rate_without(sp, lo, hi).items():
            if not np.isclose(v, w.by_rate().get(r, 0.0), rtol=1e-9, atol=1e-9):
                fails += 1
                print(f"by_rate_without case {case} {r}: {v} != {w.by_rate().get(r)}")
        if not np.isclose(sh.total_without(sp, lo, hi), w.total, rtol=1e-9, atol=1e-9):
            fails += 1
            print(f"total_without case {case}: {sh.total_without(sp, lo, hi)} != {w.total}")
    # Speed: a year-like count of pieces and stops must take well under a second.
    a = _fake(rng, 2_000_000, 4000)
    t0 = time.perf_counter()
    pm._time_pieces_now(a, int(a.times_ns[0]), int(a.times_ns[-1]) + 1)
    secs = time.perf_counter() - t0
    print(f"2 M frames, 4000 stops: {secs:.2f} s")
    if secs > 5:
        fails += 1
        print("too slow")
    print("FAIL" if fails else "OK")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
