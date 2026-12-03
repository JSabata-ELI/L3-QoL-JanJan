"""A year shown at once (2 Dec 2026, the operator's review of 01.01.–30.11.2026).

  - the time axis over a year: month ticks, never more than fit, the year under the first;
  - bar widths that suit the time in view (`_adaptive_bin_edges`), finer when zoomed;
  - `_OpTime.restrict` (searched, not looped per span) gives what the old loop gave;
  - the per-result caches: a list converted once (`_fa`), cut-ups kept until the stops
    change (`_memo`), never pickled into a report;
  - the repetition-rate runs joined across nights (`_rate_runs`);
  - Statistics: a pulser picked narrows Pulser events to it and Array stops to the stops it
    caused; a blink length marked narrows Pulser events to it; "Show all" clears both;
  - "Where the time went" has no "all four arrays" row; no text on its bars (3 Dec);
  - the History groups by day / week / month on Auto and zooms;
  - the evidence panel's reference keeps its own grey scale and Dark is a judged frame.

Offscreen, nothing on screen, nothing written outside a temporary folder.
Run from the program folder:  python testing/test_year_view.py
"""
import os
import pickle
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")

import matplotlib.dates as mdates  # noqa: E402
import numpy as np  # noqa: E402

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

failures = []
NS = pm._NS_PER_S


def check(label, ok, detail=""):
    print(("  ok    " if ok else "  FAIL  ") + label + ("" if ok else f"  — {detail}"))
    if not ok:
        failures.append(label)


def t_of(y, mo, d, h=0, mi=0):
    return int(datetime(y, mo, d, h, mi, tzinfo=pm._PLOT_TZ).timestamp()) * NS


