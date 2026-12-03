"""The four arrays together, and warm-up from the dump bus — no archiver, no frames.

What is scripted here is the operator's rule of 29 Oct 2026:
  - warm-up is read off the voltage (lit, below full power), not off the pictures;
  - no frame is read while an array warms up or is off;
  - all four at full power is operation, all four lit with one still warming is warm-up,
    one to three lit is maintenance, none lit is off;
  - the converters' few-second skew does not create a maintenance period of its own.

Run from the program folder:  python testing/test_fleet.py
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402

S = pm._NS_PER_S
M = 60 * S
T0 = 1_782_281_299_000_000_000
failures = []


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def volts(segments):
    """[(t_from, t_to, volts)] → one sample per second, as the archiver would give."""
    out = []
    for a, b, v in segments:
        t = a
        while t < b:
            out.append((t, float(v)))
            t += S
    return out


def cam_power(key, segments, window):
    """`_cam_power` with the archiver replaced by the scripted voltage."""
    real = pm._cpva_samples_chunked
    try:
        pm._cpva_samples_chunked = (
            lambda ch, spans, chunk_s, threads=None, _v=volts(segments), **_kw:
            _v if "DumpBus" in ch else [])
        return pm._cam_power(key, [window], pm.AnalysisParams())
    finally:
        pm._cpva_samples_chunked = real


def main():
    window = (T0, T0 + 120 * M)
    # Off 10 min, warm 10 min, full 40 min, off 10 min, warm 10 min, full 40 min.
    day = [(T0, T0 + 10 * M, 0), (T0 + 10 * M, T0 + 20 * M, 80),
           (T0 + 20 * M, T0 + 60 * M, 95), (T0 + 60 * M, T0 + 70 * M, 0),
           (T0 + 70 * M, T0 + 80 * M, 80), (T0 + 80 * M, T0 + 120 * M, 95)]

    _say("Warm-up from the dump bus")
    cp = cam_power("PD1M1", day, window)
    check("full stretches", len(cp.full_spans), 2)
    check("warm-up stretches", len(cp.warm_spans), 2)
    check("first warm-up ~10 min",
          round((cp.warm_spans[0][1] - cp.warm_spans[0][0]) / M), 10)

    _say("No frame read while warming or off")
    files = [(T0 + k * S, Path(f"f{k}.png")) for k in range(0, 120 * 60, 1)]
    kept, _note = pm.plan_reading(files, cp, pm.AnalysisParams(energy_guided=False))
    full = pm._SpanSet([(a, b + 1) for a, b in cp.full_spans])
    check("every kept frame at full power", all(full.contains(t) for t, _p in kept), True)
    warm = pm._SpanSet(cp.warm_spans)
    check("no kept frame in warm-up", any(warm.contains(t) for t, _p in kept), False)

    _say("All four arrays together")
    # PD4 comes up 5 s late (converter skew) in the first stretch; in the second stretch
    # only PD1 and PD3 run (maintenance).
    skew = [(T0, T0 + 10 * M + 5 * S, 0), (T0 + 10 * M + 5 * S, T0 + 20 * M, 80),
            (T0 + 20 * M, T0 + 60 * M, 95), (T0 + 60 * M, T0 + 120 * M, 0)]
    first_only = [(T0, T0 + 10 * M, 0), (T0 + 10 * M, T0 + 20 * M, 80),
                  (T0 + 20 * M, T0 + 60 * M, 95), (T0 + 60 * M, T0 + 120 * M, 0)]
    cams = {"PD1M1": cam_power("PD1M1", day, window),
            "PD2M1": cam_power("PD2M1", first_only, window),
            "PD3M1": cam_power("PD3M1", day, window),
            "PD4M1": cam_power("PD4M1", skew, window)}
    f = pm.fleet_modes(cams, [window])
    modes = [p.mode for p in f.periods]
    _say("    " + " | ".join(f"{p.label} {pm._fmt_dur(p.duration_ns)}" for p in f.periods))
    check("modes in order", modes,
          [pm.MODE_OFF, pm.MODE_WARM, pm.MODE_RUN, pm.MODE_OFF, pm.MODE_MAINT])
    check("operation ~40 min", round(f.total_ns(pm.MODE_RUN) / M), 40)
    check("maintenance ~50 min (warm-up included)", round(f.total_ns(pm.MODE_MAINT) / M), 50)
    check("maintenance with 2 arrays", sorted(f.maint_by_count()), [2])
    check("maintenance arrays", f.of(pm.MODE_MAINT)[0].arrays, ("PD1M1", "PD3M1"))

    _say("One dump bus missing")
    cams["PD2M1"].failed = True
    check("no fleet without all four", pm.fleet_modes(cams, [window]), None)

    _say("")
    _say("ALL PASS" if not failures else f"{len(failures)} FAILED: {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
