"""Render what changed on 9 Dec 2026 to PNGs, with the real Windows fonts and nothing on
screen (QT_QPA_PLATFORM=minimal:enable_fonts — the keyboard focus is never taken):
the All Data table, the Pulser Map's event strip
(whole period and zoomed), the History arrays row and the Export graphs dialog with a list.

    python testing/render_9dec.py
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "render_9dec"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
pm.apply_app_style(app)
pm._REPORT_DIR_FILE = OUT / "report_dir.txt"
pm._headless = lambda: True
pm._VIEW_PREFS_PATH = OUT / "view_prefs.json"

rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for r in rois:
    t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
    r.ref_brightness, r.ref_contrast = t, c
rng = np.random.default_rng(5)
script = [(40, "ok", None), (1, "dark", ["C4"]), (30, "ok", None)]
for n in ["A2", "B2", "C2", "D2", "E2", "A3", "B3", "C3"]:
    script += [(4, "dark", [n]), (3, "ok", None)]
# A fault well after the one-by-one run, for the map's event strip.
script += [(240, "ok", None), (6, "dark", ["D5"]), (60, "ok", None)]
s1 = tp.build(rois, ref, script, rng)
s3 = tp.build(rois, ref, [(60, "ok", None), (2, "dark", ["B4"]), (100, "ok", None),
                          (5, "dark", ["E6"]), (80, "ok", None)], rng)
params = pm.AnalysisParams()

w = pm.PulserMonitorWidget()
w.resize(1600, 1000)
w._results_by_camera = {"PD1M1": s1, "PD3M1": s3}
w._scan_rois = {"PD1M1": list(rois), "PD3M1": list(rois)}
w._scan_params = params
w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(s1[0].ts_ns), pm._ns_to_dt(s1[-1].ts_ns)
w._start_dt, w._end_dt = w._scan_start_dt, w._scan_end_dt
w._tw_picked = True


def _job(cam):
    # As the window builds it, but with no power reading to gate by (none here).
    j = w._analysis_job(cam)
    return dict(tests_out=j["tests_out"], rois=j["rois"], sample_points=j["sample_points"],
                params=params, excluded=j["excluded"], cam=cam)


w._analysis_by_camera = {c: pm._analyse_leaving_tests(_job(c)) for c in ("PD1M1", "PD3M1")}
w._present_results()
w.show()
app.processEvents()

# All Data
w._tabs.setCurrentWidget(w._tab_all)
app.processEvents()
w._tab_all._ensure_extra()
app.processEvents()
w._tab_all.grab().save(str(OUT / "alldata.png"))

# Pulser Map: a pulser with events, an event picked
w._tabs.setCurrentWidget(w._tab_map)
app.processEvents()
m = w._tab_map
names = [st.name for st in m._stats]
if "D5" in names:
    m._select_pulser(names.index("D5"))
    app.processEvents()
    if m._events:
        m._set_event(0)
app.processEvents()
m.ensure_drawn()
app.processEvents()
m.grab().save(str(OUT / "map_event_whole.png"))
m._ev_zoom.setChecked(True)
app.processEvents()
m.grab().save(str(OUT / "map_event_zoom.png"))
m._ev_zoom.setChecked(False)

# History: the arrays row
w._tabs.setCurrentWidget(w._tab_hist)
app.processEvents()
w._tab_hist._arr_btns["PD1M1"].setChecked(True)
app.processEvents()
w._tab_hist.grab().save(str(OUT / "history_arrays.png"))
w._tab_hist._arr_btns["PD1M1"].setChecked(False)

# Export graphs with a list
w._gx_turn = pm._RunGraphTab._CAM_DEFAULT
w._gx_touch = {}
pm._set_view_pref(pm._GX_PREF, {})
dlg = pm._GraphExportDialog(w, None)
dlg.setWindowModality(pm.Qt.WindowModality.NonModal)
dlg.resize(1300, 950)
dlg.show()
app.processEvents()
dlg._tmr.stop()
dlg._ticks["stats|PD3M1"].setChecked(True)
dlg._pbtns[("PD1M1", "C4")].setChecked(True)
dlg._pbtns[("PD3M1", "B4")].setChecked(True)
dlg._together = True
dlg._mode_btns[1].setChecked(True)
dlg._tmr.stop()
dlg._add_entry()
dlg._set_all(False)
dlg._clear_pulsers()
dlg._ticks["history|PD1M1"].setChecked(True)
dlg._ticks["history|PD3M1"].setChecked(True)
dlg._rr_btns[2].click()
dlg._tmr.stop()
dlg._add_entry()
dlg._set_all(False)
dlg._ticks["map|PD1M1"].setChecked(True)
dlg._tmr.stop()
dlg._add_entry()
dlg._blist.cellWidget(2, 0).findChild(pm.QCheckBox).setChecked(True)
dlg._per_btns[-1].click()
dlg._per_sb.setValue(8)
dlg._blist.selectRow(1)
dlg._tmr.stop()
dlg._refresh()
app.processEvents()
dlg.grab().save(str(OUT / "export_list.png"))
pm._set_view_pref(pm._GX_PREF, {})
dlg.close()
w.close()
print("saved", OUT)
