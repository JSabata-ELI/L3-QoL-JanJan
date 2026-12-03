"""Render the views changed on 19 Nov 2026 (time axes, map, Statistics, All, Run Graph
overview) from saved bench results, to be looked at.

Uses QT_QPA_PLATFORM=minimal:enable_fonts — real fonts, nothing on screen, focus never
taken.

    python testing/render_review.py <bench day folder with PD*M1.pkl> [--out DIR]
"""
import argparse
import os
import pickle
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", default=str(Path(os.environ.get("TEMP", "C:/Temp"))
                                         / "pulser_review"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    w = pm.PulserMonitorWidget()
    w.resize(1900, 1050)
    w._results_by_camera, w._analysis_by_camera, w._scan_rois = {}, {}, {}
    for p in sorted(Path(args.folder).glob("PD*M1.pkl")):
        with open(p, "rb") as f:
            d = pickle.load(f)
        cam = d["cam"]
        w._rois_by_camera[cam] = list(d["rois"])
        w._scan_rois[cam] = list(d["rois"])
        w._results_by_camera[cam] = d["samples"]
        w._analysis_by_camera[cam] = d["analysis"]
    cams = list(w._results_by_camera)
    w._result_cam_combo.blockSignals(True)
    w._result_cam_combo.clear()
    for c in cams:
        w._result_cam_combo.addItem(c)
    if len(cams) > 1:
        w._result_cam_combo.addItem(pm.ALL_KEY)
    w._result_cam_combo.blockSignals(False)
    first = cams[0]
    w._results = list(w._results_by_camera[first])
    w._rois = list(w._scan_rois[first])
    w._tab_all.update_data(w._analysis_by_camera)
    w._render_all_tabs()
    w._sync_view_checks()
    w.show()
    app.processEvents()

    def grab(name):
        app.processEvents()
        w.grab().save(str(out / f"{name}.png"))

    for key in cams + ([pm.ALL_KEY] if len(cams) > 1 else []):
        lab = "All" if key == pm.ALL_KEY else pm._cam_label(key)
        w._result_cam_combo.setCurrentText(key)
        app.processEvents()
        w._tabs.setCurrentWidget(w._tab_map)
        w._tab_map._metric_combo.setCurrentText("Status")
        grab(f"{lab}_map_status")
        w._tab_map._metric_combo.setCurrentText("Uptime %")
        grab(f"{lab}_map_uptime")
        w._tab_map._metric_combo.setCurrentText("Status")
        w._tabs.setCurrentWidget(w._stats_stack)
        grab(f"{lab}_stats")
        w._tabs.setCurrentWidget(w._tab_all)
        grab(f"{lab}_alldata")
        w._tabs.setCurrentWidget(w._run_stack)
        run = w._tab_run
        if key == pm.ALL_KEY:
            grab(f"{lab}_run_overview")
        else:
            run._view_btns[1].click()
            grab(f"{lab}_run_2d")
    print(f"written to {out}")
    w.close()


if __name__ == "__main__":
    main()
