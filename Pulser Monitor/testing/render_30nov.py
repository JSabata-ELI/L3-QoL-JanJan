"""Render the views changed on 30 Nov 2026 to PNG, to be looked at.

QT_QPA_PLATFORM=minimal:enable_fonts — real fonts, nothing on the screen, no focus taken.
    python testing/render_30nov.py [--out DIR]
"""
import argparse
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(os.environ.get("TEMP", "C:/Temp"))
                                         / "pulser_render_30nov"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    import test_blinks as tb
    rois, ref = tb.prepared()
    samples, an, *_rest = tb.build_day(rois, ref)
    cam = tb.CAM
    lo, hi = int(an.times_ns[0]), int(an.times_ns[-1]) + 1
    mid = (lo + hi) // 2
    an.rate_spans = {pm.RR_HIGH: [(lo, mid)], pm.RR_LOW: [(mid, hi)]}
    w = pm.PulserMonitorWidget()
    w.resize(1600, 1000)
    w._rois_by_camera[cam] = list(rois)
    w._results_by_camera = {cam: samples}
    w._analysis_by_camera = {cam: an}
    w._result_cam_combo.clear()
    w._result_cam_combo.addItem(cam)
    w._results = list(samples)
    w._rois = list(rois)
    w._tab_all.update_data(w._analysis_by_camera)
    w._render_all_tabs()
    w.show()
    app.processEvents()

    def grab(name):
        for _i in range(5):
            app.processEvents()
        w.grab().save(str(out / f"{name}.png"))

    w._tabs.setCurrentWidget(w._tab_map)
    grab("map_status")
    w._tab_map._rr_btns[2].click()
    grab("map_status_33hz")
    w._tab_map._rr_btns[0].click()
    w._tabs.setCurrentWidget(w._stats_stack)
    st = w._tab_stats
    grab("stats_totals")
    st._use_btns[1].click()
    st._log_chk.setChecked(True)
    grab("stats_timeline_log")
    st._use_btns[0].click()
    st._log_chk.setChecked(False)
    w._tabs.setCurrentWidget(w._rates_stack)
    rt = w._rates_stack.currentWidget()
    grab("rates")
    rt._h_all_chk.setChecked(True)
    rt._hv_btns[1].click()
    grab("rates_all_per_shots")
    rt._h_all_chk.setChecked(False)
    rt._hv_btns[0].click()
    w._tabs.setCurrentWidget(w._run_stack)
    w._tab_run._view_btns[1].click()
    grab("rungraph_2d")
    for chk in w._tab_run._filter_chks.values():
        chk.setChecked(True)
    grab("rungraph_2d_all_shown")
    w._tab_run._view_btns[0].click()
    # The Run Graph of the main window draws on demand; one on its own, with the data.
    pm._RunGraphTab._view = "2d"
    rg = pm._RunGraphTab()
    rg.resize(1300, 900)
    rg.update_data(samples, rois, an, 0.6, 0.4, cam)
    rg.show()
    for name, on in (("rungraph_own_default", None), ("rungraph_own_all", True)):
        if on is not None:
            for chk in rg._filter_chks.values():
                chk.setChecked(on)
        for _i in range(5):
            app.processEvents()
        rg.grab().save(str(out / f"{name}.png"))
    rg.close()
    print(f"written to {out}")
    w.close()


if __name__ == "__main__":
    main()
