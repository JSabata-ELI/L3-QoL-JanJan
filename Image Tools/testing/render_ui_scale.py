"""Render the Image Slider at a given UI scale, panel shown and hidden.

Shows the window WITHOUT taking keyboard focus (WA_ShowWithoutActivating +
WindowDoesNotAcceptFocus), with real fonts (windows platform), in the program's
own look, and saves two PNGs.

    python testing/render_ui_scale.py 0.8 C:/some/out/dir
"""

import os
import sys
import tempfile
from pathlib import Path

SCALE = sys.argv[1] if len(sys.argv) > 1 else "0.8"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.gettempdir())
os.environ["QT_SCALE_FACTOR"] = SCALE
os.environ["QT_QPA_PLATFORM"] = "windows"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="eli_render_scale_")
os.environ["IMAGE_TOOLS_NO_KNOWN_CAMERAS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt                          # noqa: E402
from PySide6.QtWidgets import QApplication             # noqa: E402

import is_t as sl                                      # noqa: E402
import main as M                                       # noqa: E402


def settle(app, n=20):
    for _ in range(n):
        app.processEvents()


def main():
    app = QApplication.instance() or QApplication([])
    M.install_app_look(app)
    v = sl.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    v.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    v.resize(1280, 860)
    v.move(40, 40)
    v.show()
    settle(app)
    OUT.mkdir(parents=True, exist_ok=True)
    a = OUT / f"slider_scale_{SCALE}_panel.png"
    v.grab().save(str(a))
    v._panel_strip.click()
    settle(app)
    b = OUT / f"slider_scale_{SCALE}_hidden.png"
    v.grab().save(str(b))
    v._panel_strip.click()           # leave the user's remembered state as it was
    settle(app)
    print(a)
    print(b)
    v.close()


if __name__ == "__main__":
    main()
