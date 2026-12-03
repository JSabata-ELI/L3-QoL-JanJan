"""Does DA2 really blink more than DA1/DA3/DA4, or is it how each array is read?

The arrays are not read the same way (`plan_reading`): DA1/DA3/DA4 only around energy dips
below `dip_dev` (plus one frame per 5 s), DA2 (no archived energy) around much smaller
file-size dips — effectively frame by frame. A blink too small or too short to pull the
array energy below the dip threshold is then only seen on DA2.

This probe works from the program's local measure cache only (no image is read from the
share; the archiver is read for the gates, dump bus and energy). For every array it:
  * analyses EVERY cached frame at full power ("every frame") — meaningful where the cache
    holds the array densely (coverage is printed);
  * for arrays with energy, also analyses only the frames the energy-guided plan would read
    ("guided", what a normal Scan shows), and lists the blinks it misses;
  * prints blinks per hour of judged time, the drop and dark-length distributions, how
    noisy a healthy pulser's score is, and the top pulsers.
A pickle with every blink (for the image sheets) goes to %TEMP%/pulser_bench/fairness.

    python testing/probe_da_fairness.py --days 2026-10-20,2026-10-21,2026-10-22,2026-10-23
"""
import argparse
import copy
import json
import os
import pickle
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402
import pm_measure  # noqa: E402

CAMS = ["PD1M1", "PD2M1", "PD3M1", "PD4M1"]
OUT = Path(os.environ.get("TEMP", "C:/Temp")) / "pulser_bench" / "fairness"


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")
    sys.stdout.flush()


def hms(ns: int) -> str:
    return pm._ns_to_dt(ns).strftime("%H:%M:%S")


def cached_samples(cache, s_ns: int, e_ns: int, active) -> list:
    """Every frame of [s_ns, e_ns] the cache holds, as SamplePoints (path unknown)."""
    out = []
    for f in sorted(cache.dir.glob("*.npz")):
        if f.name.count(".") > 1:
            continue                    # a temporary file of a running scan
        hour = f.stem
        for ts, (means, fm, con) in cache._load(hour).items():
            if s_ns <= ts <= e_ns and (active is None or active.contains(ts)):
                out.append(pm.SamplePoint(int(ts), Path(""), means, fm, roi_contrasts=con))
    out.sort(key=lambda sp: sp.ts_ns)
    return out


def coverage(samples: list, spans: list) -> float:
    """Share of the judged full-power time where the cached frames are at most 0.6 s apart."""
    ts = np.array([sp.ts_ns for sp in samples], dtype=np.int64)
    tot = dense = 0
    for a, b in spans:
        tot += b - a
        t = ts[(ts >= a) & (ts <= b)]
        if t.size > 1:
            d = np.diff(t)
            dense += int(d[d <= 0.6e9].sum())
    return dense / tot if tot else 0.0


def analyse(rois, samples, params, gate, cp, power, s_ns, e_ns):
    excluded, notes, hpe_failed = gate
    return pm.analyze_camera(rois, samples, params, excluded=excluded, gate_notes=notes,
                             gate_hpe_failed=hpe_failed, power=cp, low_power=power.low_all,
                             gate_power_failed=cp is None, window_ns=(s_ns, e_ns))


def blinks_of(an, rois) -> list:
    out = []
    for r, st in zip(rois, an.stats):
        for ev in st.events:
            if ev.is_blink:
                out.append({"name": r.name, "t": int(ev.start_ns),
                            "score": float(ev.min_score), "partial": bool(ev.partial),
                            "dark": int(ev.dark_frames), "kind": ev.kind})
    return sorted(out, key=lambda b: b["t"])


