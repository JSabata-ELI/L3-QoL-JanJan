"""Shot Finder: the shot histogram under the picture.

1. The counting itself: bars on multiples of the bar width, and the per-unit list
   (10 = 9.5 … 10.5, empty units listed as 0).
2. The real tab with two fake day rows: tick "Shot histogram", pick one day, then
   both — the list and the total follow the selection. A screenshot is written to
   testing/sf_histogram.png. The window is shown off-screen and never takes focus.
3. Hover over a bar lights it and writes its count; a click opens the list of that
   bar's shots, and a row of it shows only that shot's image in the preview (no
   day window) without touching the results selection. Screenshots sf_histogram_hover.png and
   sf_histogram_popup.png.

Run:  python testing/test_sf_histogram.py
"""
import os
import sys
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import tempfile                                      # noqa: E402

from PySide6.QtWidgets import QApplication          # noqa: E402

import sf_t                                          # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = []


def check(what, got, want):
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {what}: {got!r}" + ("" if ok else f" (want {want!r})"))
    if not ok:
        fails.append(what)


# ── 1. counting ───────────────────────────────────────────────────────────
lefts, counts = sf_t._hist_counts([10.0, 10.1, 10.2, 10.39, 11.0], 0.2)
check("bars 0.2 edges", lefts, [10.0, 10.2, 10.4, 10.6, 10.8, 11.0])
check("bars 0.2 counts", counts, [2, 2, 0, 0, 0, 1])
check("bars 1 J", sf_t._hist_counts([9.99, 10.0, 10.99], 1.0), ([9.0, 10.0], [1, 2]))
check("bars empty", sf_t._hist_counts([], 0.5), ([], []))
check("whole units",
      sf_t._whole_unit_counts([9.5, 10.49, 10.5, 12.2, 11.6]),
      [(10, 2), (11, 1), (12, 2)])
check("whole units gap",
      sf_t._whole_unit_counts([10.0, 13.0]),
      [(10, 1), (11, 0), (12, 0), (13, 1)])
check("whole units empty", sf_t._whole_unit_counts([]), [])

# ── 2. in the tab ─────────────────────────────────────────────────────────
# The state file goes to a temp folder: the test must not tick the operator's box.
sf_t.ShotFinderWidget._UI_STATE_PATH = Path(tempfile.mkdtemp()) / "state.json"

