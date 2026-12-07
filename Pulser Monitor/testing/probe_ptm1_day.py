"""PTM1 against the blinks of real library days — what the program logs after a scan.

Reads the library (read only), analyses each day as "Show from library" does, then runs
`_ptm1_job` (shot log + archiver). The PTM1 cache goes to a temp folder unless --cache.

    python testing/probe_ptm1_day.py 2026-11-10 2026-10-22
    python testing/probe_ptm1_day.py 2026-08-04 --list      (every blink with its PTM1)
"""
import argparse
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import main as pm  # noqa: E402


def analyse_day(day: str) -> tuple:
    tz = pm.TZ_PRAGUE
    d = datetime.strptime(day, "%Y-%m-%d")
    lo = int(d.replace(hour=0, tzinfo=tz).timestamp()) * pm._NS_PER_S
    hi = lo + 24 * 3600 * pm._NS_PER_S
    lib = pm._library()
    res = lib.load_range(list(pm.CAMERAS), lo, hi)
    head = res["head"] or {}
    info, _n = pm._power_from_head(head, lo, hi, res["covered"])
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = pm._SpanSet(pm._invert_spans(active, lo, hi))
    out = {}
    for cam, c in res["cams"].items():
        fr = c["frames"]
        if not len(fr["ts"]):
            continue
        rois = [pm.RoiDefinition.from_dict(r) for r in c["rois"]]
        cp = info.cams.get(cam) if info is not None and not info.failed else None
        cp = None if cp is None or cp.failed else cp
        a = pm.analyze_camera(rois, pm._samples_from_frames(fr), pm.AnalysisParams(),
                              power=cp, excluded=excluded, gate_notes=["x"],
                              low_power=info.low_all if info is not None else None,
                              window_ns=(lo, hi), gate_power_failed=cp is None)
        pm._apply_out_levels(cam, a)
        out[cam] = a
    return out, lo, hi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("days", nargs="+")
    ap.add_argument("--cache", default="")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    cache = Path(args.cache) if args.cache else Path(tempfile.mkdtemp(prefix="pm_ptm1_"))
    for day in args.days:
        an, lo, hi = analyse_day(day)
        print(f"\n== {day}: " + ", ".join(f"{pm._cam_label(c)} {len(a.times_ns)} frames"
                                          for c, a in an.items()))
        res = pm._ptm1_job(an, lo, hi, cache)
        for line in res["lines"]:
            print("  " + line)
        if args.list:
            for ev, chk in sorted(res["checks"], key=lambda x: x[0].start_ns):
                cam = next((pm._cam_label(c) for c, a in an.items()
                            for st in a.stats for e in st.events if e is ev), "?")
                name = next((st.name for a in an.values() for st in a.stats
                             if ev in st.events), "?")
                print(f"    {pm._fmt_ms(ev.start_ns)} {cam} {name:<3} "
                      f"{pm._event_kind_str(ev):<28} {chk.text()}")


if __name__ == "__main__":
    main()
