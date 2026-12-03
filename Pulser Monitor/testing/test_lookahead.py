"""The stop still open where the watched time ends, judged by reading past the end.

  - no look-ahead: as before — no culprit is a long stop, a culprit a pulser trip with
    fate 'not restarted';
  - back soon after the end, nobody dark first: a short stop;
  - not back within the look-ahead: a long stop, culprit or not;
  - a culprit, back after the end and lit again in the frames read there: a pulser trip,
    revived; still dark there: a dead pulser;
  - in every case the stop is cut at the watched end — nothing after it is counted;
  - `needs_lookahead` and `_watched_end` pick the right moment to read from.

No window is shown (offscreen); the frames are the real reference image, as in
test_pulser.py.
    python testing/test_lookahead.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402

failures = []
S = pm._NS_PER_S


def check(label, got, want):
    ok = got == want
    tp._say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def main():
    rois = tp.load_rois()
    ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
    for r in rois:
        t, _ring, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
        r.ref_brightness, r.ref_contrast = t, c
    rng = np.random.default_rng(11)
    victim = "C4"
    params = pm.AnalysisParams()

    def scene(culprit: bool):
        """Running, then (optionally) the victim dark, then the array off for the last
        two minutes of the window."""
        script = [(20, "ok", None)]
        if culprit:
            script.append((7, "dark", [victim]))
        script.append((24, "blank", None))
        samples = tp.build(rois, ref, script, rng)
        cut = samples[-1].ts_ns + tp.CADENCE_NS
        return samples, cut

    def after(cut: int, back_s: "float | None", victim_dark: bool = False,
              n_frames: int = 30) -> pm.Lookahead:
        la = pm.Lookahead(cut_ns=cut, horizon_ns=cut + 35 * 60 * S, read=True)
        if back_s is None:
            la.note = "not back"
            return la
        la.back_ns = cut + int(back_s * S)
        arr = ref.copy()
        if victim_dark:
            r = next(q for q in rois if q.name == victim)
            ring = pm._tile_floor_contrast(arr, r.x, r.y, r.w, r.h)[1]
            arr[r.y:r.y + r.h, r.x:r.x + r.w] = ring
        m, c, _fm = tp.measure(arr, rois)
        t0 = la.back_ns + 30 * S
        la.samples = [(t0 + i * tp.CADENCE_NS, list(m), list(c)) for i in range(n_frames)]
        la.frames = len(la.samples)
        la.note = "back"
        return la

    def run(samples, cut, la):
        return pm.analyze_camera(rois, samples, params, window_ns=(samples[0].ts_ns, cut),
                                 lookahead=la)

    tp._say("No culprit")
    samples, cut = scene(False)
    an = run(samples, cut, None)
    check("no look-ahead: long stop, as before", [t.kind for t in an.trips], [pm.GAP_LONG])
    an = run(samples, cut, after(cut, 180))
    check("back 3 min after the end: short stop", [t.kind for t in an.trips],
          [pm.GAP_SHORT])
    tr = an.trips[0]
    check("...cut at the watched end", tr.end_ns <= cut, True)
    check("...the return remembered", tr.back_after_ns, cut + 180 * S)
    check("...not an outage", len(an.outages), 0)
    an = run(samples, cut, after(cut, 9 * 60))
    check("back 9 min after the end: long stop", [t.kind for t in an.trips], [pm.GAP_LONG])
    an = run(samples, cut, after(cut, None))
    check("not back within the look-ahead: long stop", [t.kind for t in an.trips],
          [pm.GAP_LONG])

    tp._say("\nA pulser took it down")
    samples, cut = scene(True)
    an = run(samples, cut, None)
    check("no look-ahead: pulser trip, not restarted",
          ([t.kind for t in an.trips], an.trips[0].fates if an.trips else {}),
          ([pm.GAP_TRIP], {victim: "not restarted"}))
    an = run(samples, cut, after(cut, 120))
    check("back after the end and lit there: pulser trip, revived",
          ([t.kind for t in an.trips], an.trips[0].fates if an.trips else {}),
          ([pm.GAP_TRIP], {victim: "revived"}))
    check("...counted only up to the watched end", an.trips[0].end_ns <= cut, True)
    an = run(samples, cut, after(cut, 120, victim_dark=True))
    check("back after the end, still dark there: dead pulser",
          ([t.kind for t in an.trips], an.trips[0].fates if an.trips else {}),
          ([pm.GAP_DEAD], {victim: "dead"}))
    # Under two minutes of frames read after the return: too little to call it dead.
    an = run(samples, cut, after(cut, 120, victim_dark=True, n_frames=10))
    check("...only 45 s read there: not judged dead",
          an.trips[0].fates if an.trips else {}, {victim: "not judged after the window"})
    an = run(samples, cut, after(cut, None))
    check("not back within the look-ahead: long stop, culprit named",
          ([t.kind for t in an.trips], an.trips[0].cause_names if an.trips else []),
          ([pm.GAP_LONG], [victim]))

    tp._say("\nWhen to read past the end")
    end = 1_000_000 * S
    cp_run = pm.CamPower(cam=tp.CAM, full_spans=[(end - 3600 * S, end - 1 * S)])
    cp_off = pm.CamPower(cam=tp.CAM, full_spans=[(end - 3600 * S, end - 120 * S)])
    check("running at the end: nothing to read", pm.needs_lookahead(cp_run, end), False)
    check("off for the last 2 min: read past it", pm.needs_lookahead(cp_off, end), True)
    check("no dump bus: nothing to read", pm.needs_lookahead(None, end), False)
    check("never ran: nothing to read",
          pm.needs_lookahead(pm.CamPower(cam=tp.CAM), end), False)
    ex = pm._SpanSet([(end - 3 * 3600 * S, end)])
    check("window end inside gated-out time: the gate's start",
          pm._watched_end(end, ex), end - 3 * 3600 * S)
    check("no gate: the window end", pm._watched_end(end, None), end)

    tp._say("\n" + ("ALL PASS" if not failures else f"FAILURES: {failures}"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
