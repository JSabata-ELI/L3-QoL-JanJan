"""
pm_measure.py — Pulser Monitor's per-frame measurement and its on-disk cache.

Kept apart from main.py on purpose: the scan measures frames in worker PROCESSES, and a
worker only has to import this file (numpy + PIL) instead of the whole program (Qt,
matplotlib, 11 000 lines). Measured 2 Nov 2026: a worker that imports main.py starts in
~1.8 s and holds ~90 MB; one that imports only this starts in ~0.4 s with ~28 MB.

Nothing here may import Qt or main.py.
"""

import hashlib
import io
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image as PilImage

# The archiver stretches each camera's full scale onto the 16-bit range, so 65535 is the
# camera-independent absolute scale for every frame. See `main._to_unit_scale`.
FULL_SCALE_16 = 65535.0

# How far outside the ROI box to look for the local dark floor, as a fraction of the box
# size. Has to reach past the tile edge to the separator even when the box is drawn a
# little off-centre, without reaching into the next tile but one.
FLOOR_PAD = 0.35

# Raised whenever the numbers `measure_image` returns change meaning; every cached
# measurement made under another version is then ignored.
MEASURE_VERSION = 1


def _pct(a: np.ndarray, q: float) -> float:
    """`np.percentile(a, q)` (linear method), via one partial sort.

    Same value as numpy's to the last bit or two, without its per-call overhead — the scan
    takes 80 of these per frame. Integer arrays are read as floats only after the sort, so
    a uint16 frame is never copied to float as a whole."""
    n = a.size
    k = (q / 100.0) * (n - 1)
    lo = int(k)
    hi = min(lo + 1, n - 1)
    part = np.partition(a, (lo, hi), axis=None)
    v_lo = float(part[lo])
    return v_lo + (float(part[hi]) - v_lo) * (k - lo)


def tile_floor_contrast(arr: np.ndarray, x: int, y: int, w: int, h: int) -> tuple:
    """(tile, floor, contrast) for one ROI rect, in the units of `arr`.

    tile  = 75th percentile inside the box — the lit part of it. A percentile rather than
            the median because a box is often drawn a little larger than the pulser tile,
            or slightly off it, so part of its interior is the dark separator; the median
            then sits between the two levels and moves with the box's alignment rather
            than with the pulser. The top quarter is the tile wherever the box sits, and
            it still ignores the bright diagonal reflection and hot specks.
    floor = 10th percentile of a window reaching `FLOOR_PAD` beyond the box — the dark
            separator around the pulser, found wherever it happens to be instead of being
            assumed to lie in a thin ring hugging the box.
    contrast = tile − floor.

    This is deliberately insensitive to how the ROI boxes are drawn. The previous version
    took the median of the box minus the median of a 2-6 px ring just outside it, which
    silently required every box to trace its tile almost exactly: a box overlapping the
    separator pulled the median down, and a box smaller than its tile put the ring ON the
    lit tile, so the "glow" being subtracted was the pulser's own light. Both collapse the
    contrast of a perfectly healthy pulser — measured on PD4M1, five boxes read 0.00-0.57
    of their reference while their brightness had not moved at all, indistinguishable from
    the 0.00-0.33 of genuinely dead ones. With this measure the same five read 0.89-1.05
    against 0.25-0.43 for the dead, so the two no longer overlap.

    Subtracting a LOCAL floor also handles the optical crosstalk between pulsers: each one
    spills light onto its neighbours' tiles, so when one dies its neighbourhood dims too.
    Because the floor is measured next to each pulser rather than globally, that shared
    dimming cancels out of the difference."""
    h_img, w_img = arr.shape
    x0 = max(0, x); y0 = max(0, y)
    x1 = min(w_img, x + w); y1 = min(h_img, y + h)
    if x1 <= x0 or y1 <= y0:
        return 0.0, 0.0, 0.0
    tile = _pct(arr[y0:y1, x0:x1], 75)
    mx = int((x1 - x0) * FLOOR_PAD) + 3
    my = int((y1 - y0) * FLOOR_PAD) + 3
    win = arr[max(0, y0 - my):min(h_img, y1 + my),
              max(0, x0 - mx):min(w_img, x1 + mx)]
    floor = _pct(win, 10) if win.size else 0.0
    return tile, floor, max(0.0, tile - floor)


