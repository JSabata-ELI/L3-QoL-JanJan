"""Render check: the Shot Finder's conditions table (03.11.2026).

The PV conditions are a table — tick · PV name · condition · values · ✕ — one row
per PV. Checked here, inside a panel as narrow as the real one (260 px of room in a
280 px scroll area):

  * one row per condition, the band boxes on the name's row, a Range condition
    with a long channel name included (it used to break onto a second line);
  * the name is shown whole — never cut, never elided — and a table wider than
    the panel gets a horizontal scrollbar instead;
  * the table is exactly as tall as its rows (+ the scrollbar when it has one);
  * no box cuts its text, a short value's box stays narrow (no spin arrows);
  * the amber mark on a band that lets everything through / a swapped range;
  * house look: white cells with dark ink, a heading of its own grey;
  * the wheel: an unclicked box passes the notch on to the panel behind the
    table; a clicked box under the pointer takes it;
  * ✕ removes its row, from inside its own click.

Shown as a real window off to the side, never taking the keyboard focus.

Run:  python testing/test_sf_pv_row.py [output.png]
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt      # noqa: E402
from PySide6.QtGui import QFocusEvent, QWheelEvent          # noqa: E402
from PySide6.QtWidgets import (QApplication, QScrollArea, QVBoxLayout,  # noqa: E402
                               QWidget)

import sf_t                                                  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail != "" else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


app = QApplication([])
# As the program runs: the app-wide wheel guard is on.
sf_t.install_wheel_guard(app)
app.setStyle("Fusion")
app.setStyleSheet("QWidget { background: #f3f3f3; color: #111; }"
                  "QLabel { background: transparent; }")

# The panel saves its band on every rebuild: keep the operator's own state file out.
sf_t.ShotFinderWidget._UI_STATE_PATH = (
    Path(tempfile.mkdtemp(prefix="sf_pv_row_")) / "shotfinder_ui_state.json")
w = sf_t.ShotFinderWidget()
LONG = "L3-OM1FF-PM312:EnergyLongChannelName"
# One row per band mode, a long typed-in channel name in Range mode, the ±2000 J
# case, a swapped range, an unticked row, short and very long values.
w._pv_cfg = [
    {"col": "sbw4", "target": 20.0, "tol": 2.0,    "filter": True},
    {"col": "ptm1", "target": 20.0, "tol": 2000.0, "filter": True},
    {"col": "pcm2", "mode": "pct", "target": 20.0, "pct": 5.0, "filter": True},
    {"col": LONG, "mode": "range", "lo": 22.0, "hi": 18.0, "filter": True},
    {"col": "sbw4", "mode": "above", "lo": 19.5, "filter": True},
    {"col": "ptm1", "mode": "below", "hi": 21.25, "filter": True},
    {"col": "pcm2", "target": 10.0, "tol": 0.0,    "filter": False},
    {"col": "sbw4", "mode": "range", "lo": 10.0, "hi": 15.0, "filter": True},
    {"col": "ptm1", "mode": "range", "lo": -200.0, "hi": 12345.75, "filter": True},
]
# Nine-digit values are checked on a table of their own at the end: such a row
# is wider than the panel by itself, so it cannot share the in-view check.
HUGE = {"col": "sbw4", "mode": "range", "lo": -123456789.5, "hi": 987654321.25,
        "filter": True}
w._rebuild_pv_rows()
tbl = w._pv_table_sf

# The panel: a 280 px scroll area, the table and a tall filler under it, so the
# panel has something to scroll.
panel = QScrollArea()
panel.setWidgetResizable(True)
panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
panel.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
body = QWidget()
lay = QVBoxLayout(body)
lay.setContentsMargins(2, 2, 2, 2)
tbl.setParent(None)
lay.addWidget(tbl)
filler = QWidget()
filler.setFixedHeight(1500)
lay.addWidget(filler)
panel.setWidget(body)
panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
panel.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                     | Qt.WindowType.WindowDoesNotAcceptFocus)
panel.resize(280, 460)
panel.move(-2000, 0)
panel.show()
for _ in range(8):
    app.processEvents()

out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "sf_pv_row.png"
panel.grab().save(str(out))
# And scrolled to the right end: the boxes of the long-named Range row.
tbl.horizontalScrollBar().setValue(tbl.horizontalScrollBar().maximum())
for _ in range(3):
    app.processEvents()
out_r = out.with_name(out.stem + "_scrolled.png")
panel.grab().save(str(out_r))
tbl.horizontalScrollBar().setValue(0)
app.processEvents()
print(f"screenshots: {out}  {out_r}")

print("\nOne row per condition")
check("one table row per PV", tbl.rowCount() == len(w._pv_cfg) == len(w._pv_rows),
      (tbl.rowCount(), len(w._pv_rows)))
for i, r in enumerate(w._pv_rows):
    rect = tbl.visualRect(tbl.model().index(i, sf_t._PvCondTable.COL_VALUES))
    if not r["cfg"]["filter"]:
        continue
    sb = next(r[n] for n in ("target_sb", "lo_sb", "hi_sb") if r[n].isVisibleTo(tbl))
    y = sb.mapTo(tbl.viewport(), sb.rect().center()).y()
    if not rect.top() <= y <= rect.bottom():
        check(f"row {i} boxes sit in their own row", False, (y, rect.top(), rect.bottom()))
check("every row's boxes sit in that row", not [f for f in FAILURES if "own row" in f])

print("\nNames whole, the table scrolls sideways")
fm = tbl.fontMetrics()
for i, r in enumerate(w._pv_rows):
    it = r["name_item"]
    want = w._col_short(r["col"])
    need = fm.horizontalAdvance(it.text())
    have = tbl.columnWidth(sf_t._PvCondTable.COL_NAME)
    if it.text() != want or "…" in it.text() or need + 2 * 6 > have:
        check(f"row {i} name whole", False, (it.text(), need, have))
check("every name is whole and fits its column",
      not [f for f in FAILURES if "name whole" in f])
long_row = w._pv_rows[3]
check("the long channel name is the row's name", long_row["name_item"].text() == LONG,
      long_row["name_item"].text())
check("column order: tick, PV, Condition, Values, ✕",
      (sf_t._PvCondTable.COL_TICK, sf_t._PvCondTable.COL_NAME,
       sf_t._PvCondTable.COL_MODE, sf_t._PvCondTable.COL_VALUES,
       sf_t._PvCondTable.COL_REMOVE) == (0, 1, 2, 3, 4))
# Unscrolled, in the narrow panel: the tick of every row is in view (the long
# name pushes the controls after it to the right; the table scrolls sideways).
vp_w = tbl.viewport().width()
hidden = []
for i, r in enumerate(w._pv_rows):
    for key in ("chk",):
        wdg = r[key]
        if not wdg.isVisibleTo(tbl):
            continue
        right = wdg.mapTo(tbl.viewport(), wdg.rect().topRight()).x()
        if right > vp_w:
            hidden.append((i, key, right, vp_w))
check("unscrolled: the tick of every row in view", not hidden,
      hidden or "")
hbar = tbl.horizontalScrollBar()
check("wider than the panel → a horizontal scrollbar", hbar.maximum() > 0,
      hbar.maximum())
cols_w = sum(tbl.columnWidth(c) for c in range(tbl.columnCount()))
check("the table stays inside the panel", tbl.width() <= panel.viewport().width(),
      (tbl.width(), panel.viewport().width()))
want_h = (tbl.horizontalHeader().height()
          + sum(tbl.rowHeight(i) for i in range(tbl.rowCount()))
          + 2 * tbl.frameWidth() + hbar.sizeHint().height())
check("the table is as tall as its rows + the scrollbar", tbl.height() == want_h,
      (tbl.height(), want_h))
check("and does not scroll up and down itself",
      tbl.verticalScrollBar().maximum() == 0, tbl.verticalScrollBar().maximum())

print("\nNumber boxes fit their content")
cut, wide = [], []
for r in w._pv_rows:
    for n in ("target_sb", "tol_sb", "pct_sb", "lo_sb", "hi_sb"):
        sb = r[n]
        if not sb.isVisibleTo(tbl):
            continue
        le = sb.lineEdit()
        need = le.fontMetrics().horizontalAdvance(sb.text())
        if need > le.width():
            cut.append((r["col"], n, sb.text(), le.width(), need))
        # 64 px fixed, then ~53 px with arrows, were both twice the value; a
        # short value stays within ~37 px, the bold amber look a few px more.
        limit = 43 if sb.styleSheet() == w._PV_WARN_QSS else 37
        if len(sb.text()) <= 4 and sb.width() > limit:
            wide.append((r["col"], n, sb.text(), sb.width()))
check("no box cuts its value", not cut, cut or "")
check("a short value's box stays narrow", not wide, wide or "")
for r in w._pv_rows:
    holder = r["band_w"].parentWidget()
    cell = tbl.visualRect(tbl.model().index(w._pv_rows.index(r),
                                            sf_t._PvCondTable.COL_VALUES))
    if r["band_w"].isVisibleTo(tbl) and r["band_w"].geometry().right() > holder.width():
        check(f"{r['col']} band inside its cell", False,
              (r["band_w"].geometry().right(), holder.width(), cell.width()))
check("every band fits its cell", not [f for f in FAILURES if "inside its cell" in f])

print("\nMarks")
r_wide, r_swap = w._pv_rows[1], w._pv_rows[3]
check("±2000 around 20 is marked", r_wide["tol_sb"].styleSheet() == w._PV_WARN_QSS)
check("a swapped range marks both ends",
      r_swap["lo_sb"].styleSheet() == w._PV_WARN_QSS
      and r_swap["hi_sb"].styleSheet() == w._PV_WARN_QSS)
check("an unticked row hides its condition and values",
      not w._pv_rows[6]["mode_cb"].isVisibleTo(tbl)
      and not w._pv_rows[6]["band_w"].isVisibleTo(tbl))

print("\nHouse look")
img = tbl.grab().toImage()
img.save(str(out.with_name(out.stem + "_table.png")))
# The grab is in device pixels; the positions below are in widget pixels.
_dpr = img.devicePixelRatio() or 1.0
img = img.scaled(round(img.width() / _dpr), round(img.height() / _dpr))
hdr_h = tbl.horizontalHeader().height()
fw = tbl.frameWidth()
# The unticked row's empty Values cell, and the heading above its right end.
row6 = tbl.visualRect(tbl.model().index(6, sf_t._PvCondTable.COL_VALUES))
name_x = fw + min(row6.right(), tbl.viewport().width()) - 4
cell_px = img.pixelColor(name_x, fw + hdr_h + row6.center().y())
head_px = img.pixelColor(name_x, fw + 3)
check("cells are white", cell_px.lightness() >= 250, cell_px.name())
check("the heading is its own (darker) grey",
      head_px.lightness() < cell_px.lightness() and head_px.lightness() > 200,
      head_px.name())
for i, r in enumerate(w._pv_rows):
    it = r["name_item"]
    if (it.foreground().color().name() != "#16202c"
            or it.background().color().name() != "#ffffff"):
        check(f"row {i} colours", False)
check("every name: dark ink on white, both set",
      not [f for f in FAILURES if "colours" in f])
# Every cell holder is see-through: a tick cell pixel off the box is white too.
tick_rect = tbl.visualRect(tbl.model().index(0, sf_t._PvCondTable.COL_TICK))
tick_px = img.pixelColor(fw + tick_rect.left() + 1,
                         fw + hdr_h + tick_rect.top() + 1)
chk0 = w._pv_rows[0]["chk"]
check("the tick box is whole inside its cell",
      chk0.width() >= chk0.sizeHint().width()
      and chk0.parentWidget().width() >= chk0.sizeHint().width(),
      (chk0.width(), chk0.sizeHint().width(), chk0.parentWidget().width()))
check("the tick cell is the table's white, not panel grey", tick_px.lightness() >= 250,
      tick_px.name())


def wheel(target, dy=-120):
    pos = QPointF(target.rect().center())
    ev = QWheelEvent(pos, QPointF(target.mapToGlobal(pos.toPoint())), QPoint(0, 0),
                     QPoint(0, dy), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                     False)
    QApplication.sendEvent(target, ev)
    for _ in range(3):
        app.processEvents()


print("\nWheel")
sb = w._pv_rows[0]["target_sb"]
v0 = sb.value()
panel.verticalScrollBar().setValue(0)
wheel(sb)
check("an unclicked box keeps its value", sb.value() == v0, sb.value())
check("and the panel behind the table scrolled",
      panel.verticalScrollBar().value() > 0, panel.verticalScrollBar().value())
panel.verticalScrollBar().setValue(0)
wheel(tbl.viewport())
check("a notch on the table itself scrolls the panel",
      panel.verticalScrollBar().value() > 0, panel.verticalScrollBar().value())
# Clicked and under the pointer: the window never takes the focus here, so the
# questions Qt would answer are answered for it (the box's own arming, and the
# guard's "wheelReady" that the same click would have set).
sb.hasFocus = lambda: True
sb.underMouse = lambda: True
sb.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
sb.setProperty("wheelReady", True)
wheel(sb, dy=120)
check("a clicked box under the pointer steps", sb.value() != v0, (v0, sb.value()))
sb.underMouse = lambda: False
v1 = sb.value()
wheel(sb, dy=120)
check("the pointer elsewhere: no step", sb.value() == v1, sb.value())
sb.underMouse = lambda: True
wheel(sb, dy=120)
check("back over it: it steps again (still selected)", sb.value() != v1, sb.value())
sb.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))
sb.setProperty("wheelReady", False)
sb.hasFocus = lambda: False
v2 = sb.value()
wheel(sb, dy=120)
check("clicked elsewhere: no step", sb.value() == v2, sb.value())
cb = w._pv_rows[0]["mode_cb"]
i0 = cb.currentIndex()
wheel(cb)
check("an unclicked condition box keeps its mode", cb.currentIndex() == i0,
      cb.currentIndex())

print("\nRemove")
# The ✕ removes the PV (its column), so both PCM2 rows of this test go.
n_left = sum(1 for c in w._pv_cfg if c["col"] != "pcm2")
w._pv_rows[2]["rm_btn"].click()
for _ in range(3):
    app.processEvents()
check("✕ takes its PV's rows out", tbl.rowCount() == n_left == len(w._pv_cfg),
      (tbl.rowCount(), n_left, len(w._pv_cfg)))
check("the others are still there",
      [r["col"] for r in w._pv_rows][:3] == ["sbw4", "ptm1", LONG],
      [r["col"] for r in w._pv_rows][:3])

print("\nNine-digit values")
w._pv_cfg = [dict(HUGE)]
w._rebuild_pv_rows()
for _ in range(3):
    app.processEvents()
for n in ("lo_sb", "hi_sb"):
    sb = w._pv_rows[0][n]
    le = sb.lineEdit()
    need = le.fontMetrics().horizontalAdvance(sb.text())
    check(f"{sb.text()} is not cut", need <= le.width(), (need, le.width()))

panel.hide()
print()
if FAILURES:
    print(f"{len(FAILURES)} FAILED:")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
print("PASS")
sys.exit(0)
