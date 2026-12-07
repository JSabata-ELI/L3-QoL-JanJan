"""Shot Finder: right-button zoom in the day window's curve, as in CSS Logger.

1. A right drag narrows the time axis to the dragged stretch; the time labels
   follow (minutes instead of fixed hours).
2. A right click that does not move steps back out one zoom.
3. A left click still picks the nearest shot.
4. Drawing another day starts unzoomed.
5. The toolbar's checked mode (Pan / Zoom) has a light-blue background.

Run:  python testing/test_day_graph_zoom.py   (off-screen, no window, no focus)
"""
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtWidgets import QApplication          # noqa: E402

import sf_t                                          # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = []


def check(what, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {what}" + (f": {detail}" if detail else ""))
    if not ok:
        fails.append(what)


sf_t.ShotFinderWidget._UI_STATE_PATH = Path(tempfile.mkdtemp()) / "state.json"
app = QApplication([])
w = sf_t.ShotFinderWidget()
w.resize(1200, 700)

# A day of samples, one every 10 minutes from 06:00 to 20:00, and three shots.
day = date(2026, 10, 26)
t0 = int(sf_t.datetime(2026, 10, 26, 6, 0, tzinfo=sf_t.PRAGUE).timestamp()) * 10**9
samples = [{"_ns": t0 + i * 600 * 10**9, "sbw4": str(5.0 + (i % 10))}
           for i in range(85)]
shots = [{"_ns": t0 + k * 3600 * 10**9, "sbw4": "12.0"} for k in (3, 4, 5)]
crit = [{"col": "sbw4", "target_csv": 12.5, "lo_ui": 10.0, "hi_ui": 15.0}]
dr = sf_t._DayResult(day, None, "sbw4", 12.5, 0.0, 12.5, None,
                     rows_in_tol=shots, criteria_csv=crit, status="data")
dr.per_col = {"sbw4": samples}

w._day_rows = list(shots)
w._draw_day_graph(dr)
ax, canvas = w._day_ax, w._day_canvas
canvas.resize(900, 400)
canvas.draw()
full = ax.get_xlim()

from matplotlib.backend_bases import MouseEvent      # noqa: E402


def mouse(name, xdata, button):
    x, y = ax.transData.transform((xdata, sum(ax.get_ylim()) / 2))
    ev = MouseEvent(name, canvas, x, y, button=button)
    canvas.callbacks.process(name, ev)


# 1. Right drag from 09:00 to 10:00.
import matplotlib.dates as mdates                     # noqa: E402
x9 = mdates.date2num(sf_t._ns_to_prague(t0 + 3 * 3600 * 10**9))
x10 = mdates.date2num(sf_t._ns_to_prague(t0 + 4 * 3600 * 10**9))
check("zoom band exists", w._day_zoom_span is not None)
mouse("button_press_event", x9, 3)
mouse("motion_notify_event", x10, 3)
mouse("button_release_event", x10, 3)
lo, hi = ax.get_xlim()
check("right drag zooms", abs(lo - x9) < 1e-6 and abs(hi - x10) < 1e-6,
      f"{lo:.5f}..{hi:.5f}")
canvas.draw()
labels = [t.get_text() for t in ax.get_xticklabels() if t.get_text()]
check("labels inside the zoom", len(labels) >= 3, repr(labels))

# 2. Right click without moving: back out.
mid = (lo + hi) / 2
mouse("button_press_event", mid, 3)
mouse("button_release_event", mid, 3)
back = ax.get_xlim()
check("right click steps out", abs(back[0] - full[0]) < 1e-6
      and abs(back[1] - full[1]) < 1e-6, f"{back}")

# 3. Left click picks the nearest shot.
picked = []
w._select_day_shot_by_ns = lambda ns: picked.append(ns)
mouse("button_press_event", x10, 1)
check("left click picks a shot", len(picked) == 1
      and abs(picked[0] - (t0 + 4 * 3600 * 10**9)) < 60 * 10**9)

# 4. Another day starts unzoomed.
mouse("button_press_event", x9, 3)
mouse("motion_notify_event", x10, 3)
mouse("button_release_event", x10, 3)
w._draw_day_graph(dr)
canvas.draw()
check("new drawing empties the zoom stack", w._day_xlim_stack == [])
check("new drawing shows the whole day",
      abs(ax.get_xlim()[1] - ax.get_xlim()[0] - (full[1] - full[0])) < 1e-6)

# 5. The checked toolbar button is marked.
qss = w._day_toolbar.styleSheet()
check("checked button has a background", "QToolButton:checked" in qss
      and "#bbd4f8" in qss)

print("PASS" if not fails else f"FAIL: {fails}")
sys.exit(0 if not fails else 1)
