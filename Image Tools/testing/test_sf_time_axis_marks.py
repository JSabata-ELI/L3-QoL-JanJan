"""The time-axis marks in sf_t (port of CSS Logger/time_axis_marks.py, 03.11.2026).

Day-start dashed lines, the weekend tint and the tick levels, on a matplotlib Agg
figure — no window, no Qt.

    python testing/test_sf_time_axis_marks.py
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import matplotlib                                    # noqa: E402
matplotlib.use("Agg")
import matplotlib.dates as mdates                    # noqa: E402
from matplotlib.figure import Figure                 # noqa: E402

import sf_t                                          # noqa: E402

FAILURES: "list[str]" = []
UTC = timezone.utc


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail != "" else ""))
    if not cond:
        FAILURES.append(name)


def axes(lo: datetime, hi: datetime, width_in=8.0):
    fig = Figure(figsize=(width_in, 3), dpi=100)
    ax = fig.add_subplot(111)
    ax.plot([lo, hi], [0, 1])
    ax.set_xlim(mdates.date2num(lo), mdates.date2num(hi))
    return fig, ax


def store(ax):
    return ax.__dict__.get(sf_t._TM_ATTR, {})


print("\nLevels by density")
lv = [n for n, *_ in sf_t.time_mark_visible_levels(0.0, 1.0, 800)]
check("a whole day at 800 px: day + hour, no 15 min", lv[:2] == ["day", "hour"]
      and "15min" not in lv, lv)
lv = [n for n, *_ in sf_t.time_mark_visible_levels(0.0, 7.0, 800)]
check("a week: 6 h fills in instead of the hour", "6h" in lv and "hour" not in lv, lv)
lv = [n for n, *_ in sf_t.time_mark_visible_levels(0.0, 1 / 24, 800)]
check("one hour: down to the minute", "1min" in lv and "5min" in lv, lv)
check("nothing for an empty range", sf_t.time_mark_visible_levels(1.0, 1.0, 800) == [])

print("\nEach place in its coarsest level only")
pos = sf_t.time_mark_positions(
    mdates.date2num(datetime(2026, 11, 3, 0, tzinfo=UTC)),
    mdates.date2num(datetime(2026, 11, 3, 23, 59, tzinfo=UTC)), UTC,
    [lv for lv in sf_t.TIME_MARK_LEVELS if lv[0] in ("day", "hour")])
check("one day mark", len(pos["day"]) == 1, len(pos["day"]))
check("23 hour marks (midnight is the day's)", len(pos["hour"]) == 23, len(pos["hour"]))

print("\nDay lines and weekend tint")
# Fri 30 Oct 12:00 → Tue 3 Nov 12:00: four midnights, one weekend.
fig, ax = axes(datetime(2026, 10, 30, 12, tzinfo=UTC), datetime(2026, 11, 3, 12, tzinfo=UTC))
sf_t.paint_time_marks(ax, UTC, px_width=640)
days = store(ax).get("days", [])
lines = [a for a in days if a.get_label() == "_day_start"]
tints = [a for a in days if a.get_label() == "_weekend"]
check("four day lines", len(lines) == 4, len(lines))
check("one weekend tint", len(tints) == 1, len(tints))
if tints:
    x0 = mdates.num2date(tints[0].get_x(), tz=UTC)
    x1 = mdates.num2date(tints[0].get_x() + tints[0].get_width(), tz=UTC)
    check("Saturday 00:00 to Monday 00:00",
          (x0.day, x0.hour, x1.day, x1.hour) == (31, 0, 2, 0), (x0, x1))
xlim = ax.get_xlim()
fig.canvas.draw()
check("the marks do not move the axis", ax.get_xlim() == xlim)

print("\nA window that opens on a Sunday is tinted from its start")
fig, ax = axes(datetime(2026, 11, 1, 10, tzinfo=UTC), datetime(2026, 11, 2, 10, tzinfo=UTC))
sf_t.paint_day_marks(ax, UTC)
tints = [a for a in store(ax)["days"] if a.get_label() == "_weekend"]
check("tinted", len(tints) == 1 and abs(tints[0].get_x() - ax.get_xlim()[0]) < 1e-9)

print("\nRepainting replaces, never piles up")
sf_t.paint_time_marks(ax, UTC, px_width=640)
n1 = len(ax.artists) + len(ax.lines) + len(ax.patches)
sf_t.paint_time_marks(ax, UTC, px_width=640)
n2 = len(ax.artists) + len(ax.lines) + len(ax.patches)
check("same number of artists", n1 == n2, (n1, n2))

print("\nFollowing the zoom")
fig, ax = axes(datetime(2026, 11, 3, 0, tzinfo=UTC), datetime(2026, 11, 4, 0, tzinfo=UTC))
sf_t.follow_time_marks(ax, UTC)
ax.set_xlim(mdates.date2num(datetime(2026, 11, 3, 10, tzinfo=UTC)),
            mdates.date2num(datetime(2026, 11, 3, 11, tzinfo=UTC)))
ticks = store(ax).get("ticks", [])
n_marks = sum(len(t.get_xdata()) for t in ticks)
check("zoomed to an hour: minute-level marks painted", n_marks >= 50, n_marks)

print()
if FAILURES:
    print(f"{len(FAILURES)} FAILED: {FAILURES}")
    sys.exit(1)
print("all checks passed")
