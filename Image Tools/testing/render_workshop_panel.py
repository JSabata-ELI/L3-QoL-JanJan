"""Render the Workshop's side panel, one picture per task page, plus the whole
window, so they can be LOOKED at.

Offscreen has no fonts and lies about text size, so this runs on the real platform;
the window is shown without taking the keyboard focus. Uses the program's own look
(the application style sheet of main.py) and a scratch settings folder.

    python testing/render_workshop_panel.py [out_dir]

Written: panel_<page>.png for each task page, window.png.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="wk_render_")

import numpy as np                                                    # noqa: E402
from PySide6.QtCore import Qt                                         # noqa: E402
from PySide6.QtWidgets import QApplication                            # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "renders"
OUT.mkdir(parents=True, exist_ok=True)

app = QApplication(sys.argv[:1])
app.setStyle("Fusion")
_m = re.search(r'app\.setStyleSheet\("""(.*?)"""\)',
               (HERE / "main.py").read_text(encoding="utf-8"), re.S)
app.setStyleSheet(_m.group(1) if _m else "")

import is_t                                                           # noqa: E402
sys.modules.setdefault("image_slider", is_t)
import wk_t                                                           # noqa: E402


def pump(n=30):
    for _ in range(n):
        app.processEvents()


def beam(cx, cy, h=480, w=640, peak=3600.0):
    y, x = np.mgrid[0:h, 0:w]
    g = peak * np.exp(-(((x - cx) / 40.0) ** 2 + ((y - cy) / 28.0) ** 2)) + 150 + 0.2 * x
    return g.astype(np.uint16)


def main() -> int:
    w = wk_t.WorkshopWidget()
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    w.resize(1500, 1000)
    w.move(20, 20)
    w.show()
    pump()
    for k, (cx, cy) in enumerate(((330, 230), (300, 250), (360, 210))):
        a = beam(cx, cy)
        w.receive_image((a // 16).astype(np.uint8), f"PAM10_NF  14:23:0{k}.834",
                        raw=a, full_scale=4095.0, camera="PAM10_NF")
        pump()
    pump(60)
    w._fit_panel_width()
    w.grab().save(str(OUT / "window.png"))
    for key, *_r in wk_t._TASK_PAGES:
        w._show_task(key)
        pump(30)
        w._panel.adjustSize()
        pump(10)
        w._panel.grab().save(str(OUT / f"panel_{key}.png"))
        print(key, w._panel.width(), "x", w._panel.height())

    # The collage, one tile dragged and one shrunk by hand.
    from PySide6.QtCore import QPointF
    w._apply_picks(list(w._collage_order), [], w._combine_ref())
    pump(30)
    arr = w._arranger
    img = w._canvas.display_image()
    W, H = img.width(), img.height()
    for a, b in (((W * 0.25, H * 0.25), (W * 0.62, H * 0.70)),
                 ((W * 0.75 - 2, H * 0.5 - 2), (W * 0.62, H * 0.38))):
        arr.press(QPointF(*a), w._canvas._zoom)
        for i in range(1, 7):
            arr.drag(QPointF(a[0] + (b[0] - a[0]) * i / 6, a[1] + (b[1] - a[1]) * i / 6))
        arr.release()
        pump(20)
    w._show_task("collage")
    pump(20)
    w.grab().save(str(OUT / "collage_arranged.png"))

    # The Optics window of the active image's camera, without taking the focus.
    is_t.pointing_optics_put("PAM10_NF", {"field": "near", "pixel_um": 4.4,
                                          "m": "1/66", "f_mm": 300.0})
    w._optics_dlg = wk_t._OpticsWindow(w)
    w._optics_dlg.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w._optics_dlg.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    w._optics_dlg.show_for("PAM10_NF")
    pump(30)
    w._optics_dlg.grab().save(str(OUT / "optics_window.png"))
    w._optics_dlg.close()
    print("written to", OUT)
    w.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
