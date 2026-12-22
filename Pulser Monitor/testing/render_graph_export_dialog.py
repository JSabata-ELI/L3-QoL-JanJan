"""Render the Export graphs dialog with the real Windows platform (fonts as on screen) to
a PNG — shown without activating, so the keyboard focus is never taken.

    python testing/render_graph_export_dialog.py
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "graph_export"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
pm._REPORT_DIR_FILE = OUT / "report_dir.txt"
# A real screen, but no side effects of one: no settings, History or archiver writes.
pm._headless = lambda: True
pm._VIEW_PREFS_PATH = OUT / "view_prefs.json"


def synthetic():
    rois = tp.load_rois()
    ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
    for r in rois:
        t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
        r.ref_brightness, r.ref_contrast = t, c
    rng = np.random.default_rng(11)
    samples = tp.build(rois, ref, [
        (20, "ok", None), (1, "dark", ["C4"]), (15, "ok", None), (6, "dark", ["C4"]),
        (20, "blank", None), (20, "ok", None)], rng)
    params = pm.AnalysisParams()
    an = pm.analyze_camera(rois, samples, params)
    an2 = pm.analyze_camera(rois, samples, params)
    return {"PD1M1": (samples, rois, an), "PD3M1": (list(samples), list(rois), an2)}, params


data, params = synthetic()
w = pm.PulserMonitorWidget()
w.resize(1500, 900)
w._results_by_camera = {k: list(v[0]) for k, v in data.items()}
w._analysis_by_camera = {k: v[2] for k, v in data.items()}
w._scan_rois = {k: list(v[1]) for k, v in data.items()}
w._scan_params = params
t0, t1 = data["PD1M1"][0][0].ts_ns, data["PD1M1"][0][-1].ts_ns
w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(t0), pm._ns_to_dt(t1)
w._start_dt, w._end_dt = w._scan_start_dt, w._scan_end_dt
w._tw_picked = True
w._present_results()
app.processEvents()
w._gx_turn = pm._RunGraphTab._CAM_DEFAULT
w._gx_touch = {}

pm._set_view_pref(pm._GX_PREF, {})
dlg = pm._GraphExportDialog(w, None)
dlg.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
dlg.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
dlg.setWindowModality(Qt.WindowModality.NonModal)
dlg.resize(1250, 900)
dlg.move(40, 40)
dlg.show()
app.processEvents()
dlg._tmr.stop()
dlg.grab().save(str(OUT / "dialog_empty.png"))

for k in ("stats|PD1M1", "rates_day|PD1M1", "tower_side|PD1M1", "map|PD3M1"):
    dlg._ticks[k].setChecked(True)
dlg._pbtns[("PD1M1", "C4")].setChecked(True)
dlg._pbtns[("PD1M1", "A2")].setChecked(True)
dlg._together = True
dlg._mode_btns[1].setChecked(True)
dlg._tmr.stop()
dlg._refresh()
app.processEvents()
dlg.grab().save(str(OUT / "dialog_ticked.png"))
dlg._landscape = False
dlg._refresh()
app.processEvents()
dlg.grab().save(str(OUT / "dialog_portrait.png"))
pm._set_view_pref(pm._GX_PREF, {})
dlg.close()
print("saved", OUT)