def tiff_max_sample(pil) -> "int | None":
    """MaxSampleValue (TIFF tag 281) of an open TIFF — its DECLARED range, which is what a
    divisor has to be. None for anything else. (The PNG `MaxValue` text chunk is a per-frame
    peak, not a range, and is deliberately not read — see `main._to_unit_scale`.)"""
    if (pil.format or "").upper() != "TIFF":
        return None
    try:
        tags = pil.tag_v2 if hasattr(pil, "tag_v2") else getattr(pil, "tag", {})
        val = tags.get(281)
        if val is None:
            return None
        if isinstance(val, (list, tuple)):
            val = val[0]
        v = int(val)
        return v if v > 0 else None
    except Exception:
        return None


# Modes numpy can take straight from PIL as one gray plane, without the 32-bit copy that
# `convert("I")` makes. Anything else (RGB, palette, …) is still converted.
_NATIVE_GRAY = {"I;16", "I;16L", "I;16B", "I", "L", "F"}


def read_bytes(path_str: str) -> bytes:
    """The whole file in one read. Over the SMB share this is one large request instead of
    the dozen-odd small ones PIL makes while it walks a PNG's chunks — and each of those
    waits a full network round trip."""
    with open(path_str, "rb") as f:
        return f.read()


def read_gray(src) -> tuple:
    """(gray plane in its stored integer units, divisor to the 0..1 scale) of one image.

    `src` is a path, or the file's bytes already read (`read_bytes`)."""
    if isinstance(src, (bytes, bytearray, memoryview)):
        src = io.BytesIO(src)
    with PilImage.open(src) as pil:
        max_val = tiff_max_sample(pil)
        arr = np.asarray(pil if pil.mode in _NATIVE_GRAY else pil.convert("I"))
    return arr, float(max_val) if max_val else FULL_SCALE_16


def measure_image(src, rects: list) -> tuple:
    """(roi_means, roi_contrasts, frame_mean) of one image on the 0..1 scale.

    `src` is a path or the file's bytes. Everything is measured on the frame as stored
    (uint16 for the archive's PNGs) and only the results are scaled, so the frame is never
    copied to float as a whole. The numbers are rounded to float32, which is how the cache
    keeps them — a frame measured now and the same frame read back from the cache give
    identical results."""
    arr, scale = read_gray(src)
    h, w = arr.shape
    means, contrasts = [], []
    for (rx, ry, rw, rh) in rects:
        x0 = max(0, rx); y0 = max(0, ry)
        x1 = min(w, rx + rw); y1 = min(h, ry + rh)
        means.append(float(arr[y0:y1, x0:x1].mean()) if (x1 > x0 and y1 > y0) else 0.0)
        contrasts.append(tile_floor_contrast(arr, rx, ry, rw, rh)[2])
    # frame mean on a strided grid — plenty for the no-data floor, much cheaper.
    frame_mean = float(arr[::4, ::4].mean())
    out = np.asarray(means + contrasts + [frame_mean], dtype=np.float64) / scale
    out = out.astype(np.float32).tolist()
    k = len(rects)
    return out[:k], out[k:2 * k], out[-1]


def measure_frame(rects: list, task: tuple, data: "bytes | None" = None) -> tuple:
    """(ts_ns, path_str) → (ts_ns, roi_means | None, frame_mean, roi_contrasts).

    `data` is the file's bytes when they were already read (`measure_chunk`)."""
    ts_ns, path_str = task
    try:
        if data is None:
            data = read_bytes(path_str)
        means, contrasts, frame_mean = measure_image(data, rects)
        return (ts_ns, means, frame_mean, contrasts)
    except Exception:
        return (ts_ns, None, 0.0, None)


