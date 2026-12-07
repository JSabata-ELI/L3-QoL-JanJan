"""Widening a window (14–16 h → 14–17 h) must not read the hours already loaded again.

Two costs used to repeat in full on every new window:
  * the folder LISTING of every hour (one share read per batch of entries), and
  * the preview sweep, which decoded every frame of the overlapping hours again.

Runs the real Viewer offscreen on synthetic hour folders, for several cameras and for
one camera, and counts file-name parses (= listed entries) and preview decodes.

  python testing/test_widen_window_reuse.py
"""
import os
import sys
import shutil
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B

FAILS = []
HOUR_NS = 3600 * 1_000_000_000
START_NS = 1_760_000_000_000_000_000


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILS.append(what)


def make_hour(folder: Path, hour: int, frames: int, cam_i: int):
    from PySide6.QtGui import QImage
    import numpy as np
    folder.mkdir(parents=True, exist_ok=True)
    w, h = 48, 32
    for i in range(frames):
        ts = START_NS + hour * HOUR_NS + i * 1_000_000_000 + cam_i * 1000
        arr = np.full((h, w), 2000 + 100 * i, dtype=np.uint16)
        img = QImage(arr.tobytes(), w, h, w * 2, QImage.Format.Format_Grayscale16)
        img.save(str(folder / f"CAM{cam_i}_{ts:019d}.png"), "PNG")


def age(folder: Path, seconds: float):
    t = time.time() - seconds
    os.utime(folder, (t, t))


def main():
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    root = Path(tempfile.mkdtemp(prefix="it_widen_"))
    FR = 20
    cams = ["CAM0", "CAM1"]
    hours = {}            # (cam, hour) -> folder
    for ci, c in enumerate(cams):
        for hr in (14, 15, 16):
            f = root / f"h{hr}" / c
            make_hour(f, hr, FR, ci)
            hours[(c, hr)] = f
    for f in hours.values():
        age(f, 3600)      # finished hours: last change an hour ago

    parses = [0]
    decodes = [0]
    lock = threading.Lock()
    orig_parse = m.parse_unix_ns_from_name
    orig_proxy = m.load_proxy_gray

    def counting_parse(p):
        with lock:
            parses[0] += 1
        return orig_parse(p)

    def counting_proxy(*a, **k):
        with lock:
            decodes[0] += 1
        return orig_proxy(*a, **k)

    m.parse_unix_ns_from_name = counting_parse
    m.load_proxy_gray = counting_proxy

    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v._ts_windows = None
    v._clear_pending_landing()
    v.cb_preload_preview.setChecked(True)

    def scanned():
        return (v._multi_scan_stop is None and v._scan_task is None
                and not v.prog.isVisibleTo(v))

    def preview_done():
        tr = v._proxy_tracks
        return bool(tr) and v._proxy_total > 0 and v._proxy_done >= v._proxy_total \
            and v._proxy_inflight == 0

    def run_multi(hrs):
        lists = [[hours[(c, h)] for h in hrs] for c in cams]
        v._start_multi_cam_scan(cams, lists, None, online=False)
        B.wait_for(scanned, 30.0)
        B.wait_for(preview_done, 60.0)

    def run_single(hrs):
        v._start_scan([hours[("CAM0", h)] for h in hrs], None, "CAM0")
        B.wait_for(scanned, 30.0)
        B.wait_for(preview_done, 60.0)

    # ── several cameras ───────────────────────────────────────────────────────
    print("several cameras: 14–15 h, then widened to 14–16 h")
    m._DIR_LIST_CACHE.clear()
    run_multi([14, 15])
    check(sum(len(x) for x in v._cam_items) == 2 * 2 * FR, "first window fully loaded")
    p0, d0 = parses[0], decodes[0]
    check(d0 >= 2 * 2 * FR, f"first window previewed ({d0} decodes)")
    run_multi([14, 15, 16])
    dp, dd = parses[0] - p0, decodes[0] - d0
    check(sum(len(x) for x in v._cam_items) == 2 * 3 * FR, "widened window fully loaded")
    check(dp == 2 * FR, f"only the new hour listed ({dp} names read, want {2 * FR})")
    check(dd == 2 * FR, f"only the new hour previewed ({dd} decodes, want {2 * FR})")

    # A finished hour that changes after all (late file) is read again.
    print("a remembered hour that changed is read again")
    make_hour(hours[("CAM0", 14)], 14, FR + 3, 0)       # 3 more frames
    age(hours[("CAM0", 14)], 1800)
    p0 = parses[0]
    run_multi([14, 15, 16])
    check(len(v._cam_items[0]) == 3 * FR + 3, "late frames show up")
    check(parses[0] - p0 == FR + 3, f"only the changed folder re-listed ({parses[0] - p0})")

    # The hour still being written is never remembered.
    print("the hour still being written is always read")
    age(hours[("CAM1", 16)], 5)
    m._DIR_LIST_CACHE.pop(str(hours[("CAM1", 16)]), None)
    run_multi([16])
    p0 = parses[0]
    run_multi([16])
    check(parses[0] - p0 == FR, f"fresh folder listed again ({parses[0] - p0})")

    # ── one camera ────────────────────────────────────────────────────────────
    print("one camera: 14–15 h, then widened to 14–16 h")
    m._DIR_LIST_CACHE.clear()
    run_single([14, 15])
    check(len(v.items) == 2 * FR + 3, "first window fully loaded")
    p0, d0 = parses[0], decodes[0]
    run_single([14, 15, 16])
    check(len(v.items) == 3 * FR + 3, "widened window fully loaded")
    check(parses[0] - p0 == FR, f"only the new hour listed ({parses[0] - p0})")
    check(decodes[0] - d0 == FR, f"only the new hour previewed ({decodes[0] - d0})")

    v.close()
    app.processEvents()
    shutil.rmtree(root, ignore_errors=True)
    print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
