"""Live mode started from a fixed window that ended earlier.

Reported 12.11.2026: clicking "Live mode" showed no data and no time stamps on
the X axis; picking the time window again and clicking Live again fixed it.
Cause: the full graph redraw framed the X axis by the fixed From/To, not by
Live's own "now - span ... now", so Live's samples sat outside the view.

Checks:
1. Right after clicking Live the graph shows "now - 1 h ... now" with time
   stamps, even though From/To is yesterday 10:00-11:00.
2. A zoom left over from the fixed view does not survive the Live start.
3. After Live's first load the traces hold data inside that view.
4. A fixed-window load still running when Live starts does not paint over
   Live or release Live's load lock.

No network (synthetic samples from test_smoke). Headless, no window takes the
focus:

    python testing/test_live_from_old_window.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import test_smoke as smoke                      # noqa: E402
import matplotlib.dates as mdates               # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def _now_num():
    return mdates.date2num(datetime.now(timezone.utc))


def _view_is_last_hour(w, tol_s=120.0):
    lo, hi = w._graph_axes[0].get_xlim()
    now = _now_num()
    d_hi = abs(hi - now) * 86400.0
    d_lo = abs(lo - (now - 1 / 24)) * 86400.0
    return d_hi <= tol_s and d_lo <= tol_s, f"lo off {d_lo:.0f} s, hi off {d_hi:.0f} s"


def _stamps_in_view(w):
    ax = w._graph_axes[0]
    w._mpl_canvas.draw()
    lo, hi = ax.get_xlim()
    ticks = [t for t in ax.get_xticks() if lo <= t <= hi]
    labels = [t.get_text() for t in ax.get_xticklabels() if t.get_text().strip()]
    return len(ticks), len(labels)


def _old_window(w):
    y = datetime.now() - timedelta(days=1)
    w._dt_from = y.replace(hour=10, minute=0, second=0, microsecond=0)
    w._dt_to = w._dt_from + timedelta(hours=1)
    w._refresh_time_labels()


def _points_in_view(w):
    lo, hi = w._graph_axes[0].get_xlim()
    n = 0
    for lines in w._graph_lines:
        for ln in lines:
            xs = ln.get_xdata()
            n += sum(1 for x in xs if lo <= float(x) <= hi)
    return n


def main() -> int:
    print("test_live_from_old_window")
    w = smoke._loaded_widget()

    # 1 + 2. Live from yesterday's window, with a zoom left on.
    _old_window(w)
    w._user_zoomed = True
    w._toggle_live_mode()
    check("Live is on", w._live_mode)
    ok, detail = _view_is_last_hour(w)
    check("the graph shows now - 1 h ... now at once", ok, detail)
    n_ticks, n_labels = _stamps_in_view(w)
    check("time stamps on the X axis at once", n_ticks > 0 and n_labels > 0,
          f"{n_ticks} ticks, {n_labels} labels")
    check("the old zoom is gone", not w._user_zoomed)

    # 3. Live's first load lands.
    ok_load = smoke._pump_until(lambda: not w._load_in_flight)
    check("Live's first load finishes", ok_load)
    ok, detail = _view_is_last_hour(w)
    check("still now - 1 h ... now after the load", ok, detail)
    n_ticks, n_labels = _stamps_in_view(w)
    check("time stamps after the load", n_ticks > 0 and n_labels > 0,
          f"{n_ticks} ticks, {n_labels} labels")
    n_pts = _points_in_view(w)
    check("the traces hold data inside the view", n_pts > 0, f"{n_pts} points")
    w._stop_live("test")

    # 4. A fixed-window load running when Live starts.
    _old_window(w)
    w._on_load_clicked()
    check("a fixed-window load is running", w._load_in_flight)
    w._toggle_live_mode()
    ok_load = smoke._pump_until(lambda: not w._load_in_flight)
    check("the load lock is released once Live has loaded", ok_load)
    check("Live is still on", w._live_mode)
    ok, detail = _view_is_last_hour(w)
    check("the old load did not paint its window over Live", ok, detail)
    check("Live's traces are on screen", _points_in_view(w) > 0)
    w._stop_live("test")

    w.close()
    print("FAILED: " + "; ".join(FAILURES) if FAILURES else "ALL PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
