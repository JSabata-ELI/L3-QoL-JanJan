"""The operator's review of a year in the library (3 Dec 2026).

  - one time table under the top progress bar; the library's clock runs on through the
    analysis and the drawing of the tabs ("Left" names the step), stops after the last;
  - Day / Week / Month bars (one choice for Rates & trends and Statistics), default Day;
    a double right-click goes back to days and the whole window; a plain right-click with
    nothing zoomed does not redraw;
  - no rate written on the 0.2 / 3.3 Hz band;
  - "Blinks per pulser": "DA1 A3" and the array's colour; the day-by-day map the same;
  - "How long a blink lasted" on a log scale by default;
  - Statistics: "Blinks per array over time" (one line per array) replaced the copy of
    "Blinks per N shots";
  - Rates & trends keeps a model per repetition rate; Blink count ↔ Per N shots on the
    map only swaps the strings.

Offscreen, nothing on screen, nothing written outside a temporary folder.
Run from the program folder:  python testing/test_review_3dec.py
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as pm  # noqa: E402
from test_year_view import _analysis, t_of  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

failures = []
NS = pm._NS_PER_S
app = QApplication.instance() or QApplication([])


def check(label, ok, detail=""):
    print(("  ok    " if ok else "  FAIL  ") + label + ("" if ok else f"  — {detail}"))
    if not ok:
        failures.append(label)


def _with_rates(a):
    lo, hi = int(a.times_ns[0]), int(a.times_ns[-1]) + 1
    mid = lo + 86400 * NS
    a.rate_spans = {pm.RR_LOW: [(lo, mid)], pm.RR_HIGH: [(mid, hi)]}
    return a


def test_xzoom():
    print("\nRight button: double click = default, plain click with nothing zoomed = nothing")
    fig = Figure()
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.plot([0, 10], [0, 1])
    calls = {"change": 0, "reset": 0}
    z = pm._XZoom(canvas, lambda _l: calls.__setitem__("change", calls["change"] + 1),
                  lambda: calls.__setitem__("reset", calls["reset"] + 1))
    z.attach(ax, "k")
    z.zoom_out()
    check("right-click on the whole window: no redraw", calls["change"] == 0, str(calls))
    z.zoom_to(2, 4)
    check("zoomed", z.zoomed == (2.0, 4.0))
    ev = SimpleNamespace(inaxes=ax, button=3, xdata=3.0, x=100.0, dblclick=True)
    z._on_press(ev)
    check("double right-click: default view, the graph told", z.zoomed is None
          and calls["reset"] == 1, f"{z.zoomed} {calls}")


def test_bins():
    print("\nDay / Week / Month")
    lo, hi = t_of(2026, 1, 1, 7), t_of(2026, 11, 30, 21)
    keep = pm._BIN_I[0]
    try:
        for i, words, n_min, n_max in ((0, "day", 330, 336), (1, "week", 48, 50),
                                       (2, "month", 11, 12)):
            pm._BIN_I[0] = i
            e, w = pm._picked_bin_edges(lo, hi, 400)
            check(f"a year by {words}: {len(e) - 1} bars", w == words
                  and n_min <= len(e) - 1 <= n_max, f"{w} {len(e) - 1}")
        pm._BIN_I[0] = 2
        e, w = pm._picked_bin_edges(t_of(2026, 5, 4, 7), t_of(2026, 5, 4, 21), 600)
        check(f"one day keeps finer bars ('{w}')", w not in ("day", "week", "month"), w)
    finally:
        pm._BIN_I[0] = keep


def test_rate_strip_no_text():
    print("\nRate band: no text on it")
    fig = Figure(figsize=(8, 3))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    lo, hi = t_of(2026, 1, 1), t_of(2026, 3, 1)
    mid = t_of(2026, 2, 1)
    ax.set_xlim(float(pm._ns_to_num(lo)), float(pm._ns_to_num(hi)))
    pm._rate_strip(ax, {pm.RR_LOW: [(lo, mid)], pm.RR_HIGH: [(mid, hi)]}, lo, hi)
    check("no rate written on the band", not ax.texts, str([t.get_text() for t in ax.texts]))
    labels = [t.get_text() for t in ax.get_legend().get_texts()]
    check("the legend names both rates", f"laser at {pm.RR_LOW}" in labels
          and f"laser at {pm.RR_HIGH}" in labels, str(labels))


def test_stats_page():
    print("\nStatistics: DA names and colours, lines per array, log scale")
    a = _with_rates(_analysis())
    tab = pm._StatsTab()
    tab.resize(1500, 950)
    tab.update_data("PD1M1", a)
    check("'How long a blink lasted' on a log scale by default", tab._log_chk.isChecked())
    ax1 = next((ax for ax in tab._fig.axes if ax.get_title().startswith("Blinks per pulser")),
               None)
    names = [t.get_text() for t in ax1.get_xticklabels()] if ax1 else []
    check("pulsers named with their array", names and all(n.startswith("DA1 ") for n in names),
          str(names))
    clr = pm._cam_clr("PD1M1").lower()
    from matplotlib.colors import to_hex
    bars = [to_hex(p.get_facecolor()) for p in ax1.patches] if ax1 else []
    check("bars in the array's colour", clr in bars, str(bars[:4]))
    ot = tab._ot_ax
    check("'Blinks per array' in place of 'Blinks over time'", ot is not None
          and "Blinks per array" in ot.get_title(loc="left"),
          ot.get_title(loc="left") if ot else "None")
    lines = [ln for ln in ot.lines if ln.get_gid() == "data"] if ot else []
    check("one line, in DA1's colour", len(lines) == 1
          and to_hex(lines[0].get_color()) == clr, str(len(lines)))
    keep = pm._BIN_I[0]
    try:
        tab._on_bin(1)
        check("Week: one point per week", "per week" in tab._ot_ax.get_title(loc="left"),
              tab._ot_ax.get_title(loc="left"))
        tab._on_view_reset()
        check("double right-click: back to days", pm._bin_pick() == 0
              and "per day" in tab._ot_ax.get_title(loc="left"),
              tab._ot_ax.get_title(loc="left"))
    finally:
        pm._BIN_I[0] = keep


def test_rates_page():
    print("\nRates & trends: bars, map names, rate models kept, quick map switch")
    a = _with_rates(_analysis())
    tab = pm._RatesTab()
    tab.resize(1500, 950)
    keep = pm._BIN_I[0]
    try:
        pm._BIN_I[0] = 0
        tab.update_data("PD1M1", a)
        ov = tab._ov_ax
        check("'Blinks per N shots' by day by default", "one bar per day" in ov.get_title(),
              ov.get_title())
        tab._on_bin(2)
        check("Month picked", "one bar per month" in tab._ov_ax.get_title(),
              tab._ov_ax.get_title())
        tab._on_view_reset()
        app.processEvents()
        check("double right-click: days again", pm._bin_pick() == 0
              and tab._bin_btns[0].isChecked())
        hax = tab._heat_ax
        rows = [t.get_text() for t in hax.get_yticklabels()] if hax else []
        check("map rows named with their array", rows and all(r.startswith("DA1 ")
                                                              for r in rows), str(rows))
        m0 = tab._model
        tab._on_rr(1)
        m1 = tab._model
        tab._on_rr(0)
        check("the model of a rate is kept", tab._model is m0 and m1 is not m0)
        tab._on_rr(1)
        check("…both ways", tab._model is m1)
        tab._on_rr(0)
        calls = {"n": 0}
        orig = tab._redraw_heat
        tab._redraw_heat = lambda: calls.__setitem__("n", calls["n"] + 1)
        tab._hv_btns[1].click()
        check("Blink count → Per N shots: no redraw of the map", calls["n"] == 0
              and "number = blinks /" in tab._heat_ax.get_title(loc="left"),
              f"{calls} {tab._heat_ax.get_title(loc='left')!r}")
        tab._hv_btns[0].click()
        tab._redraw_heat = orig
        tab.warm_models()
        check("warm_models leaves the picked rate", pm._RR_PICK[0] == 0
              and tab._model is m0)
    finally:
        pm._BIN_I[0] = keep


def test_time_table():
    print("\nOne time table; the library's clock runs to the last tab")
    w = pm.PulserMonitorWidget()
    check("the report's figures are the top table", w._report_vals is w._time_vals
          and "data" in w._time_vals)
    w._set_report_busy(True, "Library: reading")
    w._report_t0 -= 29.0                     # the read took 29 s
    w._set_report_busy(False, "")
    w._total_frames = 0
    w._time_table_continue(w._report_t0, "analysing")
    check("the clock runs on after the read", w._time_timer.isActive()
          and w._time_vals["left"].text() == "analysing")
    w._scan_t0 -= 60.0                       # a minute of analysis later
    w._time_table_continue(w._scan_t0, "drawing the tabs")
    w._update_time_table()
    el = w._time_vals["elapsed"].text()
    check(f"elapsed counts from the start of the read ({el})", el.startswith("1:2")
          or el.startswith("0:01:2"), el)
    w._prebuild, w._prebuild_ticking = [], True
    w._prebuild_next()
    check("stopped after the last tab", not w._time_timer.isActive()
          and w._time_vals["left"].text() == "—")


def main():
    test_xzoom()
    test_bins()
    test_rate_strip_no_text()
    test_stats_page()
    test_rates_page()
    test_time_table()
    print()
    if failures:
        print(f"{len(failures)} FAILED: " + "; ".join(failures))
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
