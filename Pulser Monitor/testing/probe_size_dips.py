"""Would reading only around FILE-SIZE dips still find every blink?

The arrays without an archived energy (DA2) are read frame by frame. A frame with one
pulser dark compresses a little better, so its PNG is a little smaller — and the size comes
free with the folder listing. This probe checks, on real days, whether the size can serve
as the same kind of POINTER the energy is on the other arrays: frames around each size dip
plus one every 5 s are read, and the pixels still decide everything.

Nothing is decoded from the share: the measured frames come from the program's local cache
(`%LOCALAPPDATA%\\PulserMonitor\\measure_cache`), only the hour folders are listed (for the
sizes) and the archiver is read (gates, dump bus, energy). The share is never written to.

For each threshold it reports:
  * frames read with the size guide vs reading every frame at full power;
  * blinks found from every cached frame ("truth") whose first dark frame the size plan
    would NOT read — must be zero;
  * (arrays read frame by frame, DA2) the whole analysis run again on only the size-guided
    frames, and every blink compared with the full reading.
  * (arrays with energy) how many energy dips have a size dip next to them.

    python testing/probe_size_dips.py --day 2026-10-22 --cam PD2M1
    python testing/probe_size_dips.py --day 2026-10-22 --cam PD1M1 --devs -0.002,-0.004
"""
import argparse
import copy
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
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


def list_with_sizes(cam: str, start_ns: int, end_ns: int, active) -> list:
    """[(ts_ns, path, size)] — the program's own hour listing, sizes kept."""
    w = pm._FileScanWorker(None, pm.IMAGES_ROOT_OPTIONS["Lab"], pm.CAMERAS[cam],
                           start_ns, end_ns, pm.MIN_IMAGE_BYTES, [0], 0, active)
    cur = datetime.fromtimestamp(start_ns / 1e9, tz=timezone.utc).replace(
        minute=0, second=0, microsecond=0)
    last = datetime.fromtimestamp(end_ns / 1e9, tz=timezone.utc)
    out = []
    while cur <= last:
        for ts, p, size in w._list_hour(cur)[0]:
            if size >= pm.MIN_IMAGE_BYTES and start_ns <= ts <= end_ns \
                    and (active is None or active.contains(ts)):
                out.append((ts, p, size))
        cur += timedelta(hours=1)
    out.sort(key=lambda x: x[0])
    return out


def from_cache(cache, files: list) -> tuple:
    samples, missing = [], 0
    for ts, p in files:
        got = cache.get(ts)
        if got is None:
            missing += 1
            continue
        samples.append(pm.SamplePoint(ts, Path(p), got[0], got[1], roi_contrasts=got[2]))
    return samples, missing


def analyse(rois, samples, params, excluded, notes, hpe_failed, cp, power, s_ns, e_ns):
    return pm.analyze_camera(rois, samples, params, excluded=excluded, gate_notes=notes,
                             gate_hpe_failed=hpe_failed, power=cp, low_power=power.low_all,
                             gate_power_failed=cp is None, window_ns=(s_ns, e_ns))


def blinks_of(an, rois) -> list:
    out = []
    for r, st in zip(rois, an.stats):
        for ev in st.events:
            if ev.is_blink:
                out.append((r.name, int(ev.start_ns), float(ev.min_score)))
    return sorted(out, key=lambda b: b[1])


def size_dev(sized: list, spans: list) -> tuple:
    """(ts array, deviation from the 31-frame running median), per full-power stretch so a
    stretch boundary never enters a median."""
    ts_all, dev_all = [], []
    for a, b in spans:
        part = [(t, s) for t, _p, s in sized if a <= t <= b]
        if len(part) < 3:
            continue
        ts_all.append(np.array([t for t, _ in part], dtype=np.int64))
        dev_all.append(pm._running_dev(np.array([s for _, s in part], dtype=np.float64)))
    if not ts_all:
        return np.zeros(0, np.int64), np.zeros(0)
    return np.concatenate(ts_all), np.concatenate(dev_all)


