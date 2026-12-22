"""Every blink carries its intensity drop in percent, and the two blink lines ('Dark below',
'Full blink below') only filter what was measured: changing them and pressing "Apply
changes" re-counts the finished scan from the frames already read, without a new scan.

Scripted on synthetic frames cut out of the real all-alive reference (as test_blinks.py):
  - pulser FULL goes out completely       -> drop ~100 %, a full blink at any setting;
  - pulser HALF fires at 45 %             -> drop ~55 %, a full blink at the defaults,
                                             a partial one with 'Full blink below' 0.35;
  - pulser WEAK fires at 85 %             -> drop ~15 %, not counted at 'Dark below' 0.80,
                                             counted (partial) at 0.90.

Run from the program folder:  python testing/test_drop_filter.py
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402
import test_blinks as tb  # noqa: E402

S, T0, CAM = tb.S, tb.T0, tb.CAM
FULL, HALF, WEAK = "C4", "B6", "E3"
failures = tb.failures


def build(rois, ref):
    fr = tb.Frames(rois, ref)
    seconds = []
    for s in range(0, 20):
        seconds.append((s, dict(scale=0.28)))
    for s in range(20, 320):
        kw = {}
        if s == 120:
            kw["dark"] = (FULL,)
        elif s == 160:
            kw["dim"] = {HALF: 0.45}
        elif s == 200:
            kw["dim"] = {WEAK: 0.85}
        seconds.append((s, kw))
    samples = fr.samples(seconds)
    full = [(T0 + 20 * S, T0 + 320 * S)]
    # 'Dark below' set to 0.80 here: the default is 0.95 since 17 Dec 2026, under which
    # WEAK (85 %) is a blink already; this test is about the lines filtering, not defaults.
    p = pm.AnalysisParams(blink_below=0.80)
    cp = pm.CamPower(
        cam=CAM, full_spans=full, lit_spans=[(T0, T0 + 320 * S)],
        warm_spans=[(T0, T0 + 20 * S)],
        judged_spans=[(a + int(p.edge_start_s * S), b - int(p.edge_end_s * S)) for a, b in full],
        has_energy=True,
        dips=[(T0 + 120 * S, T0 + 120 * S, -0.035), (T0 + 160 * S, T0 + 160 * S, -0.02),
              (T0 + 200 * S, T0 + 200 * S, -0.004)])
    return samples, cp, p


def blinks_of(an):
    """{name: [(drop %, partial)]} of every blink."""
    out = {}
    for st in an.stats:
        for ev in st.events:
            if ev.is_blink:
                out.setdefault(st.name, []).append((pm._drop_pct(ev), ev.partial))
    return out


def test_drop_text():
    tb._say("\nDrop in percent")
    ev = pm.DropoutEvent(start_ns=0, min_score=0.42)
    tb.check("score 0.42 is a 58 % drop", pm._drop_text(ev), "58 %")
    tb.check("no score: a dash", pm._drop_text(pm.DropoutEvent(start_ns=0)), "—")
    tb.check("score below zero clips at 100 %", pm._drop_pct(
        pm.DropoutEvent(start_ns=0, min_score=-0.1)), 100.0)


def test_analysis(rois, ref):
    tb._say("\nThe blink lines as filters, straight on the analysis")
    samples, cp, p = build(rois, ref)
    an = pm.analyze_camera(rois, samples, p, power=cp)
    b = blinks_of(an)
    tb.check("dark below 0.80: FULL and HALF blink, WEAK does not", sorted(b),
             sorted([FULL, HALF]))
    tb.check("FULL dropped ~100 %", b[FULL][0][0] > 90, True)
    tb.check("HALF dropped ~55 % and is a full blink",
             (45 < b[HALF][0][0] < 65, b[HALF][0][1]), (True, False))
    import dataclasses
    an2 = pm.analyze_camera(rois, samples,
                            dataclasses.replace(p, blink_below=0.90, full_below=0.35),
                            power=cp)
    b2 = blinks_of(an2)
    tb.check("dark below 0.90: WEAK counted too", sorted(b2), sorted([FULL, HALF, WEAK]))
    tb.check("WEAK dropped ~15 % and is partial",
             (8 < b2[WEAK][0][0] < 22, b2[WEAK][0][1]), (True, True))
    tb.check("full below 0.35: HALF is now partial", b2[HALF][0][1], True)
    return samples, cp, p, an


def test_gui_recount(rois, samples, cp, p, an):
    tb._say("\nChanging the boxes re-counts the finished scan, no new scan")
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    w = pm.PulserMonitorWidget()          # never shown: focus is never taken
    w._results_by_camera = {CAM: samples}
    w._scan_rois = {CAM: list(rois)}
    w._analysis_by_camera = {CAM: an}
    w._scan_params = p
    w._result_cam_combo.blockSignals(True)
    w._result_cam_combo.clear()
    w._result_cam_combo.addItem(CAM)
    w._result_cam_combo.setCurrentText(CAM)
    w._result_cam_combo.blockSignals(False)
    w._results = list(samples)
    w._rois = list(rois)
    # The job as the scan would give it, with this camera's power.
    w._analysis_job = lambda cam: dict(rois=list(rois), sample_points=list(samples),
                                       params=w._scan_params, power=cp)
    w._thr_sb.setValue(0.90)
    w._thr_low_sb.setValue(0.35)
    app.processEvents()
    # Since 21 Dec 2026 nothing is re-counted until "Apply changes" is pressed.
    tb.check("the change waits for Apply", w._analysis_by_camera[CAM] is an, True)
    tb.check("Apply is offered", w._btn_apply.isEnabled(), True)
    w._apply_settings()
    QThreadPool.globalInstance().waitForDone(60000)
    t_end = time.time() + 10
    new = w._analysis_by_camera[CAM]
    while new is an and time.time() < t_end:
        app.processEvents()
        new = w._analysis_by_camera[CAM]
    tb.check("the result was replaced", new is not an, True)
    b = blinks_of(new)
    tb.check("after the change WEAK is counted", WEAK in b, True)
    tb.check("the scan settings carry the new lines",
             (w._scan_params.blink_below, w._scan_params.full_below), (0.90, 0.35))
    tb.check("the samples were not touched", w._results_by_camera[CAM] is samples, True)


def main():
    rois, ref = tb.prepared()
    test_drop_text()
    samples, cp, p, an = test_analysis(rois, ref)
    test_gui_recount(rois, samples, cp, p, an)
    tb._say("")
    if failures:
        tb._say(f"{len(failures)} FAILED: {failures}")
        sys.exit(1)
    tb._say("all passed")


if __name__ == "__main__":
    main()
