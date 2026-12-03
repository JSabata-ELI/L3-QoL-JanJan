"""
bench_measure_read.py — how long one worker takes per frame, old way vs read-ahead.

Light: one process, no window, ~100 frames (~40 MB) from one archived hour on the share.
Even frames are measured the old way (PIL reading the file itself, one at a time), odd
frames through `pm_measure.measure_chunk` (one read per file, read ahead by threads), so
neither side profits from the other having pulled the same file through the SMB cache.
Then a few frames are measured both ways to check the numbers are identical.

    python bench_measure_read.py [hour folder] [frames]
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pm_measure  # noqa: E402

DEFAULT_HOUR = r"\\users-L3.tier0.lcs.local\cpva-image-2026\2026\11\10\10\C03-015-PD1M1DF-_-IMG"
# 40 boxes spread over the frame, roughly like a real ROI layout.
RECTS = [(40 + 110 * (i % 8), 40 + 110 * (i // 8), 60, 60) for i in range(40)]


def old_measure(task):
    ts, path = task
    try:
        means, cons, fm = pm_measure.measure_image(path, RECTS)   # PIL reads the path
        return (ts, means, fm, cons)
    except Exception:
        return (ts, None, 0.0, None)


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_HOUR
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 96
    t = time.perf_counter()
    with os.scandir(folder) as it:
        files = sorted(e.path for e in it if e.name.lower().endswith(".png"))
    print(f"listed {len(files)} PNGs in {time.perf_counter() - t:.1f} s")
    files = files[:n]
    tasks = [(i, p) for i, p in enumerate(files)]
    old_tasks, new_tasks = tasks[0::2], tasks[1::2]

    t = time.perf_counter()
    old = [old_measure(x) for x in old_tasks]
    t_old = time.perf_counter() - t

    t = time.perf_counter()
    new = []
    for j in range(0, len(new_tasks), 16):
        new += pm_measure.measure_chunk(RECTS, new_tasks[j:j + 16])
    t_new = time.perf_counter() - t

    print(f"old way : {len(old_tasks)} frames, {t_old:.2f} s, "
          f"{1000 * t_old / max(1, len(old_tasks)):.0f} ms/frame, "
          f"{sum(r[1] is None for r in old)} unread")
    print(f"new way : {len(new_tasks)} frames, {t_new:.2f} s, "
          f"{1000 * t_new / max(1, len(new_tasks)):.0f} ms/frame, "
          f"{sum(r[1] is None for r in new)} unread")
    if t_new > 0:
        print(f"speed-up: {t_old / t_new * len(new_tasks) / max(1, len(old_tasks)):.2f}x")

    # Same numbers both ways (these files are now in the SMB cache; timing not counted).
    check = tasks   # every frame of the run, both ways
    a = [old_measure(x) for x in check]
    b = pm_measure.measure_chunk(RECTS, check)
    same = all(x == y for x, y in zip(a, b))
    print(f"identical numbers on {len(check)} frames: {same}")
    return 0 if same else 1


def _real_rects(cam: str) -> list:
    """The camera's own ROI boxes from the saved configuration (read only)."""
    import json
    p = Path(os.environ.get("APPDATA", str(Path.home()))) / "PulserMonitor" / "rois.json"
    with open(p, "r", encoding="utf-8") as f:
        rois = json.load(f)["cameras"][cam]
    return [(r["x"], r["y"], r["w"], r["h"]) for r in rois]


