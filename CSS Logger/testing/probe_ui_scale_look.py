"""
Look: the whole CSS Logger window at a given UI scale (QT_SCALE_FACTOR).

Shows the window without taking the keyboard focus (WA_ShowWithoutActivating +
WindowDoesNotAcceptFocus) on the windows platform (real fonts), in the program's
own look, and saves the main tab and the Spectra tab to testing/_out/.

Run:  python testing/probe_ui_scale_look.py 0.8
"""
import os
import pathlib
import sys
import tempfile

SCALE = sys.argv[1] if len(sys.argv) > 1 else "0.8"
os.environ["QT_SCALE_FACTOR"] = SCALE
os.environ["QT_QPA_PLATFORM"] = "windows"
_TMP = tempfile.mkdtemp(prefix="css_logger_scale_look_")
os.environ["CSS_LOGGER_TABS_FILE"] = os.path.join(_TMP, "logger_tabs.json")

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
OUT = _HERE / "_out"
OUT.mkdir(exist_ok=True)

import cpva_core                                       # noqa: E402
import main as app_main                                # noqa: E402
from PySide6.QtCore import Qt                          # noqa: E402
from PySide6.QtWidgets import QApplication             # noqa: E402

cpva_core.cpva_fetch_samples = lambda *a, **k: []
app_main.CSSLoggerWidget._maybe_autostart_live = lambda self: None
for fn in ("save_config", "save_presets", "save_condition_presets", "save_custom_pvs"):
    setattr(app_main, fn, lambda *a, **k: None)

app = QApplication.instance() or QApplication(sys.argv)
app_main.install_app_look(app)
win = app_main.CPVASuiteWindow()
win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
win.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
win.resize(1280, 860)
win.move(40, 40)
win.show()
for _ in range(30):
    app.processEvents()
a = OUT / f"ui_scale_{SCALE}_logger.png"
win.grab().save(str(a))
win._main_tabs.setCurrentIndex(1)
for _ in range(30):
    app.processEvents()
b = OUT / f"ui_scale_{SCALE}_spectra.png"
win.grab().save(str(b))
print(a)
print(b)
win.close()