# Files read ahead at once inside one worker. Measured 19 Nov 2026: a worker spent ~120 ms
# per frame, of which decoding and measuring are only ~20-30 ms — the rest was waiting for
# the share, one file at a time. Threads waiting on the network release the GIL and cost
# next to no memory (a ~0.4 MB frame each), unlike more worker processes.
_READ_THREADS = 4
_reader = None
_reader_lock = threading.Lock()


def _read_pool():
    global _reader
    with _reader_lock:
        if _reader is None:
            from concurrent.futures import ThreadPoolExecutor
            _reader = ThreadPoolExecutor(max_workers=_READ_THREADS,
                                         thread_name_prefix="pm_read")
        return _reader


def _read_or_none(path_str: str) -> "bytes | None":
    try:
        return read_bytes(path_str)
    except Exception:
        return None


def measure_chunk(rects: list, tasks: list) -> list:
    """`measure_frame` over a few frames — one pool job, so the scan knows exactly which
    frames were in a worker that disappeared. The ROI boxes travel with every job (40 small
    tuples), so one set of worker processes serves every camera of a scan.

    The chunk's files are read ahead by `_READ_THREADS` threads, and measured in order as
    they arrive: while one frame is decoded, the next ones are already on their way."""
    if len(tasks) <= 1:
        return [measure_frame(rects, t) for t in tasks]
    pool = _read_pool()
    futs = [pool.submit(_read_or_none, t[1]) for t in tasks]
    out = []
    try:
        for t, fut in zip(tasks, futs):
            data = fut.result()
            out.append(measure_frame(rects, t, data) if data is not None
                       else (t[0], None, 0.0, None))
    finally:
        for fut in futs:
            fut.cancel()
    return out


# ── Starting light worker processes ───────────────────────────────────────────────
# Windows starts a worker by running a fresh Python, which first re-runs the parent's main
# script — for this program the whole of main.py, Qt and matplotlib included, in every
# worker. Pointing the parent's `__main__` at this module while workers start makes them
# run this file instead. A frozen build does the same through the early
# `freeze_support()` at the top of main.py.
#
# numpy's maths library also reserves room for one thread per CPU core when it loads:
# ~370 MB of committed memory per worker process (measured 2 Nov 2026), ~3 GB across eight
# workers, all for matrix maths the measurement never does. One thread per worker is all
# it needs, so workers are started with that set.
_BLAS_VARS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
_spawn_lock = threading.Lock()


@contextmanager
def light_workers(enabled: bool = True):
    """Around anything that may start worker processes (creating a pool, submitting to
    it): they start with this module as their main script and a one-thread maths
    library. A no-op when `enabled` is False — a test whose job lives in its own script
    needs that script loaded in the worker."""
    if not enabled:
        yield
        return
    import sys
    import importlib.util
    with _spawn_lock:
        main_mod = sys.modules.get("__main__")
        old_spec = getattr(main_mod, "__spec__", None)
        swap = main_mod is not None and old_spec is None and not getattr(sys, "frozen", False)
        old_env = {k: os.environ.get(k) for k in _BLAS_VARS}
        for k in _BLAS_VARS:
            os.environ[k] = "1"
        try:
            if swap:
                main_mod.__spec__ = importlib.util.find_spec(__name__)
            yield
        finally:
            if swap:
                main_mod.__spec__ = old_spec
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


# ── Cache of measured frames ──────────────────────────────────────────────────────
# A frame never changes once written, so what was measured from it holds for as long as
# the ROI boxes do. Kept on the local disk, one file per camera, box layout and UTC hour;
# a second scan of the same time (another setting, a re-run, an overlapping window) reads
# these instead of the share. Frames that could not be read are not kept, so they are
# tried again next time.
CACHE_DIR = (Path(os.environ.get("LOCALAPPDATA") or Path.home())
             / "PulserMonitor" / "measure_cache")
