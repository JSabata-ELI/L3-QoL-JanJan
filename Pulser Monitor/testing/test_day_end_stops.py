"""End-of-day stops and the depth graph's marked bins (30 Nov 2026).

  - a stop with no pulser to blame after which the array was not at full power again that
    day is the end-of-day switch-off: listed, never counted; a stop a pulser caused is
    counted even at the end of the day; a short stop at noon is counted;
  - History reads the saved flag, and guesses it for stops saved without one;
  - Rates & trends: "How deep the blinks went" has a log scale switch; a click on a bin
    marks it and lists its blinks in the table instead of the ranking, a second click
    unmarks it; a row of that list shows the blink's images in place of the day-by-day map.

No archiver, no share, nothing on screen. Run from the program folder:
    python testing/test_day_end_stops.py
"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_dayend_")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + str(detail)) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


def ns(day: int, h: int, m: int = 0) -> int:
    return int(datetime(2026, 11, day, h, m).astimezone().timestamp() * pm._NS_PER_S)


# ── which stops are the end-of-day switch-off ──────────────────────────────────
print("\nEnd-of-day stops")
noon = pm.ArrayTrip(start_ns=ns(20, 12), end_ns=ns(20, 12, 5), kind=pm.GAP_SHORT)
check("short stop at noon is counted", not noon.is_day_end)
off = pm.ArrayTrip(start_ns=ns(20, 17), end_ns=ns(20, 21), kind=pm.GAP_LONG, back=False)
check("not back that day: end of day", off.is_day_end)
night = pm.ArrayTrip(start_ns=ns(20, 17), end_ns=ns(21, 7, 30), kind=pm.GAP_LONG)
check("back only next morning: end of day", night.is_day_end)
lunch = pm.ArrayTrip(start_ns=ns(20, 11, 30), end_ns=ns(20, 13), kind=pm.GAP_LONG)
check("long stop back the same day is counted", not lunch.is_day_end)
tripped = pm.ArrayTrip(start_ns=ns(20, 20, 50), end_ns=ns(20, 21), kind=pm.GAP_TRIP,
                       back=False, caused_by=[("C4", 5)])
check("a pulser's trip at the end of the day is counted", not tripped.is_day_end)
later = pm.ArrayTrip(start_ns=ns(20, 20, 55), end_ns=ns(20, 21), kind=pm.GAP_SHORT,
                     back=False)
later.back_after_ns = ns(20, 21, 2)
check("back after the scanned time, same day: counted", not later.is_day_end)
trips = [noon, off, tripped]
check("counted stops leave out only the switch-off",
      pm._counted_stops(trips) == [noon, tripped])

# ── 17 Dec 2026: the timing change OffB → Inhibit → Normal-SS (diodes down 7–10 s after
# Inhibit, back in 2–3 min) is listed, never counted ──────────────────────────────────
print("\nTiming change stops")
t_stop = ns(20, 8, 8)
tc = pm.ArrayTrip(start_ns=t_stop, end_ns=t_stop + 170 * pm._NS_PER_S, kind=pm.GAP_SHORT)
manual = pm.ArrayTrip(start_ns=ns(20, 14, 19), end_ns=ns(20, 14, 21), kind=pm.GAP_SHORT)
tc_trip = pm.ArrayTrip(start_ns=ns(20, 15), end_ns=ns(20, 15, 3), kind=pm.GAP_TRIP,
                       caused_by=[("C4", 5)])
inh = [t_stop - 9 * pm._NS_PER_S, ns(20, 15) - 5 * pm._NS_PER_S]
pm._mark_timing_stops([tc, manual, tc_trip], inh)
check("stop 9 s after Inhibit = timing change", tc.is_timing_change)
check("stop with no Inhibit near it stays counted", not manual.is_timing_change)
check("a pulser trip after Inhibit stays a trip", not tc_trip.is_timing_change)
check("counted stops leave the timing change out",
      pm._counted_stops([tc, manual, tc_trip]) == [manual, tc_trip])
far = pm.ArrayTrip(start_ns=ns(20, 9), end_ns=ns(20, 9, 2), kind=pm.GAP_SHORT)
pm._mark_timing_stops([far], [ns(20, 9) - 5 * 60 * pm._NS_PER_S])
check("Inhibit 5 min earlier: not the timing change", not far.is_timing_change)
pm._mark_timing_stops([far], None)
check("timing not read: counted", not far.is_timing_change)


# Not a stop at all: dropped from the list (timing change; 520 A → 200 A → 520 A).
lvl = pm.ArrayTrip(start_ns=ns(20, 10), end_ns=ns(20, 10, 4), kind=pm.GAP_SHORT)
off_mid = pm.ArrayTrip(start_ns=ns(20, 11), end_ns=ns(20, 11, 3), kind=pm.GAP_SHORT)
tc2 = pm.ArrayTrip(start_ns=t_stop, end_ns=t_stop + 170 * pm._NS_PER_S, kind=pm.GAP_SHORT)
trip2 = pm.ArrayTrip(start_ns=ns(20, 12), end_ns=ns(20, 12, 2), kind=pm.GAP_TRIP,
                     caused_by=[("C4", 5)])
cp = pm.CamPower(cam="PD1M1", lit_spans=[(ns(20, 7), ns(20, 10, 30)),
                                         (ns(20, 11, 2), ns(20, 13))],
                 timing_inhibit=[t_stop - 9 * pm._NS_PER_S])
kept = pm._drop_non_stops([tc2, lvl, off_mid, trip2], cp)
check("timing change and 200 A dip dropped, the rest kept", kept == [off_mid, trip2],
      [pm._fmt_ms(t.start_ns) for t in kept])
check("no power read: nothing dropped",
      len(pm._drop_non_stops([lvl, off_mid], None)) == 2)

real_http = pm._http_json
pm._http_json = lambda path, timeout, *a, **k: [
    {"time": str(ns(20, 7, 39)), "value": "OffB"},
    {"time": str(ns(20, 8, 8)), "value": "Inhibit"},
    {"time": str(ns(20, 8, 10)), "value": "Normal-SS"},
    {"time": str(ns(20, 9)), "value": 1, "metaData": {"states": ["OffB", "Inhibit"]}},
    {"time": str(ns(20, 10)), "value": "Inhibit", "severity": {"hasValue": False}}]
try:
    got = pm.timing_inhibits(ns(20, 0), ns(21, 0))
finally:
    pm._http_json = real_http
check("Inhibit read as text and as an enum", got == [ns(20, 8, 8), ns(20, 9)], got)

# Kept on disk: the archive is asked only for what the file lacks; offline, the file answers.
print("\nTiming mode kept on disk")
t_file = Path(tempfile.mkdtemp(prefix="pm_timing_")) / "timing_mode.json"
os.environ["PULSER_MONITOR_TIMING_FILE"] = str(t_file)
asked = []


def fake_archive(path, timeout, *a, **k):
    q = dict(pm.urllib.parse.parse_qsl(path.split("?", 1)[1]))
    asked.append((int(q["start"]), int(q["end"])))
    return [{"time": str(ns(20, 8, 8)), "value": "Inhibit"},
            {"time": str(ns(21, 8, 0)), "value": "Inhibit"}]


def offline(path, timeout, *a, **k):
    raise OSError("network down")


try:
    pm._http_json = fake_archive
    got, note = pm.timing_inhibits_kept(ns(20, 0), ns(21, 0))
    check("first call: read and kept", got == [ns(20, 8, 8)] and not note and t_file.exists(),
          (got, note))
    check("back-filled from 1 Jan 2026 in the same query",
          asked and asked[0][0] <= int(pm._TIMING_KEEP_FROM.timestamp()) * pm._NS_PER_S,
          asked)
    n_asked = len(asked)
    got, note = pm.timing_inhibits_kept(ns(21, 0), ns(22, 0))
    check("a day already read: archive asked only for the last minutes",
          len(asked) <= n_asked + 1 and got == [ns(21, 8, 0)], (asked[n_asked:], got))
    pm._http_json = offline
    got, note = pm.timing_inhibits_kept(ns(20, 0), ns(21, 0))
    check("offline: answered from the file", got == [ns(20, 8, 8)], (got, note))
    t_file.write_text('{"read": [], "inhibit": []}', encoding="utf-8")
    got, note = pm.timing_inhibits_kept(ns(20, 0), ns(21, 0))
    check("offline and never read: unknown, said so", got is None and "NOT read" in note,
          (got, note))
finally:
    pm._http_json = real_http
    os.environ.pop("PULSER_MONITOR_TIMING_FILE", None)

fig = pm.Figure()
ax = fig.add_subplot(111)
pm._draw_stop_bars(ax, trips)
title = ax.get_title()
check("chart counts 2 and names the one left out",
      "(2)" in title and "left out: 1" in title, title)

# ── History: the saved flag, and the guess for older days ──────────────────────
print("\nHistory")
new = [[ns(20, 12), 300.0, "short stop", [], True, False, "3.3 Hz", False],
       [ns(20, 17), 9000.0, "long stop", [], False, False, "3.3 Hz", True]]
check("saved flag read", [pm._seg_stop_is_day_end(new, x) for x in new] == [False, True])
old = [[ns(20, 12), 300.0, "long stop", [], True, False, "3.3 Hz"],
       [ns(20, 17), 9000.0, "long stop", [], False, False, "3.3 Hz"]]
check("older day: only its last long stop",
      [pm._seg_stop_is_day_end(old, x) for x in old] == [False, True])
old_trip = [[ns(20, 17), 9000.0, "pulser trip", ["C4"], False, True, "3.3 Hz"]]
check("older day: a pulser trip stays counted",
      not pm._seg_stop_is_day_end(old_trip, old_trip[0]))

# ── Rates & trends: depth graph ────────────────────────────────────────────────
print("\nRates & trends depth graph")
rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for roi in rois:
    t, _g, c = pm._tile_floor_contrast(ref, roi.x, roi.y, roi.w, roi.h)
    roi.ref_brightness, roi.ref_contrast = t, c
rng = np.random.default_rng(7)
victim = "C4"
samples = tp.build(rois, ref, [
    (20, "ok", None), (1, "dark", [victim]), (15, "ok", None), (1, "dark", [victim]),
    (20, "ok", None), (1, "dark", [victim]), (20, "ok", None)], rng)
an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
lo, hi = int(an.times_ns[0]), int(an.times_ns[-1]) + 1
pm._RatesTab.context_fn = lambda: {tp.CAM: (rois, an, lo, hi, samples)}
pm._RR_PICK[0] = 0
rt = pm._RatesTab()
rt.resize(1500, 1000)
rt.update_data(tp.CAM, an)
# The synthetic blinks go to 0 and nothing else reads lower, so no dead level is found:
# give the pulser one, as a real period with a darker reading would.
rt._model.pout[(tp.CAM, victim)] = -0.25
rt._redraw()
check("depth graph drawn", rt._depth_ax is not None and rt._depth_info is not None)
rt._depth_log.setChecked(True)
check("log scale on the depth graph", rt._depth_ax.get_yscale() == "log")
rt._depth_log.setChecked(False)
check("log scale off again", rt._depth_ax.get_yscale() == "linear")

info = rt._depth_info
bins = info["bins"]
d0 = info["known"][0][1]
k = int(np.searchsorted(bins, d0, side="right")) - 1
x = (bins[k] + bins[k + 1]) / 2.0
click = SimpleNamespace(inaxes=rt._depth_ax, xdata=x, ydata=0.5, button=1)
rt._on_press(click)
app.processEvents()
check("bin marked", rt._marks["depth"] == {k}, rt._marks)
n_in = sum(1 for _b, d in rt._depth_info["known"]
           if bins[k] <= d < bins[k + 1] or (d == bins[-1] and k == len(bins) - 2))
check("table lists the bin's blinks", rt._btbl.rowCount() == n_in and n_in > 0,
      f"{rt._btbl.rowCount()} vs {n_in}")
check("blink list shown, ranking hidden",
      not rt._btbl.isHidden() and rt._tbl.isHidden() and not rt._bin_lbl.isHidden())
check("marked bin outlined", any(getattr(p, "get_edgecolor", None)
                                 and not p.get_fill() for p in rt._depth_ax.patches))

rt._btbl.selectRow(0)
app.processEvents()
check("row click shows the images in place of the map",
      rt._evidence is not None and rt._left_stack.currentWidget() is rt._evidence)
rt._evidence.closed.emit()
check("Close brings the map back", rt._left_stack.currentIndex() == 0)

rt._depth_ax and rt._on_press(SimpleNamespace(inaxes=rt._depth_ax, xdata=x, ydata=0.5,
                                              button=1))
app.processEvents()
check("second click unmarks", rt._marks["depth"] == set(), rt._marks)
check("ranking back", not rt._tbl.isHidden() and rt._btbl.isHidden())

# ── 9 Dec 2026: a bar of "Blinks per N shots" (over time) and an hour of "By hour of day"
# list their blinks too; a click in another graph moves the marks unless "Combine marks". ──
# The synthetic scan is a few minutes long: allow a rate from very few shots, so the
# over-time bars and the hours have a height.
pm._RATE_MIN_SHOTS = 1
rt._redraw()
n_all = len(rt._model.select(rt._flt(), rt._pick))
e = rt._ov_edges
check("over-time edges kept", e is not None and len(e) >= 2)
t_first = min(b.t for b in rt._model.select(rt._flt(), rt._pick))
kt = int(np.searchsorted(e, t_first, side="right")) - 1
xt = float((pm._ns_to_num(e[kt]) + pm._ns_to_num(e[kt + 1])) / 2.0)
n_kt = sum(1 for b in rt._model.select(rt._flt(), rt._pick) if e[kt] <= b.t < e[kt + 1])
rt._mk_combine.setChecked(False)
rt._on_press(SimpleNamespace(inaxes=rt._depth_ax, xdata=x, ydata=0.5, button=1))
app.processEvents()
rt._on_press(SimpleNamespace(inaxes=rt._ov_ax, xdata=xt, ydata=0.5, button=1))
app.processEvents()
check("time bar marked, depth mark moved away",
      rt._marks["time"] == {kt} and not rt._marks["depth"], rt._marks)
check("table lists the bar's blinks", rt._btbl.rowCount() == n_kt and n_kt > 0,
      f"{rt._btbl.rowCount()} vs {n_kt} (all {n_all})")
check("time bar outlined", any(not p.get_fill() for p in rt._ov_ax.patches))
check("heading names the bar", "marked bars" in rt._bin_lbl.text(), rt._bin_lbl.text())
rt._btbl.selectRow(0)
app.processEvents()
check("time-bar row shows the images",
      rt._evidence is not None and rt._left_stack.currentWidget() is rt._evidence)
rt._evidence.closed.emit()

h0, h1 = rt._clock_h
check("clock graph drawn", rt._clock_ax is not None and h0 <= h1, rt._clock_h)
h_first = int(rt._model.hour_of[int(np.searchsorted(
    rt._model.hour_edges, t_first, side="right")) - 1])
rt._on_press(SimpleNamespace(inaxes=rt._clock_ax, xdata=h_first + 0.5, ydata=0.5,
                             button=1))
app.processEvents()
check("hour marked, time mark moved away",
      rt._marks["clock"] == {h_first} and not rt._marks["time"], rt._marks)
check("hour lists blinks", rt._btbl.rowCount() > 0, rt._btbl.rowCount())

# Combined: the hour AND the depth bin.
rt._mk_combine.setChecked(True)
rt._on_press(SimpleNamespace(inaxes=rt._depth_ax, xdata=x, ydata=0.5, button=1))
app.processEvents()
check("combine keeps both", rt._marks["clock"] == {h_first} and rt._marks["depth"] == {k},
      rt._marks)
want = len(rt._marked_blinks(rt._model))
check("combined table = blinks meeting both", rt._btbl.rowCount() == want
      and want <= n_in, f"{rt._btbl.rowCount()} vs {want}, depth alone {n_in}")
rt._mk_combine.setChecked(False)
rt._clear_marks()
rt._redraw()
check("cleared: ranking back", not rt._tbl.isHidden() and rt._btbl.isHidden())

# ── 9 Dec 2026: "Blink count" / "Per N shots" sets the colour of the map, not only the
# numbers; a legend says what the strip left of the names is. ──
check("array legend shown", not rt._arr_legend.isHidden()
      and "array" in rt._arr_legend.text(), rt._arr_legend.text())
mesh = rt._heat_mesh
check("heat mesh kept", mesh is not None)
if mesh is not None:
    rt._hv_btns[0].click()
    app.processEvents()
    a_cnt = np.ma.filled(rt._heat_mesh.get_array(), np.nan).copy()
    clim_cnt = rt._heat_mesh.get_clim()
    rt._hv_btns[1].click()
    app.processEvents()
    a_rate = np.ma.filled(rt._heat_mesh.get_array(), np.nan).copy()
    clim_rate = rt._heat_mesh.get_clim()
    check("switch changes the colours", not np.allclose(np.nan_to_num(a_cnt),
                                                        np.nan_to_num(a_rate))
          or clim_cnt != clim_rate, f"{clim_cnt} vs {clim_rate}")
    check("count grid holds whole blinks",
          np.allclose(np.nan_to_num(a_cnt), np.round(np.nan_to_num(a_cnt))))
rt.stop_background()

print("")
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
