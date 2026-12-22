"""Check the 'Drawing …' note shown while a long window's page is drawn: it goes into the
sidebar's status line and progress bar (under Scan), not over the graphs; steps reach
it, nested pages do not stack, and the line and bar get back what they showed before.

    python testing/render_drawing_note.py

Real Windows fonts (QT_QPA_PLATFORM=windows), but no window is shown: the sidebar is
grabbed off screen, so nothing takes the keyboard focus.
Picture: testing/gui_out/drawing_note.png
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

failures = []


def check(label, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' - ' + detail) if detail else ''}")
    if not cond:
        failures.append(label)


def main():
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    from datetime import datetime
    w = pm.PulserMonitorWidget()
    w.resize(1500, 900)
    tz = pm.TZ_PRAGUE
    w._scan_start_dt = datetime(2026, 1, 1, 7, tzinfo=tz)
    w._scan_end_dt = datetime(2026, 11, 30, 21, tzinfo=tz)
    lbl, bar = w._status_lbl, w._prog
    lbl.setText("Done: 22 tabs")
    before = (lbl.text(), bar.isVisibleTo(w))
    seen = []
    path = OUT / "drawing_note.png"
    with w._drawing("Drawing Rates & trends — ALL (preparing the tabs: 14 of 22)"):
        pm._draw_step("graph: blinks over time", 0.44)
        seen.append(lbl.text())
        check("bar shown with the step's share", bar.isVisibleTo(w) and bar.value() == 44,
              f"{bar.value()}")
        app.processEvents()      # lay the taller status line out before the grab
        top = lbl.mapTo(w, lbl.rect().topLeft())
        img = w.grab()
        img.copy(0, max(0, top.y() - 260), max(420, top.x() + lbl.width() + 20),
                 360).save(str(path))
        with w._drawing("inner page"):
            pm._draw_step("rendering the graphs", 0.62)
            seen.append(lbl.text())
    check("title and step reach the sidebar line",
          seen and seen[0].startswith("Drawing Rates & trends — ALL")
          and "graph: blinks over time" in seen[0], repr(seen[:1]))
    check("a page drawn inside another keeps the outer title",
          len(seen) > 1 and seen[1].startswith("Drawing Rates & trends"), repr(seen[1:]))
    check("no floating box over the tabs",
          not any(c.objectName() == "drawingNote" for c in w._tabs.findChildren(pm.QFrame)))
    check("line and bar get back what they showed",
          (lbl.text(), bar.isVisibleTo(w)) == before, repr((lbl.text(), bar.isVisibleTo(w))))
    check("hook cleared afterwards", pm._DRAW_PROGRESS[0] is None)
    check("wait cursor given back", QApplication.overrideCursor() is None)

    # 8 Dec 2026: Stop is usable while a page is drawn, then put back as it was.
    stop = w._btn_stop
    check("Stop disabled before (no scan)", not stop.isEnabled())
    with w._drawing("Drawing Statistics — DA1"):
        pm._draw_step("graph: stops", 0.3)
        check("Stop enabled while drawing", stop.isEnabled())
        check("hint in the line", "Stop: stop drawing" in lbl.text(), repr(lbl.text()))
    check("Stop disabled again", not stop.isEnabled())
    # A newer status written during the drawing stays.
    lbl.setText("Done: 22 tabs")
    with w._drawing("Drawing Statistics — DA2"):
        pm._draw_step("graph: stops", 0.3)
        lbl.setText("History saved")
    check("newer status kept", lbl.text() == "History saved", repr(lbl.text()))
    # Stop pressed: the drawing ends at the next step, the rest of the turn is skipped.
    old = pm._stop_pressed
    pm._stop_pressed = lambda _b: True
    reached = []
    try:
        w._prebuild = [("x", "y")]
        with w._drawing("Drawing Statistics — DA3"):
            pm._draw_step("graph: stops", 0.3)
            reached.append("after")
    finally:
        pm._stop_pressed = old
    check("drawing stopped at the step", reached == [], repr(reached))
    check("rest of the turn skipped", getattr(w, "_draw_cancel", False) is True)
    check("pages queued ahead dropped", w._prebuild == [])
    app.processEvents()
    check("flag clears on the next turn", getattr(w, "_draw_cancel", False) is False)
    check("hook cleared after a stop", pm._DRAW_PROGRESS[0] is None)
    check("wait cursor given back after a stop", QApplication.overrideCursor() is None)

    # The red "not used" beside "Newer reference from its date".
    a = pm.CameraAnalysis.__new__(pm.CameraAnalysis)
    a.ref_warning = "reference of 2026-12-01 not used — the boxes were redrawn"
    w._analysis_by_camera = {"PD2M1": a}
    w._update_ref_mark()
    check("mark shown", w._ref_mark.isVisibleTo(w))
    check("hover names the array", "DA2" in w._ref_mark.toolTip(), w._ref_mark.toolTip())
    app.processEvents()
    chk = w._ref_period_chk
    top = chk.mapTo(w, chk.rect().topLeft())
    p2 = OUT / "ref_mark.png"
    w.grab().copy(0, max(0, top.y() - 60), max(420, top.x() + 420), 120).save(str(p2))
    gap = w._ref_mark.mapTo(w, w._ref_mark.rect().topLeft()).x() - (top.x() + chk.width())
    check("mark sits right next to the tick box", 0 <= gap <= 12, f"gap {gap} px")
    check("tooltip dates come from the file", "1.12.2026" in chk.toolTip(), chk.toolTip())
    w._ref_period_chk.setChecked(False)
    w._update_ref_mark()
    check("no mark with the tick box off", not w._ref_mark.isVisibleTo(w))
    w.deleteLater()
    print(f"picture: {path}")
    print(f"picture: {p2}")
    print("ALL PASS" if not failures else f"FAILED: {failures}")


if __name__ == "__main__":
    main()