CACHE_LIMIT_BYTES = 3 * 1024 ** 3   # oldest hours are dropped beyond this


def _hour_key(ts_ns: int) -> str:
    return datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc).strftime("%Y%m%d_%H")


class MeasureCache:
    """Measured frames of one camera with one set of ROI boxes. Not thread-safe: one scan
    worker owns it."""

    def __init__(self, camera: str, rects: list, root: "Path | None" = None):
        root = Path(root) if root is not None else CACHE_DIR
        sig = repr((MEASURE_VERSION, [tuple(int(v) for v in r) for r in rects]))
        digest = hashlib.sha1(sig.encode("ascii")).hexdigest()[:12]
        self.root = root
        self.dir = root / f"{camera}_{digest}"
        self.k = len(rects)
        self._hours: dict = {}     # hour key → {ts: (means, frame_mean, contrasts)}
        self._dirty: set = set()

    def _load(self, hour: str) -> dict:
        got = self._hours.get(hour)
        if got is not None:
            return got
        got = {}
        path = self.dir / f"{hour}.npz"
        try:
            with np.load(path) as z:
                ts, means, cons, fm = z["ts"], z["means"], z["contrasts"], z["frame"]
            if means.ndim == 2 and means.shape[1] == self.k:
                ml, cl, fl = means.tolist(), cons.tolist(), fm.tolist()
                for i, t in enumerate(ts.tolist()):
                    got[t] = (ml[i], fl[i], cl[i])
        except Exception:
            got = {}       # missing or unreadable: measured again and rewritten
        self._hours[hour] = got
        return got

    def get(self, ts_ns: int) -> "tuple | None":
        """(roi_means, frame_mean, roi_contrasts) of a frame measured before, else None."""
        return self._load(_hour_key(ts_ns)).get(int(ts_ns))

    def put(self, ts_ns: int, means: list, frame_mean: float, contrasts: list) -> None:
        if means is None or contrasts is None or len(means) != self.k:
            return
        hour = _hour_key(ts_ns)
        self._load(hour)[int(ts_ns)] = (list(means), float(frame_mean), list(contrasts))
        self._dirty.add(hour)

    def flush(self) -> None:
        """Write every hour that gained frames. Never raises — a cache that cannot be
        written only means the next scan reads the share again."""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        for hour in sorted(self._dirty):
            rows = sorted(self._hours.get(hour, {}).items())
            if not rows:
                continue
            path = self.dir / f"{hour}.npz"
            # Own temporary name: a stopped scan's worker may still be saving the same hour
            # while the next scan's worker does.
            tmp = self.dir / f"{hour}.{os.getpid()}_{threading.get_ident()}.tmp.npz"
            try:
                np.savez(tmp,
                         ts=np.array([t for t, _ in rows], dtype=np.int64),
                         means=np.array([r[0] for _, r in rows], dtype=np.float32),
                         frame=np.array([r[1] for _, r in rows], dtype=np.float32),
                         contrasts=np.array([r[2] for _, r in rows], dtype=np.float32))
                os.replace(tmp, path)
            except Exception:
                pass
        self._dirty.clear()
        trim_cache(self.root)


def trim_cache(root: "Path | None" = None, limit: int = CACHE_LIMIT_BYTES) -> None:
    """Drop the least recently written hours once the cache outgrows `limit`."""
    root = Path(root) if root is not None else CACHE_DIR
    files = []
    try:
        for p in root.glob("*/*.npz"):
            if p.name.endswith(".tmp.npz"):
                continue
            try:
                s = p.stat()
            except OSError:
                continue
            files.append((s.st_mtime, s.st_size, p))
    except OSError:
        return
    total = sum(s for _m, s, _p in files)
    for _m, size, p in sorted(files):
        if total <= limit:
            break
        try:
            p.unlink()
            total -= size
        except OSError:
            pass
