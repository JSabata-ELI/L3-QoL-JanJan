"""Image Finder: a click on a camera in the picked-cameras list marks that camera.

The list under the Cameras button (Cam # / Camera). A real mouse click on a row
must mark every frame the camera has on the wall on screen — the Day by day wall
included — and a second click takes them back off. Two cameras clicked one after
the other are both marked.

Offscreen, frames in a temp folder, no share and no archiver:

    python testing/test_sel_table_marks_camera.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder
from test_finder_2026_11_03 import (build_archive, make_finder, results_for,
                                    wait_loaded)

if str(B.HERE) not in sys.path:
    sys.path.insert(0, str(B.HERE))

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def click_row(app, w, row: int):
    """A real left click in the middle of the row's Camera cell."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    t = w._sel_table
    rect = t.visualRect(t.model().index(row, 1))
    QTest.mouseClick(t.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, rect.center())
    # Past the double-click interval, so the next click is a click of its own.
    QTest.qWait(app.styleHints().mouseDoubleClickInterval() + 50)
    app.processEvents()


def row_of(w, folder: str) -> int:
    for r in range(w._sel_table.rowCount()):
        if w._sel_table_name(r) == folder:
            return r
    return -1


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = Path(tempfile.mkdtemp(prefix="if_seltab_"))
    try:
        cells = build_archive(tmp / "a")
        w = make_finder(m)
        w.show()            # offscreen platform: nothing reaches the screen
        folders = sorted({c["folder"] for c in cells})
        w._cams = [{"name": f, "num": m.extract_folder_number(f),
                    "label": m.extract_display_label(f), "checked": True, "qty": 1}
                   for f in folders]
        w._refresh_selected_table()
        w.fill_wall(results_for(cells))
        wait_loaded(app, w, [c["path"] for c in cells])

        dw = w._day_wall
        day_idx = next(i for i, x in w._wall_pages.items() if x is dw)
        w._view_tabs.setCurrentIndex(day_idx)
        app.processEvents()
        print("\n=== Day by day ===")
        check("the Day by day wall is the one the panel talks to", w._wall is dw)

        fa, fb = folders
        pa = {c["path"] for c in cells if c["folder"] == fa}
        pb = {c["path"] for c in cells if c["folder"] == fb}
        sel = w._wall_shared.sel

        click_row(app, w, row_of(w, fa))
        check("click on camera A marks all its frames", set(sel) == pa,
              f"{len(sel)} marked, want {len(pa)}")
        click_row(app, w, row_of(w, fb))
        check("click on camera B adds its frames", set(sel) == pa | pb,
              f"{len(sel)} marked")
        click_row(app, w, row_of(w, fa))
        check("second click on A takes A back off", set(sel) == pb,
              f"{len(sel)} marked")
        check("the panel counts what is marked",
              w._sel_wall_lbl.text() == f"{len(pb)} frames selected",
              w._sel_wall_lbl.text())
        check("the table row of a marked camera is highlighted, the other not",
              row_of(w, fb) in w._marked_table_rows()
              and row_of(w, fa) not in w._marked_table_rows(),
              str(w._marked_table_rows()))

        print("\n=== on the camera's own tab ===")
        sel.clear()
        w._on_wall_selection_changed()
        cam_idx = next(i for i, x in w._wall_pages.items()
                       if x is not dw and x.cells()[0]["cam_folder"] == fa)
        w._view_tabs.setCurrentIndex(cam_idx)
        app.processEvents()
        click_row(app, w, row_of(w, fa))
        check("click marks the camera on its own tab too", set(sel) == pa,
              f"{len(sel)} marked")
        w.close()
        w.deleteLater()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
