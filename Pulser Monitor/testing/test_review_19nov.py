"""The review of 19 Nov 2026 — no archiver, no share, no window shown.

  - time axis: horizontal ticks every ~5–10 % on round local times, the date under each
    day's first tick, or under the first and last inside one day;
  - uptime never prints 100 % for a pulser that was dark at all;
  - the dump bus over the whole window splits "no data" / gated-out time into pause,
    out of operation and below full power, and every "Where the time went" row adds up
    to the same window;
  - the Run Graph's time columns put the night band exactly where the night is;
  - playback keeps every frame around an event and stops at it;
  - "Blinks over time" bins are an hour on a multi-day window.

Run from the program folder:  python testing/test_review_19nov.py
"""
import os
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402

import main as pm  # noqa: E402

S = pm._NS_PER_S
H = 3600 * S
failures = []


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def local_ns(y, mo, d, h=0, mi=0) -> int:
    return int(datetime(y, mo, d, h, mi, tzinfo=pm._PLOT_TZ).timestamp()) * S


def num(ns) -> float:
    return float(pm._ns_to_num(ns))


def test_time_axis():
    _say("Time axis")
    lo, hi = local_ns(2026, 11, 9, 7), local_ns(2026, 11, 13, 21)
    ticks = pm._time_ticks(num(lo), num(hi), 1700, 58)
    # 9 Dec 2026: a tick every 2.5–5 % of the axis (twice as dense as before).
    check("4.5 days on a wide axis: 20–40 ticks", 20 <= len(ticks) <= 40, True)
    step_h = round((ticks[1] - ticks[0]) * 24, 3)
    check("…on a 4 h step", step_h, 4.0)
    labels = pm._time_labels(ticks)
    dated = [lb for lb in labels if "\n" in lb]
    check("a date under each day's first tick (5 days)", len(dated), 5)
    check("labels are 'HH:MM' + 'DD.MM.'", labels[0].split("\n")[1].endswith("."), True)
    lo, hi = local_ns(2026, 11, 12, 13), local_ns(2026, 11, 12, 18)
    ticks = pm._time_ticks(num(lo), num(hi), 1000, 58)
    labels = pm._time_labels(ticks)
    check("inside one day: date on first and last only",
          ["\n" in lb for lb in labels].count(True), 2)
    check("…first and last", ("\n" in labels[0], "\n" in labels[-1]), (True, True))
    check("13–18 h: 10–20 ticks", 10 <= len(ticks) <= 20, True)
    narrow = pm._time_ticks(num(lo), num(hi), 300, 58)
    check("a narrow axis gets fewer ticks (labels must fit)", len(narrow) <= 5, True)


def test_uptime_text():
    _say("Uptime text")
    st = SimpleNamespace(uptime_pct=99.9912, dark_time_ns=12 * S, is_dead=False)
    check("12 s dark out of 1.5 days is not 100 %", pm._uptime_text(st), "99.99%")
    st = SimpleNamespace(uptime_pct=99.99996, dark_time_ns=S, is_dead=False)
    check("even 99.99996 stays under 100", pm._uptime_text(st).startswith("100"), False)
    st = SimpleNamespace(uptime_pct=100.0, dark_time_ns=0, is_dead=False)
    check("never dark → 100%", pm._uptime_text(st), "100%")


def _analysis(t0, t1, lit, full, excluded=None, frames=None, hours=(7, 21)):
    cp = pm.CamPower(cam="PD3M1")
    cp.lit_all, cp.full_all, cp.whole_read = lit, full, True
    times = frames if frames is not None else list(range(t0, t1, 60 * S))
    n = len(times)
    return SimpleNamespace(
        power=cp, params=SimpleNamespace(gate_hour_start=hours[0], gate_hour_end=hours[1]),
        excluded=pm._SpanSet(excluded) if excluded else None, times_ns=times,
        trips=[], warmup_windows=[], frame_judge=[True] * n, frame_below_full=[False] * n,
        fleet=None)


def test_categories():
    _say("Pause / out of operation / below full power")
    t0 = local_ns(2026, 11, 11, 7)
    t1 = local_ns(2026, 11, 12, 21)
    # Full power 08:00–12:00 and 13:00–20:00 each day, lit below full 12:00–12:10.
    full, lit = [], []
    for d in (11, 12):
        full += [(local_ns(2026, 11, d, 8), local_ns(2026, 11, d, 12)),
                 (local_ns(2026, 11, d, 13), local_ns(2026, 11, d, 20))]
        lit += [(local_ns(2026, 11, d, 8), local_ns(2026, 11, d, 12, 10)),
                (local_ns(2026, 11, d, 13), local_ns(2026, 11, d, 20))]
    night = [(local_ns(2026, 11, 11, 21), local_ns(2026, 11, 12, 7))]
    a = _analysis(t0, t1, lit, full, excluded=night)
    cls = pm._power_classes(a, t0, t1)
    check("night is out of operation (10 h)", cls[pm.PCLS_OUT].total_ns, 10 * H)
    # pause: 07–08, 12:10–13, 20–21 on both days
    check("pause inside 07–21 with no voltage", cls[pm.PCLS_PAUSE].total_ns,
          2 * (H + 50 * 60 * S + H))
    check("below full power 12:00–12:10 twice", cls[pm.PCLS_BELOW].total_ns, 2 * 600 * S)
    # Frames only at full power: the time between is "no data" without the voltage.
    frames = [t for t in range(t0, t1, 60 * S)
              if any(s <= t < e for s, e in full)]
    a = _analysis(t0, t1, lit, full, excluded=night, frames=frames)
    a.frame_judge = [True] * len(frames)
    a.frame_below_full = [False] * len(frames)
    use = {lbl: ns for lbl, ns, _f, _i in pm._time_use(a, t0, t1)}
    check("the row adds up to the window", sum(use.values()), t1 - t0)
    check("the night is diodes off, not 'not analysed'",
          use.get("diodes off", 0) >= 10 * H, True)
    check("nothing is 'not analysed' (the array was off all night)",
          use.get("not analysed", 0), 0)
    check("lunch and evening are pause", use.get("pause", 0) > 0, True)
    check("no 'no data' left where the voltage explains it",
          use.get("no data", 0) <= 2 * 120 * S, True)