def describe(label: str, an, rois, bl: list) -> dict:
    hours = an.array_up_ns / 3.6e12
    full = sum(1 for b in bl if not b["partial"])
    part = len(bl) - full
    rate = len(bl) / hours if hours > 0 else float("nan")
    _say(f"    {label}: judged {hours:.2f} h, {len(bl)} blinks ({full} full, {part} partial)"
         f" = {rate:.1f} /h")
    if not bl:
        return {"hours": hours, "n": 0, "full": 0, "partial": 0}
    drops = np.array([1 - b["score"] for b in bl if b["score"] == b["score"]])
    edges = [0.0, 0.20, 0.30, 0.45, 1.01]
    hist = np.histogram(drops, bins=edges)[0]
    _say("      drop %: " + ", ".join(
        f"{int(lo * 100)}-{int(min(hi, 1) * 100)}: {n}"
        for lo, hi, n in zip(edges[:-1], edges[1:], hist)))
    dk = Counter(min(b["dark"], 6) for b in bl)
    _say("      dark frames: " + ", ".join(
        f"{'6+' if k == 6 else k}: {v}" for k, v in sorted(dk.items())))
    per = Counter(b["name"] for b in bl).most_common(6)
    _say("      top pulsers: " + ", ".join(f"{n} {k}" for n, k in per))
    # How noisy a healthy pulser's score is: judged frames, pulsers not dead.
    sm = an.score_matrix
    if sm is not None and an.frame_judge:
        jd = np.asarray(an.frame_judge[:sm.shape[0]], dtype=bool)
        alive = np.array([not s.is_dead for s in an.stats], dtype=bool)
        v = sm[jd][:, alive]
        v = v[np.isfinite(v)]
        if v.size:
            _say(f"      healthy score spread: p0.1 {np.percentile(v, 0.1):.3f}, "
                 f"p1 {np.percentile(v, 1):.3f}, p5 {np.percentile(v, 5):.3f}, "
                 f"median {np.median(v):.3f}; cells below 0.80: "
                 f"{np.mean(v < 0.80) * 1e4:.1f} per 10 000")
    return {"hours": hours, "n": len(bl), "full": full, "partial": part}


def lost_time(an, cp, low_all, params) -> None:
    """Where the full-power time that was NOT judged went, in minutes."""
    if cp is None or not an.times_ns:
        return
    t = np.asarray(an.times_ns, dtype=np.int64)
    dt = np.zeros(t.size, dtype=np.int64)
    dt[:-1] = np.minimum(np.diff(t), int(10 * pm._NS_PER_S))
    full = pm._SpanSet(cp.judged_spans)
    pad = int(params.low_power_pad_s * pm._NS_PER_S)
    low = pm._SpanSet([(a - pad, b + pad + 1) for a, b in low_all])
    inside = np.array([full.contains(int(x)) for x in t])
    is_low = np.array([low.contains(int(x)) for x in t])
    nod = np.asarray(an.frame_nodata[:t.size], dtype=bool)
    jud = np.asarray(an.frame_judge[:t.size], dtype=bool)
    exc = np.asarray(an.frame_excluded[:t.size], dtype=bool) if an.frame_excluded \
        else np.zeros(t.size, bool)
    m = lambda mask: dt[mask & inside].sum() / 6e10  # noqa: E731
    rest = inside & ~jud & ~nod & ~is_low & ~exc
    for w in an.warnings:
        if "did not show the pulser array" in w:
            _say(f"      {w[:60]}")
    _say(f"      judged-span time {m(np.ones(t.size, bool)):.0f} min: judged {m(jud):.0f}, "
         f"no data {m(nod & ~jud):.0f}, low power (any array) {m(is_low & ~jud & ~nod):.0f}, "
         f"gated out {m(exc & ~jud):.0f}, array-level change / stretch not judged "
         f"{m(rest):.0f}")


def match(a: list, b: list, tol_ns: int = 2_000_000_000) -> list:
    """Blinks of `a` with no blink of the same pulser within `tol_ns` in `b`."""
    by = {}
    for x in b:
        by.setdefault(x["name"], []).append(x["t"])
    return [x for x in a if not any(abs(x["t"] - t) <= tol_ns for t in by.get(x["name"], []))]


def energy_series(cam: str, cp) -> tuple:
    """(ts, deviation from the running median) of the array's archived energy over its
    full-power stretches — however sparse it is."""
    try:
        s = pm._cpva_samples_chunked(pm.ENERGY_CHANNEL.format(cam=cam), cp.full_spans,
                                     pm._ENERGY_CHUNK_S)
    except Exception as exc:
        _say(f"    energy unavailable: {exc}")
        return np.zeros(0, np.int64), np.zeros(0)
    if len(s) < 5:
        return np.zeros(0, np.int64), np.zeros(0)
    t = np.array([a for a, _v in s], dtype=np.int64)
    v = np.array([b for _a, b in s], dtype=np.float64)
    o = np.argsort(t)
    return t[o], pm._running_dev(v[o])


