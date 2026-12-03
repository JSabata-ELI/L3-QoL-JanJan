"""Same frames, two builds of the analysis: every result must come out the same.

Reads a window of the real data library (read only) and analyses each array with this
build's `analyze_camera` and with an older copy of main.py, then compares everything the
analysis produces: per-pulser stats and events, stops, stretches, states, scores, the
per-frame flags, warnings.

    python testing/compare_analysis.py <old main.py> [first day] [last day] [cams]
    python testing/compare_analysis.py C:\\...\\main_before.py 2026-11-10 2026-11-12 PD1M1

Nothing is shown on screen; no window is opened.
"""
import dataclasses
import importlib.util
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

import numpy as np  # noqa: E402
import main as new  # noqa: E402


def load_old(path: str):
    spec = importlib.util.spec_from_file_location("main_old", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["main_old"] = mod
    spec.loader.exec_module(mod)
    return mod


def same(a, b, path="") -> list:
    """Differences between two results, as text lines (empty = identical)."""
    out = []
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        aa, bb = np.asarray(a), np.asarray(b)
        if aa.shape != bb.shape:
            return [f"{path}: shape {aa.shape} vs {bb.shape}"]
        if aa.dtype.kind == "f" or bb.dtype.kind == "f":
            ok = np.array_equal(aa.astype(np.float64), bb.astype(np.float64), equal_nan=True)
        else:
            ok = np.array_equal(aa.astype(np.int64), bb.astype(np.int64))
        return [] if ok else [f"{path}: arrays differ"]
    if dataclasses.is_dataclass(a) and dataclasses.is_dataclass(b):
        for f in dataclasses.fields(a):
            out += same(getattr(a, f.name), getattr(b, f.name, None), f"{path}.{f.name}")
        return out
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} vs {len(b)}"]
        for i, (x, y) in enumerate(zip(a, b)):
            out += same(x, y, f"{path}[{i}]")
            if len(out) > 20:
                break
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return [f"{path}: keys differ"]
        for k in a:
            out += same(a[k], b[k], f"{path}[{k!r}]")
        return out
    if type(a).__name__ == "_SpanSet":
        return [] if a.spans == b.spans else [f"{path}: spans differ"]
    if isinstance(a, float) and isinstance(b, float) and np.isnan(a) and np.isnan(b):
        return []
    try:
        eq = a == b
        if isinstance(eq, np.ndarray):
            eq = eq.all()
        return [] if eq else [f"{path}: {a!r} vs {b!r}"[:300]]
    except Exception as e:      # noqa: BLE001
        return [f"{path}: cannot compare ({e})"]


def main():
    old = load_old(sys.argv[1])
    d0 = sys.argv[2] if len(sys.argv) > 2 else "2026-11-10"
    d1 = sys.argv[3] if len(sys.argv) > 3 else d0
    cams = sys.argv[4].split(",") if len(sys.argv) > 4 else list(new.CAMERAS)
    tz = new.TZ_PRAGUE
    lo = int(datetime.strptime(d0, "%Y-%m-%d").replace(hour=7, tzinfo=tz).timestamp()) * \
        new._NS_PER_S
    hi = int(datetime.strptime(d1, "%Y-%m-%d").replace(hour=21, tzinfo=tz).timestamp()) * \
        new._NS_PER_S
    lib = new._library()
    print(f"library {lib.folder}, {d0} – {d1}, {cams}")
    res = lib.load_range(cams, lo, hi)
    head = res["head"] or {}
    params = new.AnalysisParams()
    active = new._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = new._SpanSet(new._invert_spans(active, lo, hi))
    info, note = new._power_from_head(head, lo, hi, res["covered"])
    if note:
        print("  power:", note)
    failures = 0
    for cam, c in res["cams"].items():
        fr = c["frames"]
        if not len(fr["ts"]):
            continue
        rois = [new.RoiDefinition.from_dict(r) for r in c["rois"]]
        rois_o = [old.RoiDefinition.from_dict(r) for r in c["rois"]]
        cp = info.cams.get(cam) if info is not None and not info.failed else None
        cp = None if cp is None or cp.failed else cp
        cp_o = old._cp_from_dict(new._cp_to_dict(cp)) if cp is not None else None
        common = dict(excluded=excluded, gate_notes=["test"], low_power=(
            info.low_all if info is not None else None), window_ns=(lo, hi),
            gate_power_failed=bool(params.gate_full_power and cp is None))
        samples = old._samples_from_frames(fr)
        t0 = time.perf_counter()
        a_old = old.analyze_camera(rois_o, samples, old.AnalysisParams(), power=cp_o,
                                   excluded=old._SpanSet(excluded.spans),
                                   **{k: v for k, v in common.items() if k != "excluded"})
        t1 = time.perf_counter()
        a_new = new.analyze_camera(rois, dict(fr), params, power=cp, **common)
        t2 = time.perf_counter()
        a_new2 = new.analyze_camera(rois, samples, params, power=cp, **common)
        diffs = []
        for f in dataclasses.fields(a_old):
            if f.name in ("signal_matrix", "params", "power", "excluded"):
                continue
            diffs += same(getattr(a_old, f.name), getattr(a_new, f.name), f.name)
            diffs += same(getattr(a_old, f.name), getattr(a_new2, f.name),
                          f.name + " (from samples)")
        lab = new._cam_label(cam)
        print(f"{lab}: {len(fr['ts'])} frames, old {t1 - t0:.1f} s, new {t2 - t1:.1f} s, "
              f"{len(a_new.trips)} stops, {sum(s.blinks for s in a_new.stats)} blinks — "
              f"{'SAME' if not diffs else str(len(diffs)) + ' DIFFERENCES'}")
        for d in diffs[:15]:
            print("    ", d)
        failures += bool(diffs)
    print("ALL SAME" if not failures else f"{failures} array(s) differ")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
