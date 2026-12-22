"""Render the "weaker than baseline" views (17 Dec 2026) with the real Windows platform
(fonts as on screen) — the window is shown without activating, so the keyboard focus is
never taken. One made-up hour on DA1: C4 dimmed to 91 % for 30 minutes, B6 blinking.

    python testing/render_weak_level.py [output folder]

Saves map.png, detail.png, statistics.png, all_data.png, lit_weaker.png.
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"
HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "gui_out" / "weak_level"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_blinks as tb  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
pm.apply_app_style(app)
pm._REPORT_DIR_FILE = OUT / "report_dir.txt"
pm._headless = lambda: True          # no settings, History or archiver writes
pm._VIEW_PREFS_PATH = OUT / "view_prefs.json"
S = pm._NS_PER_S


def synthetic():
    rois, ref = tb.prepared()
    fr = tb.Frames(rois, ref)
    secs = []
    for s in range(0, 3600, 2):
        kw = {}
        if 600 <= s < 2400:
            kw["dim"] = {"C4": 0.91}
        if s in (900, 1500, 3000):
            kw["dark"] = ("B6",)
        secs.append((s, kw))
    samples = fr.samples(secs)
    full = [(tb.T0 - 60 * S, tb.T0 + 3600 * S)]
    p = pm.AnalysisParams()
    cp = pm.CamPower(cam=tb.CAM, full_spans=full, lit_spans=full, warm_spans=[],
                     judged_spans=full, has_energy=False, dips=[])
    an = pm.analyze_camera(rois, samples, p, power=cp, low_power=[])
    return samples, rois, an, p


samples, rois, an, params = synthetic()
w = pm.PulserMonitorWidget()
w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
w.resize(1600, 950)
w.move(30, 30)
w._results_by_camera = {tb.CAM: list(samples)}
w._analysis_by_camera = {tb.CAM: an}
w._scan_rois = {tb.CAM: list(rois)}
w._scan_params = params
t0, t1 = samples[0].ts_ns, samples[-1].ts_ns
w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(t0), pm._ns_to_dt(t1)
w._start_dt, w._end_dt = w._scan_start_dt, w._scan_end_dt
w._tw_picked = True
w.show()
app.processEvents()
w._present_results()
for _ in range(5):
    app.processEvents()


def snap(name):
    for _ in range(5):
        app.processEvents()
    w.grab().save(str(OUT / name))


def tab(label):
    for i in range(w._tabs.count()):
        if w._tabs.tabText(i).replace("&&", "&") == label:
            w._tabs.setCurrentIndex(i)
            return
    print("no tab", label)


tab("Pulser Map")
snap("map.png")
names = [r.name for r in rois]
try:
    w._tab_map._select_pulser(names.index("C4"))
except Exception as e:
    print("select failed:", e)
snap("detail.png")
tab("Statistics")
snap("statistics.png")
tab("All Data")
snap("all_data.png")
tbl = w._tab_all._tbl_cam
tbl.horizontalScrollBar().setValue(tbl.horizontalScrollBar().maximum())
tbl.verticalScrollBar().setValue(8)
snap("all_data_right.png")
tab("Pulsers lit")
try:
    w._tab_lit._show_btns[2].click()
except Exception as e:
    print("weaker toggle failed:", e)
snap("lit_weaker.png")
w.close()
print("saved", OUT)