def missed_dips(label: str, bl: list, et, edev, judged_spans: list, low_all: list,
                others: list, pad_ns: int) -> None:
    """Energy samples at least 2 % down (a full blink is 3-5 %) inside judged full power,
    outside low power, with no blink of this array within 3 s. Split into those another
    array dips with at the same moment (a system event) and this array's alone (a blink the
    camera reading missed)."""
    if et.size == 0:
        return
    js = pm._SpanSet(judged_spans)
    low = pm._SpanSet([(a - pad_ns, b + pad_ns + 1) for a, b in low_all])
    bt = np.array(sorted(b["t"] for b in bl), dtype=np.int64)
    alone, common = [], 0
    for t, d in zip(et.tolist(), edev.tolist()):
        if d > -0.02 or not js.contains(t) or low.contains(t):
            continue
        if bt.size and np.min(np.abs(bt - t)) <= 3e9:
            continue
        shared = False
        for ot, od in others:
            i = int(np.searchsorted(ot, t))
            for j in (i - 1, i):
                if 0 <= j < ot.size and abs(ot[j] - t) <= 5e8 and od[j] < -0.01:
                    shared = True
        if shared:
            common += 1
        else:
            alone.append((t, d))
    _say(f"    {label}: energy dips >= 2 % with no blink found: {len(alone)} on this array "
         f"alone, {common} shared with another array (system events)"
         + ("; e.g. " + ", ".join(f"{hms(t)} {d * 100:+.1f}%" for t, d in alone[:10])
            if alone else ""))
    return alone


def frames_at(alone: list, samples_ts, offset_ns: int, an, names: list) -> None:
    """For each missed dip: cached frames within 1 s of it, and the lowest score each pulser
    reached in them (the pulsers below 0.9 named)."""
    if not alone:
        return
    ts = np.asarray(samples_ts, dtype=np.int64)
    at = np.asarray(an.times_ns, dtype=np.int64)
    sm = an.score_matrix
    jd = np.asarray(an.frame_judge[:at.size], dtype=bool)
    have = 0
    for t, d in alone[:12]:
        t0 = t - offset_ns
        n_c = int(np.sum(np.abs(ts - t0) <= 1e9))
        have += n_c > 0
        k = np.where(np.abs(at - t0) <= 1e9)[0]
        low = ""
        if k.size and sm is not None:
            mins = np.nanmin(sm[k], axis=0)
            low = ", ".join(f"{names[r]} {mins[r]:.2f}" for r in np.argsort(mins)[:3])
        _say(f"      {hms(t)} {d * 100:+.1f}%: {n_c} cached frame(s) within 1 s, "
             f"judged {int(jd[k].sum()) if k.size else 0}; lowest scores: {low or '-'}")
    _say(f"      {have} of {min(12, len(alone))} missed dips have a cached frame beside them")


def energy_check(label: str, bl: list, et, edev, offset_ns: int, tol_ns: int,
                 judged_spans: list) -> None:
    """For each blink with an energy sample within `tol_ns` of its frame (after `offset_ns`),
    the energy's deviation there; and the same for energy samples away from any blink."""
    if et.size == 0:
        _say(f"    {label}: no energy samples")
        return
    hits = []
    for b in bl:
        t = b["t"] + offset_ns
        i = int(np.searchsorted(et, t))
        best = None
        for j in (i - 1, i):
            if 0 <= j < et.size and abs(et[j] - t) <= tol_ns:
                if best is None or abs(et[j] - t) < abs(et[best] - t):
                    best = j
        if best is not None:
            hits.append((b, float(edev[best])))
    bt = np.array(sorted(b["t"] + offset_ns for b in bl), dtype=np.int64)
    js = pm._SpanSet(judged_spans)
    away = [float(d) for t, d in zip(et.tolist(), edev.tolist())
            if js.contains(t) and (bt.size == 0 or np.min(np.abs(bt - t)) > 3e9)]
    away = np.array(away)
    _say(f"    {label}: energy rate {et.size / max(1, sum(b - a for a, b in judged_spans)) * 1e9:.2f}"
         f"/s; {len(hits)} of {len(bl)} blinks have a sample within "
         f"{tol_ns / 1e6:.0f} ms")
    if hits:
        d = np.array([h for _b, h in hits])
        _say(f"      at blinks: median {np.median(d) * 100:+.2f} %, below -1 %: "
             f"{int(np.sum(d < -0.01))} of {d.size}; values: " + ", ".join(
                 f"{b['name']} {d_ * 100:+.1f}" for b, d_ in hits[:25]))
    if away.size:
        _say(f"      away from blinks ({away.size} samples): below -1 %: "
             f"{np.mean(away < -0.01) * 100:.2f} %, p1 {np.percentile(away, 1) * 100:+.2f} %")