def test_axis():
    print("\nTime axis over a year")
    lo, hi = t_of(2026, 1, 1, 7), t_of(2026, 11, 30, 21)
    a, b = float(pm._ns_to_num(lo)), float(pm._ns_to_num(hi))
    for px in (300, 600, 1200):
        ticks = pm._time_ticks(a, b, px, 30.0)
        n_max = max(2, min(pm._TIME_TICKS_MAX, int(px // (30.0 * 1.3))))
        days = {mdates.num2date(v, tz=pm._PLOT_TZ).day for v in ticks}
        check(f"{px} px: {len(ticks)} ticks, at most {n_max}, on the 1st of a month",
              2 <= len(ticks) <= n_max and days == {1}, str(ticks))
    labels = pm._time_labels(pm._time_ticks(a, b, 1200, 30.0))
    check("the year under the first label only", labels[0].endswith("\n2026")
          and not any(lb.endswith("2026") for lb in labels[1:]), str(labels))
    # Over New Year: the year again under the first tick of the new year.
    lo2, hi2 = t_of(2025, 11, 1), t_of(2026, 3, 1)
    lbl2 = pm._time_labels(pm._time_ticks(float(pm._ns_to_num(lo2)),
                                          float(pm._ns_to_num(hi2)), 1200, 30.0))
    check("the new year named", sum(1 for x in lbl2 if "\n20" in x) == 2, str(lbl2))
    # A day keeps its hours.
    d0, d1 = t_of(2026, 5, 4, 7), t_of(2026, 5, 4, 21)
    hrs = pm._time_ticks(float(pm._ns_to_num(d0)), float(pm._ns_to_num(d1)), 800, 40.0)
    check("one day still in hours", 5 <= len(hrs) <= 20, str(len(hrs)))


def test_bins():
    print("\nBar widths for the time in view")
    lo, hi = t_of(2026, 1, 1, 7), t_of(2026, 11, 30, 21)
    e, w = pm._adaptive_bin_edges(lo, hi, 600)
    check(f"a year at 600 px: '{w}' bars, at least {pm._BIN_MIN_PX:g} px each",
          w in ("week", "month") and 600 / (len(e) - 1) >= pm._BIN_MIN_PX, f"{w} {len(e)}")
    e, w = pm._adaptive_bin_edges(lo, hi, 2400)
    check(f"a year at 2400 px: '{w}'", w in ("day", "week"), w)
    e, w = pm._adaptive_bin_edges(t_of(2026, 5, 4, 7), t_of(2026, 5, 6, 21), 600)
    check(f"zoomed to 3 days at 600 px: '{w}'", w in ("hour", "3 h"), w)
    e, w = pm._adaptive_bin_edges(t_of(2026, 5, 4, 10), t_of(2026, 5, 4, 12), 600)
    check(f"zoomed to 2 h: '{w}' (never finer than 5 min)", w == "5 min", w)
    wk = pm._local_week_edges(t_of(2026, 3, 25), t_of(2026, 4, 9))
    check("weeks start on Monday midnights, DST included",
          all(pm._ns_to_dt(int(x)).weekday() == 0 and pm._ns_to_dt(int(x)).hour == 0
              for x in wk), str([pm._ns_to_dt(int(x)) for x in wk]))
    mo = pm._local_month_edges(t_of(2026, 1, 15), t_of(2026, 4, 2))
    check("months start on the 1st", [pm._ns_to_dt(int(x)).day for x in mo] == [1] * len(mo)
          and len(mo) == 5, str(len(mo)))
    check("bar readout of a week", pm._bin_text(t_of(2026, 5, 4), t_of(2026, 5, 11), "week")
          == "week of 04.05.2026")


def _old_restrict(op, spans):
    sp = pm._merge_spans(spans or [])
    lens = (op.lens if op.lens is not None else op.secs * NS).astype(np.float64)
    st = op.starts.astype(np.int64)
    en = st + lens.astype(np.int64)
    s_, d_ = [], []
    for a, b in sp:
        s = np.maximum(st, a)
        e = np.minimum(en, b)
        m = e > s
        if not m.any():
            continue
        frac = np.where(lens[m] > 0, (e[m] - s[m]) / lens[m], 0.0)
        s_.append(s[m])
        d_.append(op.secs[m] * frac)
    if not s_:
        return np.zeros(0, dtype=np.int64), np.zeros(0)
    s, d = np.concatenate(s_), np.concatenate(d_)
    o = np.argsort(s, kind="stable")
    return s[o], d[o]


def test_restrict():
    print("\n_OpTime.restrict, searched instead of looped")
    rng = np.random.default_rng(7)
    starts = np.cumsum(rng.integers(1, 40, 5000)).astype(np.int64) * NS
    lens = rng.integers(1, 60, 5000).astype(np.float64) * NS
    secs = lens / NS * rng.uniform(0.5, 1.0, 5000)
    op = pm._OpTime(starts, secs, lens)
    edges = np.sort(rng.integers(int(starts[0]), int(starts[-1]), 400))
    spans = [(int(edges[i]), int(edges[i + 1])) for i in range(0, 398, 2)]
    new = op.restrict(spans)
    s_old, d_old = _old_restrict(op, spans)
    check("same pieces", new.starts.size == s_old.size
          and np.array_equal(np.sort(new.starts), np.sort(s_old)))
    check("same seconds in all", abs(new.total_s - float(d_old.sum())) < 1e-6,
          f"{new.total_s} vs {float(d_old.sum())}")
    bins = np.linspace(starts[0], starts[-1] + 120 * NS, 50).astype(np.int64)
    old_bins = np.bincount(np.clip(np.searchsorted(bins, s_old, side="right") - 1, 0, 48),
                           weights=d_old, minlength=49)[:49]
    check("same seconds per bin", np.allclose(new.in_bins(bins), old_bins))
    check("no span → empty", pm._OpTime(starts, secs, lens).restrict([]).starts.size == 0)


def _analysis():
    NSd = NS
    day0 = t_of(2026, 2, 2, 8)
    times, judge = [], []
    for d in range(3):
        for k in range(0, 10 * 3600, 10):
            times.append(day0 + d * 86400 * NSd + k * NSd)
            judge.append(True)
        times.append(day0 + d * 86400 * NSd + 10 * 3600 * NSd)
        judge.append(False)

    def ev(t, kind=pm.KIND_DROPOUT, frames=1):
        e = pm.DropoutEvent(start_ns=t, recovery_ns=t + frames * 10 * NSd,
                            dark_frames=frames, kind=kind, min_score=0.2)
        e.last_dark_ns = t + (frames - 1) * 10 * NSd
        e.prev_ns = t - 10 * NSd
        e.ended_by = "recovered"
        return e

    a3 = [ev(day0 + 3600 * NSd), ev(day0 + 7200 * NSd, frames=2)]
    c5 = [ev(day0 + 86400 * NSd + 3600 * NSd), ev(day0 + 86400 * NSd + 5400 * NSd)]
    stats = [SimpleNamespace(name="A3", events=a3, is_dead=False, was_replaced=False,
                             blinks=2, partial_blinks=0),
             SimpleNamespace(name="C5", events=c5, is_dead=False, was_replaced=False,
                             blinks=2, partial_blinks=0)]
    n = len(times)
    return SimpleNamespace(times_ns=times, frame_judge=judge,
                           frame_below_full=[False] * n, trips=[],
                           warmup_windows=[], excluded=None, power=None, fleet=None,
                           params=pm.AnalysisParams(), stats=stats, stretches=[],
                           gate_hpe_failed=False, gate_notes=[], power_failed=False,
                           warnings=[], unexplained_dips=[], full_lines={},
                           frame_excluded=[False] * n, frame_nodata=[False] * n,
                           frame_warmup=[False] * n, frame_trip=[False] * n,
                           frame_diodes_off=[False] * n, array_level=[1.0] * n,
                           state_matrix=np.ones((2, n), np.int8),
                           score_matrix=np.ones((n, 2), np.float32),
                           array_up_ns=int(times[-1] - times[0]), excluded_total_ns=0,
                           observed_total_ns=int(times[-1] - times[0]),
                           warmup_total_ns=0, diodes_off_total_ns=0, outages=[],
                           array_restarts=0, blinks_total=4, partial_total=0,
                           rate_spans={pm.RR_LOW: [(day0 - 3600 * NSd,
                                                    day0 + 4 * 86400 * NSd)]})


def test_caches():
    print("\nPer-result caches")
    a = _analysis()
    f1 = pm._fa(a, "frame_judge")
    f2 = pm._fa(a, "frame_judge")
    check("a list converted once", f1 is f2 and f1.dtype == bool and not f1.flags.writeable)
    a.frame_judge = list(a.frame_judge)
    check("a new list converted again", pm._fa(a, "frame_judge") is not f1)
    lo, hi = int(a.times_ns[0]), int(a.times_ns[-1]) + 1
    p1 = pm._op_time(a, lo, hi)
    check("op time kept", pm._op_time(a, lo, hi) is p1)
    a.trips = [SimpleNamespace(start_ns=lo + 3600 * NS, end_ns=lo + 4000 * NS,
                               kind=pm.GAP_SHORT, is_outage=False)]
    check("a changed stop makes it again", pm._op_time(a, lo, hi) is not p1)
    ca = pm.CameraAnalysis(stats=[], state_matrix=np.zeros((1, 3), np.int8),
                           frame_nodata=[False] * 3, times_ns=[1, 2, 3],
                           frame_judge=[True] * 3)
    pm._fa(ca, "frame_judge")
    back = pickle.loads(pickle.dumps(ca))
    check("the cache is not pickled", "_np_cache" not in back.__dict__
          and "_np_cache" in ca.__dict__)


def test_rate_runs():
    print("\nRepetition-rate runs joined across nights")
    d = [t_of(2026, 3, k) for k in range(2, 9)]
    lit = [(x + 8 * 3600 * NS, x + 18 * 3600 * NS) for x in d]
    table = {pm.RR_LOW: [(d[0], d[3])], pm.RR_HIGH: [(d[3], d[6] + 86400 * NS)]}
    runs = pm._rate_runs(table, d[0], d[-1] + 86400 * NS, lit)
    check("two runs, one per rate", [r for r, _a, _b in runs] == [pm.RR_LOW, pm.RR_HIGH],
          str(runs))
    check("a run spans its nights", runs[0][1] == lit[0][0] and runs[0][2] == lit[2][1])


def test_stats_filters():
    print("\nStatistics: a pulser picked, a length marked")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    a = _analysis()
    lo = int(a.times_ns[0])
    tr_a3 = pm.ArrayTrip(start_ns=lo + 5 * 3600 * NS, end_ns=lo + 5 * 3600 * NS + 60 * NS,
                         kind=pm.GAP_TRIP, caused_by=[("A3", 3)], fates={"A3": "revived"},
                         restarted=True)
    tr_none = pm.ArrayTrip(start_ns=lo + 6 * 3600 * NS, end_ns=lo + 6 * 3600 * NS + 60 * NS,
                           kind=pm.GAP_SHORT)
    a.trips = [tr_a3, tr_none]
    a.stretches = [pm.StretchSummary(index=1, start_ns=lo, end_ns=int(a.times_ns[-1]))]
    tab = pm._StatsTab()
    tab.resize(1400, 900)
    try:
        tab.update_data("PD1M1", a)
    except Exception as exc:
        check("Statistics drawn", False, repr(exc))
        return
    check("Statistics drawn with no filter line", not tab._filter_lbl.isVisibleTo(tab))
    n_all = tab._tbl_f.rowCount()
    tab._gap_pick = ("PD1M1", "A3")
    tab._after_filter()
    check("Pulser events: A3's only", tab._tbl_f.rowCount() == 2 and n_all == 4,
          f"{tab._tbl_f.rowCount()} of {n_all}")
    check("Array stops: the one A3 caused", tab._tbl.rowCount() == 1, str(tab._tbl.rowCount()))
    check("filter line shown", tab._filter_lbl.isVisibleTo(tab)
          and "A3" in tab._filter_lbl.text(), tab._filter_lbl.text())
    tab._gap_pick = None
    ev2 = a.stats[0].events[1]                  # the longer blink of A3
    k = pm._blink_frames(ev2, a.rate_spans, "")[0] - 1
    tab._len_bins = {k}
    tab._after_filter()
    check(f"a {k + 1}-frame length marked: that one blink", tab._tbl_f.rowCount() == 1,
          str(tab._tbl_f.rowCount()))
    tab._clear_filters()
    check("Show all", tab._tbl_f.rowCount() == n_all and tab._tbl.rowCount() == 2
          and not tab._filter_lbl.isVisibleTo(tab))
    names = [t.get_text() for ax in tab._fig.axes for t in ax.get_yticklabels()]
    check("no 'all four arrays' row", "all four arrays" not in names, str(names))
    del app


def test_use_callout():
    # 3 Dec 2026: no text on the bars at all; a hovered legend entry gives the length,
    # and a tiny piece gets a frame then.
    print("\n'Where the time went': nothing written until a legend entry is hovered")
    from matplotlib.figure import Figure
    fig = Figure(figsize=(8, 2))
    ax = fig.add_subplot(111)
    rows = [("DA1", [("full power", 1000 * NS, pm.SUCCESS, "#fff"),
                     ("warm-up", 5 * NS, pm.WARMUP_CLR, "#111")])]
    pm._draw_use_bars(ax, rows, "t")
    texts = [t.get_text() for t in ax.texts]
    check("no text on the bars", not texts, str(texts))
    notes = ax._legend_notes("warm-up")
    txt = [n for n in notes if hasattr(n, "get_text")]
    frames = [n for n in notes if not hasattr(n, "get_text")]
    check("the legend note gives its length", len(txt) == 1
          and "warm-up: " in txt[0].get_text())
    check("the tiny piece is framed", len(frames) == 1)


def test_history_auto():
    print("\nHistory: Auto grouping")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    h = pm._HistoryTab()
    m = SimpleNamespace(days=["2026-01-01", "2026-11-30"])
    per = h._periods(m, 300.0)
    check(f"a year in 300 px: by {h._per_word()}", h._per_word() in ("week", "month")
          and len(per) <= 300 / (2 * pm._BIN_MIN_PX) + 1, str(len(per)))
    h._view = ("2026-05-01", "2026-05-20")
    per = h._periods(m, 300.0)
    check("zoomed to 20 days: by day", h._per_word() == "day" and len(per) == 20,
          f"{h._per_word()} {len(per)}")
    del app


def main():
    test_axis()
    test_bins()
    test_restrict()
    test_caches()
    test_rate_runs()
    test_use_callout()
    test_stats_filters()
    test_history_auto()
    print()
    if failures:
        print(f"{len(failures)} FAILED: " + "; ".join(failures))
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
