"""Re-analyse a scanned window of one array from the measure cache — no frame is read
from the share. The archiver is still read for the gate and the full-power spans (dump
bus + energy), which for a month takes minutes: a heavy job, ask first.

Prints the events of the pulsers asked for (default D3 and E5), how deep each blink went
(lowest score — full below 'Full blink below', partial above), the dead labels, and any
warning naming those pulsers.

    python testing/probe_month_cache.py --cam PD4M1 --from 2026-09-01 --to 2026-09-30
    python testing/probe_month_cache.py --cam PD4M1 --pulsers D3,E5,B6
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402
import pm_measure  # noqa: E402


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")
    sys.stdout.flush()


def t(ns) -> str:
    return "-" if ns is None else pm._ns_to_dt(ns).strftime("%m-%d %H:%M:%S")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", default="PD4M1")
    ap.add_argument("--from", dest="d0", default="2026-09-01")
    ap.add_argument("--to", dest="d1", default="2026-09-30")
    ap.add_argument("--pulsers", default="D3,E5")
    args = ap.parse_args()

    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    cfg = json.loads((Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json")
                     .read_text(encoding="utf-8"))
    rois = [pm.RoiDefinition.from_dict(r) for r in cfg["cameras"][args.cam]]
    rects = [(r.x, r.y, r.w, r.h) for r in rois]
    tz = pm.TZ_PRAGUE
    d0 = datetime.fromisoformat(args.d0).replace(tzinfo=tz)
    d1 = datetime.fromisoformat(args.d1).replace(tzinfo=tz) + timedelta(days=1)
    start_ns, end_ns = int(d0.timestamp()) * pm._NS_PER_S, int(d1.timestamp()) * pm._NS_PER_S - 1

    cache = pm_measure.MeasureCache(pm.CAMERAS[args.cam], rects)
    files = sorted(cache.dir.glob("*.npz"))
    _say(f"cache {cache.dir}: {len(files)} hour files")
    samples = []
    for f in files:
        with np.load(f) as z:
            ts, means, cons, fm = z["ts"], z["means"], z["contrasts"], z["frame"]
        if means.ndim != 2 or means.shape[1] != len(rois):
            continue
        for i, tt in enumerate(ts.tolist()):
            if start_ns <= tt <= end_ns:
                samples.append(pm.SamplePoint(int(tt), None, means[i].tolist(), float(fm[i]),
                                              roi_contrasts=cons[i].tolist()))
    samples.sort(key=lambda sp: sp.ts_ns)
    _say(f"{len(samples)} frames {t(samples[0].ts_ns)} .. {t(samples[-1].ts_ns)}")

    params = pm.AnalysisParams(gate_hours=True, gate_high_power=True, gate_full_power=True)
    active, excluded, notes, hpe_failed = pm.active_spans(start_ns, end_ns)
    power = pm.full_power_info(start_ns, end_ns, params, active)
    cp = power.cams.get(args.cam)
    if cp is not None and cp.failed:
        cp = None
    an = pm.analyze_camera(rois, samples, params, excluded=excluded, gate_notes=notes,
                           gate_hpe_failed=hpe_failed, power=cp, low_power=power.low_all,
                           gate_power_failed=cp is None, window_ns=(start_ns, end_ns))
    by = {s.name: s for s in an.stats}
    idx = {r.name: k for k, r in enumerate(rois)}
    _say(f"\ndead: {[pm._dead_label(s) for s in an.stats if s.is_dead]}")
    _say(f"stops: {Counter(tr.kind for tr in an.trips)}")
    for name in [x.strip() for x in args.pulsers.split(",") if x.strip()]:
        st = by[name]
        _say(f"\n=== {name}: {st.status_str}, {st.blinks} blinks ({st.partial_blinks} partial),"
             f" {len(st.events)} events, dead spans "
             f"{[(t(a), t(b)) for a, b in st.dead_spans]}")
        for ev in st.events:
            _say(f"  {ev.kind:<8} {t(ev.start_ns)} -> {t(ev.recovery_ns):<15} "
                 f"min {ev.min_score:5.2f}  {'partial' if ev.partial else 'full   '} "
                 f"rs {ev.restarts}  {ev.ended_by}")
        mins = [ev.min_score for ev in st.events if ev.is_blink and np.isfinite(ev.min_score)]
        if mins:
            _say(f"  lowest score per blink: median {np.median(mins):.2f}, "
                 f"range {min(mins):.2f}..{max(mins):.2f}")
        sm = getattr(an, "score_matrix", None)
        if sm is not None:
            col = np.asarray(sm)[:, idx[name]] if np.asarray(sm).shape[1] == len(rois) \
                else np.asarray(sm)[idx[name]]
            jud = np.asarray(an.frame_judge, dtype=bool)[:len(col)]
            v = col[jud & np.isfinite(col)]
            if v.size:
                _say(f"  score on judged frames: p5 {np.percentile(v, 5):.2f}  "
                     f"median {np.median(v):.2f}  p95 {np.percentile(v, 95):.2f}")
        dfs = sum(1 for s in an.stretches if name in s.dark_from_start)
        _say(f"  dark from start in {dfs} of {len(an.stretches)} stretches")
        for w in getattr(an, "warnings", []) or []:
            if name in str(w):
                _say(f"  warning: {w}")


if __name__ == "__main__":
    main()
