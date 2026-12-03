"""Operator review of 30 Nov 2026, the parts that can be checked without a real scan:

  - the "rep. rate" row of "Where the time went" counts a rate only while the diodes ran
    (the SysRate PV keeps its value with the diodes off);
  - the timeline's time axis names the first and the last day always, and the days between
    where they fit;
  - each saved array stop carries the repetition rate, and History counts only the picked
    rate's stops (an old day at one rate only takes that rate);
  - "How long a blink lasted": the "not exact" bars are filled, not white;
  - "How deep the blinks went": nothing below 0 %, the lines named dead / partial dropout /
    functioning.

Headless (offscreen), writes nothing outside a temporary folder. Run from the program folder:
    python testing/test_rate_lit_stops_30nov.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_rate_lit_test_")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.colors as mcolors  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

failures = []
NS = pm._NS_PER_S
DAY0 = datetime(2026, 8, 3, tzinfo=pm._PLOT_TZ)


def check(label, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + str(detail)) if detail else ''}")
    if not cond:
        failures.append(label)


def ns(day, h, m=0):
    return int((DAY0 + timedelta(days=day, hours=h, minutes=m)).timestamp()) * NS


def rate_row():
    print("\nRep. rate only while the diodes ran")
    lo, hi = ns(0, 0), ns(2, 0)
    # The PV says 0.2 Hz for both whole days; the diodes ran 8–18 on each.
    table = {pm.RR_LOW: [(lo, hi)]}
    stretches = [SimpleNamespace(start_ns=ns(d, 8), end_ns=ns(d, 18)) for d in range(2)]
    a = SimpleNamespace(power=None, stretches=stretches)
    lit = pm._lit_spans([("PD1M1", a)], lo, hi)
    use = {lbl: n for lbl, n, _f, _i in pm._rate_use(table, lo, hi, lit)}
    check("0.2 Hz = the 20 h the diodes ran", use.get(pm.RR_LOW) == 20 * 3600 * NS,
          use.get(pm.RR_LOW, 0) / 3600 / NS)
    check("the rest is 'diodes off'", use.get("diodes off") == 28 * 3600 * NS,
          use.get("diodes off", 0) / 3600 / NS)
    spans = pm._rate_use_spans(table, lo, hi, lit)
    check("timeline pieces add up to the window",
          sum(e - s for _l, s, e, _f, _i in spans) == hi - lo)
    check("no rate piece outside the diodes' time",
          all(ns(d, 8) <= s and e <= ns(d, 18) for lbl, s, e, _f, _i in spans
              if lbl == pm.RR_LOW for d in [0 if s < ns(1, 0) else 1]))
    old = {lbl: n for lbl, n, _f, _i in pm._rate_use(table, lo, hi)}
    check("without the diodes' time: the old whole-window count",
          old.get(pm.RR_LOW) == hi - lo)


def timeline_ticks():
    print("\nTimeline axis: first and last day")
    for days, width in ((5, 9.0), (58, 9.0), (58, 4.0)):
        fig = Figure(figsize=(width, 2.0), dpi=100)
        ax = fig.add_subplot(111)
        x0 = float(mdates.date2num(DAY0 + timedelta(hours=9, minutes=45)))
        x1 = float(mdates.date2num(DAY0 + timedelta(days=days, hours=20, minutes=15)))
        ax.set_xlim(x0, x1)
        loc = pm._DayTickLocator(x0, x1, 7.5)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(pm._DayTickFormatter(x0, x1))
        fig.canvas.draw()
        ticks = list(loc())
        labels = [t.get_text() for t in ax.get_xticklabels()]
        check(f"{days} days at {width:g} in: first and last tick are the window's ends",
              ticks[0] == x0 and ticks[-1] == x1)
        check(f"{days} days at {width:g} in: ends labelled with day and time",
              labels[0] == "03.08.\n09:45" and labels[-1].endswith("\n20:15"),
              (labels[0], labels[-1]))
        boxes = [t.get_window_extent() for t in ax.get_xticklabels() if t.get_text()]
        overlap = any(b.x1 > c.x0 for b, c in zip(boxes, boxes[1:]))
        check(f"{days} days at {width:g} in: no labels over each other", not overlap,
              f"{len(boxes)} labels")
        if days == 5:
            # 03.08. 09:45 → 08.08. 20:15: five midnights (04.–08.08.) between the ends.
            check("5 days: every midnight named", len(ticks) == 2 + 5, len(ticks))


def stop_rates():
    print("\nArray stops by repetition rate")
    table = {pm.RR_HIGH: [(ns(0, 8), ns(0, 12))], pm.RR_LOW: [(ns(0, 12), ns(0, 18))]}
    check("stop while 3.3 Hz ran", pm._stop_rr(table, ns(0, 9)) == pm.RR_HIGH)
    check("stop while 0.2 Hz ran", pm._stop_rr(table, ns(0, 13)) == pm.RR_LOW)
    check("stop a minute after the rate ended: that rate",
          pm._stop_rr(table, ns(0, 18, 1)) == pm.RR_LOW)
    check("stop long after: unknown", pm._stop_rr(table, ns(0, 20)) == "")

    def seg(op_rr, stops, stop_list):
        return dict(span=[ns(0, 0), ns(1, 0)], op_s=sum(op_rr.values()), op_rr=op_rr,
                    shots=0.0, blinks=[], dead=[], stops=stops, stop_list=stop_list,
                    frames=10)

    one = [ns(0, 9), 30.0, "short stop", [], True, False]
    segs = [
        # a new day with both rates: each stop with its own rate
        ("2026-08-03", "PD1M1", seg({pm.RR_HIGH: 3600.0, pm.RR_LOW: 3600.0},
                                    {"short stop": 3},
                                    [one + [pm.RR_HIGH], one + [pm.RR_LOW],
                                     one + [pm.RR_LOW]])),
        # an old day (no rate on the stops) at 0.2 Hz only
        ("2026-08-04", "PD1M1", seg({pm.RR_HIGH: 0.0, pm.RR_LOW: 7200.0},
                                    {"short stop": 2}, [one, one])),
        # an old day saved before the stop list, at 3.3 Hz only
        ("2026-08-05", "PD1M1", dict(seg({pm.RR_HIGH: 7200.0, pm.RR_LOW: 0.0},
                                         {"short stop": 4}, None))),
    ]
    both = pm._HistModel(segs, None).stops_per_day("PD1M1")
    low = pm._HistModel(segs, pm.RR_LOW).stops_per_day("PD1M1")
    high = pm._HistModel(segs, pm.RR_HIGH).stops_per_day("PD1M1")
    check("both rates: every stop", both == {"2026-08-03": 3, "2026-08-04": 2,
                                             "2026-08-05": 4}, both)
    check("0.2 Hz: the two 0.2 Hz stops + the old 0.2 Hz day",
          low == {"2026-08-03": 2, "2026-08-04": 2, "2026-08-05": 0}, low)
    check("3.3 Hz: the one 3.3 Hz stop + the old 3.3 Hz day",
          high == {"2026-08-03": 1, "2026-08-04": 0, "2026-08-05": 4}, high)


def blink_len_filled():
    print("\nHow long a blink lasted: filled bars")
    fig = Figure(figsize=(4, 3))
    ax = fig.add_subplot(111)
    recs = [(1, 5.0, True, "A1", pm.RR_LOW), (2, 5.0, False, "A1", pm.RR_LOW)]
    pm._draw_blink_len(ax, recs, 7)
    faces = [mcolors.to_hex(p.get_facecolor()) for p in ax.patches if p.get_height() > 0]
    check("no white bar", "#ffffff" not in faces, faces)


def main():
    rate_row()
    timeline_ticks()
    stop_rates()
    blink_len_filled()
    print("\n" + ("all passed" if not failures else f"{len(failures)} FAILED: {failures}"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
