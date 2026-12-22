"""Render check of the Shot Finder's new controls, with the program's own look.

One window, shown once without taking the keyboard focus, grabbed and closed. The
picture, testing/shotfinder_new_controls.png, holds:

  - the search bar with its Stop button (a search in progress) and, under it, the
    status line a failed settings write shows;
  - the send bar (Copying for the Slider) with its Stop;
  - the Log group's "Clear archiver cache" button;
  - the results table with two pinned rows (blue dot) and the Compare panel under
    it: one column per pinned shot, a Δ column after the second;
  - to the right, the results table's right-click menu (rendered, not opened).

Nothing is read from the archiver or the share; the state file and the cache live
in a temporary folder.

  python testing/render_shotfinder_new_controls.py
"""
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"     # offscreen has no fonts — it lies
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
# Never read or write the operator's remembered settings from a render.
os.environ["SF_STATE_DIR"] = tempfile.mkdtemp(prefix="render_sf_state_")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B                       # noqa: E402

OUT = Path(__file__).resolve().parent / "shotfinder_new_controls.png"
COL = "sbw4"
CAMS = ["C02-101-CAM"]


def result(sf, day, value0):
    tz = sf.PRAGUE if sf.PRAGUE else timezone.utc
    rows = []
    for k in range(5):
        dt = datetime(day.year, day.month, day.day, 10, k, tzinfo=tz)
        rows.append({"_dt": dt.replace(tzinfo=None), "_ns": int(dt.timestamp() * 1e9),
                     COL: f"{value0 + k * 0.02:.3f}"})
    return {
        "day": day, "cam": CAMS[0], "status": "data", "reason": "",
        "best_row": rows[0], "rows_in_tol": rows, "col": COL,
        "actual": value0, "diff": abs(value0 - 10.0), "target_csv": 10.0,
        "hour_folder": None, "folder_path": None, "img_path": None,
        "per_col": {COL: rows}, "col_meta": {COL: {"source": "api", "status": "ok"}},
        "search_cols": [COL], "extra_cols": [],
        "criteria_csv": [{"col": COL, "target_csv": 10.0, "target_ui": 10.0,
                          "lo_csv": 9.0, "hi_csv": 11.0, "band_text": "10 ± 1 J"}],
        "display_vals": {COL: (rows[0][COL], "ok")},
    }


def main():
    import importlib.util
    B.load_slider()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainter, QPixmap, QColor
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
    app = QApplication.instance() or QApplication([])
    spec = importlib.util.spec_from_file_location("it_main", str(B.HERE / "main.py"))
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    mm.install_app_look(app)

    sys.path.insert(0, str(B.HERE))
    import sf_t
    sf_t.ShotFinderWidget._load_cameras = lambda self: None
    sf_t.ShotFinderWidget._warm_channel_list = lambda self: None

    host = QWidget()
    host.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    host.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus
                        | Qt.WindowType.FramelessWindowHint)
    host.setStyleSheet("background: #f3f3f3;")
    lay = QHBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    w = sf_t.ShotFinderWidget()
    lay.addWidget(w)
    host.resize(1500, 1150)

    # Rows, two of them pinned.
    w._run_wants_images = False
    w._rebuild_result_tabs(CAMS)
    days = [date(2026, 8, 17), date(2026, 8, 18), date(2026, 8, 19)]
    for d, v in zip(days, (10.02, 10.48, 9.81)):
        w._on_day_result(result(sf_t, d, v))
    w._on_search_done()

    # A search in progress: the bar with Stop. And the status line of a failed write.
    w._search_running = True
    w._prog_take("search", 5, "reading PV data · 2026-08-18 · 1/1 PV(s)")
    w._on_progress(2.4)
    w._state_warned = False
    w._state_write_failed(PermissionError(13, "Access is denied"))
    # The send bar with its Stop.
    w._wk_bar.begin("To Slider", 40)
    w._wk_bar.set_progress(17, 40, "copying 17 / 40")
    # The Log group open, to show Clear archiver cache.
    try:
        w._sections["log"].set_expanded(True)
    except Exception:
        pass

    host.move(30, 30)
    host.show()
    for _ in range(5):
        app.processEvents()
    # Pinned the way the operator does it: on a window that is on screen.
    w._pin_rows([0, 1])
    w._table.selectRow(1)
    for _ in range(15):
        app.processEvents()
    shot = host.grab()

    menu = w._table.build_context_menu(1)
    menu.adjustSize()
    mpm = menu.grab()

    # Composed in physical pixels: grab() carries the screen's scale factor.
    shot.setDevicePixelRatio(1.0)
    mpm.setDevicePixelRatio(1.0)
    out = QPixmap(shot.width() + mpm.width() + 30, max(shot.height(), mpm.height() + 20))
    out.fill(QColor("#d9dde3"))
    p = QPainter(out)
    p.drawPixmap(0, 0, shot)
    p.drawPixmap(shot.width() + 15, 10, mpm)
    p.end()
    out.save(str(OUT))
    print(f"saved {OUT}  ({out.width()}x{out.height()})")
    print("  stop visible:", not w._btn_search_stop.isHidden(),
          " size:", w._btn_search_stop.size().toTuple(),
          " bar:", w._prog.size().toTuple())
    print("  compare cols:", w._cmp_table.columnCount(),
          [w._cmp_table.horizontalHeaderItem(c).text().replace("\n", " / ")
           for c in range(w._cmp_table.columnCount())])
    print("  menu:", [a.text() for a in menu.actions() if a.text()])
    w._search_running = False
    w._wk_bar.end()
    host.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    sys.exit(main())
