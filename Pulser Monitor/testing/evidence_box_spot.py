"""
evidence_box_spot.py — evidence picture for one pulser: where its light falls vs its box.

Panels (crop around the box): all-on (median of the camera's reference photos), the photo
with the pulser off, the difference (= the pulser's own light) with the box and measured
centre, and the difference summed across the box's width, row by row (vertical profile).

Usage (from the program folder):
    python testing/evidence_box_spot.py PC4E8
Output: testing/out/box_check/evidence_<folder>.png
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import check_boxes_vs_refs as C  # noqa: E402
import pm_measure as M  # noqa: E402


def main(folder_name: str):
    rois = C.load_rois()
    k, pul, _ = C.parse_folder(folder_name)
    cam = C.CAM_OF_ARRAY[k]
    names, rects = rois[cam]["names"], rois[cam]["rects"]
    i = names.index(pul)
    x, y, w, h = rects[i]

    own = sorted((C.REF_ROOT / folder_name).glob(f"{cam}_DF__*.png"))
    day = C.photo_day(own[0])
    stack = []
    for d in sorted(C.REF_ROOT.iterdir()):
        if d.is_dir() and C.parse_folder(d.name) and C.CAM_OF_ARRAY[C.parse_folder(d.name)[0]] == cam:
            for f in d.glob(f"{cam}_DF__*.png"):
                if C.photo_day(f) != day:
                    continue
                a, sc = M.read_gray(str(f))
                if C.pattern_ok(a, cam, rois):
                    stack.append(a.astype(np.float32) / sc)
    base = np.median(np.stack(stack), axis=0)
    a, sc = M.read_gray(str(own[0]))
    off = a.astype(np.float32) / sc
    far = [j for j in range(len(names)) if j != i]
    m = C.box_mask(base.shape, rects, far)
    off = off * float(np.median(base[m]) / np.median(off[m]))
    dif = C.smooth(base - off)

    H, W = base.shape
    x0, y0 = max(0, x - w), max(0, y - h)
    x1, y1 = min(W, x + 2 * w), min(H, y + 2 * h)
    win = np.clip(dif[y0:y1, x0:x1], 0, None)
    sp = np.where(win >= C.SPOT_FRAC * win.max(), win, 0.0)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    cx, cy = (sp * xx).sum() / sp.sum(), (sp * yy).sum() / sp.sum()
    inside = sp[(yy >= y) & (yy < y + h) & (xx >= x) & (xx < x + w)].sum() / sp.sum()

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, axs = plt.subplots(1, 4, figsize=(17, 7.5),
                            gridspec_kw={"width_ratios": [1, 1, 1, 0.9]})
    ext = (x0 - 0.5, x1 - 0.5, y1 - 0.5, y0 - 0.5)
    lo, hi = np.percentile(base[y0:y1, x0:x1], [1, 99.5])
    for ax, img, title in ((axs[0], base, "All pulsers on\n(median of the photos)"),
                           (axs[1], off, f"{C.ARRAY_NAME[cam]} {pul} off\n({own[0].name})")):
        ax.imshow(img[y0:y1, x0:x1], cmap="gray", vmin=lo, vmax=hi, extent=ext)
        ax.set_title(title, fontsize=11)
    dmax = float(np.percentile(win, 99.5))
    axs[2].imshow(np.clip(dif[y0:y1, x0:x1], 0, None), cmap="inferno", vmin=0, vmax=dmax,
                  extent=ext)
    axs[2].set_title(f"Difference = {pul}'s own light\n"
                     f"{inside:.0%} of it inside the box", fontsize=11)
    for ax in axs[:3]:
        ax.add_patch(Rectangle((x - 0.5, y - 0.5), w, h, fill=False, ec="#00d000", lw=2))
        for j, n in enumerate(names):
            rx, ry, rw, rh = rects[j]
            if j != i and rx < x1 and rx + rw > x0 and ry < y1 and ry + rh > y0:
                ax.add_patch(Rectangle((rx - 0.5, ry - 0.5), rw, rh, fill=False,
                                       ec="#4aa3ff", lw=1, ls="--"))
                ax.text(rx + 2, ry + 2, n, color="#4aa3ff", fontsize=9, va="top")
        ax.text(x + 2, y + 2, pul, color="#00d000", fontsize=10, va="top", fontweight="bold")
        ax.plot([x + w / 2], [y + h / 2], "o", color="#00d000", ms=7, mfc="none", mew=2)
        ax.plot([cx], [cy], "+", color="#ff2020", ms=14, mew=2.5)
        ax.set_xlim(x0 - 0.5, x1 - 0.5)
        ax.set_ylim(y1 - 0.5, y0 - 0.5)
        ax.set_xlabel("x (px)")
    axs[0].set_ylabel("y (px)")

    prof = np.clip(dif[y0:y1, x:x + w], 0, None).sum(axis=1)
    rows = np.arange(y0, y1)
    axs[3].plot(prof, rows, color="#c04000", lw=2)
    axs[3].axhspan(y, y + h, color="#00d000", alpha=0.15, label="box rows")
    axs[3].axhline(y + h / 2, color="#00a000", lw=1.5, label="box centre")
    axs[3].axhline(cy, color="#ff2020", lw=1.5, ls="--", label="light centre")
    axs[3].set_ylim(y1, y0)
    axs[3].set_xlabel("pulser light, summed across the box width")
    axs[3].set_title("Row by row", fontsize=11)
    axs[3].legend(loc="lower right", fontsize=9)
    axs[3].grid(alpha=0.3)
    fig.suptitle(f"{C.ARRAY_NAME[cam]} {pul}: green box / ○ = box centre (y {y + h / 2:.0f}),"
                 f"  red + = light centre (y {cy:.0f}),  shift {cy - (y + h / 2):+.0f} px",
                 fontsize=13)
    fig.tight_layout()
    p = HERE / "out" / "box_check" / f"evidence_{folder_name}.png"
    fig.savefig(p, dpi=100, facecolor="white")
    print("written", p)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "PC4E8")
