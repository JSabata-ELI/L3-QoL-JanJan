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
check("bin marked", rt._depth_bins == {k}, rt._depth_bins)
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
check("second click unmarks", rt._depth_bins == set(), rt._depth_bins)
check("ranking back", not rt._tbl.isHidden() and rt._btbl.isHidden())
rt.stop_background()

print("")
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
