"""Render the "Pulsers lit" tab to PNG with the real Windows fonts and nothing on screen
(QT_QPA_PLATFORM=minimal:enable_fonts — the keyboard focus is never taken), from a made-up
two-month result of two arrays (weekends off, a few deaths, a part-day, a replacement).

    python testing/render_pulsers_lit.py
Writes testing/gui_out/render_pulsers_lit/*.png
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "render_pulsers_lit"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import main as pm  # noqa: E402
import test_pulsers_lit as t  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
pm.apply_app_style(app)
pm._VIEW_PREFS_PATH = OUT / "view_prefs.json"

days = [d for d in range(56) if d % 7 < 5]
da1 = t.make(days, {"A1": [(t.ns(9, 7), t.ns(23, 10))],
                    "C4": [(t.ns(15, 8), t.ns(15, 13))],
                    "E8": [(t.ns(0, 8), None)]})
da2 = t.make([d for d in days if d not in (30, 31)],
             {"B6": [(t.ns(37, 14), None)]})
tab = pm._LitTab()
tab.resize(1400, 760)
tab.set_data({"PD1M1": da1, "PD2M1": da2})
tab.refresh()
tab.grab().save(str(OUT / "lit.png"))
tab._on_show(1)
tab.grab().save(str(OUT / "dark.png"))
tab._on_show(0)
tab._y_boxes[0].setValue(70)
x = tab._pts[10][0]
tab._xzoom.zoom_to(x - 7, x + 7)
tab._canvas.draw()
tab.grab().save(str(OUT / "zoomed_y70.png"))
print("written to", OUT)
_ = SimpleNamespace
