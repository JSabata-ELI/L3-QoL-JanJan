"""
measure_ref_drift.py — how far each pulser's brightness drifts from the February reference.

For every library day and array: the frames at full power, each pulser's contrast over its
February all-good contrast (`ref_contrast` of the day's boxes), divided by the frame's
median of that ratio (the whole array brightening or dimming cancels, as in the program's
"dark from start" check). The day's value per pulser = median over its frames.
1.0 = the same share of the array's light as in February.

The program calls a pulser "dark from start" when this falls below its dark line
min(0.85, (1 + zero) / 2) (zero from off_levels.json). The question: does a LIT pulser's
drift reach that line?

Read-only. Usage (from the program folder):
    python testing/measure_ref_drift.py
Output: testing/out/ref_drift/ (drift_<DA>.png heat maps, drift_lines.png, drift.txt, drift.json)
"""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
import pm_library as L  # noqa: E402

OUT = HERE / "out" / "ref_drift"
CAMS = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
MIN_FRAMES = 200          # a day with fewer full-power frames of an array is left out
DEAD_BELOW = 0.45         # day value below this: the pulser is out that day, not drifting


def dark_lines(off: dict) -> dict:
    return {n: min(0.85, (1.0 + z) / 2.0) for n, z in off.items()}


def in_spans(ts: np.ndarray, spans) -> np.ndarray:
    m = np.zeros(ts.size, bool)
    for a, b in spans:
        m |= (ts >= a) & (ts < b)
    return m


def _args():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--from", dest="day_from", default=None,
                    help="first day to read, YYYY-MM-DD (default: every library day)")
    ap.add_argument("--to", dest="day_to", default=None, help="last day to read, YYYY-MM-DD")
    ap.add_argument("--cam", default=None, help="one camera only, e.g. PD3M1")
    ap.add_argument("--pulser", default=None,
                    help="with --cam: print this pulser's value day by day, e.g. D5")
    return ap.parse_args()


