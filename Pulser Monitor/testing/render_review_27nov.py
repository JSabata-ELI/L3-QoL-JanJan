"""Render the views changed on 27 Nov 2026 (rates per N shots, blink length, own full /
partial line, map words and time strip, History day by day) to be looked at.

Re-analyses a saved bench day with the current code (so every blink carries its length),
then grabs the map, Statistics, Rates & trends and History tabs and the sidebar.
QT_QPA_PLATFORM=minimal:enable_fonts — real fonts, nothing on screen, focus never taken.
History is the operator's own, read only (nothing is saved: the result is not scanned).

    python testing/render_review_27nov.py <bench day folder with PD*M1.pkl> [--out DIR]
"""
import argparse
import os
import pickle
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
# The operator's History, to be READ (headless runs read none unless a folder is named).
# Nothing is written: `_maybe_save_history` is switched off below.
os.environ.setdefault("PULSER_MONITOR_HISTORY_DIR", str(
    Path(os.environ.get("APPDATA", "")) / "PulserMonitor" / "history"))
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", default=str(Path(os.environ.get("TEMP", "C:/Temp"))
                                         / "pulser_review_27nov"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    w = pm.PulserMonitorWidget()
    w.resize(1900, 1050)
    w._maybe_save_history = lambda *a, **k: None          # never write the History here
    w._results_by_camera, w._analysis_by_camera, w._scan_rois = {}, {}, {}
    for p in sorted(Path(args.folder).glob("PD*M1.pkl")):
        with open(p, "rb") as f:
            d = pickle.load(f)
        cam, old = d["cam"], d["analysis"]
        a = pm.analyze_camera(list(d["rois"]), d["samples"], old.params or
                              pm.AnalysisParams(), power=old.power,
                              window_ns=(d["start_ns"], d["end_ns"]))
        a.fleet = getattr(old, "fleet", None)
        a.rate_spans = {}
        pm._apply_out_levels(cam, a)
        w._rois_by_camera[cam] = list(d["rois"])
        w._scan_rois[cam] = list(d["rois"])
        w._results_by_camera[cam] = d["samples"]
        w._analysis_by_camera[cam] = a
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
    w.show()
    app.processEvents()

    def grab(name, widget=None):
        app.processEvents()
        (widget or w).grab().save(str(out / f"{name}.png"))

    for key in [first] + ([pm.ALL_KEY] if len(cams) > 1 else []):
        lab = "All" if key == pm.ALL_KEY else pm._cam_label(key)
        w._result_cam_combo.setCurrentText(key)
        app.processEvents()
        w._tabs.setCurrentWidget(w._tab_map)
        w._tab_map._metric_combo.setCurrentText("Status")
        grab(f"{lab}_map_status")
        w._tabs.setCurrentWidget(w._stats_stack)
        grab(f"{lab}_stats")
        w._tabs.setCurrentWidget(w._rates_stack)
        grab(f"{lab}_rates")
    w._tabs.setCurrentWidget(w._tab_hist)
    w._tab_hist.refresh(force=True)
    grab("history")
    sb = getattr(w, "_full_share_sb", None)
    if sb is not None:
        saved = dict(w._section_state)
        w._set_all_sections(True)
        app.processEvents()
        grab("sidebar_blink_lines", sb.parentWidget().parentWidget())
        # Never leave the operator's saved section state changed by a render.
        for k, v in saved.items():
            w._section_state[k] = v
        pm.save_section_state(saved)
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
