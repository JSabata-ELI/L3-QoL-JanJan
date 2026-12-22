"""
check_boxes_vs_refs.py — check the hand-drawn pulser boxes against the reference photos.

Z:\\Diodes_references\\PC<k><pulser> holds frames taken with that one pulser 100 % off and
every other pulser running. "All on" for a camera = per-pixel median of its frames over every
folder of the same photo day (each pulser is off in only one of them). The difference
all-on minus pulser-X-off is X's own light spot; this script compares that spot with X's box:

  offset   distance of the spot's light-weighted centre from the box centre (px, and % of
           the box's half size)
  inside   share of the spot's light that falls inside the box
  peak_in  whether the spot's brightest point lies inside the box

Read-only: nothing in the program or in rois.json changes.

Usage (from the program folder):
    python testing/check_boxes_vs_refs.py
Output: testing/out/box_check/ (box_check.txt, overlay_<camera>.png)
"""

import json
import os
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
import pm_measure as M  # noqa: E402

REF_ROOT = Path(r"Z:\Diodes_references")
ROIS = Path(os.path.expandvars(r"%APPDATA%\PulserMonitor\rois.json"))
OUT_DIR = HERE / "out" / "box_check"

CAM_OF_ARRAY = {1: "PD1M1", 2: "PD2M1", 3: "PD3M1", 4: "PD4M1"}
ARRAY_NAME = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
KNOWN_DEAD = {"PD4M1": ["D3"]}
PATTERN_MIN = 0.50

# Flag thresholds.
OFFSET_MAX = 0.30      # spot centre further than 30 % of the box's half size from its centre
INSIDE_MIN = 0.50      # less than half of the spot's light inside the box
SPOT_FRAC = 0.30       # spot = pixels above 30 % of the difference's peak near the box


def load_rois() -> dict:
    d = json.loads(ROIS.read_text(encoding="utf-8"))
    out = {}
    for cam, lst in d["cameras"].items():
        out[cam] = {"names": [r["name"] for r in lst],
                    "rects": [(int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"]))
                              for r in lst],
                    "ref": np.array([float(r.get("ref_contrast") or 0) for r in lst])}
    return out


def parse_folder(name: str):
    m = re.match(r"PC([1-4])([A-E][1-8])\b(.*)$", name)
    return (int(m.group(1)), m.group(2), m.group(3).strip()) if m else None


def photo_day(p: Path) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})__", p.name)
    return m.group(1) if m else "?"


def pattern_ok(arr, cam, rois) -> bool:
    con = np.array([M.tile_floor_contrast(arr, *r)[2] for r in rois[cam]["rects"]], float)
    ref = rois[cam]["ref"]
    if np.std(con) <= 0 or np.std(ref) <= 0:
        return False
    return float(np.corrcoef(con, ref)[0, 1]) >= PATTERN_MIN


def box_mask(shape, rects, idx) -> np.ndarray:
    m = np.zeros(shape, bool)
    for i in idx:
        x, y, w, h = rects[i]
        m[max(0, y):y + h, max(0, x):x + w] = True
    return m


def smooth(a: np.ndarray, k: int = 2) -> np.ndarray:
    """Box blur (2k+1)^2 via cumulative sums."""
    p = np.pad(a, k, mode="edge")
    c = p.cumsum(0).cumsum(1)
    c = np.pad(c, ((1, 0), (1, 0)))
    n = 2 * k + 1
    return (c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]) / (n * n)


def shift_between(ref: np.ndarray, img: np.ndarray) -> tuple:
    """(dy, dx) to roll `img` by so it lines up with `ref` (phase correlation)."""
    a = ref - ref.mean()
    b = img - img.mean()
    r = np.fft.ifft2(np.fft.fft2(a) * np.conj(np.fft.fft2(b)))
    r = np.abs(r)
    dy, dx = np.unravel_index(int(np.argmax(r)), r.shape)
    H, W = r.shape
    if dy > H // 2:
        dy -= H
    if dx > W // 2:
        dx -= W
    return int(dy), int(dx)


