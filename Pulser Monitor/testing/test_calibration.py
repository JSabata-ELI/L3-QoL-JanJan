"""Calibrate: the proposals land in the empty stretch between the two measured groups, and
too little data proposes nothing.

Synthetic scan with known groups:
  - pulser scores: healthy 1.00 ± 0.01, partial blinks down to 0.60-0.72, full ones to
    0.30-0.45            → Dark below between 0.72 and ~0.94, Full blink below 0.45-0.60;
  - frames read every 0.3 s, hiccups of 3 s, pauses of 300 s, stops of 2-90 min
                         → Gap factor 3.0, Outage from 30 s, Short stop ~13 min;
  - frame brightness: blank 0.04, warm-up 0.31, normal 1.0 → No-data level ~0.12.
Plus the window: built without being shown (offscreen), Apply puts values in the boxes.

    python testing/test_calibration.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []
NS = pm._NS_PER_S


def say(text):
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, ok, detail=""):
    say(f"  {'PASS' if ok else 'FAIL'}  {label} {detail}")
    if not ok:
        failures.append(label)


def make_scan(seed=1, n=20000, rois=40, warm_source="reference"):
    rng = np.random.default_rng(seed)
    sm = rng.normal(1.0, 0.01, size=(n, rois)).astype(np.float32)
    judge = [True] * n
    pos = 100
    for k in range(60):
        r = k % rois
        low = rng.uniform(0.60, 0.72) if k % 2 else rng.uniform(0.30, 0.45)
        sm[pos:pos + 3, r] = [0.9 * low + 0.1, low, 0.95 * low + 0.05]
        pos += 300
    t0 = 1_800_000_000 * NS
    trips = [pm.ArrayTrip(start_ns=t0 + i * 10 ** 13, end_ns=t0 + i * 10 ** 13 + int(m * 60 * NS),
                          kind=pm.GAP_SHORT) for i, m in enumerate((2, 3, 4, 40, 90))]
    a = pm.CameraAnalysis(stats=[], state_matrix=np.zeros((rois, n)), frame_nodata=[False] * n,
                          times_ns=[], trips=trips, score_matrix=sm)
    a.frame_judge = judge
    a.warm_level_source = warm_source
    a.array_level = [0.31] * 50 + [1.0] * (n - 50)
    # Frames read: 0.3 s apart with a little jitter, six 3 s hiccups, five 300 s pauses.
    samples, t = [], t0
    for i in range(6000):
        step = 0.3 + rng.uniform(-0.01, 0.01)
        if i % 1000 == 500:
            step = 3.0
        if i % 1200 == 700:
            step = 300.0
        t += int(step * NS)
        fm = 0.42 * (1 + rng.normal(0, 0.005))
        if 1000 <= i < 1100:
            fm = 0.018
        elif 2000 <= i < 2200:
            fm = 0.13
        samples.append(pm.SamplePoint(ts_ns=t, path=None, roi_means=[], frame_mean=fm))
    return {"PD1M1": a}, {"PD1M1": samples}


def by_key(sugs):
    return {s.key: s for s in sugs}


def main():
    params = pm.AnalysisParams()
    an, sm = make_scan()
    s = by_key(pm.calibrate(an, sm, params))
    for k, v in s.items():
        say(f"    {v.label:28s} now {v.now!s:6s} -> {v.value!s:6s} | {v.basis}")
    check("Dark below between partial blinks and ripple", s["dark"].value is not None
          and 0.74 <= s["dark"].value <= 0.92, s["dark"].value)
    check("Full blink below between full and partial", s["full"].value is not None
          and 0.46 <= s["full"].value <= 0.59, s["full"].value)
    check("Gap factor clears jitter, catches hiccups", s["gap"].value == 3.0, s["gap"].value)
    check("Outage from between hiccups and stops", s["outmin"].value == 30.0,
          s["outmin"].value)
    check("No-data level between blank and warm-up", s["nodata"].value is not None
          and 0.08 <= s["nodata"].value <= 0.18, s["nodata"].value)
    check("Warm-up level auto with reference images", s["warm"].value == 0.0)
    check("Short stop between quick and long stops", s["off"].value is not None
          and 5 <= s["off"].value <= 30, s["off"].value)
    check("Short stop not ticked by default (operator's number)", s["off"].tick is False)

    an2, sm2 = make_scan(warm_source="none")
    w = by_key(pm.calibrate(an2, sm2, params))["warm"]
    check("Warm-up level measured without reference", w.value == 0.31, w.value)

    tiny = pm.CameraAnalysis(stats=[], state_matrix=np.zeros((2, 5)), frame_nodata=[False] * 5,
                             times_ns=[], score_matrix=np.ones((5, 2), dtype=np.float32))
    tiny.frame_judge = [True] * 5
    t = by_key(pm.calibrate({"PD1M1": tiny}, {"PD1M1": []}, params))
    check("too little data proposes nothing",
          all(v.value is None or v.key == "warm" for v in t.values()),
          {k: v.value for k, v in t.items()})

    print("\nWindow and Apply")
    wdg = pm.PulserMonitorWidget()
    check("Calibrate off before a scan", wdg._btn_calibrate.isEnabled() is False)
    check("Calibrate sits in Detection",
          wdg._sections["detection"].isAncestorOf(wdg._btn_calibrate))
    sugs = pm.calibrate(an, sm, wdg._analysis_params())
    dlg = pm._CalibrateDialog(sugs, wdg._cal_fmt, wdg._apply_calibration, wdg)
    ticked = [x.key for x, c in zip(dlg._sugs, dlg._ticks) if c.isChecked()]
    check("Short stop unticked in the window", "off" not in ticked, ticked)
    dlg._apply()
    check("Apply sets Dark below", abs(wdg._thr_sb.value() - s["dark"].value) < 1e-9,
          wdg._thr_sb.value())
    check("Apply sets Full blink below",
          abs(wdg._thr_low_sb.value() - s["full"].value) < 1e-9, wdg._thr_low_sb.value())
    check("Short stop left alone", wdg._off_sb.value() == 8.0, wdg._off_sb.value())
    check("change logged", "Calibrate: Dark below" in wdg._log.toPlainText())

    print("\n" + ("ALL PASS" if not failures else f"FAILURES: {failures}"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
