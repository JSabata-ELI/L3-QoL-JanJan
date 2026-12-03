"""The array-stop kinds of 30 Oct 2026 and the operator's corrections of them.

  - a dead pulser tried again twice: one dead-pulser stop and two restart attempts, each
    its own row, each naming the pulser;
  - no culprit: short stop within 'Short stop up to', long stop after it — whatever the
    length inside those bands (manual and outage are not told apart any more);
  - kinds saved before 30 Oct ('manual', 'diodes_off', ...) map to the new ones;
  - a kind changed on the Statistics tab: shown with ✎, re-counted, written to the CSV,
    saved, and put back on a fresh result of the same day; set back, it is forgotten.

No window is shown (offscreen) and the corrections file is a temporary one.
    python testing/test_stop_kinds.py
"""
import csv
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
TMP = Path(tempfile.mkdtemp(prefix="pm_kinds_"))
pm.STOP_KINDS_PATH = TMP / "stop_kinds.json"
failures = []


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def main():
    rois = tp.load_rois()
    ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
    for r in rois:
        t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
        r.ref_brightness, r.ref_contrast = t, c
    rng = np.random.default_rng(5)
    victim = "C4"
    p = pm.AnalysisParams(dead_confirm_min=600.0)

    _say("A dead pulser, tried again twice")
    script = [(20, "ok", None), (7, "dark", [victim])]
    for _ in range(2):
        script += [(25, "blank", None), (6, "dark", [victim])]
    script += [(25, "blank", None), (20, "dark", [victim])]
    an = pm.analyze_camera(rois, tp.build(rois, ref, script, rng), p)
    kinds = [t.kind for t in an.trips]
    check("dead pulser, then two restart attempts", kinds[:3],
          [pm.GAP_DEAD, pm.GAP_RETRY, pm.GAP_RETRY])
    check("each attempt names the pulser", [t.retry_for for t in an.trips[1:3]],
          [victim, victim])
    check("...and says so in its label", an.trips[1].kind_label, f"restart attempt ({victim})")
    check("restart attempts count as outages (a pulser is to blame)",
          all(t.is_outage for t in an.trips[:3]), True)

    _say("\nRestart attempts end (30 Nov / 3 Dec 2026): at most four quick tries")
    s5 = [(20, "ok", None), (7, "dark", [victim])]
    for _ in range(5):
        s5 += [(25, "blank", None), (6, "dark", [victim])]
    s5 += [(25, "blank", None), (20, "dark", [victim])]
    a5t = pm.analyze_camera(rois, tp.build(rois, ref, s5, rng), p)
    check("a fifth try is judged on its own (the operators try 1-4 times)",
          [t.kind for t in a5t.trips][:6],
          [pm.GAP_DEAD] + [pm.GAP_RETRY] * 4 + [pm.GAP_SHORT])
    s_run = [(20, "ok", None), (7, "dark", [victim]), (25, "blank", None),
             (150, "dark", [victim]), (25, "blank", None), (20, "ok", None)]
    a_run = pm.analyze_camera(rois, tp.build(rois, ref, s_run, rng), p)
    check("a 12-min run with the pulser dark is no restart attempt",
          [t.kind for t in a_run.trips][1:2], [pm.GAP_SHORT])
    s_lit = [(20, "ok", None), (7, "dark", [victim])]
    for _ in range(3):
        s_lit += [(25, "blank", None), (6, "dark", [victim])]
    s_lit += [(25, "blank", None), (20, "ok", None)]
    a_lit = pm.analyze_camera(rois, tp.build(rois, ref, s_lit, rng), p)
    check("dark through 3 restarts, lit later: the culprit stop is a dead pulser",
          [t.kind for t in a_lit.trips],
          [pm.GAP_DEAD, pm.GAP_RETRY, pm.GAP_RETRY, pm.GAP_RETRY])

    _say("\nA kind changed by hand re-classifies the pulser (18 Nov 2026)")
    dead_frames = tp.build(rois, ref, script, np.random.default_rng(5))
    base = pm.analyze_camera(rois, dead_frames, p)
    s0 = base.trips[0].start_ns
    by = {s.name: s for s in base.stats}
    check("by the program: the culprit is dead", by[victim].is_dead, True)
    as_trip = pm.analyze_camera(rois, dead_frames, p,
                                kind_overrides=[(s0, pm.GAP_TRIP)])
    by_t = {s.name: s for s in as_trip.stats}
    check("called a pulser trip: shown as changed",
          (as_trip.trips[0].kind, as_trip.trips[0].kind_auto, as_trip.trips[0].edited),
          (pm.GAP_TRIP, pm.GAP_DEAD, True))
    check("...the pulser is no longer counted dead", by_t[victim].is_dead, False)
    check("...its dark run is a trip", [ev.kind for ev in by_t[victim].events][:1],
          [pm.KIND_TRIP])
    as_short = pm.analyze_camera(rois, dead_frames, p,
                                 kind_overrides=[(s0, pm.GAP_SHORT)])
    by_s = {s.name: s for s in as_short.stats}
    check("called a short stop: the pulser caused no outage", by_s[victim].caused_trips, 0)
    check("...and took nobody down: no trip event",
          pm.KIND_TRIP in [ev.kind for ev in by_s[victim].events], False)
    check("...not an outage", as_short.trips[0].is_outage, False)

    _say("\nA long stop with a culprit is not an outage it caused")
    long_frames = tp.build(rois, ref, [(20, "ok", None), (6, "dark", [victim]),
                                       (120, "blank", None), (20, "ok", None)], rng)
    a_long = pm.analyze_camera(rois, long_frames, pm.AnalysisParams())
    check("a long stop, culprit named", ([t.kind for t in a_long.trips],
                                         a_long.trips[0].cause_names),
          ([pm.GAP_LONG], [victim]))
    check("...'Caused array outages' stays 0",
          {s.name: s for s in a_long.stats}[victim].caused_trips, 0)

    _say("\nNo culprit: short or long, nothing in between")
    for blank, want in ((20, pm.GAP_SHORT), (60, pm.GAP_SHORT), (120, pm.GAP_LONG)):
        a2 = pm.analyze_camera(rois, tp.build(
            rois, ref, [(20, "ok", None), (blank, "blank", None), (20, "ok", None)], rng),
            pm.AnalysisParams())
        check(f"{blank * 5} s down", [t.kind for t in a2.trips], [want])
        check("...not an outage", len(a2.outages), 0)

    _say("\nOld kind names")
    for old, new in (("manual", pm.GAP_SHORT), ("unexplained", pm.GAP_SHORT),
                     ("bigger_problem", pm.GAP_LONG), ("diodes_off", pm.GAP_LONG),
                     ("trip", pm.GAP_TRIP)):
        check(f"'{old}'", pm.ArrayTrip(0, 1, kind=old).kind, new)

    _say("\nChanging a kind on the Statistics tab")
    a3 = pm.analyze_camera(rois, tp.build(
        rois, ref, [(20, "ok", None), (20, "blank", None), (20, "ok", None)], rng),
        pm.AnalysisParams())
    tr = a3.trips[0]
    check("the program said short stop", (tr.kind, tr.edited), (pm.GAP_SHORT, False))
    tab = pm._StatsTab()
    seen = []
    tab.stop_kinds_changed.connect(seen.append)
    tab.update_data(tp.CAM, a3)
    cb = tab._tbl.cellWidget(0, 0)
    check("the kind is a drop-down with the five kinds", cb.count(), len(pm.GAP_KINDS))
    cb.setCurrentIndex(pm.GAP_KINDS.index(pm.GAP_LONG))
    app.processEvents()
    check("changed to long stop, marked edited", (tr.kind, tr.kind_auto, tr.edited),
          (pm.GAP_LONG, pm.GAP_SHORT, True))
    check("the other tabs were told", seen, [tp.CAM])
    cb = tab._tbl.cellWidget(0, 0)
    check("the row shows ✎", cb.currentText().startswith("✎"), True)
    use = pm._time_use(a3, a3.times_ns[0], a3.times_ns[-1])
    check("the time bar re-counted it as a long stop",
          [c[0] for c in use if c[0] in ("short stop", "long stop")], ["long stop"])
    out = TMP / "trips.csv"
    pm._write_trips_csv(str(out), tp.CAM, a3)
    row = next(csv.DictReader(out.open(encoding="utf-8")))
    check("the CSV has both verdicts", (row["kind"], row["kind_by_program"],
                                        row["changed_by_user"]),
          (pm.GAP_LONG, pm.GAP_SHORT, "1"))
    check("saved", pm._load_stop_kinds().get(tp.CAM, [{}])[0].get("kind"), pm.GAP_LONG)

    a4 = pm.analyze_camera(rois, tp.build(
        rois, ref, [(20, "ok", None), (20, "blank", None), (20, "ok", None)],
        np.random.default_rng(5)), pm.AnalysisParams())
    # The same stop, scanned again: a fresh result of the same frames.
    a4.trips[0].start_ns = tr.start_ns + 2 * pm._NS_PER_S
    check("a fresh scan of the same day gets it back", pm._apply_stop_kinds(tp.CAM, a4.trips),
          1)
    check("...as long stop, edited", (a4.trips[0].kind, a4.trips[0].edited),
          (pm.GAP_LONG, True))
    other = pm.analyze_camera(rois, tp.build(
        rois, ref, [(20, "ok", None), (20, "blank", None), (20, "ok", None)], rng),
        pm.AnalysisParams())
    other.trips[0].start_ns = tr.start_ns + 600 * pm._NS_PER_S
    check("a different stop is left alone", pm._apply_stop_kinds(tp.CAM, other.trips), 0)
    check("another array is left alone", pm._apply_stop_kinds("PD3M1", a4.trips[:0]), 0)

    cb = tab._tbl.cellWidget(0, 0)
    cb.setCurrentIndex(pm.GAP_KINDS.index(pm.GAP_SHORT))
    app.processEvents()
    check("set back to the program's verdict: not edited", (tr.kind, tr.edited),
          (pm.GAP_SHORT, False))
    check("...and forgotten", pm._load_stop_kinds().get(tp.CAM), [])
    tab.deleteLater()

    _say("\nIn the window: analysed off the GUI thread, a hand change re-counted")
    from PySide6.QtCore import QThreadPool
    import time as _time

    def _settle():
        t = _time.monotonic()
        while _time.monotonic() - t < 30:
            QThreadPool.globalInstance().waitForDone(50)
            app.processEvents()
            if QThreadPool.globalInstance().activeThreadCount() == 0:
                app.processEvents()
                break

    w = pm.PulserMonitorWidget()
    w._results_by_camera = {tp.CAM: list(dead_frames)}
    w._scan_rois = {tp.CAM: list(rois)}
    w._scan_params = p
    w._power_info = None
    w._excluded_spans = None
    w._scan_start_dt = pm._ns_to_dt(dead_frames[0].ts_ns)
    w._scan_end_dt = pm._ns_to_dt(dead_frames[-1].ts_ns)
    w._scanning = True
    w._btn_scan.setEnabled(False)
    pm.STOP_KINDS_PATH.write_text("{}", encoding="utf-8")
    w._finish_all_scans()
    check("Scan stays off while analysing", w._btn_scan.isEnabled(), False)
    _settle()
    an_w = w._analysis_by_camera.get(tp.CAM)
    check("analysed, Scan back on", (an_w is not None, w._btn_scan.isEnabled()),
          (True, True))
    check("the culprit dead, as by the program",
          {s.name: s for s in an_w.stats}[victim].is_dead, True)
    tr0 = an_w.trips[0]
    tr0.set_kind(pm.GAP_TRIP)
    pm._save_stop_kind(tp.CAM, tr0)
    w._on_stop_kinds_changed(tp.CAM)
    _settle()
    an_r = w._analysis_by_camera.get(tp.CAM)
    check("re-counted: a new analysis", an_r is not an_w, True)
    check("...the pulser no longer dead",
          {s.name: s for s in an_r.stats}[victim].is_dead, False)
    check("...the stop keeps the hand-set kind", (an_r.trips[0].kind, an_r.trips[0].edited),
          (pm.GAP_TRIP, True))
    w.deleteLater()

    _say("")
    _say("ALL PASS" if not failures else f"{len(failures)} FAILED: {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
