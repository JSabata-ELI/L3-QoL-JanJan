"""The pulser tests (pulsers switched off one by one for reference photos) on real library
days: every dark run and stop in a short window — read the first and last pulser switched
off to set a row of `_PULSER_TEST_PERIODS` — and the counts with those periods left out.
Read only — the library is not written. Light: a few hours of one day.

    python testing/probe_pulser_tests.py 2026-12-01 09:30 12:30
    python testing/probe_pulser_tests.py 2026-12-03 11:00 12:40 --cams PD4M1
    python testing/probe_pulser_tests.py 2026-12-01 09:30 12:30 --quiet   (counts only)
"""
import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import main as pm  # noqa: E402


def _t(ns):
    return pm._ns_to_dt(int(ns)).strftime("%H:%M:%S") if ns is not None else "-"


def analyse(day: str, h0: str, h1: str, cams: list, excluded_extra=None):
    d = datetime.strptime(day, "%Y-%m-%d")
    tz = pm.TZ_PRAGUE

    def at(hm):
        h, m = (int(x) for x in hm.split(":"))
        return int(d.replace(hour=h, minute=m, tzinfo=tz).timestamp()) * pm._NS_PER_S
    lo, hi = at(h0), at(h1)
    lib = pm._library()
    res = lib.load_range(cams, lo, hi)
    head = res["head"] or {}
    info, _note = pm._power_from_head(head, lo, hi, res["covered"])
    out = {}
    for cam, c in res["cams"].items():
        fr = c["frames"]
        if not len(fr["ts"]):
            continue
        rois = [pm.RoiDefinition.from_dict(r) for r in c["rois"]]
        cp = info.cams.get(cam) if info is not None and not info.failed else None
        cp = None if cp is None or cp.failed else cp
        low = info.low_all if info is not None else None
        excl = pm._SpanSet(list((excluded_extra or {}).get(cam, [])))
        a = pm.analyze_camera(rois, pm._samples_from_frames(fr), pm.AnalysisParams(),
                              power=cp, excluded=excl, gate_notes=["probe"], low_power=low,
                              window_ns=(lo, hi), gate_power_failed=cp is None, cam=cam)
        pm._apply_out_levels(cam, a)
        out[cam] = a
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("day")
    ap.add_argument("start")
    ap.add_argument("end")
    ap.add_argument("--cams", default="PD1M1,PD2M1,PD3M1,PD4M1")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    cams = [c for c in args.cams.split(",") if c]
    res = analyse(args.day, args.start, args.end, cams)
    found = {}
    for cam, a in res.items():
        lab = pm._cam_label(cam)
        evs = sorted(((st.name, ev) for st in a.stats for ev in st.events),
                     key=lambda ne: ne[1].start_ns)
        print(f"\n== {lab}: {len(a.times_ns)} frames, {len(evs)} dark runs, "
              f"{len(a.trips)} stops")
        if not args.quiet:
            for name, ev in evs:
                dur = (ev.recovery_ns - ev.start_ns) / 1e9 if ev.recovery_ns else -1
                print(f"   {_t(ev.start_ns)}  {name:<3} {ev.kind:<8} {dur:7.1f}s "
                      f"dark {ev.dark_frames:>4}  min {ev.min_score:.2f}")
            for tr in a.trips:
                print(f"   stop {_t(tr.start_ns)}–{_t(tr.end_ns)} {tr.kind} "
                      f"culprits {' '.join(tr.cause_names)}")
        tests = pm._left_out_spans(cam, int(a.times_ns[0]), int(a.times_ns[-1])) \
            if len(a.times_ns) else []
        found[cam] = tests
        for s, e in tests:
            print(f"   LEFT OUT (_PULSER_TEST_PERIODS) {_t(s)}–{_t(e)}")
    if any(found.values()):
        again = analyse(args.day, args.start, args.end, cams, found)
        for cam, a in again.items():
            n = sum(1 for st in a.stats for ev in st.events if ev.is_blink)
            print(f"   {pm._cam_label(cam)} with the tests left out: {n} blinks, "
                  f"{len(a.trips)} stops")


if __name__ == "__main__":
    main()
