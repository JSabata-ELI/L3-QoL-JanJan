"""Why is a nearly black frame scored as a pulser's darkest reading? (2 Dec 2026)

The operator saw DA2 D8's fault of 9 Feb 2026 16:24 – 10 Feb 01:26 with a "Dark" image of
the whole array black, score 0.06 — and D8's blink levels over the year measured against
that 0.06. This reads the days around one event from the data library (nothing is written)
analyses them as "Show from library" does, and prints every frame inside the event:
judged or not, the frame's mean, the array level, the pulser's score and state, and the
flags that keep a frame from being judged.

    python testing/probe_dark_frame.py [first day] [last day] [array] [pulser] [event start]
    python testing/probe_dark_frame.py 2026-02-09 2026-02-10 PD2M1 D8 "2026-02-09 16:24"

Light: two days of one array.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import numpy as np  # noqa: E402

import main as pm  # noqa: E402


def main():
    d0 = sys.argv[1] if len(sys.argv) > 1 else "2026-02-09"
    d1 = sys.argv[2] if len(sys.argv) > 2 else "2026-02-10"
    cam = sys.argv[3] if len(sys.argv) > 3 else "PD2M1"
    name = sys.argv[4] if len(sys.argv) > 4 else "D8"
    at = sys.argv[5] if len(sys.argv) > 5 else "2026-02-09 16:24"
    tz = pm.TZ_PRAGUE
    lo = int(datetime.strptime(d0, "%Y-%m-%d").replace(tzinfo=tz).timestamp()) * pm._NS_PER_S
    hi = int(datetime.strptime(d1, "%Y-%m-%d").replace(hour=23, minute=59,
                                                       tzinfo=tz).timestamp()) * pm._NS_PER_S
    t_at = int(datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=tz).timestamp()) \
        * pm._NS_PER_S
    res = pm._library_read_job([cam], lo, hi, lambda *_a: None)
    head = res["head"] or {}
    c = res["cams"][cam]
    params = pm.AnalysisParams()
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = pm._SpanSet(pm._invert_spans(active, lo, hi))
    info, _note = pm._power_from_head(head, lo, hi, res["covered"])
    cp = info.cams.get(cam) if info is not None and not info.failed else None
    cp = None if cp is None or cp.failed else cp
    a = pm.analyze_camera(c["rois"], c["samples"], params, excluded=excluded, power=cp,
                          low_power=info.low_all if info else None, window_ns=(lo, hi))
    print(f"{pm._cam_label(cam)} {d0} – {d1}: {len(c['samples'])} frames, "
          f"dump bus {'read' if cp is not None else 'NOT read'}")
    r = next(i for i, s in enumerate(a.stats) if s.name == name)
    st = a.stats[r]
    ev = min(st.events, key=lambda e: abs(int(e.start_ns) - t_at))
    end = ev.recovery_ns or int(a.times_ns[-1]) + 1
    print(f"{name}: {pm._event_kind_str(ev)} {pm._fmt_ms(ev.start_ns)} → "
          f"{pm._fmt_ms(end)}, min score {ev.min_score}, dark frames {ev.dark_frames}")
    t = np.asarray(a.times_ns, dtype=np.int64)
    k0 = int(np.searchsorted(t, ev.start_ns, side="left")) - 3
    k1 = int(np.searchsorted(t, end, side="left")) + 3
    jud = pm._fa(a, "frame_judge")
    flags = {f: pm._fa(a, f) for f in ("frame_nodata", "frame_warmup", "frame_below_full",
                                        "frame_excluded", "frame_trip", "frame_diodes_off")}
    lvl = np.asarray(a.array_level, dtype=float) if len(a.array_level) else None
    smp = c["samples"]
    if hasattr(smp, "ts") and hasattr(smp, "frame"):
        fmean = dict(zip((int(x) for x in smp.ts), (float(x) for x in smp.frame)))
    else:
        fmean = {int(sp.ts_ns): float(getattr(sp, "frame_mean", np.nan)) for sp in smp}
    sc = a.score_matrix[:, r]
    print(f"{'time':>23} {'judged':>6} {'state':>5} {'score':>6} {'level':>6} "
          f"{'f.mean':>7}  flags")
    shown = 0
    for i in range(max(0, k0), min(len(t), k1)):
        on = [f.replace("frame_", "") for f, v in flags.items() if i < v.size and v[i]]
        s = float(sc[i]) if i < sc.size else np.nan
        # Long events: the frames around the start and end, and every judged dark one.
        near = i < k0 + 12 or i > k1 - 12
        if not near and not (jud[i] and np.isfinite(s) and s < 0.3):
            continue
        shown += 1
        if shown > 400:
            print("… (more)")
            break
        print(f"{pm._fmt_ms(int(t[i])):>23} {('yes' if jud[i] else 'no'):>6} "
              f"{int(a.state_matrix[r, i]):>5} {s:6.3f} "
              f"{(lvl[i] if lvl is not None and i < lvl.size else np.nan):6.3f} "
              f"{fmean.get(int(t[i]), np.nan):7.4f}  {' '.join(on)}")
    lv = pm._pulser_out_levels(cam, a).get(name)
    print(f"{name}'s 0 % level in this window: {lv}")


if __name__ == "__main__":
    main()
