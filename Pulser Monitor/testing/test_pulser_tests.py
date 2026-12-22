"""Pulser tests left out: the fixed periods in `_PULSER_TEST_PERIODS` (the pulsers of an
array switched off one by one for the reference photos) are neither read nor judged.

Synthetic frames from test_pulser.py (5 s apart). Offscreen, nothing on screen, the
keyboard focus is never taken.

Checked:
- the periods: DA1-DA3 on 1 Dec 2026, DA4 on 3 Dec 2026, Prague times; clipped to a
  window; nothing for another day or array
- the frames listed for a scan skip the array's own period only
- a period over made-up frames: no events inside it, the gate note says so, the time is
  counted as left out; outside the window nothing changes

    python testing/test_pulser_tests.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "pulser_tests"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


def hm(ns):
    return pm._ns_to_dt(ns).strftime("%d.%m. %H:%M:%S")


print("\nThe periods")
got = {c: [(hm(a), hm(b)) for a, b in pm._left_out_spans(c)] for c in pm.CAMERAS}
want = {"PD1M1": [("01.12. 10:14:15", "01.12. 10:31:55")],
        "PD2M1": [("01.12. 10:37:45", "01.12. 10:53:10")],
        "PD3M1": [("01.12. 10:52:50", "01.12. 11:12:00")],
        "PD4M1": [("03.12. 11:53:30", "03.12. 12:08:30")]}
check("each array's period, Prague time", got == want, str(got))
day1 = pm._cet_ns("2026-12-01 00:00:00")
day2 = pm._cet_ns("2026-12-02 00:00:00")
check("DA4 has none on 1.12.", pm._left_out_spans("PD4M1", day1, day2) == [])
cut = pm._left_out_spans("PD1M1", pm._cet_ns("2026-12-01 10:20:00"), day2)
check("clipped to the window", [(hm(a), hm(b)) for a, b in cut]
      == [("01.12. 10:20:00", "01.12. 10:31:55")], str(cut))

print("\nNot read")
lo, hi = pm._cet_ns("2026-12-01 10:00:00"), pm._cet_ns("2026-12-01 12:00:00")
act = pm._listing_spans("PD1M1", None, None, lo, hi)
mid = pm._cet_ns("2026-12-01 10:20:00")
check("DA1: a frame inside the period is not listed", not act.contains(mid))
check("DA1: frames before and after are", act.contains(lo + 60 * pm._NS_PER_S)
      and act.contains(pm._cet_ns("2026-12-01 10:40:00")))
check("DA4 on 1.12.: the whole window", pm._listing_spans("PD4M1", None, None, lo, hi) is None)
gate = pm._SpanSet([(lo, pm._cet_ns("2026-12-01 10:25:00"))])
act2 = pm._listing_spans("PD1M1", gate, None, lo, hi)
check("with the hour gate: the gate's time less the period",
      act2.contains(lo + 60 * pm._NS_PER_S) and not act2.contains(mid)
      and not act2.contains(pm._cet_ns("2026-12-01 10:40:00")))

print("\nNot judged")
rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for r in rois:
    t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
    r.ref_brightness, r.ref_contrast = t, c
rng = np.random.default_rng(5)
EIGHT = ["A2", "B2", "C2", "D2", "E2", "A3", "B3", "C3"]
script = [(20, "ok", None)]
for n in EIGHT:
    script += [(4, "dark", [n]), (3, "ok", None)]
script += [(30, "ok", None)]
s1 = tp.build(rois, ref, script, rng)
t0, t1 = s1[0].ts_ns, s1[-1].ts_ns
p0 = t0 + 15 * 5 * pm._NS_PER_S            # from shortly before the first switched off
p1 = t0 + (20 + 8 * 7 + 5) * 5 * pm._NS_PER_S
saved = dict(pm._LEFT_OUT_SPANS)
pm._LEFT_OUT_SPANS[tp.CAM] = [(p0, p1)]
try:
    w = pm.PulserMonitorWidget()
    w._results_by_camera = {tp.CAM: list(s1)}
    w._scan_rois = {tp.CAM: list(rois)}
    w._scan_params = pm.AnalysisParams()
    w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(t0), pm._ns_to_dt(t1)
    w._start_dt, w._end_dt = w._scan_start_dt, w._scan_end_dt
    jb = w._analysis_job(tp.CAM)
    check("the job carries the period", jb is not None and jb.get("tests_out") == [(p0, p1)],
          str(jb and jb.get("tests_out")))
    check("…and leaves it out", jb["excluded"] is not None
          and jb["excluded"].contains((p0 + p1) // 2))
    a = pm._analyse_leaving_tests(jb)
    left = [st.name for st in a.stats if st.events and st.name in EIGHT]
    check("no events inside it", not left, str(left))
    check("recorded on the result", a.tests_out == [(p0, p1)])
    check("the gate note says so", any("pulser test" in g for g in a.gate_notes),
          str(a.gate_notes))
    check("counted as left out time", a.excluded_total_ns >= (p1 - p0) * 0.9,
          f"{a.excluded_total_ns / 1e9:.0f} s")
    pm._LEFT_OUT_SPANS[tp.CAM] = [(t1 + 3600 * pm._NS_PER_S, t1 + 7200 * pm._NS_PER_S)]
    jb2 = w._analysis_job(tp.CAM)
    none_out = not jb2["tests_out"]
    a2 = pm._analyse_leaving_tests(jb2)
    n2 = sum(1 for st in a2.stats if st.events and st.name in EIGHT)
    check("a period outside the window changes nothing", none_out and n2 == 8, str(n2))
finally:
    pm._LEFT_OUT_SPANS.clear()
    pm._LEFT_OUT_SPANS.update(saved)

print()
if failures:
    print(f"FAILED ({len(failures)}): " + "; ".join(failures))
    sys.exit(1)
print("All passed.")
