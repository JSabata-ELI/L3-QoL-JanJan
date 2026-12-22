"""The library used by two programs at once (11 Dec 2026): the night scan saves while the
Pulser Monitor window stays open.

1. Two DayLibrary objects on one folder stand for the two programs: what one saves, the
   other sees within its reload check; neither's index write loses the other's days —
   not a completeness flush, not a save of its own, not a save of another array of the
   same day.
2. A real second process saves a day while this one holds the write mutex: it waits for
   it, and its day then shows up here.

    python testing/test_library_two_programs.py
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pm_library as pl  # noqa: E402

failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


H = 3600 * pl.NS
ROIS = [dict(name=f"P{i}", x=i * 10, y=0, w=8, h=8) for i in range(3)]
LABELS = {"PD1M1": "DA1", "PD2M1": "DA2"}


def frames(ts, n_rois=3, val=0.5):
    ts = np.asarray(ts, np.int64)
    n = ts.size
    return dict(ts=ts, means=np.full((n, n_rois), val, np.float32),
                frame=np.full(n, 0.4, np.float32),
                contrasts=np.full((n, n_rois), val / 2, np.float32),
                has_c=np.ones(n, bool), paths=np.asarray([f"f{t}.png" for t in ts.tolist()]))


def save_day(lib, day, cam="PD1M1", h0=8, h1=10):
    a, _b = pl.day_bounds(day)
    lo, hi = a + h0 * H, a + h1 * H
    ts = np.arange(lo, hi, 60 * pl.NS)
    head = dict(active=[[lo, hi]], power={cam: dict(cam=cam, full_spans=[[lo, hi]])},
                rates={"0.2 Hz": [[lo, hi]]})
    lib.save({cam: dict(frames=frames(ts), rois=ROIS, every=[[lo, hi]])}, head, [[lo, hi]])


def on_disk(folder):
    return pl.DayLibrary(folder, labels=LABELS).index()


def two_objects():
    print("two programs, one folder")
    folder = Path(tempfile.mkdtemp(prefix="pm_lib_two_"))
    win = pl.DayLibrary(folder, labels=LABELS)        # the open window
    night = pl.DayLibrary(folder, labels=LABELS)      # the night scan
    save_day(win, "2026-12-01")
    win.index()
    save_day(night, "2026-12-02")
    win._checked_at = 0.0
    check("the window sees the night's day after its reload check",
          "2026-12-02" in win.index(), str(sorted(win.index())))

    # The window works out a completeness answer and writes it: the night's next day,
    # saved in between and not yet seen here, must survive.
    win._RELOAD_CHECK_S = 1e9
    save_day(night, "2026-12-03")
    win.completeness("2026-12-01", "PD1M1")
    win.flush_held()
    disk = on_disk(folder)
    check("a completeness flush keeps the other program's new day",
          {"2026-12-01", "2026-12-02", "2026-12-03"} <= set(disk), str(sorted(disk)))
    check("... and writes its own answer",
          "held" in (disk.get("2026-12-01") or {}).get("PD1M1", {}))

    # A save of the window's own, blind to the night's newest day.
    save_day(night, "2026-12-04")
    save_day(win, "2026-12-05")
    disk = on_disk(folder)
    check("a save keeps the other program's day it never saw",
          {"2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"} <= set(disk),
          str(sorted(disk)))

    # Both save a different array of the same day.
    save_day(night, "2026-12-06", cam="PD1M1")
    save_day(win, "2026-12-06", cam="PD2M1")
    disk = on_disk(folder)
    check("two arrays of one day saved by the two programs both kept",
          set((disk.get("2026-12-06") or {})) == {"PD1M1", "PD2M1"},
          str(disk.get("2026-12-06")))
    day = night.read_day("2026-12-06", "PD1M1")
    check("the day file itself is intact", day is not None and len(day["frames"]["ts"]) == 120)


CHILD = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
import numpy as np
import pm_library as pl
lib = pl.DayLibrary(sys.argv[2], labels={"PD1M1": "DA1"})
a, _ = pl.day_bounds("2026-12-09")
H = 3600 * pl.NS
ts = np.arange(a + 8 * H, a + 9 * H, 60 * pl.NS, dtype=np.int64)
n = ts.size
fr = dict(ts=ts, means=np.full((n, 3), .5, np.float32), frame=np.full(n, .4, np.float32),
          contrasts=np.full((n, 3), .25, np.float32), has_c=np.ones(n, bool),
          paths=np.asarray(["x.png"] * n))
t0 = time.monotonic()
lib.save({"PD1M1": dict(frames=fr, rois=[{"name": f"P{i}"} for i in range(3)])},
         {}, [[a + 8 * H, a + 9 * H]])
print(f"{time.monotonic() - t0:.2f}")
"""


def two_processes(scratch: Path):
    print("a real second process")
    folder = Path(tempfile.mkdtemp(prefix="pm_lib_proc_"))
    here = pl.DayLibrary(folder, labels=LABELS)
    save_day(here, "2026-12-08")
    here.index()
    script = scratch / "child_save.py"
    script.write_text(CHILD, encoding="utf-8")
    with pl.cross_process_lock():
        p = subprocess.Popen([sys.executable, str(script), str(HERE.parent), str(folder)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        time.sleep(2.5)
    out, err = p.communicate(timeout=60)
    took = float(out.strip() or 0) if p.returncode == 0 else -1
    check("the other process waited for the write mutex", took >= 1.0,
          f"took {took} s {err.strip()[-200:]}")
    here._checked_at = 0.0
    check("its day shows up here", "2026-12-09" in here.index(), str(sorted(here.index())))
    check("... and this program's day is still there", "2026-12-08" in on_disk(folder))


if __name__ == "__main__":
    two_objects()
    two_processes(Path(tempfile.mkdtemp(prefix="pm_lib_child_")))
    print("ALL OK" if not failures else f"FAILED: {failures}")
    sys.exit(1 if failures else 0)
