"""Render check of the 14.12.2026 UI changes, with a real platform (offscreen has no fonts).

  * speed_list_14dec.png  - the Image Slider's playback speed list: % speeds, then the
                            new fixed "fr/s" speeds; every entry legible, none cut.
  * offset_wall_14dec.png - Image Finder tiles: a frame on the moment, frames taken
                            from another time ("(+42 s)", "(-3 min 10 s)"), and a tile
                            whose read failed ("could not be read yet - trying again").

Windows are shown without taking the keyboard focus.

    python testing/render_speed_and_offset_14dec.py
"""
import os
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bench_common as B                                  # noqa: E402
from test_finder_moment import load_finder                # noqa: E402
from render_day_wall import frame, ns_at                  # noqa: E402


def no_focus(w):
    from PySide6.QtCore import Qt
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)


def main() -> int:
    import importlib.util
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication, QListView
    app = QApplication.instance() or QApplication([])
    spec = importlib.util.spec_from_file_location("it_main", str(B.HERE / "main.py"))
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    mm.install_app_look(app)

    # ── speed list ──────────────────────────────────────────────────────────
    m.Viewer._UI_STATE_PATH = Path(tempfile.gettempdir()) / "render_slider_ui_state.json"
    m.Viewer._UI_STATE_SHARED = {}
    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    cb = v.speed_cb
    print("speed entries:", [cb.itemText(i) for i in range(cb.count())])
    lv = QListView()
    lv.setModel(cb.model())
    lv.setFont(cb.font())
    rows_h = sum(lv.sizeHintForRow(i) for i in range(cb.count()))
    lv.resize(max(cb.sizeHint().width(), lv.sizeHintForColumn(0) + 24), rows_h + 6)
    no_focus(lv)
    lv.move(40, 40)
    lv.show()
    for _ in range(10):
        app.processEvents()
    out1 = HERE / "speed_list_14dec.png"
    lv.grab().save(str(out1))
    print("combo width", cb.sizeHint().width(), "- written:", out1)
    lv.close()

    # ── Image Finder tiles with offsets ─────────────────────────────────────
    f = load_finder()
    wall = f._DayWall()
    day = date(2026, 12, 10)
    asked = ns_at(day, 10, 0)
    cells = []
    for i, (cam, off_ns) in enumerate([
            ("C03-035-PTM11wNF", 2_000_000_000),
            ("C03-039-PAM10NF", 42_000_000_000),
            ("C03-040-PFM13NF", -190_000_000_000),
            ("C03-041-PASF1NF", 0)]):
        p = Path(f"offset_{i}.png")
        if i < 3:
            wall._shared.raw[p] = frame(i)
        cells.append({"day": day, "cam": cam, "cam_folder": cam + "-_-IMG", "path": p,
                      "ts_ns": asked + off_ns, "status": "found",
                      "meta": {"source": "pv", "asked_ns": asked}})
    ldr = getattr(wall._shared, "loader", None)
    if ldr is not None:
        ldr.failed[Path("offset_3.png")] = (time.monotonic() + 3600, 2.0)
    wall.set_cells(cells)
    sc = f._WallScroll()
    sc.setWidgetResizable(True)
    sc.setWidget(wall)
    wall._scroll_host = sc
    sc.resize(1240, 420)
    no_focus(sc)
    sc.show()
    app.processEvents()
    wall._relayout()
    for _ in range(10):
        app.processEvents()
    for c in wall.cells():
        print("  caption:", wall._caption(c))
    out2 = HERE / "offset_wall_14dec.png"
    sc.grab().save(str(out2))
    print("written:", out2)
    sc.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