def read_rate(folder: str, threads_list: list, n: int) -> int:
    """Reading throughput only, `n` fresh frames per thread count (no decoding)."""
    from concurrent.futures import ThreadPoolExecutor
    with os.scandir(folder) as it:
        files = sorted(e.path for e in it if e.name.lower().endswith(".png"))
    k = len(threads_list)
    pick = files[::max(1, len(files) // (n * k))][:n * k]
    for i, threads in enumerate(threads_list):
        s = pick[i::k]
        t = time.perf_counter()
        with ThreadPoolExecutor(max_workers=threads) as ex:
            sizes = list(ex.map(lambda p: len(pm_measure.read_bytes(p)), s))
        dt = time.perf_counter() - t
        print(f"read with {threads:2d} threads: {len(s) / dt:.0f} frames/s, "
              f"{sum(sizes) / dt / 1e6:.0f} MB/s")
    return 0


def split(folder: str, cam: str, n: int) -> int:
    """Where the time of one frame goes: share read, PNG decode (PIL, and OpenCV when it is
    installed), measuring — then reading throughput with 4 / 8 / 12 threads, each on its
    own frames so none profits from the SMB cache. Files are only ever opened "rb"."""
    from concurrent.futures import ThreadPoolExecutor
    import numpy as np
    rects = _real_rects(cam)
    with os.scandir(folder) as it:
        files = sorted(e.path for e in it if e.name.lower().endswith(".png"))
    print(f"{cam}: {len(files)} PNGs in the hour, using {n} for the split")
    if len(files) < n * 4:
        print("not enough frames in this hour")
        return 1
    # Spread over the hour, disjoint sets per test.
    pick = files[::max(1, len(files) // (n * 4))][:n * 4]
    sets = [pick[i::4] for i in range(4)]

    # 1) one frame at a time: read, decode, measure
    t_read = t_pil = t_cv = t_meas = 0.0
    blobs = []
    for p in sets[0]:
        t = time.perf_counter(); b = pm_measure.read_bytes(p); t_read += time.perf_counter() - t
        blobs.append(b)
    for b in blobs:
        t = time.perf_counter(); arr, scale = pm_measure.read_gray(b); t_pil += time.perf_counter() - t
    try:
        import cv2
    except ImportError:
        cv2 = None
    same = None
    if cv2 is not None:
        same = True
        for b in blobs:
            t = time.perf_counter()
            a2 = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_UNCHANGED)
            t_cv += time.perf_counter() - t
            a1, _s = pm_measure.read_gray(b)
            if a2 is None or a1.shape != a2.shape or a1.dtype != a2.dtype \
                    or not np.array_equal(a1, a2):
                same = False
    arr, scale = pm_measure.read_gray(blobs[0])
    for b in blobs:
        a, _s = pm_measure.read_gray(b)
        # measuring alone, on the already decoded plane
        t = time.perf_counter()
        h, w = a.shape
        for (rx, ry, rw, rh) in rects:
            x0 = max(0, rx); y0 = max(0, ry); x1 = min(w, rx + rw); y1 = min(h, ry + rh)
            if x1 > x0 and y1 > y0:
                float(a[y0:y1, x0:x1].mean())
            pm_measure.tile_floor_contrast(a, rx, ry, rw, rh)
        float(a[::4, ::4].mean())
        t_meas += time.perf_counter() - t
    k = len(blobs)
    mb = sum(len(b) for b in blobs) / k / 1e6
    print(f"frame {arr.shape[1]}x{arr.shape[0]} {arr.dtype}, {mb:.2f} MB on average")
    print(f"per frame: read {1000 * t_read / k:.0f} ms, PIL decode {1000 * t_pil / k:.0f} ms, "
          + (f"OpenCV decode {1000 * t_cv / k:.0f} ms (identical to PIL: {same}), "
             if cv2 is not None else "OpenCV not installed, ")
          + f"measure {1000 * t_meas / k:.0f} ms")

    # 2) reading throughput with more threads
    for threads, s in zip((4, 8, 12), sets[1:]):
        t = time.perf_counter()
        with ThreadPoolExecutor(max_workers=threads) as ex:
            sizes = list(ex.map(lambda p: len(pm_measure.read_bytes(p)), s))
        dt = time.perf_counter() - t
        print(f"read with {threads:2d} threads: {len(s) / dt:.0f} frames/s, "
              f"{sum(sizes) / dt / 1e6:.0f} MB/s")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--rate":
        # python bench_measure_read.py --rate <hour folder> <threads,threads,...> [frames]
        sys.exit(read_rate(sys.argv[2], [int(x) for x in sys.argv[3].split(",")],
                           int(sys.argv[4]) if len(sys.argv) > 4 else 80))
    if len(sys.argv) > 1 and sys.argv[1] == "--split":
        # python bench_measure_read.py --split <hour folder> <camera> [frames per test]
        sys.exit(split(sys.argv[2], sys.argv[3],
                       int(sys.argv[4]) if len(sys.argv) > 4 else 60))
    sys.exit(main())