def main():
    a = _args()
    lib = L.DayLibrary(labels=CAMS)
    idx = lib.index()
    days = sorted(d for d in idx
                  if (a.day_from is None or d >= a.day_from)
                  and (a.day_to is None or d <= a.day_to))
    cams = [a.cam] if a.cam else list(CAMS)
    offl = json.loads((APP / "off_levels.json").read_text(encoding="utf-8"))["cameras"]
    res = {cam: {"days": [], "names": None, "vals": []} for cam in CAMS}
    for n_day, day in enumerate(days):
        head = lib.read_head(day)
        power = head.get("power") or {}
        for cam in cams:
            if cam not in idx[day]:
                continue
            d = lib.read_day(day, cam, fields=("contrasts", "has_c"))
            if d is None:
                continue
            rois = d["meta"].get("rois") or []
            names = [r.get("name") for r in rois]
            ref = np.array([float(r.get("ref_contrast") or 0) for r in rois])
            fr = d["frames"]
            ts = np.asarray(fr["ts"], np.int64)
            con = np.asarray(fr["contrasts"], np.float64)
            ok = np.asarray(fr["has_c"], bool) if fr["has_c"].size else np.ones(ts.size, bool)
            full = (power.get(cam) or {}).get("full_spans") or []
            if not full:
                continue
            m = ok & in_spans(ts, full)
            if m.sum() < MIN_FRAMES or not (ref > 0).all():
                continue
            rel = con[m] / ref[None, :]
            lvl = np.median(rel, axis=1)
            good = lvl > 0.3              # array actually lit
            if good.sum() < MIN_FRAMES:
                continue
            rel = rel[good] / lvl[good, None]
            r = res[cam]
            if r["names"] is None:
                r["names"] = names
            if names != r["names"]:
                print("boxes differ:", day, cam)
                continue
            r["days"].append(day)
            r["vals"].append(np.median(rel, axis=0))
        if n_day % 30 == 0:
            print(day, flush=True)

    if a.day_from or a.day_to or a.cam:
        # A part of the library: print only, the year-long pictures in OUT stay as they are.
        for cam in cams:
            r = res[cam]
            if not r["days"]:
                print(cam, "no days")
                continue
            names = r["names"]
            V = np.array(r["vals"])
            if a.pulser and a.pulser in names:
                j = names.index(a.pulser)
                print(f"{CAMS[cam]} {a.pulser}: share of the array's light vs reference")
                for d, v in zip(r["days"], V[:, j]):
                    print(f"  {d}  {v:5.2f}")
            print(f"{CAMS[cam]}: median over the days, lowest first")
            med = np.median(V, axis=0)
            for j in np.argsort(med)[:12]:
                print(f"  {names[j]:4} {med[j]:5.2f}  last day {V[-1, j]:5.2f}")
        return

    OUT.mkdir(parents=True, exist_ok=True)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from datetime import datetime

    lines_txt = ["Per pulser: daily value vs February (1.0 = same as February), on days it was "
                 f"lit (value >= {DEAD_BELOW}).",
                 "dark line = the 'dark from start' line; margin = lowest lit day minus line;"
                 " days<line = lit days already under it (would be called dark).",
                 f"{'array':5} {'pulser':6} {'days':>4} {'p5':>5} {'median':>6} {'p95':>5} "
                 f"{'min':>5} {'line':>5} {'margin':>6} {'days<line':>9}"]
    summary = {}
    for cam, r in res.items():
        if not r["days"]:
            continue
        V = np.array(r["vals"])               # days × pulsers
        names = r["names"]
        dl = dark_lines(offl.get(cam, {}).get("off", {}))
        summary[cam] = {}
        for j, n in enumerate(names):
            v = V[:, j]
            lit = v[v >= DEAD_BELOW]
            line = dl.get(n, 0.55)
            if lit.size == 0:
                lines_txt.append(f"{CAMS[cam]:5} {n:6}  out every day")
                continue
            under = int((lit < line).sum())
            p5, med, p95 = np.percentile(lit, [5, 50, 95])
            summary[cam][n] = dict(days=int(lit.size), p5=p5, median=med, p95=p95,
                                   min=float(lit.min()), line=line, under=under)
            lines_txt.append(f"{CAMS[cam]:5} {n:6} {lit.size:4d} {p5:5.2f} {med:6.2f} "
                             f"{p95:5.2f} {lit.min():5.2f} {line:5.2f} "
                             f"{lit.min() - line:+6.2f} {under:9d}")
        # heat map
        order = sorted(range(len(names)), key=lambda j: (names[j][0], int(names[j][1:])))
        fig, ax = plt.subplots(figsize=(min(26, 4 + len(r["days"]) * 0.08), 11))
        im = ax.imshow(V[:, order].T, aspect="auto", cmap="RdBu", vmin=0.6, vmax=1.4,
                       interpolation="nearest")
        ax.set_yticks(range(len(order)))
        ax.set_yticklabels([names[j] for j in order], fontsize=8)
        step = max(1, len(r["days"]) // 20)
        ax.set_xticks(range(0, len(r["days"]), step))
        ax.set_xticklabels([datetime.strptime(d, "%Y-%m-%d").strftime("%d.%m.")
                            for d in r["days"][::step]], fontsize=8)
        cb = fig.colorbar(im, ax=ax, fraction=0.025)
        cb.set_label("share of the array's light vs February (1.0 = same)")
        ax.set_title(f"{CAMS[cam]}: each pulser's brightness vs the February reference, "
                     f"per day at full power (dark red = much darker, blue = brighter)",
                     fontsize=12)
        fig.tight_layout()
        fig.savefig(OUT / f"drift_{CAMS[cam]}.png", dpi=100, facecolor="white")
        plt.close(fig)

    # one picture: per pulser, lit days' range vs its dark line
    fig, axs = plt.subplots(4, 1, figsize=(18, 16))
    for ax, cam in zip(axs, CAMS):
        s = summary.get(cam) or {}
        ns = sorted(s, key=lambda n: (n[0], int(n[1:])))
        x = np.arange(len(ns))
        for i, n in enumerate(ns):
            e = s[n]
            ax.plot([i, i], [e["min"], e["p95"]], color="#9aa", lw=1)
            ax.plot([i, i], [e["p5"], e["p95"]], color="#2266aa", lw=5, solid_capstyle="butt")
            ax.plot(i, e["median"], "o", color="#0b2a4a", ms=4)
            ax.plot([i - 0.4, i + 0.4], [e["line"]] * 2, color="#d00000", lw=2)
            if e["under"]:
                ax.text(i, e["min"] - 0.03, str(e["under"]), color="#d00000", ha="center",
                        va="top", fontsize=8, fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(ns, fontsize=8)
        ax.set_xlim(-0.7, len(ns) - 0.3)
        ax.set_ylim(0.3, 1.5)
        ax.axhline(1.0, color="#888", lw=0.8, ls=":")
        ax.set_ylabel(CAMS[cam], fontsize=12)
        ax.grid(axis="y", alpha=0.3)
    axs[0].set_title("Lit days vs February: blue bar = 5–95 % of the days, dot = median, grey "
                     "= down to the lowest lit day; red line = 'dark from start' line; red "
                     "number = lit days already under it", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / "drift_lines.png", dpi=100, facecolor="white")
    plt.close(fig)

    txt = "\n".join(lines_txt)
    (OUT / "drift.txt").write_text(txt, encoding="utf-8")
    (OUT / "drift.json").write_text(json.dumps(
        {cam: dict(days=r["days"], names=r["names"],
                   vals=[list(map(float, v)) for v in r["vals"]])
         for cam, r in res.items()}), encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
