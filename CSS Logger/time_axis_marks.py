"""Calendar marks on a matplotlib time axis.

* ``paint_day_marks``: a dashed line at the start of every day in view, and
  weekends (Saturday 00:00 – Monday 00:00) tinted light red.
* ``paint_tick_levels``: tick marks in levels, longest for a day start, then
  6 h, hour, 15 min, 5 min, 1 min — each level only where its marks stand at least
  ``MIN_GAP_PX`` apart on screen, and a finer level never repeats a place a
  coarser one already marks. Matplotlib's own tick marks are made invisible
  (the labels stay where they are, at the distance of the longest mark).

Both work on the axis numbers (``matplotlib.dates``). ``tz`` says which clock
those numbers mean: the Prague zone for an axis of aware times, UTC for an
axis drawn from naive local wall-clock times (they are stored as if UTC).

The artists are kept on the axes and replaced on every call, so calling again
after a zoom, a pan or a live scroll is what keeps them right. They are added
with ``add_artist`` and never move the axis limits.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.markers import TICKDOWN
from matplotlib.patches import Rectangle

# 5 px drew a fortnight's hour marks as a solid comb under the axis (user,
# 30.10.2026); at 9 px that view gets the 6 h marks instead.
MIN_GAP_PX = 9.0

# Thinner day lines and a paler weekend tint: still visible, less glaring
# (user, 3.11.2026; was lw 1.2 and alpha 0.35).
DAY_LINE = dict(color="#37474F", lw=0.8, ls=(0, (4, 3)), alpha=0.8)
WEEKEND_FILL = "#FFCDD2"
WEEKEND_ALPHA = 0.22

# (name, step in seconds, mark length in points, colour, line width)
LEVELS = [
    ("day",   86400, 10.0, "#263238", 1.4),
    ("6h",    21600,  8.5, "#37474F", 1.1),
    ("hour",   3600,  7.0, "#455A64", 1.0),
    ("15min",   900,  4.5, "#607D8B", 1.0),
    ("5min",    300,  3.0, "#90A4AE", 0.9),
    ("1min",     60,  2.2, "#90A4AE", 0.8),
]

_ATTR = "_time_axis_marks"
_MAX_DAYS = 1200          # longer windows: no day lines (they would be a solid wall)


def _remove(ax, kind):
    store = ax.__dict__.setdefault(_ATTR, {})
    for art in store.pop(kind, []):
        try:
            art.remove()
        except Exception:
            pass
    return store


def _num_to_dt(num, tz):
    return mdates.num2date(num, tz=tz)


def _dt_to_num(dt):
    return mdates.date2num(dt)


def _days_in_view(lo, hi, tz):
    """Local dates whose midnight lies in [lo, hi] (axis numbers)."""
    d0 = _num_to_dt(lo, tz).date()
    d1 = _num_to_dt(hi, tz).date()
    if (d1 - d0).days > _MAX_DAYS:
        return []
    out = []
    d = d0
    while d <= d1 + timedelta(days=1):
        out.append(d)
        d += timedelta(days=1)
    return out


def _midnight_num(d: date, tz):
    return _dt_to_num(datetime(d.year, d.month, d.day, tzinfo=tz))


def paint_day_marks(ax, tz):
    """Dashed day starts and weekend tint over the axis' current x range."""
    store = _remove(ax, "days")
    lo, hi = sorted(ax.get_xlim())
    if hi <= lo:
        return []
    arts = []
    trans = ax.get_xaxis_transform()
    days = _days_in_view(lo, hi, tz)
    for d in days:
        x = _midnight_num(d, tz)
        if lo < x < hi:
            ln = Line2D([x, x], [0, 1], transform=trans, zorder=1.5,
                        label="_day_start", **DAY_LINE)
            ax.add_artist(ln)
            arts.append(ln)
        if d.weekday() == 5:                       # Saturday 00:00 – Monday 00:00
            x0 = max(lo, x)
            x1 = min(hi, _midnight_num(d + timedelta(days=2), tz))
            if x1 > x0:
                rect = Rectangle((x0, 0), x1 - x0, 1, transform=trans,
                                 facecolor=WEEKEND_FILL, alpha=WEEKEND_ALPHA,
                                 edgecolor="none", zorder=0.2,
                                 label="_weekend")
                ax.add_artist(rect)
                arts.append(rect)
    if days and days[0].weekday() == 6:
        # The window opens on a Sunday: its Saturday started before the view.
        x1 = min(hi, _midnight_num(days[0] + timedelta(days=1), tz))
        if x1 > lo:
            rect = Rectangle((lo, 0), x1 - lo, 1, transform=trans,
                             facecolor=WEEKEND_FILL, alpha=WEEKEND_ALPHA,
                             edgecolor="none", zorder=0.2, label="_weekend")
            ax.add_artist(rect)
            arts.append(rect)
    store["days"] = arts
    return arts


