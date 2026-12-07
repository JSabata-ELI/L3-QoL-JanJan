"""Render the Image Finder's Save window, its left panel and a wall carrying the
PV strip and marks — UNDER main.py's app stylesheet — and look at them.

    QT_QPA_PLATFORM=windows PYTHONIOENCODING=utf-8 python render_save_view_dialog.py [OUT_DIR]

(The file name is the old one: it rendered the Save view dialog, which went into the
one Save window on 29.10.2026.)

A QDialog is a plain QWidget, and the app stylesheet paints those light grey with
dark ink — so a style meant for the dark PV sidebar comes out white-on-near-white
there. Offscreen has no fonts and cannot be trusted for this; render it properly.
Every window is shown WITHOUT taking the keyboard focus.

Writes save_window.png, finder_panel.png and wall_pv_strip.png into OUT_DIR
(default: beside this file).
"""
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from test_finder_moment import load_finder


def app_stylesheet() -> str:
    """The stylesheet main.py puts on the application, read out of main.py itself
    so this cannot drift from what the program really does."""
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(
        encoding="utf-8", errors="ignore")
    marker = 'app.setStyleSheet("""'
    a = src.find(marker)
    if a < 0:
        return ""
    a += len(marker)
    b = src.find('"""', a)
    return src[a:b] if b > a else ""


def no_focus(w):
    """Shown, never activated — the operator keeps typing wherever they were."""
    from PySide6.QtCore import Qt
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)


def pump(app, s: float):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def write_frames(root: Path, n_cams: int, n_days: int) -> list:
    import numpy as np
    from PIL import Image as PilImage, PngImagePlugin
    from zoneinfo import ZoneInfo
    cells = []
    for d in range(n_days):
        day = date(2026, 9, 1) + timedelta(days=d)
        for c in range(n_cams):
            ts = int(datetime(day.year, day.month, day.day, 10, c,
                              tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)
            cam = f"C03-0{30 + c}-PTM{c}NF"
            folder = f"{cam}-_-IMG"
            yy, xx = np.mgrid[0:240, 0:320]
            img = np.exp(-(((xx - 150 - 6 * d) ** 2 + (yy - 120) ** 2) / 1500.0))
            arr = np.clip(img * (20000 + 4000 * c), 0, 65535).astype(np.uint16)
            p = root / folder / f"{folder}_-_{ts}.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            meta = PngImagePlugin.PngInfo()
            meta.add_text("MaxValue", "4095")
            PilImage.fromarray(arr).save(str(p), pnginfo=meta)
            cells.append({"path": p, "cam": cam, "cam_folder": folder, "day": day,
                          "ts_ns": ts, "pick": None, "status": "found", "meta": {}})
    return cells


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QColor
    app = QApplication.instance() or QApplication(sys.argv)
    css = app_stylesheet()
    if css:
        app.setStyleSheet(css)
    tmp = Path(tempfile.mkdtemp(prefix="if_render_"))
    cells = write_frames(tmp, 4, 3)

    # ── the Finder with a wall, PV strip on, a mark ──
    w = m.ImageFinderWidget()
    no_focus(w)
    w.resize(1500, 950)
    w._energy_selected_cols = ["SBW4", "PTM1"]
    w._energy_hidden_pvs = set()
    w._pv_refresh_table()
    w._cb_pv_preview.setChecked(True)
    w._on_pv_preview_toggle()
    w._energy_results = []
    w._energy_by_path = {}
    w._pv_strip_text = lambda p: "PTM1: 100.882 J   |   Compressed SBW4: -0.07908"
    w._wall_shared.pv_text = w._pv_strip_text
    w.show()
    pump(app, 0.5)
    w.fill_wall(w._results_from_files([c["path"] for c in cells]))
    pump(app, 3.0)
    wall = w._wall
    wall._shared.ov[cells[0]["path"]] = {
        "cross": [{"id": 1, "x": 0.47, "y": 0.5}, {"id": 2, "x": 0.2, "y": 0.3}],
        "circle": [{"id": 3, "x": 0.47, "y": 0.5, "rx": 0.15, "ry": 0.2}],
        "square": []}
    wall._shared.sel_mark = ("cross", 2)
    for wl in w._all_walls():
        wl.update()
    pump(app, 1.0)
    w.grab().save(str(out_dir / "finder_panel.png"))
    w._wall.grab().save(str(out_dir / "wall_pv_strip.png"))
    # Every group open — without writing the operator's saved open/closed state.
    w._write_ui_state_file = lambda upd: None
    for key, sec in w._sections.items():
        sec.set_expanded(True)
    pump(app, 0.5)
    for key in ("pv", "actions", "display"):
        w._sections[key].grab().save(str(out_dir / f"group_{key}.png"))

    # ── the Save window ──
    frames = w._frames_on_the_wall()
    snap = w._save_snapshot()
    snap["pv_text"] = lambda path, cols, allow_network=False: "PTM1: 100.882 J   |   Compressed SBW4: -0.07908"
    dlg = m._SaveWindow(frames, snap, True, w)
    no_focus(dlg)
    dlg._mode_btns["cam"].setChecked(True)
    dlg.show()
    pump(app, 4.0)
    dlg.grab().save(str(out_dir / "save_window.png"))
    dlg._fmt_btns["pdf"].setChecked(True)
    dlg._mode_btns["day"].setChecked(True)
    pump(app, 3.0)
    dlg.grab().save(str(out_dir / "save_window_pdf.png"))
    dlg.reject()
    w.close()
    print("written into", out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