def main():
    rois = load_rois()
    # cam -> list of (pulser, folder, day, frame as float)
    frames = {}
    for d in sorted(REF_ROOT.iterdir()):
        if not d.is_dir():
            continue
        p = parse_folder(d.name)
        if p is None:
            continue
        k, pul, extra = p
        cam = CAM_OF_ARRAY[k]
        for f in sorted(d.glob(f"{cam}_DF__*.png")):
            arr, scale = M.read_gray(str(f))
            if not pattern_ok(arr, cam, rois):
                print("dropped (pattern):", d.name, f.name)
                continue
            frames.setdefault(cam, []).append((pul, d.name, photo_day(f),
                                               arr.astype(np.float32) / scale))
    print({c: len(v) for c, v in frames.items()}, "frames")

    rows = []
    overlay = {}
    for cam, lst in sorted(frames.items()):
        names, rects = rois[cam]["names"], rois[cam]["rects"]
        all_idx = list(range(len(names)))
        days = sorted({day for _, _, day, _ in lst})
        base = {day: np.median(np.stack([a for _, _, dd, a in lst if dd == day]), axis=0)
                for day in days}
        main_day = max(days, key=lambda dd: sum(1 for x in lst if x[2] == dd))
        spots = {}
        # one spot per pulser (average the difference over its folders)
        diffs = {}
        for pul, folder, day, a in lst:
            b = base[day]
            i = names.index(pul)
            far = [j for j in all_idx if j != i]
            m = box_mask(a.shape, rects, far)
            g = float(np.median(b[m]) / max(np.median(a[m]), 1e-9))   # exposure match
            diffs.setdefault(pul, []).append(b - a * g)
        for pul in names:
            i = names.index(pul)
            x, y, w, h = rects[i]
            if pul in KNOWN_DEAD.get(cam, []):
                # Dead in every photo: the "on" image is the program's February all-good
                # reference (pulser lit), the "off" image this year's all-on median.
                ag = sorted(APP.glob(f"C03-*-{cam}DF-*allgood.png"))
                if not ag:
                    rows.append((cam, pul, None, None, None, None, "dead in photos"))
                    continue
                a_on, sc = M.read_gray(str(ag[0]))
                a_on = a_on.astype(np.float32) / sc
                b = base[main_day]
                sy, sx = shift_between(b, a_on)
                print(f"{cam} February reference vs now: shift dx={sx} dy={sy} px")
                a_on = np.roll(a_on, (sy, sx), axis=(0, 1))
                far = [j for j in all_idx if j != i]
                m = box_mask(b.shape, rects, far)
                g = float(np.median(b[m]) / max(np.median(a_on[m]), 1e-9))
                diffs[pul] = [a_on * g - b]
                dead_src = f"from Feb reference {ag[0].name}"
            else:
                dead_src = ""
            if pul not in diffs:
                rows.append((cam, pul, None, None, None, None, "no photo"))
                continue
            dif = smooth(np.mean(diffs[pul], axis=0))
            # search window: the box plus one box size around it
            H, W = dif.shape
            x0, y0 = max(0, x - w), max(0, y - h)
            x1, y1 = min(W, x + 2 * w), min(H, y + 2 * h)
            win = np.clip(dif[y0:y1, x0:x1], 0, None)
            peak = float(win.max())
            if peak <= 0:
                rows.append((cam, pul, None, None, None, None, "no spot"))
                continue
            sp = np.where(win >= SPOT_FRAC * peak, win, 0.0)
            yy, xx = np.mgrid[y0:y1, x0:x1]
            tot = float(sp.sum())
            cx, cy = float((sp * xx).sum() / tot), float((sp * yy).sum() / tot)
            inside = float(sp[(yy >= y) & (yy < y + h) & (xx >= x) & (xx < x + w)].sum() / tot)
            py, px = np.unravel_index(int(np.argmax(win)), win.shape)
            px, py = px + x0, py + y0
            peak_in = (x <= px < x + w) and (y <= py < y + h)
            bx, by = x + w / 2, y + h / 2
            dx, dy = cx - bx, cy - by
            rel = max(abs(dx) / (w / 2), abs(dy) / (h / 2))
            flag = []
            if rel > OFFSET_MAX:
                flag.append("off-centre")
            if inside < INSIDE_MIN:
                flag.append("spot outside")
            if not peak_in:
                flag.append("peak outside")
            res = ", ".join(flag) or "OK"
            if dead_src:
                res += f"  ({dead_src})"
            rows.append((cam, pul, dx, dy, rel, inside, res))
            spots[pul] = (cx, cy, bool(flag))
        overlay[cam] = (base[main_day], rects, names, spots)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = [f"Spot centre vs box centre. Flag: offset > {OFFSET_MAX:.0%} of half box, "
             f"inside < {INSIDE_MIN:.0%}, or brightest point outside the box.",
             f"{'array':5} {'pulser':6} {'dx px':>6} {'dy px':>6} {'offset':>7} "
             f"{'inside':>7}  result"]
    for cam, pul, dx, dy, rel, inside, flag in rows:
        if dx is None:
            lines.append(f"{ARRAY_NAME[cam]:5} {pul:6} {'':>6} {'':>6} {'':>7} {'':>7}  {flag}")
        else:
            lines.append(f"{ARRAY_NAME[cam]:5} {pul:6} {dx:6.1f} {dy:6.1f} {rel:7.0%} "
                         f"{inside:7.0%}  {flag}")
    txt = "\n".join(lines)
    (OUT_DIR / "box_check.txt").write_text(txt, encoding="utf-8")
    print(txt)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    for cam, (img, rects, names, spots) in overlay.items():
        H, W = img.shape
        fig, ax = plt.subplots(figsize=(W / 80, H / 80), dpi=100)
        lo, hi = np.percentile(img, [1, 99.7])
        ax.imshow(img, cmap="gray", vmin=lo, vmax=hi)
        for (x, y, w, h), n in zip(rects, names):
            s = spots.get(n)
            col = "#ff8c00" if (s is None or s[2]) else "#00d000"
            ax.add_patch(Rectangle((x - 0.5, y - 0.5), w, h, fill=False, ec=col, lw=1.5))
            ax.text(x + 2, y + 2, n, color=col, fontsize=8, va="top", ha="left",
                    fontweight="bold")
            if s is not None:
                ax.plot([s[0]], [s[1]], marker="+", color="#ff2020", ms=9, mew=1.8)
        ax.set_title(f"{ARRAY_NAME[cam]} ({cam}) — boxes: green OK, orange flagged; "
                     f"red + = measured pulser centre", fontsize=10)
        ax.set_axis_off()
        p = OUT_DIR / f"overlay_{ARRAY_NAME[cam]}.png"
        fig.savefig(p, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        print("written", p)


if __name__ == "__main__":
    main()
