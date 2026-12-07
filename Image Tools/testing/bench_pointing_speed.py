"""Pointing analysis speed: the 3 Sep 2026 per-frame code vs the current one.

    python testing/bench_pointing_speed.py                 (synthetic 16-bit frames)
    python testing/bench_pointing_speed.py --folder DIR    (real frames from DIR)

Prints the time per frame of both, single-threaded and with the 16-thread pool the
task uses, plus a profile of where the current code spends its time.
"""
import argparse
import cProfile
import pstats
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_common as B                                             # noqa: E402


def old_process_one(item, threshold, pixel_mm):
    """The 3 Sep 2026 code (known_good/2026-09-03_fast_slider), unchanged."""
    from PIL import Image as PilImage
    try:
        pil_img = PilImage.open(str(item.path))
        w0, h0 = pil_img.size
        pil_img = pil_img.convert("I") if pil_img.mode in ("I", "I;16") else pil_img.convert("L")
        scale = max(w0, h0) / 512.0
        if scale > 1.0:
            pil_img = pil_img.resize((max(1, int(w0 / scale)), max(1, int(h0 / scale))),
                                     PilImage.Resampling.BILINEAR)
        arr = np.asarray(pil_img, dtype=np.float32).copy()
        w, h = arr.shape[1], arr.shape[0]
    except Exception:
        return None
    bx = max(1, w // 20); by = max(1, h // 20)
    corners = np.concatenate([arr[:by, :bx].ravel(), arr[:by, -bx:].ravel(),
                              arr[-by:, :bx].ravel(), arr[-by:, -bx:].ravel()])
    arr = np.clip(arr - float(np.median(corners)), 0, None)
    if arr.max() <= 0:
        return None
    thr_abs = arr.max() * (threshold / 100.0)
    arr[arr < thr_abs] = 0
    irr = arr.sum()
    xs = np.arange(w, dtype=np.float32); ys = np.arange(h, dtype=np.float32)
    return (item.ts_ns, float(arr.sum(axis=0) @ xs) / irr, float(arr.sum(axis=1) @ ys) / irr)


def make_frames(n, size):
    from PIL import Image
    d = Path(tempfile.mkdtemp(prefix="pa_bench_"))
    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[0:size[1], 0:size[0]]
    out = []
    for i in range(n):
        cx = size[0] / 2 + rng.normal(0, 5); cy = size[1] / 2 + rng.normal(0, 5)
        img = 200 + rng.normal(0, 15, size[::-1]) + 30000 * np.exp(
            -((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 40.0 ** 2))
        p = d / f"f{i:04d}.png"
        Image.fromarray(np.clip(img, 0, 65535).astype(np.uint16)).save(p)
        out.append(p)
    return out


def timed(fn, items, workers):
    t = time.perf_counter()
    if workers == 1:
        for it in items:
            fn(it)
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(fn, items))
    return (time.perf_counter() - t) / len(items) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder")
    ap.add_argument("-n", type=int, default=60)
    ap.add_argument("--w", type=int, default=2048)
    ap.add_argument("--h", type=int, default=1536)
    ap.add_argument("--thr", type=float, default=90.0)
    a = ap.parse_args()

    m = B.load_slider()
    if a.folder:
        paths = sorted(p for p in Path(a.folder).iterdir()
                       if p.suffix.lower() in (".png", ".tif", ".tiff", ".bmp"))[:a.n]
    else:
        paths = make_frames(a.n, (a.w, a.h))
    items = [SimpleNamespace(path=p, ts_ns=i) for i, p in enumerate(paths)]
    print(f"{len(items)} frames, first {paths[0].name}")

    new = lambda it: m.PointingAnalysisTask._process_one(it, a.thr, 1.0, "peak")  # noqa: E731
    old = lambda it: old_process_one(it, a.thr, 1.0)                             # noqa: E731
    new(items[0]); old(items[0])           # warm-up: imports, file cache
    for workers in (1, 16):
        to = timed(old, items, workers); tn = timed(new, items, workers)
        print(f"  {workers:2d} thread(s): old {to:7.1f} ms/frame   new {tn:7.1f} ms/frame"
              f"   ratio {tn / to:4.1f}x")

    pr = cProfile.Profile()
    pr.enable()
    for it in items:
        new(it)
    pr.disable()
    pstats.Stats(pr).sort_stats("cumulative").print_stats(18)


if __name__ == "__main__":
    main()
