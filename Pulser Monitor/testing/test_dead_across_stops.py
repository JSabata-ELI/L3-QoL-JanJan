"""A dark run across array stops is ONE event, and dying takes restarts (23 Nov 2026).

The case that prompted it: DA4 D3 went dark on 8 Sep at 10:37 and stayed dark for three
weeks. Every long stop (lunch, night) closed its dark run as "still down" and the next
stretch opened a new "fault" — twenty-one open faults, and D3 never called dead. And a
pulser dark from the window start that was replaced during a long stop never got its
"back" time, so it was never shown as "dead — replaced".

The operators' rule: after a pulser goes out they try two or three restarts; one that does
not come is dead from the moment it went out until it lights again.

Scripted, five full-power stretches with 20-min stops between them (1 s frames):
  C4  lit, dark from 200 s to the end        -> one DEAD event from 200 s, still down
  E6  dark from the first frame, lit from S4 -> dead before the window, replaced, hatched
  B6  dark 500 s .. end of S1, lit at S2     -> one fault, back after the stop
  A3  dark 300 s .. 2100 s (one restart)     -> one fault, recovered at 2100 s, not dead

Run from the program folder:  python testing/test_dead_across_stops.py
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402
import test_blinks as tb  # noqa: E402

S, T0 = tb.S, tb.T0
check, _say = tb.check, tb._say


def secs(ev_ns):
    return None if ev_ns is None else int((ev_ns - T0) // S)


def main():
    rois, ref = tb.prepared()
    fr = tb.Frames(rois, ref)
    p = pm.AnalysisParams()
    e0, e1 = int(p.edge_start_s * S), int(p.edge_end_s * S)
    full_s = [(0, 600), (1800, 2400), (3600, 4200), (5400, 6000), (7200, 7800)]
    seconds = []
    for a, b in full_s:
        for s in range(a, b):
            dark = []
            if s >= 200:
                dark.append("C4")
            if s < 5400:
                dark.append("E6")
            if 500 <= s < 600:
                dark.append("B6")
            if 300 <= s < 2100:
                dark.append("A3")
            seconds.append((s, dict(dark=tuple(dark))))
    samples = fr.samples(seconds)
    full = [(T0 + a * S, T0 + b * S) for a, b in full_s]
    cp = pm.CamPower(cam=tb.CAM, full_spans=full, lit_spans=full,
                     judged_spans=[(a + e0, b - e1) for a, b in full], has_energy=False)
    an = pm.analyze_camera(rois, samples, p, power=cp, low_power=[],
                           window_ns=(T0, T0 + 7900 * S))
    by = {s.name: s for s in an.stats}

    _say("\nThe stops")
    check("only long stops, nobody to blame",
          {t.kind for t in an.trips}, {pm.GAP_LONG})

    _say("\nC4: lit, then dark for good")
    c4 = by["C4"]
    check("one event, not one per stretch", len(c4.events), 1)
    check("...dead", (c4.events[0].kind, c4.is_dead), (pm.KIND_DEAD, True))
    check("...from when it went out", secs(c4.dead_since_ns), 200)
    check("...still down", c4.dead_until_ns, None)
    check("...solid red, not hatched", c4.was_replaced, False)
    check("...not 'before the window'", c4.dead_before_window, False)
    check("...a death is no blink", c4.blinks, 0)
    check("the map cell says when", pm._dead_cell_text(c4).startswith("† "), True)

    _say("\nE6: dark from the first frame, replaced during a stop")
    e6 = by["E6"]
    check("one event", len(e6.events), 1)
    check("...dead", e6.events[0].kind, pm.KIND_DEAD)
    check("...before the window", e6.dead_before_window, True)
    check("...back when S4 ran", 5400 <= (secs(e6.dead_until_ns) or 0) <= 5400 + 60, True)
    check("...dead — replaced", e6.status_str, "dead — replaced")
    check("the chip says before and back",
          ("† before" in pm._dead_label(e6), "→" in pm._dead_label(e6)), (True, True))
    # 30 Nov 2026: the cell says it was dead from the start and when it lit again.
    cell = pm._dead_cell_text(e6)
    check("the map cell says dead at start and back",
          (cell.startswith("† start – "), cell.endswith("still dead")), (True, False))
    check("...compact on the All page",
          pm._dead_cell_text(e6, compact=True).startswith("† until "),
          True)
    check("...not dead the whole window (it lit again)", pm._dead_whole_window(e6), False)

    _say("\nB6: dark up to a stop, lit right after it")
    b6 = by["B6"]
    check("one fault", [ev.kind for ev in b6.events], [pm.KIND_FAULT])
    check("...back after the stop", b6.events[0].ended_by, "back after stop")
    check("...the outage is what was seen, not the 20-min stop",
          secs(b6.events[0].recovery_ns) <= 610, True)
    check("...not dead", b6.is_dead, False)

    _say("\nA3: dark through one restart, then lit")
    a3 = by["A3"]
    check("one fault", [ev.kind for ev in a3.events], [pm.KIND_FAULT])
    check("...recovered when it lit", 2100 <= secs(a3.events[0].recovery_ns) <= 2102, True)
    check("...one restart survived", a3.events[0].restarts, 1)
    check("...not dead", a3.is_dead, False)

    _say("\nThe restarts headline still counts outages only")
    check("no outages, no restarts", (len(an.outages), an.array_restarts), (0, 0))

    if tb.failures:
        _say(f"\n{len(tb.failures)} FAILED: {tb.failures}")
        sys.exit(1)
    _say("\nALL PASS")


if __name__ == "__main__":
    main()