def hms(ns: int) -> str:
    return pm._ns_to_dt(ns).strftime("%H:%M:%S")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="2026-10-22")
    ap.add_argument("--cam", default="PD2M1")
    ap.add_argument("--hours", default="0-24")
    ap.add_argument("--devs", default="-0.001,-0.002,-0.003,-0.005,-0.008")
    ap.add_argument("--debug", default="")   # a pulser name: print its events both ways
    args = ap.parse_args()

    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    cam = args.cam
    cfg = json.loads((Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json")
                     .read_text(encoding="utf-8"))
    rois = [pm.RoiDefinition.from_dict(r) for r in cfg["cameras"][cam]]
    rects = [(r.x, r.y, r.w, r.h) for r in rois]
    cache = pm_measure.MeasureCache(pm.CAMERAS[cam], rects)

    tz = pm.TZ_PRAGUE
    d = datetime.fromisoformat(args.day)
    h0, h1 = (int(x) for x in args.hours.split("-"))
    s_ns = int(datetime(d.year, d.month, d.day, h0, tzinfo=tz).timestamp()) * pm._NS_PER_S
    e_ns = (int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()) + h1 * 3600 - 1) \
        * pm._NS_PER_S
    params = pm.AnalysisParams(gate_hours=True, gate_high_power=True, gate_full_power=True,
                               energy_guided=True)

    t0 = time.time()
    active, excluded, notes, hpe_failed = pm.active_spans(s_ns, e_ns)
    power = pm.full_power_info(s_ns, e_ns, params, active, energy_for=[cam])
    cp = power.cams.get(cam)
    if cp is None or cp.failed:
        _say(f"{cam} {args.day}: no full-power gate ({cp.note if cp else 'none'}) — stop")
        return 1
    _say(f"{cam} {args.day}: archiver read in {time.time() - t0:.0f}s; {cp.note}")

    t0 = time.time()
    sized = list_with_sizes(cam, s_ns, e_ns, active)
    files = [(t, p) for t, p, _s in sized]
    _say(f"listed {len(files)} frames in {time.time() - t0:.0f}s")
    if not files:
        return 1

    # Every frame at full power — what DA2 reads today.
    p_all = copy.copy(params)
    p_all.energy_guided = False
    cp_plain = copy.copy(cp)
    kept_all, note_all = pm.plan_reading(files, cp_plain, p_all)
    _say(f"every-frame plan: {note_all}")

    # Truth: every cached frame of the day (DA2: every frame; energy arrays: the frames the
    # energy-guided scans read, which include every energy dip).
    truth_samples, missing = from_cache(cache, kept_all)
    _say(f"cache holds {len(truth_samples)} of {len(kept_all)} full-power frames "
         f"({missing} not cached)")
    if not truth_samples:
        return 1
    # Analysed exactly as before the size guide existed.
    p_old = copy.copy(params)
    p_old.size_guided = False
    an_t = analyse(rois, truth_samples, p_old, excluded, notes, hpe_failed, cp, power,
                   s_ns, e_ns)
    truth = blinks_of(an_t, rois)
    _say(f"truth: {len(truth)} blinks from the cached frames")
    dense_cam = not cp.has_energy

    ts_s, dev_s = size_dev(sized, cp.full_spans)
    if ts_s.size:
        _say(f"size deviation: p0.1 {np.percentile(dev_s, 0.1) * 100:+.2f}%, "
             f"p1 {np.percentile(dev_s, 1) * 100:+.2f}%, "
             f"median {np.median(dev_s) * 100:+.2f}%")
    # What the size did at every true blink: the lowest deviation within ±1.5 s.
    win = int(params.dip_window_s * pm._NS_PER_S)
    at_blink = []
    for name, t, sc in truth:
        m = (ts_s >= t - win) & (ts_s <= t + win)
        at_blink.append(float(dev_s[m].min()) if m.any() else float("nan"))
    if at_blink:
        ab = np.array(at_blink)
        _say("size deviation at the blinks: " + ", ".join(
            f"{n} {hms(t)} {v * 100:+.2f}% (score {sc:.2f})"
            for (n, t, sc), v in sorted(zip(truth, ab), key=lambda x: x[1])[:40]))
    if cp.has_energy and cp.dips:
        mins = []
        for a, b, _dd in cp.dips:
            m = (ts_s >= a - win) & (ts_s <= b + win)
            mins.append(float(dev_s[m].min()) if m.any() else float("nan"))
        mins = np.array(mins)

    for dv in [float(x) for x in args.devs.split(",")]:
        dips = pm._energy_dips(ts_s, dev_s, cp.judged_spans, dv)
        cp_g = copy.copy(cp)
        cp_g.has_energy = True
        cp_g.dips = dips
        kept_g, _note = pm.plan_reading(files, cp_g, params)
        kset = {t for t, _p in kept_g}
        missed = [b for b in truth if b[1] not in kset]
        line = (f"size dip below {dv * 100:+.2f}%: {len(dips)} dips, reads {len(kept_g)} of "
                f"{len(kept_all)} frames ({100 * len(kept_g) / max(1, len(kept_all)):.1f}%); "
                f"blinks whose first dark frame is not read: {len(missed)}")
        if cp.has_energy and cp.dips:
            line += (f"; energy dips with a size dip beside them: "
                     f"{int(np.sum(mins < dv))}/{len(mins)}")
        _say(line)
        for n, t, sc in missed[:15]:
            m = (ts_s >= t - win) & (ts_s <= t + win)
            near = float(dev_s[m].min()) * 100 if m.any() else float("nan")
            since = min((t - a for a, _b in cp.full_spans if a <= t), default=-1) / 1e9
            _say(f"    missed {n} {hms(t)} score {sc:.2f}; size {near:+.2f}% nearby; "
                 f"{since:.0f} s after full power began")
        if dense_cam:
            g_samples, _m = from_cache(cache, kept_g)
            an_g = analyse(rois, g_samples, params, excluded, notes, hpe_failed, cp, power,
                           s_ns, e_ns)
            got = blinks_of(an_g, rois)
            tk = {(n, t) for n, t, _s in truth}
            gk = {(n, t) for n, t, _s in got}
            _say(f"    re-analysed on the guided frames: {len(got)} blinks; "
                 f"only in full reading {len(tk - gk)}, only in guided {len(gk - tk)}")
            for n, t in sorted(tk - gk, key=lambda x: x[1])[:10]:
                _say(f"      only full: {n} {hms(t)}")
            for n, t in sorted(gk - tk, key=lambda x: x[1])[:10]:
                _say(f"      only guided: {n} {hms(t)}")

    # The program's own reading plan (`plan_reading` with the listing's sizes, default
    # settings) — what a Scan does now.
    sizes = {t: s for t, _p, s in sized}
    kept_p, note_p = pm.plan_reading(files, cp, params, sizes)
    _say(f"\nprogram plan: {note_p}")
    if dense_cam:
        p_samples, _m = from_cache(cache, kept_p)
        an_p = analyse(rois, p_samples, params, excluded, notes, hpe_failed, cp, power,
                       s_ns, e_ns)
        got = blinks_of(an_p, rois)
        tk = {(n, t) for n, t, _s in truth}
        gk = {(n, t) for n, t, _s in got}
        same = tk == gk
        _say(f"program plan: {len(kept_p)} of {len(kept_all)} frames "
             f"({100 * len(kept_p) / max(1, len(kept_all)):.1f}%), {len(got)} blinks vs "
             f"{len(truth)} reading every frame — "
             + ("IDENTICAL" if same else
                f"only full {sorted((n, hms(t)) for n, t in tk - gk)[:10]}, "
                f"only guided {sorted((n, hms(t)) for n, t in gk - tk)[:10]}"))
        dead_t = sorted(s.name for s in an_t.stats if s.is_dead) \
            if hasattr(an_t.stats[0], "is_dead") else []
        dead_p = sorted(s.name for s in an_p.stats if s.is_dead) \
            if hasattr(an_p.stats[0], "is_dead") else []
        _say(f"dead pulsers: every frame {dead_t}, program plan {dead_p}")
        if args.debug:
            _say("full-power stretches: " + ", ".join(
                f"{hms(a)}-{hms(b)}" for a, b in cp.full_spans))
            for lab, an in (("every frame", an_t), ("program plan", an_p)):
                for r, st in zip(rois, an.stats):
                    if r.name != args.debug:
                        continue
                    _say(f"  {lab}: {r.name} events:")
                    for ev in st.events:
                        _say(f"    {ev.kind} {hms(ev.start_ns)} -> "
                             f"{hms(ev.recovery_ns) if ev.recovery_ns else '-'} "
                             f"dark {ev.dark_frames} ended_by {ev.ended_by}")
                k = [r.name for r in rois].index(args.debug)
                t0d = cp.full_spans[0][0]
                rows = [(i, t) for i, t in enumerate(an.times_ns)
                        if t0d - 5 * pm._NS_PER_S <= t <= t0d + 200 * pm._NS_PER_S]
                sm = an.score_matrix
                jd = an.frame_judge
                _say("    " + " ".join(
                    f"{hms(t)}:{int(an.state_matrix[k, i])}"
                    f"/{(sm[i, k] if sm is not None and i < sm.shape[0] else float('nan')):.2f}"
                    f"{'J' if i < len(jd) and jd[i] else ''}"
                    for i, t in rows[::max(1, len(rows) // 60)]))
                for s in an.stretches:
                    _say(f"    stretch {s.index} {hms(s.start_ns)}-{hms(s.end_ns)} "
                         f"judged={s.judged} dark_from_start={s.dark_from_start} "
                         f"note={getattr(s, 'note', '')}")
        return 0 if same and dead_t == dead_p else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