def test_fleet_row_total():
    _say("All four arrays row")
    t0, t1 = local_ns(2026, 11, 11, 7), local_ns(2026, 11, 12, 21)
    f = pm.FleetModes(periods=[
        pm.FleetPeriod(t0, local_ns(2026, 11, 11, 8), pm.MODE_OFF),
        pm.FleetPeriod(local_ns(2026, 11, 11, 8), local_ns(2026, 11, 11, 20), pm.MODE_RUN,
                       tuple(pm.CAMERAS)),
        pm.FleetPeriod(local_ns(2026, 11, 11, 20), t1, pm.MODE_OFF)])
    a = SimpleNamespace(params=SimpleNamespace(gate_hour_start=7, gate_hour_end=21))
    use = {lbl: ns for lbl, ns, _f, _i in pm._fleet_use(f, t0, t1, a)}
    check("adds up to the window", sum(use.values()), t1 - t0)
    check("the night is diodes off", use.get("diodes off"), 10 * H)


def test_time_grid():
    _say("Run Graph time columns")
    t0, t1 = local_ns(2026, 11, 11, 7), local_ns(2026, 11, 12, 21)
    full = [(local_ns(2026, 11, 11, 8), local_ns(2026, 11, 11, 20)),
            (local_ns(2026, 11, 12, 8), local_ns(2026, 11, 12, 20))]
    night = [(local_ns(2026, 11, 11, 21), local_ns(2026, 11, 12, 7))]
    frames = [t for t in range(t0, t1, 60 * S) if any(s <= t < e for s, e in full)]
    a = _analysis(t0, t1, full, full, excluded=night, frames=frames)
    disp = np.ones((1, len(frames)))
    img, edges = pm._states_on_time_grid(disp, frames, frames[0], frames[-1], a,
                                         n_cols=1440)
    mids = (edges[:-1] + edges[1:]) // 2
    in_night = (mids > night[0][0] + 60 * S) & (mids < night[0][1] - 60 * S)
    check("every night column is out of operation",
          bool(np.all(img[0, in_night] == 8.0)), True)
    eve = (mids > local_ns(2026, 11, 11, 20, 5)) & (mids < local_ns(2026, 11, 11, 20, 55))
    check("20–21 h with no voltage is pause", bool(np.all(img[0, eve] == 7.0)), True)
    day = (mids > local_ns(2026, 11, 11, 9)) & (mids < local_ns(2026, 11, 11, 19))
    check("full power stays ON", bool(np.all(img[0, day] == 1.0)), True)


def test_playback_plan():
    _say("Playback")
    t0 = local_ns(2026, 11, 12, 14)
    frames = [(t0 + i * 300_000_000, f"f{i}") for i in range(12000)]   # 1 h at 3.3 Hz
    ev_t = t0 + 1800 * S
    events = [(ev_t, 3, "C4 — dropout")]
    plan = pm._plan_playback(frames, events, t0, t0 + H)
    check("thinned to about the limit", len(plan) < 800, True)
    near = [ts for ts, _p in plan if abs(ts - ev_t) <= 3 * S]
    check("every frame within 3 s of the blink kept", len(near), 21)
    stops = pm._event_stops(plan, events)
    k = next(iter(stops))
    check("it stops on the first frame at the blink", plan[k][0] >= ev_t, True)
    check("…not later than one frame after", plan[k][0] - ev_t < 300_000_000, True)


def test_blink_bins():
    _say("Blinks over time bins")
    lo, hi = local_ns(2026, 11, 9, 7, 13), local_ns(2026, 11, 13, 20, 40)
    e = pm._blink_bin_edges(lo, hi)
    check("an hour per bin on a multi-day window", int(e[1] - e[0]), H)
    check("bins on whole hours", int(e[0] % H), 0)
    e = pm._blink_bin_edges(lo, lo + 4 * H)
    check("15 min on a 4 h window", int(e[1] - e[0]), 900 * S)


def main():
    test_time_axis()
    test_uptime_text()
    test_categories()
    test_fleet_row_total()
    test_time_grid()
    test_playback_plan()
    test_blink_bins()
    _say("")
    if failures:
        _say(f"{len(failures)} FAILED: " + "; ".join(failures))
        sys.exit(1)
    _say("ALL PASS")


if __name__ == "__main__":
    main()
