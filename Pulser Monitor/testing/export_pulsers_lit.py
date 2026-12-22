"""Write the "Pulsers lit" CSVs (pulsers_lit_days.csv, pulsers_lit_changes.csv) for any
range of the real data library, without a window — the same analysis "Show from library"
runs (pulser-test periods left out, the operator's stop kinds applied), then the tab's
`_lit_per_day` / `_write_lit_csv`.

    python testing/export_pulsers_lit.py 2026-01-01 2026-12-10 [--out C:\\Dev\\scripts\\Pulser Monitor\\results]

Reads the library only (nothing is written into it, nor into the History). Heavy: minutes
of CPU and several GB of memory for a year — run it when the PC is not needed for a while.
"""
import argparse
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("start")
    ap.add_argument("end")
    ap.add_argument("--out", default=r"C:\Dev\scripts\Pulser Monitor\results")
    args = ap.parse_args()
    tz = pm.TZ_PRAGUE
    lo = int(datetime.strptime(args.start, "%Y-%m-%d").replace(tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    hi = int(datetime.strptime(args.end, "%Y-%m-%d").replace(hour=23, minute=59,
                                                              tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    cams = list(pm.CAMERAS)
    t0 = time.perf_counter()
    res = pm._library_read_job(cams, lo, hi, lambda *_a: None)
    print(f"read: {time.perf_counter() - t0:.0f} s", flush=True)
    head = res["head"] or {}
    params = pm.AnalysisParams()
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    base_excl = pm._invert_spans(active, lo, hi)
    info, _note = pm._power_from_head(head, lo, hi, res["covered"])
    out = {}
    for cam, c in res["cams"].items():
        if not len(c["samples"]):
            continue
        cp = info.cams.get(cam) if info is not None and not info.failed else None
        cp = None if cp is None or cp.failed else cp
        tests = pm._left_out_spans(cam, lo, hi)
        t1 = time.perf_counter()
        a = pm._analyse_leaving_tests(dict(
            tests_out=tests, rois=c["rois"], sample_points=c["samples"], params=params,
            excluded=pm._SpanSet(list(base_excl) + list(tests)), power=cp,
            low_power=info.low_all if info else None, window_ns=(lo, hi),
            kind_overrides=pm._stop_kind_overrides(cam), cam=cam))
        out[cam] = pm._spill_result(a, cam)
        print(f"{pm._cam_label(cam)}: analysed in {time.perf_counter() - t1:.0f} s, "
              f"{sum(1 for s in a.stats if s.is_dead)} pulsers dead at some time",
              flush=True)
    rows = pm._lit_per_day(out)
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    tag = f"_{args.start}_{args.end}"
    pm._write_lit_csv(folder, rows, tag)
    n = sum(1 for r in rows if r["total"] > 0)
    print(f"{n} days with a count, {len(pm._lit_changes(rows))} changes")
    print(f"written: {folder / f'pulsers_lit_days{tag}.csv'}")
    print(f"written: {folder / f'pulsers_lit_changes{tag}.csv'}")
    print(f"done in {time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
