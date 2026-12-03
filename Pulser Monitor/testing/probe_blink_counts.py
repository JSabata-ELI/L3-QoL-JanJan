"""Are a pulser's blinks real dark periods, or one flickering pulser counted per frame read?

Reads a pickle written by bench_day.py (no share, no archiver) and prints, for the pulsers
with most blinks: how many dark runs, how long each was in frames, the lowest score in
each, the gaps between them, and how many frames were judged for that pulser at all.

    python testing/probe_blink_counts.py --pkl %TEMP%/pulser_bench/2026-10-23/PD2M1.pkl
"""
import argparse
import os
import pickle
import sys
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")

import main as pm  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkl", required=True)
    ap.add_argument("--top", type=int, default=4)
    args = ap.parse_args()
    with open(args.pkl, "rb") as f:
        d = pickle.load(f)
    an = d["analysis"]
    p = an.params
    print(f"camera {d['cam']}: {len(an.times_ns)} frames, blink_below "
          f"{getattr(p, 'blink_below', '?')}, debounce {getattr(p, 'debounce', '?')}, "
          f"dropout_frames {getattr(p, 'dropout_frames', '?')}")
    judged = int(sum(1 for j in an.frame_judge if j)) if an.frame_judge else 0
    print(f"frames judged (array at full power, inside the gate): {judged}")
    ranked = sorted(an.stats, key=lambda s: -s.blinks)[:args.top]
    names = [r.name for r in d["rois"]]
    sc = an.score_matrix
    for s in ranked:
        r = names.index(s.name)
        evs = [e for e in s.events if e.is_blink]
        lens = Counter(e.dark_frames for e in evs)
        mins = np.array([e.min_score for e in evs if e.min_score == e.min_score])
        ts = [e.start_ns for e in evs]
        gaps = np.diff(ts) / 1e9 if len(ts) > 1 else np.array([])
        col = sc[:, r] if sc is not None else None
        print(f"\n{s.name}: {s.blinks} blinks ({s.dropouts} dropouts, {s.faults} faults, "
              f"{s.trips} trips, {s.partial_blinks} partial), judged frames {s.frames}, "
              f"on {s.on_frames}, off {s.off_frames}")
        print("  dark-run length in frames -> count:",
              ", ".join(f"{k}:{v}" for k, v in sorted(lens.items())))
        if mins.size:
            print(f"  lowest score in run: p10 {np.percentile(mins, 10):.2f}  median "
                  f"{np.median(mins):.2f}  p90 {np.percentile(mins, 90):.2f}")
        if gaps.size:
            print(f"  gap between blinks [s]: p10 {np.percentile(gaps, 10):.0f}  median "
                  f"{np.median(gaps):.0f}  p90 {np.percentile(gaps, 90):.0f}")
        if col is not None:
            v = col[np.isfinite(col)]
            if v.size:
                near = np.mean((v > 0.7) & (v < 0.9)) * 100
                print(f"  score over the day: p5 {np.percentile(v, 5):.2f}  median "
                      f"{np.median(v):.2f}  share within 0.7-0.9: {near:.1f} %")


if __name__ == "__main__":
    main()
