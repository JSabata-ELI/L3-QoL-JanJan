"""Offline check of the Pulser Monitor analysis engine.

Builds a synthetic frame sequence out of the real all-alive reference image, so the ROI
geometry, the floor-contrast measurement and the classifier are all exercised on real
pixels — only the failures are scripted.

The cases below are organised around the four things a dark run can be (dropout, fault,
trip, dead) and what a stop of the array can be (an archive gap that is no stop at all, a
manual stop, an outage with no pulser, switched off, a pulser trip, a dead pulser, a bigger
problem). Most of them exist because the analyser once got them wrong on a real day:
eleven healthy pulsers reported dead at the moment the array was switched off for the
evening, seventeen "array trips" from about eight, and the day's two genuinely dead pulsers
dated to a mid-morning trip they had nothing to do with.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

APP = Path(r"c:\Users\jan.moucka.eli-laser\OneDrive - ELI ERIC\ELI Beamlines\Python"
           r"\programy\L3-QoL-JanJan\Pulser Monitor")
sys.path.insert(0, str(APP))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402

CAM = "PD1M1"
CADENCE_NS = 5_000_000_000     # the real archives run ~5 s apart
T0 = 1_782_281_299_685_534_000

failures = []


def _say(text: str) -> None:
    """Print through whatever the console can encode.

    A Windows console here is cp1250, and the labels and values below legitimately contain
    en dashes and arrows — losing the whole test run to a UnicodeEncodeError in the reporting
    line would be absurd."""
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def load_rois():
    cfg = Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    return [pm.RoiDefinition.from_dict(r) for r in data["cameras"][CAM]]


def measure(arr, rois):
    """One frame -> (roi_means, roi_contrasts, frame_mean), same maths as the worker."""
    means, contrasts = [], []
    for r in rois:
        y0, y1 = max(0, r.y), min(arr.shape[0], r.y + r.h)
        x0, x1 = max(0, r.x), min(arr.shape[1], r.x + r.w)
        means.append(float(arr[y0:y1, x0:x1].mean()) if (x1 > x0 and y1 > y0) else 0.0)
        contrasts.append(pm._tile_floor_contrast(arr, r.x, r.y, r.w, r.h)[2])
    return means, contrasts, float(arr[::4, ::4].mean())


def blank_frame(shape, rng):
    """A frame with the diodes off, as the archiver really writes it.

    Not a dark frame: the camera's gain lifts pure sensor noise to a mid-grey, measured
    on 13 Aug at mean 0.36 with p1 0.19 / p99 0.57 and a vertical gradient — brighter
    than three quarters of a running frame. Reproducing that here is the point: a blank
    frame has to be recognised by its LACK OF STRUCTURE, not by being dim."""
    h, w = shape
    grad = np.linspace(0.30, 0.46, h, dtype=np.float32)[:, None]
    return np.clip(rng.normal(0.0, 0.085, (h, w)).astype(np.float32) + grad, 0, 1)


def build(rois, ref, script, rng):
    """script: list of (n_frames, kind, payload). Returns SamplePoints.

    Blank frames are measured once and reused: they differ only by noise, and generating a
    fresh 720x310 random array per frame made the longer scripts here take minutes."""
    samples, t = [], T0
    blank_cache = None
    for n, kind, payload in script:
        for _ in range(n):
            if kind == "blank":
                if blank_cache is None:
                    blank_cache = measure(blank_frame(ref.shape, rng), rois)
                m, c, fm = blank_cache
                m, c = list(m), list(c)
            else:
                arr = ref.copy()
                if kind == "warm":
                    arr *= payload
                elif kind == "dark":
                    for name in payload:
                        r = next(q for q in rois if q.name == name)
                        # A dead pulser's tile falls to the surrounding separator level.
                        ring = pm._tile_floor_contrast(arr, r.x, r.y, r.w, r.h)[1]
                        arr[r.y:r.y + r.h, r.x:r.x + r.w] = ring
                m, c, fm = measure(arr, rois)
            samples.append(pm.SamplePoint(t, None, m, fm, roi_contrasts=c))
            t += CADENCE_NS
    return samples


def kinds(st):
    """Event kinds of one pulser, in order — the whole verdict in one comparable value."""
    return [ev.kind for ev in st.events]


def main():
    global failures
    rois = load_rois()
    ref_path = pm._bundled_ref(CAM, "allgood")
    ref = pm._load_as_float32_gray(ref_path)
    _say(f"reference {ref_path.name}  {ref.shape}  mean={ref.mean():.4f}")

    # Reference levels in the config are the OLD (wrong-scale) ones; re-measure, exactly
    # as the v1->v2 migration does, so the test exercises the corrected pipeline.
    for r in rois:
        t, _ring, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
        r.ref_brightness, r.ref_contrast = t, c

    rng = np.random.default_rng(7)
    victim = "C4"     # a mid-array pulser, well away from the dim left column
    vi = next(i for i, r in enumerate(rois) if r.name == victim)

    # ── Test 1: dropout, fault, and a trip the victim caused ──────────────────
    _say("\nTest 1 — dropout / fault / caused trip / restart")
    samples = build(rois, ref, [
        (20, "ok", None),
        (1,  "dark", [victim]),        # 1 frame -> dropout (a flicker)
        (20, "ok", None),
        (8,  "dark", [victim]),        # 8 frames, array stays up -> fault
        (20, "ok", None),
        (6,  "dark", [victim]),        # dark past the flicker limit -> trip, and the cause
        (25, "blank", None),           # array down 125 s: empty, noise-only frames
        (20, "ok", None),              # switched back on
    ], rng)
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    st = {s.name: s for s in an.stats}[victim]
    check("victim event kinds", kinds(st), ["dropout", "fault", "trip"])
    check("victim dropouts", st.dropouts, 1)
    check("victim faults", st.faults, 1)
    check("victim trips", st.trips, 1)
    check("array outages", len(an.outages), 1)
    check("victim caused outages", st.caused_trips, 1)
    check("outage cause names", an.outages[0].cause_names if an.outages else [], [victim])
    check("array restarts", an.array_restarts, 1)
    others = [s.name for s in an.stats
              if s.name != victim and (s.dropouts or s.faults or s.trips or s.is_dead)]
    check("no other pulser flagged", others, [])
    # The dim left column used to be marked dead for a whole day by a global threshold.
    check("nothing dead", [s.name for s in an.stats if s.is_dead], [])
    # Uptime is over ARRAY-UP time now, so all forty share a denominator: the victim was
    # dark for 14 of the 94 frames the array was actually running.
    ups = {round(s.uptime_pct, 1) for s in an.stats if s.name != victim}
    check("healthy pulsers all at 100 %", ups, {100.0})
    check("victim below 100 %", st.uptime_pct < 95.0, True)

    # ── Test 1b: the fault/trip split is decided by the LOOK-AHEAD ────────────
    # Same length of dark run, twice; the only difference is whether the array falls after
    # it. This replaces the old "trip dropout", which called any dark run overlapping an
    # outage a trip and so counted 47 of them on a day with about eight.
    _say("\nTest 1b — same dark run: fault if the array holds, trip if it falls")
    # Six dark frames: past "Dropout up to" (5), within "Bypass" (7).
    stay = build(rois, ref, [(20, "ok", None), (6, "dark", [victim]), (20, "ok", None)], rng)
    fall = build(rois, ref, [(20, "ok", None), (6, "dark", [victim]),
                             (25, "blank", None), (20, "ok", None)], rng)
    an_s = pm.analyze_camera(rois, stay, pm.AnalysisParams())
    an_f = pm.analyze_camera(rois, fall, pm.AnalysisParams())
    check("array held -> fault", kinds({s.name: s for s in an_s.stats}[victim]), ["fault"])
    check("array fell -> trip", kinds({s.name: s for s in an_f.stats}[victim]), ["trip"])
    # The operator's Bypass (18 Nov 2026): dark for longer than 7 frames before the fall,
    # it did not take the array down — a fault, and the stop has no culprit.
    early = build(rois, ref, [(20, "ok", None), (9, "dark", [victim]),
                              (25, "blank", None), (20, "ok", None)], rng)
    an_e = pm.analyze_camera(rois, early, pm.AnalysisParams())
    check("dark 9 frames before the fall -> not the culprit",
          [t.cause_names for t in an_e.trips], [[]])
    check("...a fault", kinds({s.name: s for s in an_e.stats}[victim]), ["fault"])
    an_b = pm.analyze_camera(rois, early, pm.AnalysisParams(culprit_bypass_frames=10))
    check("...the culprit again with Bypass 10",
          [t.cause_names for t in an_b.trips], [[victim]])
    # Dark 3 frames, lit again for 2, dark again 5, then the fall: the same culprit, one
    # event (the operator's own example).
    burst = build(rois, ref, [(20, "ok", None), (3, "dark", [victim]), (2, "ok", None),
                              (5, "dark", [victim]), (25, "blank", None),
                              (20, "ok", None)], rng)
    an_u = pm.analyze_camera(rois, burst, pm.AnalysisParams())
    st_u = {s.name: s for s in an_u.stats}[victim]
    check("dark-lit-dark before the fall: the culprit",
          [t.cause_names for t in an_u.trips], [[victim]])
    check("...one event, a trip", kinds(st_u), ["trip"])
    check("...starting at its first dark frame",
          st_u.events[0].start_ns if st_u.events else None, burst[20].ts_ns)
    two = build(rois, ref, [(20, "ok", None), (2, "dark", [victim]), (25, "blank", None),
                            (20, "ok", None)], rng)
    check("dark only 2 frames before the fall -> no culprit",
          [t.cause_names for t in pm.analyze_camera(rois, two, pm.AnalysisParams()).trips],
          [[]])

    # ── Test 2: warm-up ───────────────────────────────────────────────────────
    # The real warm-up level, measured on 2026-08-13/14 across all four cameras, is
    # 0.27-0.35 of normal — well BELOW the OFF threshold, so this is the case that would
    # report the whole array as dropped out if warm-up were not found first.
    _say("\nTest 2 — warm-up (array at the real ~0.28 of normal)")
    warm_factor = 0.28
    warm_arr = ref * warm_factor
    for r in rois:
        t, _ring, c = pm._tile_floor_contrast(warm_arr, r.x, r.y, r.w, r.h)
        r.warm_brightness, r.warm_contrast = t, c
    samples = build(rois, ref, [
        (30, "warm", warm_factor),
        (40, "ok", None),
        (15, "warm", warm_factor),
        (20, "ok", None),
    ], rng)
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    check("warm level source", an.warm_level_source, "reference")
    check("warm level ≈ 0.28", round(an.warm_level_used, 2), 0.28)
    check("warm-up windows", len(an.warmup_windows), 2)
    check("warm-up frames", sum(an.frame_warmup), 45)
    check("warm-up is not mistaken for no-data", sum(an.frame_nodata), 0)
    check("warm-up is not an outage", len(an.outages), 0)
    check("no events while warming",
          sum(s.total_off_events for s in an.stats), 0)
    check("nothing dead while warming", [s.name for s in an.stats if s.is_dead], [])
    # 30 + 15 warm frames, each covering one 5 s interval up to the first normal frame.
    check("warm-up total", pm._fmt_dur(an.warmup_total_ns), "3m 45s")
    # Warm-up must be OUTSIDE the uptime denominator: it is its own category, not run time.
    check("array-up time excludes warm-up",
          pm._fmt_dur(an.array_up_ns), pm._fmt_dur(59 * CADENCE_NS))

    # ── Test 2b: nothing is judged inside a warm-up stretch ───────────────────
    # This used to assert the opposite. Judging inside warm-up means dividing each score by
    # the warm ratio (~0.28), i.e. multiplying by ~3.6 — which makes a genuinely dead pulser
    # read as alive. That fake ON is what dated the two real deaths of 4 Aug to a
    # mid-morning trip instead of to the first frame of the day.
    _say("\nTest 2b — warm-up frames are not judged at all")
    samples = build(rois, ref, [(10, "ok", None), (10, "warm", warm_factor)], rng)
    for sp in samples[10:]:           # blank out the victim in the warm frames only
        sp.roi_contrasts[vi] = 0.0
        sp.roi_means[vi] = 0.0
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    st = {s.name: s for s in an.stats}[victim]
    check("warm-up still detected", sum(an.frame_warmup), 10)
    check("no verdict from warm frames", kinds(st), [])
    check("nobody flagged", [s.name for s in an.stats if s.is_dead], [])

    # ── Test 3: a pulser dark for the whole window ────────────────────────────
    _say("\nTest 3 — pulser dark for the whole window is dead")
    p_fast = pm.AnalysisParams(dead_confirm_min=1.0)   # 60 s, so 40 frames suffice
    samples = build(rois, ref, [(40, "dark", [victim])], rng)
    an = pm.analyze_camera(rois, samples, p_fast)
    st = {s.name: s for s in an.stats}[victim]
    check("dead", st.is_dead, True)
    check("dead from the first frame", st.dead_since_ns, an.times_ns[0])
    check("still dark at the end", st.dead_until_ns, None)
    check("only the victim is dead", [s.name for s in an.stats if s.is_dead], [victim])
    # There is no "dead from start" category any more; the timestamp says it.
    check("no dead-from-start attribute", hasattr(st, "dead_from_start"), False)

    # ── Test 3b: a window where the diodes were off the whole time ────────────
    _say("\nTest 3b — window with the array never up")
    samples = build(rois, ref, [(380, "blank", None)], rng)
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    check("every frame is no-data", sum(an.frame_nodata), 380)
    check("nothing reported dead", [s.name for s in an.stats if s.is_dead], [])
    check("one stretch covering the window", len(an.trips), 1)
    check("read as a long stop, not an outage", an.trips[0].kind, pm.GAP_LONG)
    check("no outages", len(an.outages), 0)

    # ── Test 4: debounce must not silently delete a flicker ───────────────────
    _say("\nTest 4 — default debounce keeps single-frame flickers")
    samples = build(rois, ref, [(15, "ok", None), (1, "dark", [victim]),
                                (15, "ok", None)], rng)
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    check("flicker kept at debounce=1", {s.name: s for s in an.stats}[victim].dropouts, 1)
    an2 = pm.analyze_camera(rois, samples, pm.AnalysisParams(debounce=2))
    check("flicker erased at debounce=2", {s.name: s for s in an2.stats}[victim].dropouts, 0)

    # ── Test 5: a short gap in the archive is not an outage ───────────────────
    # At 3.3 Hz the cadence is 0.30 s, so without a floor in real SECONDS a gap of barely
    # over a second became an "array trip". One day reported 17 of them, and 17 restarts.
    _say("\nTest 5 — a short archive gap is a gap, not an outage")
    samples = build(rois, ref, [(20, "ok", None), (8, "blank", None), (20, "ok", None)], rng)
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    check("45 s of nothing is no outage", len(an.outages), 0)
    check("no ArrayTrip emitted at all", len(an.trips), 0)
    check("no restart counted", an.array_restarts, 0)
    check("nobody blamed, nobody dead",
          [s.name for s in an.stats if s.is_dead or s.trips], [])
    # It still has to break the run: joining ON->ON across it would claim the pulsers were
    # observed running through time nobody measured.
    check("the gap is still no-data", sum(an.frame_nodata) > 0, True)

    # ── Test 6: what became of the pulser that took the array down ────────────
    # The operator's rule (27 Oct 2026): it may light again only on the second or third
    # restart — then it REVIVED, however many short stops it took. Never lit again after
    # the restarts: DEAD. Lit again only after a long pause (a new pulser takes 40-90 min,
    # or it happened overnight): it was REPLACED, and it still died that day. The stops
    # in between, with the culprit still dark and nothing new going dark first, are the
    # operator trying it again: RESTART ATTEMPTS for that pulser (30 Oct 2026).
    _say("\nTest 6 — the culprit revives, dies, or is replaced")
    p_rs = pm.AnalysisParams(dead_confirm_min=600.0)   # the never-lit clock out of the way
    def outage_script(n_outages, blank=25, lit_after=True):
        script = [(20, "ok", None), (7, "dark", [victim])]
        for _ in range(n_outages):
            script += [(blank, "blank", None), (6, "dark", [victim])]
        return script + [(blank, "blank", None)] + ([(20, "ok", None)] if lit_after else
                                                    [(20, "dark", [victim])])
    # 3 Dec 2026: dead when it does not light on the second or third revival
    # (`dead_restarts` default 3); lit on the third is revived.
    p_rs = pm.AnalysisParams(dead_confirm_min=600.0)
    check("default: dead after 3 restarts", p_rs.dead_restarts, 3)
    script2 = build(rois, ref, outage_script(2), rng)
    an3 = pm.analyze_camera(rois, script2, p_rs)
    st3 = {s.name: s for s in an3.stats}[victim]
    check("lit on the third restart -> revived, a trip", kinds(st3), ["trip"])
    check("...not dead", st3.is_dead, False)
    check("the first stop is a pulser trip, the rest restart attempts for it",
          [t.kind for t in an3.trips], [pm.GAP_TRIP, pm.GAP_RETRY, pm.GAP_RETRY])
    check("...each attempt names the pulser", [t.retry_for for t in an3.trips[1:]],
          [victim, victim])
    check("the culprit's fate is recorded", an3.trips[0].fates, {victim: "revived"})
    # Set to 2: the same day is a death, its two tries restart attempts.
    an2r = pm.analyze_camera(rois, script2,
                             pm.AnalysisParams(dead_confirm_min=600.0, dead_restarts=2))
    check("dead after 2 set: lit on the third -> dead",
          kinds({s.name: s for s in an2r.stats}[victim]), ["dead"])
    check("...a dead pulser, then restart attempts",
          [t.kind for t in an2r.trips], [pm.GAP_DEAD, pm.GAP_RETRY, pm.GAP_RETRY])
    # Lit only on the fourth revival: dead (until it lit), all three tries listed.
    an4 = pm.analyze_camera(rois, build(rois, ref, outage_script(3), rng), p_rs)
    check("lit only on the fourth restart -> dead",
          kinds({s.name: s for s in an4.stats}[victim]), ["dead"])
    check("...a dead pulser and three restart attempts",
          [t.kind for t in an4.trips],
          [pm.GAP_DEAD, pm.GAP_RETRY, pm.GAP_RETRY, pm.GAP_RETRY])
    an_d = pm.analyze_camera(rois, build(rois, ref, outage_script(2, lit_after=False), rng),
                             p_rs)
    st_d = {s.name: s for s in an_d.stats}[victim]
    check("never lit again after the restarts -> dead", st_d.is_dead, True)
    check("...one death", kinds(st_d), ["dead"])
    check("...and the stop it caused is a dead pulser", an_d.trips[0].kind, pm.GAP_DEAD)
    check("...the two tries after it are restart attempts, each its own row",
          [t.kind for t in an_d.trips[1:3]], [pm.GAP_RETRY, pm.GAP_RETRY])
    # 400 blank frames at 5 s = 33 min: back only after a long pause -> a new pulser.
    an_r = pm.analyze_camera(rois, build(rois, ref, outage_script(0, blank=400), rng), p_rs)
    st_r = {s.name: s for s in an_r.stats}[victim]
    check("lit again only after a long pause -> replaced", st_r.status_str,
          "dead — replaced")
    check("...the stop is a dead pulser", [t.kind for t in an_r.trips], [pm.GAP_DEAD])
    check("...fate replaced", an_r.trips[0].fates, {victim: "replaced"})

    # ── Test 6b: the two ways of being dead, and the one that is not ──────────
    # The operator's definition: dead is a pulser that was restarted and did not come back,
    # or one that never lit at all today. A pulser that ran, went out and then simply sat
    # there while NOBODY restarted the array is neither — it was never asked to come back,
    # so nothing about it has been demonstrated. The clock used to kill it anyway, which
    # turned a long harmless fault into a death and dated it to the wrong minute.
    _say("\nTest 6b — the clock only kills a pulser that never lit")
    never = "D2"          # dark from the very first frame
    p_fast = pm.AnalysisParams(dead_confirm_min=1.0)   # 60 s, so 12 frames is plenty
    samples = build(rois, ref, [(20, "dark", [never]),
                                (60, "dark", [never, victim])], rng)
    an = pm.analyze_camera(rois, samples, p_fast)
    by = {s.name: s for s in an.stats}
    check("never lit -> dead", by[never].is_dead, True)
    check("dead from the first frame", by[never].dead_since_ns, an.times_ns[0])
    check("ran, then went dark, nobody restarted -> not dead", by[victim].is_dead, False)
    check("...it is a fault", kinds(by[victim]), ["fault"])
    check("only the never-lit one is dead",
          [s.name for s in an.stats if s.is_dead], [never])

    # ── Test 7: the 17:07 case — the array going off is not forty deaths ──────
    # The array powers down at the end of the day. During the ramp the weakest pulsers read
    # OFF for about a second, and then the samples stop. The old code called every one of
    # those a death: eleven of them, all stamped with the same minute.
    _say("\nTest 7 — the array being switched off is not a death")
    samples = build(rois, ref, [
        (60, "ok", None),
        (2,  "dark", [victim]),        # the dimming ramp, ~10 s
        (380, "blank", None),          # diodes off for the rest of the window
    ], rng)
    an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
    st = {s.name: s for s in an.stats}[victim]
    check("nothing dead", [s.name for s in an.stats if s.is_dead], [])
    check("the ramp is a dropout", kinds(st), ["dropout"])
    check("the shutdown is a long stop",
          [t.kind for t in an.trips], [pm.GAP_LONG])
    check("not an outage", len(an.outages), 0)
    check("not a restart", an.array_restarts, 0)

    # ── Test 8: what a stop was, by culprit and by length ────────────────────
    # The operator's table (revised 30 Oct 2026): nothing dark first and back within 8 min
    # — a short stop, whatever its length (a manual stop of ours and the array going down
    # with nobody to blame look the same in the frames); longer — a long stop, culprit or
    # not; a pulser dark right up to it and back within 8 min — a pulser trip.
    _say("\nTest 8 — short stop / long stop / pulser trip")
    def stop_of(blank, culprit):
        script = [(20, "ok", None)]
        if culprit:
            script.append((7, "dark", [victim]))
        script += [(blank, "blank", None), (20, "ok", None)]
        return pm.analyze_camera(rois, build(rois, ref, script, rng), pm.AnalysisParams())
    an = stop_of(20, False)           # ~105 s
    check("nothing dark first, back in under 3 min -> short stop",
          [t.kind for t in an.trips], [pm.GAP_SHORT])
    check("a short stop is not an outage", len(an.outages), 0)
    check("...nor a restart", an.array_restarts, 0)
    an = stop_of(60, False)           # ~5 min
    check("nothing dark first, 3-8 min -> still a short stop",
          [t.kind for t in an.trips], [pm.GAP_SHORT])
    check("...not counted as an outage", len(an.outages), 0)
    an = stop_of(120, False)          # ~10 min
    check("nothing dark first, over 8 min -> long stop",
          [t.kind for t in an.trips], [pm.GAP_LONG])
    an = stop_of(20, True)            # ~105 s, but a pulser took it down
    check("a pulser dark right up to it -> pulser trip, however short",
          [t.kind for t in an.trips], [pm.GAP_TRIP])
    check("...the culprit named", an.trips[0].cause_names, [victim])
    check("...counted as an outage and a restart", (len(an.outages), an.array_restarts),
          (1, 1))
    an = stop_of(140, True)           # ~12 min, then it lit again
    check("a pulser took it down and it stayed down past 8 min -> long stop",
          [t.kind for t in an.trips], [pm.GAP_LONG])
    check("...the culprit still named", an.trips[0].cause_names, [victim])
    # A pulser dark only for a couple of frames before the array went off is the array
    # dimming as it goes off, not a culprit.
    short = build(rois, ref, [(20, "ok", None), (2, "dark", [victim]), (20, "blank", None),
                              (20, "ok", None)], rng)
    an = pm.analyze_camera(rois, short, pm.AnalysisParams())
    check("dark only 10 s before the stop is no culprit",
          [t.kind for t in an.trips], [pm.GAP_SHORT])

    _say("\n" + ("ALL PASS" if not failures else f"FAILURES: {failures}"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
