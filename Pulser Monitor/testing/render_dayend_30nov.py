"""Render the second round of 30 Nov 2026 changes to PNG, to be looked at: the Array stops
chart without the end-of-day switch-offs, the depth graph's log scale and marked bins,
the blink list under it and a blink's images in place of the day-by-day map.

QT_QPA_PLATFORM=minimal:enable_fonts — real fonts, nothing on the screen, no focus taken.
    python testing/render_dayend_30nov.py [--out DIR]
"""
import argparse
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(os.environ.get("TEMP", "C:/Temp"))
                                         / "pulser_render_dayend"))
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
    w = pm.PulserMonitorWidget()
    w.resize(1600, 1000)
    w._rois_by_camera[cam] = list(rois)
    w._scan_rois[cam] = list(rois)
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

    w._tabs.setCurrentWidget(w._stats_stack)
    grab("stats_stops")
    w._tabs.setCurrentWidget(w._rates_stack)
    rt = w._rates_stack.currentWidget()
    # Synthetic blinks all go to 0: give each blinking pulser a darker dead reading.
    for key in {(b.cam, b.name) for b in rt._model.blinks}:
        rt._model.pout.setdefault(key, -0.25)
    rt._redraw()
    grab("rates_depth")
    info = rt._depth_info
    if info:
        bins = info["bins"]
        d0 = info["known"][0][1]
        k = int(np.searchsorted(bins, d0, side="right")) - 1
        rt._on_press(SimpleNamespace(inaxes=rt._depth_ax, xdata=(bins[k] + bins[k + 1]) / 2,
                                     ydata=0.5, button=1))
        grab("rates_bin_marked")
        rt._btbl.selectRow(0)
        grab("rates_blink_images")
        rt._depth_log.setChecked(True)
        grab("rates_log")
    print(f"written to {out}")
    w.close()


if __name__ == "__main__":
    main()
