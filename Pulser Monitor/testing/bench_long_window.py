"""Show a long range from the real data library the way "Show from library" does, without a
window: read it, analyse every array one after another, move big results to disk — and
report the time and the peak memory of the process.

    python testing/bench_long_window.py 2026-01-01 2026-11-30

Reads the library only (nothing is written into it). Heavy: minutes of CPU and several GB
of memory for a year — run it when the PC is not needed for a while.
"""
import ctypes
import ctypes.wintypes as wt
import os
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


class _PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def mem() -> tuple:
    """(private GB now, peak private GB) of this process."""
    c = _PMC()
    c.cb = ctypes.sizeof(c)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = wt.HANDLE      # the pseudo-handle −1, not cut to 32 bits
    get = ctypes.windll.psapi.GetProcessMemoryInfo
    get.argtypes = [wt.HANDLE, ctypes.POINTER(_PMC), wt.DWORD]
    get(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.PagefileUsage / 1e9, c.PeakPagefileUsage / 1e9


def main():
    d0 = sys.argv[1] if len(sys.argv) > 1 else "2026-10-01"
    d1 = sys.argv[2] if len(sys.argv) > 2 else "2026-11-30"
    tz = pm.TZ_PRAGUE
    lo = int(datetime.strptime(d0, "%Y-%m-%d").replace(hour=7, tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    hi = int(datetime.strptime(d1, "%Y-%m-%d").replace(hour=21, tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    cams = list(pm.CAMERAS)
    lib = pm._library()
    print(f"library {lib.folder}\nwindow {d0} 07:00 – {d1} 21:00, "
          f"about {lib.frames_in(cams, lo, hi):,} frames".replace(",", " "))
    t0 = time.perf_counter()
    res = pm._library_read_job(cams, lo, hi, lambda *_a: None)
    print(f"read: {time.perf_counter() - t0:.0f} s, memory {mem()[0]:.2f} GB "
          f"(peak {mem()[1]:.2f})")
    head = res["head"] or {}
    params = pm.AnalysisParams()
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = pm._SpanSet(pm._invert_spans(active, lo, hi))
    info, _note = pm._power_from_head(head, lo, hi, res["covered"])
    out = {}
    for cam, c in res["cams"].items():
        cp = info.cams.get(cam) if info is not None and not info.failed else None
        cp = None if cp is None or cp.failed else cp
        t1 = time.perf_counter()
        a = pm.analyze_camera(c["rois"], c["samples"], params, excluded=excluded,
                              power=cp, low_power=info.low_all if info else None,
                              window_ns=(lo, hi))
        a = pm._spill_result(a, cam)
        out[cam] = a
        print(f"{pm._cam_label(cam)}: {len(c['samples']):,} frames, analysed in "
              f"{time.perf_counter() - t1:.0f} s, {len(a.trips)} stops, {a.blinks_total} "
              f"blinks, on disk: {type(a.score_matrix).__name__} — memory "
              f"{mem()[0]:.2f} GB (peak {mem()[1]:.2f})".replace(",", " "))
    # What the tabs then do with it: the time pieces of every array, a path lookup.
    t2 = time.perf_counter()
    for cam, a in out.items():
        pm._time_pieces(a, int(a.times_ns[0]), int(a.times_ns[-1]) + 1)
        sm = res["cams"][cam]["samples"]
        if len(sm):
            sm.path_at(int(sm.ts[len(sm) // 2]))
    print(f"tabs' sums + an image path: {time.perf_counter() - t2:.1f} s")
    print(f"done in {time.perf_counter() - t0:.0f} s, peak memory {mem()[1]:.2f} GB")


if __name__ == "__main__":
    main()
