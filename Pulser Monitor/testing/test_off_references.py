"""
test_off_references.py — the measured "one pulser off" levels (off_levels.json, 3 Dec 2026).

Checks:
  - the file beside the program loads: 40 zeros per array, DA4 D3 from February (0.356);
  - zero(X|S) and lit(X|S) follow the additive light model, a dead neighbour lowers both;
  - _stretch_scores: a pulser dimmed only by its neighbour going out reads ~1.0 with the
    correction (and is a "blink" without it); a pulser whose zero is 0.70, dark from the
    start, is caught by its own line (the old 0.55 line missed it);
  - _apply_out_levels: Level 0 % = the measured zero, every pulser gets one, a dead run
    above its zero is "partly out";
  - without the file everything falls back to the old rule.

Headless, no window. Run: python testing/test_off_references.py
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

FAILED = []
NS = 1_000_000_000
T0 = 1_780_000_000 * NS


def check(name, got, want, tol=None):
    ok = (abs(got - want) <= tol) if tol is not None else (got == want)
    print(("  ok    " if ok else "  FAIL  ") + f"{name}: {got!r}" + ("" if ok else f" (want {want!r})"))
    if not ok:
        FAILED.append(name)


NAMES = [f"{c}{r}" for c in "ABCDE" for r in range(1, 9)]


def test_file():
    print("\nThe reference file")
    d = pm._off_levels()
    check("found beside the program", pm._off_levels_path() is not None, True)
    for cam in ("PD1M1", "PD2M1", "PD3M1", "PD4M1"):
        check(f"{cam}: 40 zeros", len(pm._off_cam(cam).get("off") or {}), 40)
        offs = list((pm._off_cam(cam).get("off") or {}).values())
        check(f"{cam}: zeros between 0.1 and 0.8", all(0.1 <= v <= 0.8 for v in offs), True)
    check("DA4 D3 zero from February", pm._off_zero("PD4M1", "D3"), 0.356, 1e-6)
    check("energy drops for DA1/DA3/DA4, none for DA2",
          [bool(pm._off_cam(c).get("energy_drop_pct")) for c in pm.CAMERAS],
          [True, False, True, True])
    check("basis names the photos", "measured with it alone off" in pm._off_basis(), True)
    check("unknown camera: nothing", pm._off_zero("XX", "A1"), None)
    return d


def test_model():
    print("\nzero(X|S) / lit(X|S)")
    cam = "PD3M1"
    w = pm._off_cam(cam)["w"]
    # a neighbour pair with a real coupling
    d, x = next((d, x) for d, xs in w.items() for x, v in xs.items() if v >= 0.05)
    off = pm._off_cam(cam)["off"][x]
    wd = w[d][x]
    check(f"{x} alone: its measured zero", pm._off_zero(cam, x), off, 1e-9)
    check(f"{x} next to dead {d}: (off − w)/(1 − w)", pm._off_zero(cam, x, [d]),
          (off - wd) / (1 - wd), 1e-9)
    check("a far pulser does not count", pm._off_zero(cam, "A1", ["E8"]),
          pm._off_zero(cam, "A1"), 1e-12)
    m = pm._off_w_matrix(cam, NAMES)
    check("w matrix: diagonal empty", float(np.abs(np.diag(m)).max()), 0.0)
    check("w matrix: entry matches", m[NAMES.index(d), NAMES.index(x)], wd, 1e-12)
    return cam, d, x, wd


def _scores(sig, feb, params, w_mat=None, dark_line=None):
    n = sig.shape[0]
    times = [T0 + i * 5 * NS for i in range(n)]
    sid = np.zeros(n, dtype=int)
    return pm._stretch_scores(sig, feb, [True] * n, times, sid, 1, [1.0] * sig.shape[1],
                              params, w_mat=w_mat, dark_line=dark_line)


def test_neighbour_correction(cam, d, x, wd):
    print("\nA neighbour going out")
    p = pm.AnalysisParams()
    n = 40
    sig = np.ones((n, 40))
    sig += np.random.default_rng(1).normal(0, 0.005, sig.shape)
    i_d, i_x = NAMES.index(d), NAMES.index(x)
    sig[30:, i_d] = pm._off_zero(cam, d)          # D goes out at frame 30
    sig[30:, i_x] *= (1 - wd)                     # X loses the light D gave it
    feb = sig.copy()
    m = pm._off_w_matrix(cam, NAMES)
    raw, _ch, _ = _scores(sig, feb, p)
    cor, _ch, _ = _scores(sig, feb, p, w_mat=m)
    check(f"{x} without correction reads 1 − w", float(np.median(raw[30:, i_x])), 1 - wd, 0.02)
    check(f"{x} with correction reads 1.0", float(np.median(cor[30:, i_x])), 1.0, 0.02)
    check(f"{d} itself still out", float(np.median(cor[30:, i_d])) < p.full_below, True)


def test_dark_from_start():
    print("\nDark from the start of a stretch")
    p = pm.AnalysisParams()
    sig = np.ones((20, 40))
    sig += np.random.default_rng(2).normal(0, 0.005, sig.shape)
    i = 7
    sig[:, i] = 0.70                              # dead the whole stretch, zero 0.70
    feb = sig.copy()                              # its February score: 0.70
    old, _c, info_old = _scores(sig, feb, p)
    line = np.full(40, p.dead_rel)
    line[i] = min(0.85, (1 + 0.70) / 2)
    new, _c, info_new = _scores(sig, feb, p, dark_line=line)
    check("old 0.55 line: not dark from start", i in info_old[0]["dark"], False)
    check("old line: it reads 1.0 (its dark level became its reference)",
          float(np.median(old[:, i])), 1.0, 0.02)
    check("own line 0.85: dark from start", i in info_new[0]["dark"], True)
    check("own line: it reads its dark 0.70", float(np.median(new[:, i])), 0.70, 0.02)
    check("a lit pulser at 0.90 of February stays lit",
          (lambda s: (s.__setitem__((slice(None), 3), 0.90), _scores(s, s.copy(), p,
           dark_line=line)[2][0]["dark"])[1])(sig.copy()).count(3), 0)


def test_apply():
    print("\nLevel and full / partial on the measured zero")
    cam = "PD1M1"
    zero_e5 = pm._off_zero(cam, "E5")

    def blink(sc):
        return pm.DropoutEvent(start_ns=T0, recovery_ns=T0 + NS, kind=pm.KIND_DROPOUT,
                               min_score=sc, partial=True)

    e5 = [blink(zero_e5), blink(0.95), blink(zero_e5 - 0.15)]
    sts = [SimpleNamespace(name="E5", events=e5, is_dead=False, partial_blinks=0),
           SimpleNamespace(name="A1", events=[], is_dead=False, partial_blinks=0)]
    a = SimpleNamespace(stats=sts, params=pm.AnalysisParams(), stretches=[],
                        score_matrix=None, times_ns=[T0])
    pm._apply_out_levels(cam, a)
    check("E5 level = measured zero", a.full_lines["E5"][1], zero_e5, 1e-12)
    check("E5: blink at its zero → level 0 %", pm._level_pct(zero_e5, zero_e5), 0.0)
    check("E5: at zero FULL, at 0.95 PARTIAL, below zero FULL",
          [e.partial for e in e5], [False, True, False])
    check("below its zero by 0.15: neighbour out too; at its zero: not",
          [e.below_zero for e in e5], [False, False, True])
    check("...kind text names the neighbour", "neighbour out too" in pm._event_kind_str(e5[2]),
          True)
    check("A1 never blinked: still has its zero", a.full_lines["A1"][1],
          pm._off_zero(cam, "A1"), 1e-12)
    check("basis says measured", "measured" in a.full_lines["A1"][2], True)

    # A dead pulser reading well above its zero = partly out; at its zero = out.
    for reading, want in ((0.92, True), (pm._off_zero(cam, "C4"), False)):
        n = 30
        sm = np.ones((n, 40))
        ci = NAMES.index("C4")
        sm[:, ci] = reading
        ev = pm.DropoutEvent(start_ns=T0, recovery_ns=None, kind=pm.KIND_DEAD,
                             min_score=reading)
        st = SimpleNamespace(name="C4", events=[ev], is_dead=True, partial_blinks=0,
                             dead_spans=[(T0, None)], dead_since_ns=T0, dead_until_ns=None)
        others = [SimpleNamespace(name=nm, events=[], is_dead=False, partial_blinks=0)
                  for nm in NAMES if nm != "C4"]
        stats = others[:ci] + [st] + others[ci:]
        a = SimpleNamespace(stats=stats, params=pm.AnalysisParams(), stretches=[],
                            score_matrix=sm, times_ns=[T0 + i * NS for i in range(n)],
                            frame_judge=np.ones(n, dtype=bool))
        pm._apply_out_levels(cam, a)
        check(f"dead C4 reading {reading:.2f}: partly out = {want}", ev.partly_out, want)
        check("...kind text", pm._event_kind_str(ev).endswith("(partly out)"), want)
        nb = [k for k, v in a.full_lines.items() if "next to dead C4" in v[2]]
        check("...its neighbours' zeros account for it", len(nb) > 0, True)


def test_blink_lines():
    """3 Dec 2026: each pulser's dark line half-way to its own zero where that is above
    the global line — a pulser whose zero is 0.75 now goes dark when fully out. Checked
    with the line of before 17 Dec 2026 (0.80), where the raise matters; at the default
    0.90 (21 Dec 2026) every line is 0.90 (the raise is capped at 0.90, never below the
    global line)."""
    print("\nPer-pulser dark lines")
    d90, _o90 = pm._blink_lines("PD2M1", NAMES, pm.AnalysisParams())
    check("default 0.90: every dark line 0.90", (float(d90.min()), float(d90.max())),
          (0.90, 0.90))
    p = pm.AnalysisParams(blink_below=0.80)
    dark, out = pm._blink_lines("PD2M1", NAMES, p)
    i_e2 = NAMES.index("E2")
    z = pm._off_zero("PD2M1", "E2")
    check("DA2 E2 (zero ~0.75): dark line half-way to its zero", dark[i_e2],
          (1 + z) / 2, 1e-9)
    check("…above 0.80", dark[i_e2] > 0.8, True)
    check("a pulser with a low zero keeps 0.80", float(np.min(dark)), p.blink_below, 1e-12)
    check("never above the cap", float(np.max(dark)) <= pm._BLINK_LINE_MAX, True)
    check("clearly-out line of E2 = 70 % of the way to its zero", out[i_e2],
          1 - p.full_share * (1 - z), 1e-9)
    check("clearly-out line never below full_below", float(np.min(out)) >= p.full_below, True)
    # E2 fully out reads its zero: dark now, while the 0.80 line said lit in noise.
    n = 40
    sig = np.ones((n, 40))
    sig[20:, i_e2] = z + 0.06                       # out, a little noise up
    feb = sig.copy()
    m = pm._off_w_matrix("PD2M1", NAMES)
    sc, _ch, _ = pm._stretch_scores(sig, feb, [True] * n, [T0 + i * 5 * NS for i in range(n)],
                                    np.zeros(n, dtype=int), 1, [1.0] * 40, p, w_mat=m,
                                    blink_lines=dark, out_lines=out)
    s_out = float(np.median(sc[20:, i_e2]))
    check("E2 out + noise: above the old 0.80, below its own line",
          p.blink_below <= s_out < dark[i_e2], True)
    saved = pm._off_levels
    pm._off_levels = lambda: {}
    try:
        d0, o0 = pm._blink_lines("PD2M1", NAMES, p)
        check("without the file: the global lines", (float(d0.min()), float(d0.max()),
                                                      float(o0.max())),
              (p.blink_below, p.blink_below, p.full_below))
    finally:
        pm._off_levels = saved


def test_fallback():
    print("\nWithout the file: the old rule")
    saved = pm._off_levels
    pm._off_levels = lambda: {}
    try:
        check("no zero", pm._off_zero("PD1M1", "A1"), None)
        check("no w matrix", pm._off_w_matrix("PD1M1", NAMES), None)
        ev = pm.DropoutEvent(start_ns=T0, recovery_ns=T0 + NS, kind=pm.KIND_DROPOUT,
                             min_score=0.6, partial=True)
        a = SimpleNamespace(stats=[SimpleNamespace(name="E5", events=[ev], is_dead=False,
                                                   partial_blinks=0)],
                            params=pm.AnalysisParams(), stretches=[], score_matrix=None,
                            times_ns=[T0])
        pm._apply_out_levels("PD1M1", a)
        check("own lowest reading", a.full_lines["E5"][1], 0.6)
    finally:
        pm._off_levels = saved


if __name__ == "__main__":
    test_file()
    args = test_model()
    test_neighbour_correction(*args)
    test_dark_from_start()
    test_apply()
    test_blink_lines()
    test_fallback()
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED: {FAILED}")
        sys.exit(1)
    print("ALL PASSED")
