"""Render the Image Finder's new controls (08.12.2026) so they can be LOOKED at:

  * "Refresh today" next to "Load data" in the Source group;
  * the job strip over the wall — "Loading data (6 cameras)", its bar and Stop.

Offscreen has no fonts and lies about text size, so this runs on the real platform.
ONE window, shown without activation and refusing focus, grabbed once, closed. No
network is touched.

    PYTHONIOENCODING=utf-8 python testing/render_finder_new_controls.py
Writes testing/finder_new_controls.png (whole tab) and
testing/finder_new_controls_zoom.png (the two places, at 2x).
"""
import os
import sys
import tempfile
import threading
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"

from test_finder_moment import load_finder  # noqa: E402


def main() -> int:
    m = load_finder()
    from PySide6.QtCore import Qt, QTimer, QRect
    from PySide6.QtGui import QPixmap, QPainter
    from PySide6.QtWidgets import QApplication
    from render_save_view_dialog import app_stylesheet, no_focus

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    css = app_stylesheet()
    if css:
        app.setStyleSheet(css)

    tmp = tempfile.TemporaryDirectory(prefix="finder_render_")
    m.ImageFinderWidget._PV_STATE_PATH = Path(tmp.name) / "finder_ui_state.json"
    m.ImageFinderWidget._auto_select_today = lambda self: None
    w = m.ImageFinderWidget()
    no_focus(w)
    w.resize(1180, 760)
    w.move(40, 40)
    w.show()

    ev = threading.Event()
    w._job_begin("collect", "Loading data (6 cameras)", ev, total=6)
    w._job_progress("collect", 2, 6)
    w._sync_job_strip()

    def shoot():
        app.processEvents()
        here = Path(__file__).resolve().parent
        full = w.grab()
        out = here / "finder_new_controls.png"
        full.save(str(out))

        # grab() is in device pixels (a 150 % screen gives 1.5x): crop in those.
        dpr = full.devicePixelRatio() or 1.0

        def rect_of(widget, pad=6):
            tl = widget.mapTo(w, widget.rect().topLeft())
            return QRect(int((tl.x() - pad) * dpr), int((tl.y() - pad) * dpr),
                         int((widget.width() + 2 * pad) * dpr),
                         int((widget.height() + 2 * pad) * dpr))

        load_row = rect_of(w._btn_view).united(rect_of(w._btn_refresh_today))
        strip = rect_of(w._job_strip)
        strip.setWidth(min(strip.width(), 520))
        parts = [full.copy(load_row), full.copy(strip)]
        scale = 2
        zw = max(p.width() for p in parts) * scale
        zh = sum(p.height() for p in parts) * scale + 10
        z = QPixmap(zw, zh)
        z.fill(Qt.GlobalColor.white)
        p = QPainter(z)
        y = 0
        for part in parts:
            p.drawPixmap(0, y, part.scaled(part.width() * scale, part.height() * scale))
            y += part.height() * scale + 10
        p.end()
        out2 = here / "finder_new_controls_zoom.png"
        z.save(str(out2))
        print("Load data   :", w._btn_view.width(), "x", w._btn_view.height())
        print("Refresh today:", w._btn_refresh_today.width(), "x",
              w._btn_refresh_today.height(), "text fits:",
              w._btn_refresh_today.fontMetrics().horizontalAdvance(
                  w._btn_refresh_today.text()) < w._btn_refresh_today.width())
        print("job strip   :", w._job_strip.width(), "x", w._job_strip.height(),
              "| label", w._job_strip_lbl.width(), "| bar", w._job_strip_bar.width(),
              "| stop", w._job_strip_stop.width(), "x", w._job_strip_stop.height())
        print("written:", out)
        print("written:", out2)
        w.close()
        app.quit()

    QTimer.singleShot(1200, shoot)
    app.exec()
    try:
        tmp.cleanup()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