app = QApplication([])
app.setStyle("Fusion")
w = sf_t.ShotFinderWidget()
w.setAttribute(sf_t.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
w.setWindowFlags(sf_t.Qt.WindowType.Tool
                 | sf_t.Qt.WindowType.WindowDoesNotAcceptFocus)
w.resize(1400, 820)
w.move(-3000, 0)
w.show()
app.processEvents()

check("histogram hidden at start", w._shot_hist.isVisible(), False)
w._cb_hist.setChecked(True)
app.processEvents()
check("histogram shown when ticked", w._shot_hist.isVisible(), True)


def _rows(vals):
    return [{"_ns": 1_700_000_000_000_000_000 + i, "sbw4": str(v)}
            for i, v in enumerate(vals)]


crit = [{"col": "sbw4", "target_csv": 12.5, "lo_ui": 10.0, "hi_ui": 15.0}]
d1 = sf_t._DayResult(date(2026, 10, 27), None, "sbw4", 12.5, 0.0, 12.5, None,
                     rows_in_tol=_rows([10.1, 10.3, 11.0, 11.2, 11.4, 14.9]),
                     criteria_csv=crit, status="data")
d2 = sf_t._DayResult(date(2026, 10, 28), None, "sbw4", 12.5, 0.0, 12.5, None,
                     rows_in_tol=_rows([12.0, 12.1]),
                     criteria_csv=crit, status="data")
w._cam_results[w._current_cam_key()].extend([d1, d2])
t = w._table
t.setRowCount(2)
t.selectRow(0)
app.processEvents()
lst = w._shot_hist._list


def _list():
    return [(lst.item(i, 0).text(), lst.item(i, 1).text())
            for i in range(lst.rowCount())]


unit = w._col_unit("sbw4")
u = f" {unit}" if unit and unit != "—" else ""
check("one day", _list(),
      [(f"10{u}", "2"), (f"11{u}", "3"), (f"12{u}", "0"), (f"13{u}", "0"),
       (f"14{u}", "0"), (f"15{u}", "1"), ("Total", "6")])

t.selectAll()
app.processEvents()
check("two days total", _list()[-1], ("Total", "8"))
check("two days 12", _list()[2], (f"12{u}", "2"))

check("bar widths", [w._hist_bin_cb.itemData(i) for i in range(w._hist_bin_cb.count())],
      [0.05, 0.1, 0.2, 0.5, 1.0])
w._hist_bin_cb.setCurrentIndex(4)          # 1 J bars
app.processEvents()
for _ in range(5):
    app.processEvents()
w._shot_hist._canvas.draw()
out = HERE / "sf_histogram.png"
w.grab().save(str(out))
print(f"screenshot: {out}")

# ── 3. hover and click on a bar ───────────────────────────────────────────
from matplotlib.backend_bases import MouseEvent      # noqa: E402

hist = w._shot_hist
canvas = hist._canvas
canvas.draw()


def _mouse(name, xdata, button=None):
    x, y = hist._ax.transData.transform((xdata, 0.5))
    ev = MouseEvent(name, canvas, x, y, button=button)
    canvas.callbacks.process(name, ev)
    return ev


_mouse("motion_notify_event", 11.5)                  # 1 J bars: the 11 bar
check("hover lights one bar", (hist._hot, hist._hot_rect.get_visible(),
                                hist._hot_rect.get_x()),
      (hist._lefts.index(11.0), True, 11.0))
check("hover text", hist._hot_text.get_text().split("  (")[0], f"11 … 12{u}: 3 shots")
_mouse("motion_notify_event", 13.5)                  # an empty bar: nothing lit
check("empty bar not lit", hist._hot, -1)
check("text gone", hist._hot_text, None)
_mouse("motion_notify_event", 11.5)
canvas.callbacks.process("axes_leave_event", None)
check("leave clears", (hist._hot, hist._hot_text), (-1, None))

# The pop-up shown without taking focus, off to the side.
w._bin_window = w._build_bin_window()
w._bin_window.setAttribute(sf_t.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
w._bin_window.setWindowFlag(sf_t.Qt.WindowType.WindowDoesNotAcceptFocus, True)
w._bin_window.raise_ = lambda: None
w._place_bin_window = lambda: (w._bin_window.resize(340, 260),
                               w._bin_window.move(-3000, 900))

got = []
hist.bin_clicked.connect(lambda lo, hi, s: got.append((lo, hi, len(s))))
_mouse("button_press_event", 11.5, button=1)
app.processEvents()
check("click hands on the bar", got, [(11.0, 12.0, 3)])
check("pop-up rows", w._bin_table.rowCount(), 3)
check("pop-up title", w._bin_window.windowTitle(), f"11 … 12{u} — 3 shots")
check("pop-up values", [w._bin_table.item(i, 2).text() for i in range(3)],
      ["11", "11.2", "11.4"])

shown = []
w._show_day_panel = lambda dr: shown.append(("day", dr.day))
w._select_day_shot_by_ns = lambda ns: shown.append(("ns", ns))
looked = []
w._find_image_for_shot = (lambda dr, cam, dt, ns, cache, *a:
                          looked.append((dr.day, cam, ns)))
main_sel = sorted(set(i.row() for i in t.selectedIndexes()))
# A row with pictures: only its image is looked for, the day is NOT opened.
d1.status, d1.hour_folder, d1.cam = "ok", Path(tempfile.mkdtemp()), "CAM1"
w._bin_table.selectRow(1)
app.processEvents()
w._preview_pool.waitForDone(3000)
app.processEvents()
check("row opens no day", shown, [])
check("row looks for its image", looked,
      [(date(2026, 10, 27), "CAM1", 1_700_000_000_000_000_003)])
d1.status, d1.hour_folder, d1.cam = "data", None, None
check("main selection untouched",
      sorted(set(i.row() for i in t.selectedIndexes())), main_sel)
check("pop-up still up", w._bin_window.isVisible(), True)

sf_t.ShotFinderWidget._place_bin_window(w)          # the real placement
check("pop-up on the screen, left half",
      (lambda a, g: (g.left() >= a.left(), g.bottom() + 40 <= a.bottom(),
                     g.center().x() < a.center().x()))(
          w.window().screen().availableGeometry(), w._bin_window.geometry()),
      (True, True, True))
w._bin_window.move(-3000, 900)

w._cb_hist_log.setChecked(True)            # log axis: same bars, decades
app.processEvents()
canvas.draw()
check("log axis", (hist._ax.get_yscale(), hist._ax.get_ylim()[0]), ("log", 0.5))
check("log keeps the counts", len(hist._count_arts), sum(1 for b in hist._bins if b))
hist.grab().save(str(HERE / "sf_histogram_log.png"))
w._cb_hist_log.setChecked(False)
app.processEvents()
check("plain axis again", hist._ax.get_yscale(), "linear")

hist._set_hot(hist._lefts.index(12.0))
canvas.draw()
out2 = HERE / "sf_histogram_hover.png"
hist.grab().save(str(out2))
w._bin_window.grab().save(str(HERE / "sf_histogram_popup.png"))
print(f"screenshots: {out2}, sf_histogram_popup.png")

w._hist_bin_cb.setCurrentIndex(0)                    # new bars: the list goes
app.processEvents()
check("bar width change closes pop-up", w._bin_window.isVisible(), False)

t.clearSelection()
app.processEvents()
check("nothing picked", lst.rowCount(), 0)

w._cb_hist.setChecked(False)
app.processEvents()
check("hidden when unticked", w._shot_hist.isVisible(), False)
w.close()

print("PASS" if not fails else f"FAIL: {fails}")
sys.exit(0 if not fails else 1)
