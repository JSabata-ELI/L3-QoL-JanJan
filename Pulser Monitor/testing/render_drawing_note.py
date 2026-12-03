"""Render the 'Drawing …' note shown over the tabs while a long window's page is drawn,
and check the hook: steps reach the note, the note goes away, nested pages do not stack.

    python testing/render_drawing_note.py

Real Windows fonts (QT_QPA_PLATFORM=windows), but no window is shown: the note is grabbed
off screen, so nothing takes the keyboard focus. Picture: testing/gui_out/drawing_note.png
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
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

failures = []


def check(label, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' - ' + detail) if detail else ''}")
    if not cond:
        failures.append(label)


def main():
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(1200, 700)
    note = pm._DrawingNote(host)
    note.show_step("Drawing Statistics — DA1", "table: pulser events, 14 000 of 52 311",
                   0.89, 37)
    img = note.grab()
    path = OUT / "drawing_note.png"
    img.save(str(path))
    check("note rendered", path.exists() and img.width() > 300, str(img.size()))
    note.show_step("Drawing Run Graph — DA1", "", None, 4)
    check("no bar when the page has no steps", not note._bar.isVisibleTo(note))
    note.grab().save(str(OUT / "drawing_note_nobar.png"))

    # The hook on the real window: a year shows the note at once, steps reach it.
    from datetime import datetime
    w = pm.PulserMonitorWidget()
    tz = pm.TZ_PRAGUE
    w._scan_start_dt = datetime(2026, 1, 1, 7, tzinfo=tz)
    w._scan_end_dt = datetime(2026, 11, 30, 21, tzinfo=tz)
    seen = []
    with w._drawing("Drawing Statistics — DA1"):
        pm._draw_step("graph: blinks over time", 0.44)
        seen.append(w._draw_note._step.text())
        with w._drawing("inner page"):
            pm._draw_step("rendering the graphs", 0.62)
            seen.append(w._draw_note._title.text())
    check("step text reaches the note", seen and seen[0].startswith("graph: blinks over time"),
          str(seen))
    check("a page drawn inside another keeps the outer title",
          len(seen) > 1 and seen[1] == "Drawing Statistics — DA1", str(seen))
    check("note hidden and hook cleared afterwards",
          not w._draw_note.isVisibleTo(w._tabs) and pm._DRAW_PROGRESS[0] is None)
    check("wait cursor given back", QApplication.overrideCursor() is None)
    w.deleteLater()
    print(f"picture: {path}")
    print("ALL PASS" if not failures else f"FAILED: {failures}")


if __name__ == "__main__":
    main()
