"""The beam check keeps TotalPower, and reads it cheaply (user, 21.12.2026: "TotalPower
must not be skipped — there must be a check that the image holds data and is not just
noise, or at least a checkbox").

1. The cheap TotalPower read (22.12.2026): the background is the reading at the
   day's first image, each frame one small read; no overview, no whole window.
2. Image Finder's empty-frame check (condition search, Search next, moments):
   TotalPower first, the pixels where it cannot tell; with "Check the beam with
   TotalPower" off the archiver is not asked. A noise frame whose MaxValue is high
   is still empty.
3. The "off" judge never tells.

Runs offscreen, no share, no network:

    python testing/test_totalpower_check.py
"""
import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported

FAILURES: "list[str]" = []

CAM = "C03-040-PFM13NF-_-IMG"
DAY = "2026-08-17"


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def load_finder():
    B.load_slider()
    if "image_finder" in sys.modules:
        return sys.modules["image_finder"]
    argv, sys.argv = sys.argv, ["if_t.py"]
    try:
        spec = importlib.util.spec_from_file_location(
            "image_finder", str(B.HERE / "if_t.py"))
        m = importlib.util.module_from_spec(spec)
        sys.modules["image_finder"] = m
        spec.loader.exec_module(m)
        return m
    finally:
        sys.argv = argv


def ns_of(h, mi, s=0):
    return int(datetime(2026, 8, 17, h, mi, s, tzinfo=timezone.utc).timestamp() * 1e9)


class Fakes:
    """Stands in for the archiver: counts every request."""

    def __init__(self, cpva, minmax):
        self.cpva = cpva
        self.minmax = minmax
        self.n_minmax = 0
        self.n_slices = 0
        self.n_full = 0
        self.real = (cpva.fetch_minmax, cpva.fetch_values_ex, cpva.get_day)

    def __enter__(self):
        c = self.cpva

        def fetch_minmax(channel, lo, hi, **kw):
            self.n_minmax += 1
            return "minmax", self.minmax(lo, hi)

        def fetch_values_ex(channel, lo, hi, **kw):
            self.n_slices += 1
            # one reading every 10 s; lit (1000) from 10:00 on, dark (10) before
            out = []
            t = lo - lo % 10_000_000_000
            while t <= hi:
                out.append((t, 1000.0 if t >= ns_of(10, 0) else 10.0))
                t += 10_000_000_000
            return out, channel

        def get_day(channel, date_key, **kw):
            self.n_full += 1
            lo, hi = kw.get("span_ns")
            pts = [(t, 1000.0 if t >= ns_of(10, 0) else 10.0)
                   for t in range(lo, hi, 60_000_000_000)]
            return c.DayResult(pts, "ok", 0.0)

        c.fetch_minmax, c.fetch_values_ex, c.get_day = (
            fetch_minmax, fetch_values_ex, get_day)
        return self

    def __exit__(self, *_a):
        self.cpva.fetch_minmax, self.cpva.fetch_values_ex, self.cpva.get_day = self.real


def good_bins(lo, hi):
    step = (hi - lo) // 100
    return [(lo + i * step, 10.0, 1000.0 if i % 3 == 0 else 12.0) for i in range(101)]


def check_cheap_judge(cpva):
    """22.12.2026: the archiver refuses a day of TotalPower, so the background
    is the reading at the day's first image and each frame is one small read —
    never an overview, never the whole window."""
    span = (ns_of(8, 0), ns_of(12, 0))
    print("\n=== TotalPower: background at the first image, one read per frame ===")
    with Fakes(cpva, good_bins) as f:
        j = cpva.FrameJudge(CAM, DAY, span_ns=span,
                            first_frame=lambda: ns_of(7, 0, 0))
        check("lit frame is not empty", j.is_empty(ns_of(10, 30)) is False)
        check("dark frame is empty", j.is_empty(ns_of(9, 0)) is True)
        check("background + two frames = three small reads",
              f.n_slices == 3, f"{f.n_slices}")
        check("no overview, no whole-window read",
              f.n_minmax == 0 and f.n_full == 0, f"{f.n_minmax} / {f.n_full}")
    print("\n=== the switched-off judge never tells ===")
    nj = cpva.NoFrameJudge()
    check("no channel, no answer",
          nj.channel is None and nj.is_empty(ns_of(10, 0)) is None
          and not nj.can_tell())


class _Box:
    def __init__(self, on):
        self.on = on

    def isChecked(self):
        return self.on


class _Loader:
    def __init__(self, arr):
        self.arr = arr
        self.reads = 0

    def read_now(self, p):
        self.reads += 1
        return (self.arr, 4095.0)


def check_finder_blank(m):
    import numpy as np
    cpva = m.cpva
    rng = np.random.default_rng(1)
    noise = rng.normal(500.0, 60.0, (256, 256)).astype(np.float32)   # MaxValue ~800
    beam = noise.copy()
    beam[96:160, 96:160] += 3000.0

    asked = []

    class _J:
        channel = "C03-040-PFM13NF:TotalPower"

        def __init__(self, answer):
            self.answer = answer

        def is_empty(self, t):
            return self.answer

    def make_widget(on, arr):
        w = m.ImageFinderWidget.__new__(m.ImageFinderWidget)
        w._cb_tp_check = _Box(on)
        w._tp_dead_channels = set()
        w._wall_shared = type("S", (), {})()
        w._wall_shared.loader = _Loader(arr)
        return w

    real = cpva.frame_judge
    n = [0]

    def path():
        n[0] += 1
        return Path(f"{CAM}_-_{ns_of(10, 0) + n[0]}.png")

    try:
        print("\n=== Image Finder: TotalPower first, then the pixels ===")
        answer = [False]
        cpva.frame_judge = lambda *a, **k: asked.append(a) or _J(answer[0])
        w = make_widget(True, noise)
        check("TotalPower lit: not blank, pixels not read",
              w._frame_is_blank(path(), CAM) is False
              and w._wall_shared.loader.reads == 0)
        answer[0] = True
        check("TotalPower at background: blank",
              w._frame_is_blank(path(), CAM) is True)
        answer[0] = None
        check("TotalPower cannot tell, noise frame: blank by the pixels",
              w._frame_is_blank(path(), CAM) is True
              and w._wall_shared.loader.reads == 1)
        w = make_widget(True, beam)
        check("TotalPower cannot tell, beam frame: not blank",
              w._frame_is_blank(path(), CAM) is False)
        print("\n=== the box off: the archiver is not asked ===")
        asked.clear()
        w = make_widget(False, noise)
        check("noise frame: blank by the pixels", w._frame_is_blank(path(), CAM) is True)
        w = make_widget(False, beam)
        check("beam frame: not blank", w._frame_is_blank(path(), CAM) is False)
        check("no TotalPower judge asked", not asked, str(len(asked)))
        print("\n=== the answer is remembered ===")
        p = path()
        w = make_widget(False, beam)
        w._frame_is_blank(p, CAM)
        w._frame_is_blank(p, CAM)
        check("the frame is read once", w._wall_shared.loader.reads == 1,
              str(w._wall_shared.loader.reads))
    finally:
        cpva.frame_judge = real


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    check_cheap_judge(m.cpva)
    check_finder_blank(m)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