def visible_levels(lo, hi, px_width):
    """The levels whose marks stand at least MIN_GAP_PX apart, coarse first.
    The 6 h level only fills in when the hour marks are too dense."""
    span_s = (hi - lo) * 86400.0
    if span_s <= 0 or px_width <= 0:
        return []
    px_per_s = px_width / span_s
    names = [lv for lv in LEVELS if lv[1] * px_per_s >= MIN_GAP_PX]
    if any(lv[0] == "hour" for lv in names):
        names = [lv for lv in names if lv[0] != "6h"]
    return names


def level_positions(lo, hi, tz, levels):
    """{level name: [axis numbers]} — each place only in its coarsest level."""
    days = _days_in_view(lo, hi, tz)
    taken = set()
    out = {}
    for name, step, *_ in levels:
        xs = []
        for d in days:
            base = datetime(d.year, d.month, d.day, tzinfo=tz)
            for k in range(86400 // step):
                # Wall-clock steps from midnight, so the marks stay on whole
                # local hours across a daylight-saving change.
                t = base + timedelta(seconds=k * step)
                if step < 86400 and t.astimezone(tz).date() != d:
                    continue
                x = _dt_to_num(t.astimezone(timezone.utc))
                if lo <= x <= hi:
                    key = round(x * 86400)
                    if key not in taken:
                        taken.add(key)
                        xs.append(x)
        out[name] = xs
    return out


def paint_tick_levels(ax, tz, px_width=None):
    """Level tick marks under the axis' current x range."""
    store = _remove(ax, "ticks")
    lo, hi = sorted(ax.get_xlim())
    if px_width is None:
        try:
            px_width = ax.get_window_extent().width
        except Exception:
            px_width = 800.0
    levels = visible_levels(lo, hi, px_width)
    # Guard: a level that would need more marks than pixels is a bug, not a
    # picture (and would cost seconds); keep only what fits.
    levels = [lv for lv in levels if (hi - lo) * 86400.0 / lv[1] <= px_width]
    pos = level_positions(lo, hi, tz, levels)
    arts = []
    longest = 0.0
    for name, _step, length, color, lw in levels:
        xs = pos.get(name) or []
        if not xs:
            continue
        longest = max(longest, length)
        ln = Line2D(xs, [0.0] * len(xs), transform=ax.get_xaxis_transform(),
                    linestyle="none", marker=TICKDOWN, markersize=length,
                    markeredgewidth=lw, markeredgecolor=color, clip_on=False,
                    zorder=2.6, label="_tick_level")
        ax.add_artist(ln)
        arts.append(ln)
    # Matplotlib's own marks: invisible, but as long as the longest level so
    # the labels keep clear of the drawn marks.
    try:
        ax.tick_params(axis="x", which="major", length=longest or 3.5,
                       color=(0, 0, 0, 0))
        ax.tick_params(axis="x", which="minor", length=0)
    except Exception:
        pass
    store["ticks"] = arts
    return arts


def paint_time_marks(ax, tz, px_width=None):
    paint_day_marks(ax, tz)
    paint_tick_levels(ax, tz, px_width)


def follow_zoom(ax, tz):
    """Repaint the marks whenever the x range of ``ax`` changes (a plot whose
    ticks are not re-applied by its owner after a zoom)."""
    if ax.__dict__.get("_time_axis_follow"):
        return
    busy = {"on": False}

    def _changed(a):
        if busy["on"]:
            return
        busy["on"] = True
        try:
            paint_time_marks(a, tz)
        finally:
            busy["on"] = False
    ax.callbacks.connect("xlim_changed", _changed)
    ax.__dict__["_time_axis_follow"] = True
