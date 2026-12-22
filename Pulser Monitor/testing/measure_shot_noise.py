"""
measure_shot_noise.py — how much one shot of a healthy pulser wobbles (17 Dec 2026).

Question: can "weaker" be judged on a single shot (a shot under 90 % of the pulser's
baseline), or does the camera's shot-to-shot noise alone reach that?

For every library day and array, the frames at full power: each pulser's contrast over its
reference contrast, divided by the frame's median of that ratio (the whole array brightening
or dimming cancels). Each pulser's value is then taken against its own day median, so 1.0 =
its normal level that day. Left out: frames where the array is not lit, the pulser's own dark
frames (< 0.80) and the 2 frames either side of them (the blink's ramp). Counted twice: all
remaining frames, and only "quiet" frames with no pulser of the array dark within 2 frames (a
neighbour's blink dims a pulser a little through the optics).

Per array: robust spread (1.4826 × MAD), the 1 % and 0.1 % lowest shots, and how many shots per
day fall under 95 % / 90 % — one shot, and two shots in a row. Then the worst pulsers.
With --pulser (and --cam): that pulser's day level and its shots under 90 % of its baseline
(best day level of the previous 7 days) hour by hour.

Read-only; one array at a time, histograms only (small memory). Usage (program folder):
    python testing/measure_shot_noise.py --from 2026-12-08 --to 2026-12-17
    python testing/measure_shot_noise.py --from 2026-12-01 --to 2026-12-17 --cam PD3M1 --pulser D5
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
import pm_library as L  # noqa: E402

CAMS = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
DARK = 0.80
PAD = 2
MIN_FRAMES = 200
EDGES = np.linspace(0.5, 1.5, 1001)          # 0.1 % bins


def in_spans(ts, spans):
    m = np.zeros(ts.size, bool)
    for a, b in spans:
        m |= (ts >= a) & (ts < b)
    return m


def grow(mask, pad):
    """mask widened by `pad` frames either side (along axis 0)."""
    out = mask.copy()
    for k in range(1, pad + 1):
        out[k:] |= mask[:-k]
        out[:-k] |= mask[k:]
    return out


def hist_pct(h, q):
    c = np.cumsum(h)
    if c[-1] == 0:
        return np.nan
    k = int(np.searchsorted(c, q / 100.0 * c[-1]))
    return float(EDGES[min(k, len(EDGES) - 1)])


def hist_sigma(h):
    med = hist_pct(h, 50)
    mid = (EDGES[:-1] + EDGES[1:]) / 2
    dev = np.abs(mid - med)
    order = np.argsort(dev)
    c = np.cumsum(h[order])
    if c[-1] == 0:
        return np.nan
    k = int(np.searchsorted(c, 0.5 * c[-1]))
    return 1.4826 * float(dev[order][min(k, len(order) - 1)])


def day_frames(lib, day, cam, power):
    d = lib.read_day(day, cam, fields=("contrasts", "has_c"))
    if d is None:
        return None
    rois = d["meta"].get("rois") or []
    names = [r.get("name") for r in rois]
    ref = np.array([float(r.get("ref_contrast") or 0) for r in rois])
    fr = d["frames"]
    ts = np.asarray(fr["ts"], np.int64)
    con = np.asarray(fr["contrasts"], np.float32)
    ok = np.asarray(fr["has_c"], bool) if fr["has_c"].size else np.ones(ts.size, bool)
    full = (power.get(cam) or {}).get("full_spans") or []
    if not full or not (ref > 0).all():
        return None
    m = ok & in_spans(ts, full)
    if m.sum() < MIN_FRAMES:
        return None
    rel = con[m] / ref[None, :].astype(np.float32)
    tsm = ts[m]
    lvl = np.median(rel, axis=1)
    good = lvl > 0.3
    rel, tsm = rel[good] / lvl[good, None], tsm[good]
    if rel.shape[0] < MIN_FRAMES:
        return None
    return names, tsm, rel


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="day_from", default=None)
    ap.add_argument("--to", dest="day_to", default=None)
    ap.add_argument("--cam", default=None)
    ap.add_argument("--pulser", default=None)
    a = ap.parse_args()
    lib = L.DayLibrary(labels=CAMS)
    idx = lib.index()
    days = sorted(d for d in idx if (a.day_from is None or d >= a.day_from)
                  and (a.day_to is None or d <= a.day_to))
    heads = {day: (lib.read_head(day).get("power") or {}) for day in days}
    for cam in ([a.cam] if a.cam else list(CAMS)):
        names = None
        nd = 0
        hist = {}
        cnt = {}
        day_lvl = {}
        pulser_lines = []
        for day in days:
            if cam not in idx[day]:
                continue
            got = day_frames(lib, day, cam, heads[day])
            if got is None:
                continue
            nm, tsm, rel = got
            if names is None:
                names = nm
                n = len(names)
                for s in ("all", "quiet"):
                    hist[s] = np.zeros((n, len(EDGES) - 1), np.int64)
                    cnt[s] = {k: np.zeros(n) for k in ("n95", "n90", "pair90", "shots")}
            if nm != names:
                print("boxes differ:", day, cam)
                continue
            nd += 1
            med = np.median(rel, axis=0)
            day_lvl[day] = med
            x = rel / med[None, :]
            dark = x < DARK
            own = grow(dark, PAD)
            anyd = grow(dark.any(axis=1), PAD)[:, None]
            for s, keep in (("all", ~own), ("quiet", ~own & ~anyd)):
                for j in range(len(names)):
                    v = x[keep[:, j], j]
                    hist[s][j] += np.histogram(np.clip(v, 0.5, 1.4999), EDGES)[0]
                    cnt[s]["shots"][j] += v.size
                    cnt[s]["n95"][j] += (v < 0.95).sum()
                    cnt[s]["n90"][j] += (v < 0.90).sum()
                    both = keep[:-1, j] & keep[1:, j]
                    cnt[s]["pair90"][j] += (np.maximum(x[:-1, j], x[1:, j])[both] < 0.90).sum()
            if a.pulser and a.pulser in names:
                j = names.index(a.pulser)
                prev = [day_lvl[p][j] for p in sorted(day_lvl) if p < day][-7:]
                base = max(prev) if prev else 1.0
                v = rel[:, j]
                keep = ~own[:, j]
                y = v[keep] / base
                hrs = np.array([datetime.fromtimestamp(t / 1e9).hour for t in tsm[keep]])
                parts = [f"{h:02d}h {int((y[hrs == h] < 0.90).sum())}/{int((hrs == h).sum())}"
                         for h in sorted(set(hrs))]
                pulser_lines.append(f"    {day} level {med[j]:.3f} baseline {base:.3f}  "
                                    + "  ".join(parts))
            del rel, x, dark, own, anyd
        if not nd:
            print(CAMS[cam], "no days")
            continue
        print(f"\n{CAMS[cam]}: {nd} days at full power", flush=True)
        for s in ("all", "quiet"):
            n = len(names)
            sig = np.array([hist_sigma(hist[s][j]) for j in range(n)])
            p1 = np.array([hist_pct(hist[s][j], 1) for j in range(n)])
            p01 = np.array([hist_pct(hist[s][j], 0.1) for j in range(n)])
            c = {k: v / nd for k, v in cnt[s].items()}
            label = ("all frames (own blink ±2 left out)" if s == "all"
                     else "quiet frames (no pulser of the array dark within ±2)")
            print(f"  {label}: ~{np.median(c['shots']):.0f} shots/day per pulser")
            print(f"    spread σ: median {np.nanmedian(sig) * 100:.2f} %, worst "
                  f"{np.nanmax(sig) * 100:.2f} %")
            print(f"    lowest 1 %: median {np.nanmedian(p1):.3f}; lowest 0.1 %: median "
                  f"{np.nanmedian(p01):.3f}, worst {np.nanmin(p01):.3f}")
            print(f"    shots/day under 95 %: median {np.median(c['n95']):.1f}, worst "
                  f"{c['n95'].max():.1f}; under 90 %: median {np.median(c['n90']):.2f}, "
                  f"worst {c['n90'].max():.2f}; two in a row under 90 %: median "
                  f"{np.median(c['pair90']):.2f}, worst {c['pair90'].max():.2f}")
            worst = np.argsort(-c["n90"])[:6]
            print("    most shots under 90 % per day: " + ", ".join(
                f"{names[j]} {c['n90'][j]:.1f} (2 in a row {c['pair90'][j]:.1f}, "
                f"σ {sig[j] * 100:.1f} %)" for j in worst))
            worst = np.argsort(-c["n95"])[:6]
            print("    most shots under 95 % per day: " + ", ".join(
                f"{names[j]} {c['n95'][j]:.1f}" for j in worst))
        if pulser_lines:
            print(f"\n  {CAMS[cam]} {a.pulser}: day level vs reference; shots under 90 % of the "
                  f"baseline (best of the previous 7 days) / shots, per hour")
            print("\n".join(pulser_lines))


if __name__ == "__main__":
    main()
