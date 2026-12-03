"""27 Nov 2026 review: blinks per N shots, how long a blink lasted (camera frames), each
pulser's own full / partial line, and the map cell's words and time strip.

Hand-made results, no frames read. Run from the program folder:
    python testing/test_shots_length_outlevel.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")

import numpy as np  # noqa: E402

import main as pm  # noqa: E402

# These checks pin the rule used WITHOUT the measured off levels (own lowest reading);
# the measured rule is tested in test_off_references.py.
pm._off_levels = lambda: {}

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

failures = []
NS = pm._NS_PER_S
DAY0 = datetime(2026, 11, 16, 8, tzinfo=pm._PLOT_TZ)
T0 = int(DAY0.timestamp()) * NS
PER_HI = int(0.3 * NS)          # one camera frame at 3.3 Hz


def check(label, got, want=True):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + f"{label}: {got!r}"
          + ("" if ok else f" (wanted {want!r})"))
    if not ok:
        failures.append(label)


def blink(t, frames, kind=pm.KIND_DROPOUT, neighbours=True, score=0.2):
    """A blink dark for `frames` camera frames at 3.3 Hz starting at t."""
    per = PER_HI
    last = t + (frames - 1) * per
    return pm.DropoutEvent(
        start_ns=t, recovery_ns=last + per if neighbours else last + 20 * per,
        dark_frames=frames, kind=kind, min_score=score,
        last_dark_ns=last, prev_ns=t - per if neighbours else None)


def test_length():
    print("\nHow long a blink lasted")
    evs = [blink(T0 + k * 60 * NS, f) for k, f in enumerate((1, 1, 1, 2, 3, 7))]
    evs.append(blink(T0 + 10 * 60 * NS, 2, neighbours=False))
    evs.append(blink(T0 + 11 * 60 * NS, 5, kind=pm.KIND_TRIP))       # took the array down
    st = SimpleNamespace(name="A3", events=evs, is_dead=False)
    stretch = SimpleNamespace(start_ns=T0 - 60 * NS, end_ns=T0 + 3600 * NS, judged=True)
    a = SimpleNamespace(stats=[st], times_ns=[T0, T0 + 3600 * NS],
                        rate_spans={pm.RR_HIGH: [(T0 - 3600 * NS, T0 + 7200 * NS)]})
    recs = pm._blink_len_recs(a, [stretch])
    frames = sorted(r[0] for r in recs)
    check("the trip is not counted (it took the array down)", len(recs), 7)
    check("frames counted from the times", frames, [1, 1, 1, 2, 2, 3, 7])
    check("exact when both neighbours were read", sum(1 for r in recs if r[2]), 6)
    check("seconds per frame at 3.3 Hz", round(recs[0][1], 3), 0.3)
    # Drawn: bars 1…7 and 'longer', seconds under each.
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    ax = Figure().add_subplot(111)
    info = pm._draw_blink_len(ax, recs, 7, "A3")
    check("eight bars (1…7 and longer)", info["nb"], 8)
    check("one frame = 3 blinks", int(info["sure"][pm.RR_HIGH][0]), 3)
    # Since 30 Nov 2026 the tick is the frame count; the seconds sit under it, one line
    # per rate in the rate's colour.
    check("tick is the frame count", ax.get_xticklabels()[0].get_text(), "1")
    secs = [t for t in ax.texts if t.get_text() == "0.3 s"]
    check("seconds under the tick, in the 3.3 Hz colour",
          bool(secs) and secs[0].get_color() == pm._RR_CLR[pm.RR_HIGH], True)
    ax_log = Figure().add_subplot(111)
    pm._draw_blink_len(ax_log, recs, 7, "A3", log=True)
    check("log scale", ax_log.get_yscale(), "log")
    hit = pm._blink_len_hover(info)(SimpleNamespace(xdata=2.0))
    check("hover says not exact", hit is not None and "not exact" in hit[1],)
    # At 0.2 Hz one frame is 5 s.
    a.rate_spans = {pm.RR_LOW: [(T0 - 3600 * NS, T0 + 7200 * NS)]}
    recs02 = pm._blink_len_recs(a, [stretch])
    check("0.2 Hz: 5 s per frame", round(recs02[0][1], 3), 5.0)


def test_out_levels():
    print("\nEach pulser's own full / partial line")
    p = pm.AnalysisParams()
    check("off 0.30, 70 % → line 0.51", round(pm._full_line(0.30, p), 3), 0.51)
    check("off unknown → 'Full blink below'", pm._full_line(None, p), p.full_below)
    p.full_share = 0.5
    check("off 0.30, 50 % → line 0.65", round(pm._full_line(0.30, p), 3), 0.65)
    # 30 Nov 2026: each pulser's dead level = its OWN lowest reading in the period.

    def blink(sc):
        return pm.DropoutEvent(start_ns=T0, recovery_ns=T0 + NS, kind=pm.KIND_DROPOUT,
                               min_score=sc, partial=True)

    # E5: every blink to the same depth (~0.60) → all FULL, its darkest at level 0 %.
    e5 = [blink(s) for s in (0.60, 0.61, 0.62, 0.60)]
    # B2: one deep blink (0.30) and one shallow (0.85) → deep FULL, shallow PARTIAL.
    b2 = [blink(0.30), blink(0.85)]
    # C3 dead in the period (dark reading 0.25 from the score matrix) and never blinked.
    # A pulser dead elsewhere in the History must NOT lend its level to anyone.
    store = pm._HISTORY
    store.folder.mkdir(parents=True, exist_ok=True)
    seg = dict(span=[T0 - 86400 * NS, T0 - 1], saved_at="", op_s=36000.0,
               op_rr={pm.RR_HIGH: 36000.0}, shots=120000.0, blinks=[],
               dead=[["E5", T0 - 86400 * NS, 0.10]], stops={}, frames=0)
    store._put("2026-11-15", "PD1M1", seg)
    sts = [SimpleNamespace(name="E5", events=e5, is_dead=False, partial_blinks=4),
           SimpleNamespace(name="B2", events=b2, is_dead=False, partial_blinks=2),
           SimpleNamespace(name="A1", events=[], is_dead=False, partial_blinks=0)]
    a = SimpleNamespace(stats=sts, params=pm.AnalysisParams(), stretches=[],
                        score_matrix=None, times_ns=[T0])
    pm._apply_out_levels("PD1M1", a)
    check("E5 dead level = its own lowest 0.60 (History's 0.10 ignored)",
          a.full_lines["E5"][1], 0.60)
    check("E5: blinks all to one depth → all FULL", [e.partial for e in e5],
          [False] * 4)
    check("E5: darkest blink at level 0 %", pm._level_pct(0.60, a.full_lines["E5"][1]), 0.0)
    check("B2: deep FULL, shallow PARTIAL", [e.partial for e in b2], [False, True])
    check("partial counts follow", (sts[0].partial_blinks, sts[1].partial_blinks), (0, 1))
    check("A1 never blinked, never dead → no level", a.full_lines["A1"][1], None)
    a.params.full_share = 0.20                    # only a fifth of the way counts as full
    pm._apply_out_levels("PD1M1", a)
    check("20 %: the shallow blink becomes full too", b2[1].partial, False)


def test_map_words():
    print("\nMap cell: words and time strip")
    whole = SimpleNamespace(name="B3", is_dead=True, dead_before_window=True,
                            dead_until_ns=None, dead_since_ns=T0,
                            dead_spans=[(T0, None)])
    died = SimpleNamespace(name="A3", is_dead=True, dead_before_window=False,
                           dead_until_ns=None, dead_since_ns=T0 + 86400 * NS * 14,
                           dead_spans=[(T0 + 86400 * NS * 14, None)])
    back = SimpleNamespace(name="E6", is_dead=True, dead_before_window=False,
                           dead_since_ns=T0 + 86400 * NS, dead_until_ns=T0 + 86400 * NS * 3,
                           dead_spans=[(T0 + 86400 * NS, T0 + 86400 * NS * 3)])
    check("dead the whole window", pm._dead_cell_text(whole), "dead whole window")
    check("...and so painted red", pm._dead_whole_window(whole), True)
    # 30 Nov 2026: the dead mark and the range; the All page (compact) without the words.
    check("whole window, All page: no words (the red cell says it)",
          pm._dead_cell_text(whole, compact=True), "")
    dt = pm._dead_cell_text(died)
    check("died during: date and time, still dead",
          (dt.startswith("† 30.11. "), dt.endswith(" – still dead")), (True, True))
    # '† 30.11.–' read as a typo (operator, 30 Nov 2026): said in a word.
    check("died during, All page", pm._dead_cell_text(died, compact=True), "† since 30.11.")
    bt = pm._dead_cell_text(back)
    check("died and lit again: the range", (bt.startswith("† 17.11. "), " – 19.11. " in bt),
          (True, True))
    check("died and lit again, All page", pm._dead_cell_text(back, compact=True),
          "† 17.11.–19.11.")
    check("...not red: its strip shows it", pm._dead_whole_window(back), False)
    # The strip: grey where nothing was judged, green where it was, red while dead.
    times = [T0 + k * 600 * NS for k in range(0, 6 * 24 * 4)]            # 4 days, 10 min
    judge = [(_t - T0) % (86400 * NS) < 10 * 3600 * NS for _t in times]
    a = SimpleNamespace(times_ns=times, frame_judge=judge)
    base = pm._map_strip_base(a)
    lit = pm.to_rgba(pm._STRIP_LIT)
    idle = pm.to_rgba(pm._STRIP_IDLE)
    rows = base["rgba"]
    check("strip has lit and idle parts",
          (any(tuple(r) == lit for r in rows), any(tuple(r) == idle for r in rows)),
          (True, True))
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    ax = Figure().add_subplot(111)
    pm._draw_map_strip(ax, 0, 0, base, back)
    img = ax.images[0].get_array()
    red = pm.to_rgba(pm._STRIP_DEAD)
    n_red = sum(1 for px in img[0] if tuple(px) == red)
    check("about half the strip red (dead 2 of 4 days)", 70 <= n_red <= 90, True)


def test_shots_of_saved_day():
    print("\nShots of a saved day")
    seg = {"op_rr": {pm.RR_HIGH: 3600.0, pm.RR_LOW: 3600.0}}
    check("1 h at each rate", round(pm._seg_shots(seg)), 12000 + 720)
    check("0.2 Hz alone", round(pm._seg_shots(seg, pm.RR_LOW)), 720)
    check("rate unread, shots kept", pm._seg_shots({"op_rr": {}, "shots": 500.0}), 500.0)
    check("number box text", (pm._fmt_int(12345), pm._per_shots_short()),
          ("12 345", f"/ {pm._fmt_int(pm._shots_n())} shots"))


def main():
    test_length()
    test_out_levels()
    test_map_words()
    test_shots_of_saved_day()
    print("")
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
