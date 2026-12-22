"""LOOK at the image settings window (right-click on a picture) and the name-bar menu.

    QT_QPA_PLATFORM=windows PYTHONIOENCODING=utf-8 python testing/render_image_settings_window.py

Real fonts (windows platform), main.py's own stylesheet, and nothing is shown on
screen: the widgets are rendered with grab(), so no window can take the keyboard
focus. Writes beside this file:

  image_settings_window.png        the window, two cameras on screen
  image_settings_window_mixed.png  two selected cameras that disagree (amber note)
  name_bar_menu.png                the menu of a camera's name bar

and prints the near-black share of each picture (a dark-ground leak shows up there)
and anything that sticks out past the window's right edge.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_imgset_r_"))
os.environ["APPDATA"] = str(_TMP)

import is_t                                                         # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget, QMenu          # noqa: E402
from render_display_rows import app_stylesheet                     # noqa: E402

HERE = Path(__file__).resolve().parent


def dark_share(img) -> float:
    img = img.toImage()
    n = dark = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            n += 1
            if c.red() + c.green() + c.blue() < 120:
                dark += 1
    return dark / max(1, n)


def shoot(w: QWidget, name: str) -> float:
    pm = w.grab()
    pm.save(str(HERE / name))
    d = dark_share(pm)
    print(f"  wrote {name}  ({pm.width()}x{pm.height()})  near-black {d:.1%}")
    return d


def overflow(win) -> list:
    over = []
    for c in win.findChildren(QWidget):
        if c.isHidden() or c.window() is not win:
            continue
        right = c.mapTo(win, c.rect().topRight()).x()
        if right > win.width() + 1:
            over.append((right - win.width(), type(c).__name__, getattr(c, "text", lambda: "")()))
    return over


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    css = app_stylesheet()
    if css:
        app.setStyleSheet(css)
    else:
        print("WARNING: no app stylesheet read")

    v = is_t.Viewer()                     # never shown
    v._multi_grid._selected_set = set()
    v._setup_multi_cam(["C01-A-CAM1NF", "C02-B-CAM2NF"], [])
    app.processEvents()
    bad = 0

    win = is_t.ImageSettingsWindow(v)     # never shown: grabbed
    win.set_ref_view(v._multi_grid.get_img_view(0))
    win._bind.pull_all()
    win.refresh_title()
    win.adjustSize()
    win.layout().activate()
    app.processEvents()
    d = shoot(win, "image_settings_window.png")
    bad += d > 0.02
    ov = overflow(win)
    print("  sticks out:", ov or "nothing")
    bad += bool(ov)

    v._cam_disp_reset(2)
    v._cam_disp[1]["ui"] = dict(v._cam_disp[1]["ui"], bri=60, auto_c=True)
    v._multi_grid._on_cam_clicked(0)
    v._multi_grid._on_cam_clicked(1)
    v._load_disp_from_targets()
    win._bind.pull_all()
    win.adjustSize()
    win.layout().activate()
    app.processEvents()
    d = shoot(win, "image_settings_window_mixed.png")
    bad += d > 0.02

    # The name-bar menu, parented to a tile inside the dark camera area.
    tile = v._multi_grid._cam_views[0]
    m = QMenu(tile)
    is_t._light_menu(m)
    for t in ("Auto-arrange cameras", "Rename camera", "Reference frames"):
        m.addAction(t)
    m.adjustSize()
    d = shoot(m, "name_bar_menu.png")
    bad += d > 0.05
    print("bad:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
