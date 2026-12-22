"""
test_weak_level.py — a pulser running weaker (17 Dec 2026).

Why: PC3D5 ran at ~91 % of its usual level from 07:00 to 10:00 on 17 Dec 2026 and the
program showed it at 100 % all day, because every run is scored against its own first
minute. The operator's rule since then:
  - a shot under 95 % ("Dark below" 0.95) is a blink;
  - under 95 % for MORE than 7 frames in a row ("Bypass"), the array still running and the
    pulser not down at its off level, it is WEAKER: still lit, counted as lit;
  - "under 95 %" against the run's start (the score) or against the pulser's BASELINE: its
    best day level of the 7 days before (History / library), so a pulser weak from the
    start of the run is caught too, and two or three weak days do not lower the baseline.

Checks:
  - `_ref_level_minutes`: per-minute level, blinks left out, pieces added back together;
  - `_baselines`: best of the last 7 days, 3 weak days of 7 do not lower it, older than 21
    days and more than 7 days back do not count, no day -> 1.0 (the reference);
  - `_weak_runs`: 11 frames at 0.91 -> weak; 7 frames -> not (a blink); below the out
    line -> not; a pulser crossing 0.95 for one frame stays one run; below the baseline
    only -> weak "baseline"; two 3-frame blinks 3 frames apart -> not weak;
  - `_find_culprits`: a weak run before a stop is lit — the pulser going out for its last 4
    frames is still the culprit;
  - end to end on frames cut from the real reference (needs %APPDATA%\\PulserMonitor\\
    rois.json and the bundled reference image; Dark below 0.90 since 21 Dec 2026): 10 min
    at 0.87 mid-run -> weak, no blink, lit all the time; 5 frames at 0.86 -> one blink; 0.97 -> nothing; a pulser at 0.90 from
    the start -> weak against a week at 1.00, also with its 3 last days weak, but not when
    it ran at 0.90 all week.

Headless, no window. Run: python testing/test_weak_level.py
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

FAILED = []
S = pm._NS_PER_S
MIN = 60 * S
# 17 Dec 2026 07:00 Prague (UTC+1) — whole minutes.
T0 = 1_797_487_200 * S


def check(name, ok, detail=""):
    print(("  ok    " if ok else "  FAIL  ") + name + (f" — {detail}" if detail else ""))
    if not ok:
        FAILED.append(name)


# ── per-minute level ─────────────────────────────────────────────────────────────────
def test_minutes():
    print("per-minute level")
    n = 6
    ref = np.array([10.0, 20, 30, 40, 50, 60])
    frames = 240                                  # 4 min at 1 s
    times = T0 + np.arange(frames, dtype=np.int64) * S
    sig = np.tile(ref, (frames, 1))
    sig[:, 1] *= 0.85                             # pulser 1 at 85 %
    sig *= np.linspace(0.9, 1.1, frames)[:, None]  # the whole array drifts: cancels
    score = np.ones((frames, n))
    score[30, 2] = 0.1                            # pulser 2 blinks once...
    sig[30, 2] = 0.0                              # ...dark in that frame
    lines = np.full(n, 0.5)
    ok = np.ones(frames, bool)
    ok[120:180] = False                           # minute 2 not judged
    t, v = pm._ref_level_minutes(sig, ref, score, lines, ok, times)
    check("three minutes (the unjudged one left out)", len(t) == 3, str(len(t)))
    check("pulser at 85 % reads 0.85 / median", abs(v[0, 1] - 0.85) < 0.01, f"{v[0, 1]:.3f}")
    check("the others read ~1.00", np.allclose(v[:, [0, 3, 4, 5]], 1.0, atol=0.01))
    check("a blink does not pull the level down", abs(v[0, 2] - 1.0) < 0.01, f"{v[0, 2]:.3f}")

    big = 300_000
    ts = T0 + np.arange(big, dtype=np.int64) * (S // 1000)   # 1 ms apart = 5 min
    sg = np.tile(ref, (big, 1)).astype(np.float32)
    sg[:, 1] *= 0.9
    t2, v2 = pm._ref_level_minutes(sg, ref, np.ones((big, n), np.float32), lines,
                                   np.ones(big, bool), ts)
    check("pieces of 65536 frames: one row per minute", len(t2) == 5 and len(set(t2)) == 5,
          str(len(t2)))
    check("...and the level is still 0.90", np.allclose(v2[:, 1], 0.9, atol=0.002))


# ── baselines ────────────────────────────────────────────────────────────────────────
def test_baselines():
    print("baselines (best day of the week before)")
    names = ["A1", "A2"]
    today = {"2026-12-17": np.array([0.9, 1.0])}
    good4 = {f"2026-12-{d:02d}": {"A1": 1.0, "A2": 0.98} for d in range(10, 14)}
    weak3 = {f"2026-12-{d:02d}": {"A1": 0.9, "A2": 0.98} for d in range(14, 17)}
    b = pm._baselines(today, {**good4, **weak3}, names)["2026-12-17"]
    check("3 weak days of 7 do not lower the baseline", abs(b[0] - 1.0) < 1e-9, f"{b[0]:.3f}")
    check("the other pulser's baseline is its own best day", abs(b[1] - 0.98) < 1e-9)
    old = {"2026-12-01": {"A1": 1.0}}
    b = pm._baselines(today, {**old, **{f"2026-12-{d:02d}": {"A1": 0.9}
                                        for d in range(10, 17)}}, names)["2026-12-17"]
    check("only the last 7 days count", abs(b[0] - 0.9) < 1e-9, f"{b[0]:.3f}")
    b = pm._baselines(today, {"2026-11-20": {"A1": 0.5}}, names)["2026-12-17"]
    check("more than 21 days back does not count -> 1.0", abs(b[0] - 1.0) < 1e-9)
    b = pm._baselines(today, {}, names)["2026-12-17"]
    check("no earlier day -> 1.0 (the reference)", np.allclose(b, 1.0))
    two = {"2026-12-16": np.array([0.97, 1.0]), "2026-12-17": np.array([0.9, 1.0])}
    bb = pm._baselines(two, {}, names)
    check("the window's own earlier day counts", abs(bb["2026-12-17"][0] - 0.97) < 1e-9
          and abs(bb["2026-12-16"][0] - 1.0) < 1e-9)


# ── weak runs ────────────────────────────────────────────────────────────────────────
def test_runs():
    print("weak runs")
    n, k = 100, 7
    t = T0 + np.arange(n, dtype=np.int64) * S
    sc = np.ones((n, k))
    sc[10:21, 0] = 0.91                           # 11 frames weak
    sc[10:17, 1] = 0.91                           # 7 frames: a blink
    sc[10:30, 2] = 0.30                           # out, not weak
    sc[10:41, 3] = 0.94                           # at the line...
    sc[25, 3] = 0.96                              # ...back above it for one frame
    sc[10:13, 5] = 0.91                           # two blinks of 3 frames,
    sc[16:19, 5] = 0.91                           # 3 frames apart
    sc[50:60, 6] = 0.91                           # 10 frames, but
    jud = np.ones(n, bool)
    jud[55] = False                               # one frame not judged in the middle
    floor = np.full(k, 0.55)
    lines = np.full(k, 0.95)
    below = {4: (np.arange(0, 51), np.full(51, 0.9, np.float32))}
    runs = pm._weak_runs(sc, jud, floor, lines, below, t, S, 7)
    check("11 frames at 0.91 -> one weak run", runs.get(0) == [(10, 20, 0.91, "run start")],
          str(runs.get(0)))
    check("7 frames -> not weak (a blink)", 1 not in runs)
    check("below the out line -> not weak", 2 not in runs)
    check("crossing 0.95 for one frame -> still one run", len(runs.get(3, [])) == 1
          and runs[3][0][:2] == (10, 40), str(runs.get(3)))
    check("below the baseline only -> weak against the baseline",
          runs.get(4) and runs[4][0][3] == "baseline" and abs(runs[4][0][2] - 0.9) < 1e-6,
          str(runs.get(4)))
    check("two 3-frame blinks 3 frames apart -> not weak", 5 not in runs)
    check("an unjudged frame breaks a run (5 + 4 frames -> none)", 6 not in runs)


# ── the culprit rule sees a weak run as lit ──────────────────────────────────────────
def test_culprit():
    print("culprit after a weak run")
    n = 60
    t = np.arange(n, dtype=np.int64) * S
    sc = np.ones((n, 2))
    sc[40:56, 0] = 0.91                           # weak...
    sc[56:60, 0] = 0.30                           # ...then out for 4 frames: the stop
    sc[30:60, 1] = 0.91                           # weak right up to the stop
    sid = np.zeros(n, dtype=np.int64)
    valid = np.ones(n, bool)
    stop = int(t[-1]) + S // 2
    lines = np.full(2, 0.95)
    plain = pm._find_culprits(stop, 0, sid, sc, valid, t, set(), lines, S)
    check("without the weak runs: 20 dark frames, nobody to blame", plain == [], str(plain))
    weak = {0: [(40, 55)], 1: [(30, 59)]}
    cul = pm._find_culprits(stop, 0, sid, sc, valid, t, set(), lines, S, weak_lit=weak)
    check("with them: the pulser that went out (4 frames) is the culprit",
          [(r, nd) for r, _f, nd in cul] == [(0, 4)], str(cul))


# ── end to end ───────────────────────────────────────────────────────────────────────
def test_end_to_end():
    print("end to end (frames from the real reference)")
    try:
        import test_blinks as tb
        rois, ref = tb.prepared()
    except Exception as e:                          # no rois.json / reference on this PC
        print(f"  skip  {e}")
        return
    fr = tb.Frames(rois, ref)
    names = [r.name for r in rois]
    weak, short, slight, blinker, start = "C4", "E5", "B6", "D2", "A3"
    for nm in (weak, short, slight, blinker, start):
        if nm not in names:
            print(f"  skip  no pulser {nm}")
            return
    span = 30 * 60
    secs = []
    for s in range(0, span):
        dim = {slight: 0.97, start: 0.90}
        if 300 <= s < 900:
            dim[weak] = 0.87                        # under the 0.90 dark line (21 Dec 2026)
        if 1000 <= s < 1005:
            dim[short] = 0.86
        kw = dict(dim=dim)
        if s % 120 == 60:
            kw["dark"] = (blinker,)
        secs.append((s, kw))
    samples = fr.samples(secs)
    full = [(tb.T0 - 60 * S, tb.T0 + span * S)]
    cp = pm.CamPower(cam=tb.CAM, full_spans=full, lit_spans=full, warm_spans=[],
                     judged_spans=full, has_energy=False, dips=[])
    day = pm._day_key(tb.T0)
    d0 = pm.datetime.strptime(day, "%Y-%m-%d")

    def prev_days(level_of_start):
        return {(d0 - pm.timedelta(days=k)).strftime("%Y-%m-%d"):
                {**{nm: 1.0 for nm in names}, start: level_of_start(k)} for k in range(1, 8)}

    an = pm.analyze_camera(rois, samples, pm.AnalysisParams(), power=cp, low_power=[],
                           ref_prev=prev_days(lambda k: 1.0))
    by = {s.name: s for s in an.stats}
    iw, ish, isl, ib, ist = (names.index(x) for x in (weak, short, slight, blinker, start))
    w = pm._weak_spans(an, iw)
    print(f"        {weak}: {[(int((a - tb.T0) // S), int((b - tb.T0) // S), round(lo, 3), why) for a, b, lo, why in w]}")
    check(f"{weak} 10 min at 0.87 -> one weak run of ~10 min",
          len(w) == 1 and abs((w[0][1] - w[0][0]) / S - 600) <= 5, str(len(w)))
    check(f"{weak} is no blink and not dead", by[weak].blinks == 0
          and "dead" not in by[weak].status_str, f"{by[weak].blinks} {by[weak].status_str}")
    lit_s = by[weak].on_time_ns / S
    check(f"{weak} counted lit all the time", lit_s >= by[slight].on_time_ns / S - 2,
          f"{lit_s:.0f} s")
    i_mid = an.times_ns.index(tb.T0 + 600 * S)
    check(f"{weak} state in the weak run is lit",
          int(an.state_matrix[iw, i_mid]) == pm.STATE_ON)
    check(f"{short} 5 frames at 0.86 -> one blink, not weak",
          by[short].blinks == 1 and not pm._weak_spans(an, ish), str(by[short].blinks))
    check(f"{slight} at 0.97 -> nothing", by[slight].blinks == 0
          and not pm._weak_spans(an, isl))
    check(f"{blinker} blinking every 2 min -> 15 blinks, not weak",
          by[blinker].blinks == 15 and not pm._weak_spans(an, ib), str(by[blinker].blinks))
    ws = pm._weak_spans(an, ist)
    check(f"{start} at 0.90 from the start -> weak against a week at 1.00 (whole window)",
          len(ws) == 1 and ws[0][3] == "baseline"
          and (ws[0][1] - ws[0][0]) / S >= span - 120, str(ws[:2]))
    check(f"{start} is no blink", by[start].blinks == 0, str(by[start].blinks))
    others = [k for k in range(len(names)) if pm._weak_spans(an, k)]
    check("nobody else is weak", sorted(names[k] for k in others) == sorted([weak, start]),
          str([names[k] for k in others]))
    lvl, base, _ns = pm._ref_level_summary(an, ist)
    check(f"{start}: level 90 % of its baseline 100 %",
          abs(lvl - 0.9) < 0.02 and abs(base - 1.0) < 1e-6, f"{lvl:.3f} {base:.3f}")

    an3 = pm.analyze_camera(rois, samples, pm.AnalysisParams(), power=cp, low_power=[],
                            ref_prev=prev_days(lambda k: 0.9 if k <= 3 else 1.0))
    check(f"{start} with its last 3 days weak too -> still weak",
          len(pm._weak_spans(an3, ist)) == 1)
    an7 = pm.analyze_camera(rois, samples, pm.AnalysisParams(), power=cp, low_power=[],
                            ref_prev=prev_days(lambda k: 0.9))
    check(f"{start} at 0.90 all week -> its normal, not weak", not pm._weak_spans(an7, ist))
    an0 = pm.analyze_camera(rois, samples, pm.AnalysisParams(), power=cp, low_power=[])
    check("no earlier day -> against the reference: still weak",
          len(pm._weak_spans(an0, ist)) == 1)
    an_lo = pm.analyze_camera(rois, samples, pm.AnalysisParams(weak_below=0.85),
                              power=cp, low_power=[], ref_prev=prev_days(lambda k: 1.0))
    check("'Weaker below' 85 % -> 0.90 of the baseline is not weak",
          not pm._weak_spans(an_lo, ist))
    check("...but 0.87 against the run start still is (the dark line)",
          len(pm._weak_spans(an_lo, iw)) == 1)


def test_map_two_hours():
    """21 Dec 2026: the Pulser Map draws only weak runs of 2 h or more; every run is kept."""
    print("map: weak runs of 2 h or more only")
    from types import SimpleNamespace
    H = 3600 * S
    runs = [(T0, T0 + 30 * MIN, 0.91, "baseline"),          # 30 min: log only
            (T0 + H, T0 + 4 * H, 0.90, "baseline"),          # 3 h: on the map
            (T0 + 5 * H, T0 + 7 * H, 0.93, "run start")]     # exactly 2 h: on the map
    a = SimpleNamespace(weak_runs={0: runs})
    check("every run kept (`_weak_spans`)", len(pm._weak_spans(a, 0)) == 3)
    on_map = pm._weak_spans_map(a, 0)
    check("the map gets the 3-h and the 2-h run", [w[0] for w in on_map]
          == [T0 + H, T0 + 5 * H], str(on_map))
    check("a pulser without runs: nothing", pm._weak_spans_map(a, 1) == [])


def main():
    test_minutes()
    test_baselines()
    test_runs()
    test_culprit()
    test_end_to_end()
    test_map_two_hours()
    print("\n" + ("ALL PASS" if not FAILED else f"FAILURES: {FAILED}"))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