def learn_offset(bl: list, dips: list) -> "int | None":
    """Median (energy dip time - blink frame time) for blinks with a dip within 1.5 s."""
    if not bl or not dips:
        return None
    d0 = np.array(sorted(a for a, _b, _d in dips), dtype=np.int64)
    off = []
    for b in bl:
        i = int(np.searchsorted(d0, b["t"]))
        c = [d0[j] - b["t"] for j in (i - 1, i) if 0 <= j < d0.size
             and abs(d0[j] - b["t"]) <= 1.5e9]
        if c:
            off.append(min(c, key=abs))
    return int(np.median(off)) if off else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", default="2026-10-21")
    ap.add_argument("--cams", default=",".join(CAMS))
    ap.add_argument("--hours", default="0-24")
    args = ap.parse_args()

    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    cfg = json.loads((Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json")
                     .read_text(encoding="utf-8"))
    cams = [c.strip() for c in args.cams.split(",") if c.strip()]
    OUT.mkdir(parents=True, exist_ok=True)
    summary = []
    for day in [d.strip() for d in args.days.split(",") if d.strip()]:
        d = datetime.fromisoformat(day)
        h0, h1 = (int(x) for x in args.hours.split("-"))
        tz = pm.TZ_PRAGUE
        s_ns = int(datetime(d.year, d.month, d.day, h0, tzinfo=tz).timestamp()) * pm._NS_PER_S
        e_ns = (int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()) + h1 * 3600 - 1) \
            * pm._NS_PER_S
        params = pm.AnalysisParams(gate_hours=True, gate_high_power=True,
                                   gate_full_power=True, energy_guided=True)
        p_every = copy.copy(params)
        p_every.energy_guided = False
        p_every.size_guided = False

        t0 = time.time()
        active, excluded, notes, hpe_failed = pm.active_spans(s_ns, e_ns)
        power = pm.full_power_info(s_ns, e_ns, params, active)
        gate = (excluded, notes, hpe_failed)
        _say(f"\n######## {day}  (archiver {time.time() - t0:.0f} s)")
        for n in power.notes:
            _say(f"  {n}")
        dump = {"day": day, "cams": {}}
        kept_an = {}
        for cam in cams:
            rois = [pm.RoiDefinition.from_dict(r) for r in cfg["cameras"][cam]]
            cache = pm_measure.MeasureCache(pm.CAMERAS[cam], [(r.x, r.y, r.w, r.h)
                                                              for r in rois])
            cp = power.cams.get(cam)
            if cp is not None and cp.failed:
                cp = None
            samples = cached_samples(cache, s_ns, e_ns, active)
            cov = coverage(samples, cp.judged_spans) if cp else float("nan")
            _say(f"\n  == {pm._cam_label(cam)} ({cam}): {len(samples)} cached frames, "
                 f"dense coverage of judged time {cov * 100:.0f} %, "
                 f"energy archived: {bool(cp and cp.has_energy)}")
            if not samples:
                continue
            row = {"day": day, "cam": cam, "coverage": cov}
            if cp is not None and cp.has_energy:
                # Every cached frame, but analysed with the guided settings: the cache is
                # never complete, and with them a gap of up to 5 s is not read as no-data.
                an_all = analyse(rois, samples, params, gate, cp, power, s_ns, e_ns)
                bl_all = blinks_of(an_all, rois)
                row["every"] = describe("every cached frame", an_all, rois, bl_all)
                lost_time(an_all, cp, power.low_all, params)
                kept_an[cam] = ([sp.ts_ns for sp in samples], an_all, [r.name for r in rois])
                files = [(sp.ts_ns, sp.path) for sp in samples]
                kept, _note = pm.plan_reading(files, cp, params)
                keep = {t for t, _p in kept}
                g_samples = [sp for sp in samples if sp.ts_ns in keep]
                an_g = analyse(rois, g_samples, params, gate, cp, power, s_ns, e_ns)
                bl_g = blinks_of(an_g, rois)
                row["guided"] = describe(
                    f"guided (as a Scan, {len(g_samples)} frames)", an_g, rois, bl_g)
                lost = match(bl_all, bl_g)
                extra = match(bl_g, bl_all)
                _say(f"    guided misses {len(lost)} of {len(bl_all)} blinks; "
                     f"finds {len(extra)} the every-frame reading does not")
                if lost:
                    ld = np.array([1 - b["score"] for b in lost])
                    _say(f"      missed: drop median {np.median(ld) * 100:.0f} %, "
                         f"full {sum(1 for b in lost if not b['partial'])}, "
                         f"1-frame {sum(1 for b in lost if b['dark'] <= 1)}; e.g. " + ", ".join(
                             f"{b['name']} {hms(b['t'])} -{(1 - b['score']) * 100:.0f}%"
                             for b in lost[:8]))
                dump["cams"][cam] = {"every": bl_all, "guided": bl_g, "lost": lost}
            else:
                # DA2: the cache holds what the size-guided Scans read, i.e. the program's own
                # view (validated identical to reading every frame).
                an_p = analyse(rois, samples, params, gate, cp, power, s_ns, e_ns)
                bl_p = blinks_of(an_p, rois)
                row["program"] = describe("as a Scan (size-guided)", an_p, rois, bl_p)
                lost_time(an_p, cp, power.low_all, params)
                dump["cams"][cam] = {"program": bl_p}
            summary.append(row)
        # Energy cross-check: where an archived energy sample falls on a blink's shot, a
        # real pulser going dark takes 3-5 % off it. The camera-to-energy time offset is
        # learnt from the arrays whose dips are known.
        offs = []
        for cam, got in dump["cams"].items():
            cp = power.cams.get(cam)
            if cp is not None and not cp.failed and cp.has_energy:
                o = learn_offset(got.get("every", []), cp.dips)
                if o is not None:
                    offs.append(o)
                    _say(f"\n  {pm._cam_label(cam)}: energy dip - blink frame = "
                         f"{o / 1e6:+.0f} ms (median)")
        offset = int(np.median(offs)) if offs else 0
        _say(f"\n  energy cross-check (offset {offset / 1e6:+.0f} ms, window ±150 ms):")
        series = {}
        for cam, got in dump["cams"].items():
            cp = power.cams.get(cam)
            if cp is None or cp.failed:
                continue
            et, edev = energy_series(cam, cp)
            series[cam] = (et, edev)
            bl = got.get("every") or got.get("program") or []
            energy_check(pm._cam_label(cam), bl, et, edev, offset, 150_000_000,
                         cp.judged_spans)
        for cam, (et, edev) in series.items():
            cp = power.cams[cam]
            if et.size / max(1, sum(b - a for a, b in cp.judged_spans)) * 1e9 < 1.0:
                continue        # too sparse to say anything (DA2)
            got = dump["cams"][cam]
            bl = got.get("every") or got.get("program") or []
            others = [series[c] for c in series if c != cam and series[c][0].size
                      and series[c][0].size / max(1, sum(
                          b - a for a, b in power.cams[c].judged_spans)) * 1e9 >= 1.0]
            alone = missed_dips(pm._cam_label(cam), [dict(b, t=b["t"] + offset) for b in bl],
                                et, edev, cp.judged_spans, power.low_all, others,
                                int(params.low_power_pad_s * pm._NS_PER_S))
            if cam in kept_an:
                frames_at(alone, kept_an[cam][0], offset, kept_an[cam][1], kept_an[cam][2])
        with open(OUT / f"{day}.pkl", "wb") as f:
            pickle.dump(dump, f)

    _say("\n######## blinks per hour of judged full power")
    _say(f"  {'day':<11}{'array':<6}{'coverage':>9}{'as a Scan':>12}{'every frame':>13}")
    for r in summary:
        scan = r.get("guided") or r.get("program") or {}
        ev = r.get("every") or {}

        def rate(x):
            return f"{x['n'] / x['hours']:.1f}" if x and x.get("hours") else "-"
        _say(f"  {r['day']:<11}{pm._cam_label(r['cam']):<6}{r['coverage'] * 100:>8.0f}%"
             f"{rate(scan):>12}{rate(ev):>13}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
