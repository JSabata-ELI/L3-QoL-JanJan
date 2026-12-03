"""Time the Statistics tab for a long window from the real data library, without a window.

2 Dec 2026: with 2026 shown from the library (DA1 only), a click on Statistics hung the
program for good. This reads the range as "Show from library" does, analyses one array,
then fills a Statistics page offscreen under the profiler and prints where the time went.
If a part never ends, the stack of every thread is printed every 2 minutes.

    python testing/bench_stats_year.py [first day] [last day] [array]
    python testing/bench_stats_year.py 2026-01-01 2026-11-30 PD1M1

Reads the library only (nothing is written into it). Heavy: minutes of CPU and some GB of
memory for a year.
"""
import cProfile
import faulthandler
import io
import os
import pstats
import sys
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def step(label, fn, *a, **k):
    t = time.perf_counter()
    out = fn(*a, **k)
    print(f"  {label}: {time.perf_counter() - t:.2f} s", flush=True)
    return out


def main():
    d0 = sys.argv[1] if len(sys.argv) > 1 else "2026-01-01"
    d1 = sys.argv[2] if len(sys.argv) > 2 else "2026-11-30"
    cam = sys.argv[3] if len(sys.argv) > 3 else "PD1M1"
    app = QApplication.instance() or QApplication([])
    tz = pm.TZ_PRAGUE
    lo = int(datetime.strptime(d0, "%Y-%m-%d").replace(hour=7, tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    hi = int(datetime.strptime(d1, "%Y-%m-%d").replace(hour=21, tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    lib = pm._library()
    print(f"library {lib.folder}\n{pm._cam_label(cam)}, {d0} 07:00 – {d1} 21:00, "
          f"about {lib.frames_in([cam], lo, hi):,} frames".replace(",", " "), flush=True)
    faulthandler.dump_traceback_later(120, repeat=True)

    res = step("read", pm._library_read_job, [cam], lo, hi, lambda *_a: None)
    head = res["head"] or {}
    c = res["cams"][cam]
    params = pm.AnalysisParams()
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = pm._SpanSet(pm._invert_spans(active, lo, hi))
    info, _note = pm._power_from_head(head, lo, hi, res["covered"])
    cp = info.cams.get(cam) if info is not None and not info.failed else None
    cp = None if cp is None or cp.failed else cp
    a = step("analyse", pm.analyze_camera, c["rois"], c["samples"], params,
             excluded=excluded, power=cp, low_power=info.low_all if info else None,
             window_ns=(lo, hi))
    a.fleet = info.fleet if info is not None else None
    if head.get("rates"):
        a.rate_spans = {r: [(int(x), int(y)) for x, y in sp]
                        for r, sp in head["rates"].items()}
    n_ev = sum(len(s.events) for s in a.stats)
    print(f"  {len(c['samples']):,} frames, {len(a.trips)} stops, {n_ev} pulser events, "
          f"{len(a.stretches)} stretches".replace(",", " "), flush=True)

    tab = pm._StatsTab()
    tab.resize(1600, 1000)
    prof = cProfile.Profile()
    t = time.perf_counter()
    prof.enable()
    tab.update_data(cam, a)
    t_fill = time.perf_counter() - t
    # What opening the tab adds: graphs only asked to draw while hidden are rendered.
    pm.PulserMonitorWidget._render_pending(tab)
    tab._canvas.draw()
    prof.disable()
    print(f"  filled {t_fill:.1f} s, graphs rendered {time.perf_counter() - t - t_fill:.1f} s",
          flush=True)
    print(f"Statistics page filled in {time.perf_counter() - t:.1f} s", flush=True)
    faulthandler.cancel_dump_traceback_later()
    s = io.StringIO()
    pstats.Stats(prof, stream=s).sort_stats("cumulative").print_stats(45)
    print(s.getvalue())
    s = io.StringIO()
    pstats.Stats(prof, stream=s).sort_stats("tottime").print_stats(25)
    print(s.getvalue())
    del app


if __name__ == "__main__":
    main()
