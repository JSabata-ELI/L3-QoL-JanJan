"""Calendar marks on the time axis (30.10.2026): dashed day starts, weekends
tinted light red, and tick marks in levels (day > hour > 15 min > 5 min > 1 min),
each level only when its marks stand at least 9 px apart.

    python testing/test_time_axis_marks.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib                                # noqa: E402
matplotlib.use("Agg")
from matplotlib.figure import Figure             # noqa: E402

from cpva_core import TZ_PRAGUE                  # noqa: E402
import time_axis_marks as tam                    # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def _ax(lo, hi):
    ax = Figure(figsize=(10, 4), dpi=100).add_subplot(111)
    ax.set_xlim(lo, hi)
    return ax


def _arts(ax, kind):
    return ax.__dict__.get(tam._ATTR, {}).get(kind, [])


def test_nine_days():
    print("── 9 days, Wed 21.10. 12:00 → Fri 30.10. 12:00 ──")
    lo = datetime(2026, 10, 21, 12, tzinfo=TZ_PRAGUE)
    hi = lo + timedelta(days=9)
    ax = _ax(lo, hi)
    tam.paint_time_marks(ax, TZ_PRAGUE, px_width=800)
    arts = _arts(ax, "days")
    lines = [a for a in arts if a.get_label() == "_day_start"]
    spans = [a for a in arts if a.get_label() == "_weekend"]
    check("9 dashed day starts", len(lines) == 9, str(len(lines)))
    check("one weekend block (Sat 24. – Mon 26.)", len(spans) == 1, str(len(spans)))
    if spans:
        x0 = spans[0].get_x()
        w = spans[0].get_width()
        import matplotlib.dates as mdates
        d0 = mdates.num2date(x0, tz=TZ_PRAGUE)
        d1 = mdates.num2date(x0 + w, tz=TZ_PRAGUE)
        check("…from Saturday midnight", (d0.weekday(), d0.hour) == (5, 0), str(d0))
        check("…to Monday midnight (DST change on 25.10. included)",
              (d1.weekday(), d1.hour) == (0, 0), str(d1))
    names = [lv[0] for lv in tam.visible_levels(*sorted(ax.get_xlim()), 800)]
    check("levels at 800 px: day and 6 h, no hour", names == ["day", "6h"], str(names))
    check("x limits untouched", tuple(ax.get_xlim()) == tuple(_ax(lo, hi).get_xlim()))


def test_half_hour():
    print("── 30 min, inside one day ──")
    lo = datetime(2026, 10, 28, 10, 7, tzinfo=TZ_PRAGUE)
    hi = lo + timedelta(minutes=30)
    ax = _ax(lo, hi)
    tam.paint_time_marks(ax, TZ_PRAGUE, px_width=800)
    check("no day line", not _arts(ax, "days"))
    lo_n, hi_n = sorted(ax.get_xlim())
    names = [lv[0] for lv in tam.visible_levels(lo_n, hi_n, 800)]
    check("5 min level visible", "5min" in names, str(names))
    pos = tam.level_positions(lo_n, hi_n, TZ_PRAGUE, tam.visible_levels(lo_n, hi_n, 800))
    check("no day or hour mark in the window",
          not pos.get("day") and not pos.get("hour"), str(pos.get("day")))
    check("10:15 and 10:30 on the 15 min level",
          len(pos.get("15min", [])) == 2, str(len(pos.get("15min", []))))
    check("10:10, 10:20, 10:25, 10:35 on the 5 min level",
          len(pos.get("5min", [])) == 4, str(len(pos.get("5min", []))))


    check("the remaining minutes on the 1 min level (25 of them)",
          len(pos.get("1min", [])) == 25, str(len(pos.get("1min", []))))


def test_hour_has_minute_marks_fortnight_does_not():
    print("── 1 h gets minute marks; 14 days gets no hour comb ──")
    lo = datetime(2026, 10, 12, 13, 38, tzinfo=TZ_PRAGUE)
    lo_n, hi_n = sorted(_ax(lo, lo + timedelta(hours=1)).get_xlim())
    names = [lv[0] for lv in tam.visible_levels(lo_n, hi_n, 1600)]
    check("1 h at 1600 px: minute marks", "1min" in names, str(names))
    lo = datetime(2026, 10, 16, 10, tzinfo=TZ_PRAGUE)
    lo_n, hi_n = sorted(_ax(lo, lo + timedelta(days=14)).get_xlim())
    names = [lv[0] for lv in tam.visible_levels(lo_n, hi_n, 1850)]
    check("14 days at 1850 px: day + 6 h only", names == ["day", "6h"], str(names))


def test_week_hours_when_wide():
    print("── a week on a wide plot: hour marks fit ──")
    lo = datetime(2026, 10, 19, tzinfo=TZ_PRAGUE)
    hi = lo + timedelta(days=7)
    lo_n, hi_n = sorted(_ax(lo, hi).get_xlim())
    names = [lv[0] for lv in tam.visible_levels(lo_n, hi_n, 1000)]
    check("1000 px: hours 6 px apart are too dense → 6 h", names == ["day", "6h"],
          str(names))
    names = [lv[0] for lv in tam.visible_levels(lo_n, hi_n, 1700)]
    check("1700 px: day + hour, no 6 h filler", names == ["day", "hour"], str(names))


def test_naive_wall_clock():
    print("── naive local times (PV Time Plot) read as UTC ──")
    lo = datetime(2026, 10, 24, 6)
    hi = datetime(2026, 10, 25, 18)
    ax = _ax(lo, hi)
    tam.paint_time_marks(ax, timezone.utc, px_width=800)
    lines = [a for a in _arts(ax, "days") if a.get_label() == "_day_start"]
    check("one day start (25.10. 00:00)", len(lines) == 1, str(len(lines)))
    check("repainting replaces, not piles up",
          len(_arts(ax, "ticks")) == len(tam.paint_tick_levels(ax, timezone.utc, 800)))


def main() -> int:
    print("test_time_axis_marks")
    test_nine_days()
    test_half_hour()
    test_hour_has_minute_marks_fortnight_does_not()
    test_week_hours_when_wide()
    test_naive_wall_clock()
    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) FAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
