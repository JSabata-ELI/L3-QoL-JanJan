"""Blinks per pulser on real library days: an older build (default: the commit before the
per-pulser dark lines, a58c4ec) against this one. Read only — the library is not written.

    python testing/compare_blink_lines.py 2026-11-10 2026-10-22
    python testing/compare_blink_lines.py 2026-11-10 --old a58c4ec --cams PD2M1

For each array: blinks old → new, and every pulser whose count changed, with its measured
zero (pulsers with a zero above 0.6 got a higher dark line on 3 Dec 2026).
"""
import argparse
import importlib.util
import os
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import main as new  # noqa: E402


def load_old(commit: str):
    path = Path(tempfile.gettempdir()) / f"pm_main_{commit}.py"
    if not path.exists():
        txt = subprocess.run(["git", "show", f"{commit}:Pulser Monitor/main.py"],
                             cwd=str(HERE.parent.parent), capture_output=True,
                             check=True).stdout
        path.write_bytes(txt)
    spec = importlib.util.spec_from_file_location("main_old", str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["main_old"] = mod
    spec.loader.exec_module(mod)
    return mod


def blinks(an) -> Counter:
    c = Counter()
    for st in an.stats:
        c[st.name] += sum(1 for ev in st.events if ev.is_blink)
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("days", nargs="+")
    ap.add_argument("--old", default="a58c4ec")
    ap.add_argument("--cams", default="PD1M1,PD2M1,PD3M1,PD4M1")
    args = ap.parse_args()
    old = load_old(args.old)
    tz = new.TZ_PRAGUE
    lib = new._library()
    for day in args.days:
        d = datetime.strptime(day, "%Y-%m-%d")
        lo = int(d.replace(hour=7, tzinfo=tz).timestamp()) * new._NS_PER_S
        hi = int(d.replace(hour=21, tzinfo=tz).timestamp()) * new._NS_PER_S
        cams = [c for c in args.cams.split(",") if c]
        res = lib.load_range(cams, lo, hi)
        head = res["head"] or {}
        info, _note = new._power_from_head(head, lo, hi, res["covered"])
        active = new._merge_spans(head.get("active", [])) or [(lo, hi)]
        excluded = new._SpanSet(new._invert_spans(active, lo, hi))
        print(f"\n== {day}")
        for cam, c in res["cams"].items():
            fr = c["frames"]
            if not len(fr["ts"]):
                continue
            rois = [new.RoiDefinition.from_dict(r) for r in c["rois"]]
            rois_o = [old.RoiDefinition.from_dict(r) for r in c["rois"]]
            cp = info.cams.get(cam) if info is not None and not info.failed else None
            cp = None if cp is None or cp.failed else cp
            cp_o = old._cp_from_dict(new._cp_to_dict(cp)) if cp is not None else None
            low = info.low_all if info is not None else None
            samples = new._samples_from_frames(fr)
            a_old = old.analyze_camera(rois_o, samples, old.AnalysisParams(), power=cp_o,
                                       excluded=old._SpanSet(excluded.spans),
                                       gate_notes=["x"], low_power=low, window_ns=(lo, hi),
                                       gate_power_failed=cp is None)
            a_new = new.analyze_camera(rois, samples, new.AnalysisParams(), power=cp,
                                       excluded=excluded, gate_notes=["x"], low_power=low,
                                       window_ns=(lo, hi), gate_power_failed=cp is None)
            bo, bn = blinks(a_old), blinks(a_new)
            lab = new._cam_label(cam)
            print(f"  {lab}: {len(fr['ts'])} frames, blinks {sum(bo.values())} -> "
                  f"{sum(bn.values())}; stops {len(a_old.trips)} -> {len(a_new.trips)}")
            for name in sorted(set(bo) | set(bn)):
                if bo[name] != bn[name]:
                    z = new._off_zero(cam, name)
                    print(f"     {lab} {name:<3} {bo[name]:>4} -> {bn[name]:<4} zero "
                          f"{'-' if z is None else f'{z:.2f}'}")


if __name__ == "__main__":
    main()
