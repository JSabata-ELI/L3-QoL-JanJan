"""What did each of the four arrays show just before an array stop?

Reads every frame of all four cameras from `--before` seconds ahead of the stop to a few
seconds after it, scores each pulser against its own level in the first half of that
stretch, and lists the pulsers that were dark right up to the stop (a culprit) and when
they went dark. Light: a few hundred frames per camera.

    python testing/probe_stop.py --at "2026-10-22 10:04:06" [--before 120]
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import main as pm  # noqa: E402
from bench_day import _say, list_files, measure  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--at", required=True, help='stop time, Prague: "YYYY-MM-DD HH:MM:SS"')
    ap.add_argument("--before", type=float, default=120.0)
    ap.add_argument("--after", type=float, default=10.0)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    stop = datetime.fromisoformat(args.at).replace(tzinfo=pm.TZ_PRAGUE)
    s0 = int(stop.timestamp() * 1e9)
    a, b = s0 - int(args.before * 1e9), s0 + int(args.after * 1e9)
    active = pm.active_spans(a, b)[0]
    cfg = json.loads((Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json")
                     .read_text(encoding="utf-8"))
    params = pm.AnalysisParams()
    thr = params.blink_below
    _say(f"stop {args.at}; frames {args.before:.0f} s before to {args.after:.0f} s after")
    for cam in pm.CAMERAS:
        rois = [pm.RoiDefinition.from_dict(r) for r in cfg["cameras"][cam]]
        names = [r.name for r in rois]
        files = list_files(cam, a, b, active)
        samples = measure(rois, files, args.workers)
        if not samples:
            _say(f"\n{cam}: no frames")
            continue
        ts = np.array([sp.ts_ns for sp in samples])
        con = np.array([sp.roi_contrasts or sp.roi_means for sp in samples], dtype=float)
        fm = np.array([sp.frame_mean for sp in samples])
        ref_m = ts < (a + s0) // 2
        base = np.median(con[ref_m], axis=0)
        score = con / np.where(base > 0, base, np.nan)
        # The array's own end: the first frame whose whole-frame level fell by a third.
        lvl = fm / np.median(fm[ref_m])
        drop = np.where((ts > a) & (lvl < 0.67))[0]
        end_i = int(drop[0]) if drop.size else int(np.searchsorted(ts, s0))
        cad = float(np.median(np.diff(ts))) / 1e9
        _say(f"\n{cam}: {len(samples)} frames, every {cad:.2f} s; array went dark at "
             f"{pm._ns_to_dt(int(ts[min(end_i, len(ts) - 1)])):%H:%M:%S.%f}"[:-3])
        dead_all = [n for k, n in enumerate(names) if base[k] <= 0 or score[ref_m, k].max() < thr]
        found = False
        for k, n in enumerate(names):
            if n in dead_all:
                continue
            sc = score[:end_i, k]
            if sc.size == 0 or sc[-1] >= thr:
                continue
            j = sc.size - 1
            while j > 0 and sc[j - 1] < thr:
                j -= 1
            dark_s = (ts[end_i - 1] - ts[j]) / 1e9
            found = True
            _say(f"  {n}: dark from {pm._ns_to_dt(int(ts[j])):%H:%M:%S.%f}"[:-3]
                 + f" up to the stop ({dark_s:.1f} s, {end_i - j} frame(s)), "
                 f"lowest {np.nanmin(sc[j:]):.2f}")
        if not found:
            _say("  no pulser dark right before the stop")
        blinks = [(n, int((score[:end_i, k] < thr).sum())) for k, n in enumerate(names)
                  if n not in dead_all and (score[:end_i, k] < thr).any()]
        if blinks:
            _say("  dark frames in the stretch before: "
                 + ", ".join(f"{n} {c}" for n, c in blinks))
        if dead_all:
            _say(f"  dark already at the start (dead): {', '.join(dead_all)}")


if __name__ == "__main__":
    main()
