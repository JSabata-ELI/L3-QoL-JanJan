"""Image sheets for checking blinks by eye: frame before / the dark frame / frame after.

Takes the blinks the former `probe_da_fairness.py` (removed 7 Dec 2026) stored for a day
under %TEMP%/pulser_bench/fairness and, for a sample per array, opens
the three frames from the share (read-only) and writes one PNG per blink: the whole frame
on top (the pulser's box in red), a close-up around the pulser below. Each panel is
stretched by its own 1st-99.5th percentile, so it shows the pattern, not absolute
brightness.

    python testing/probe_da_sheets.py --day 2026-10-22 --n PD2M1=20,PD1M1=5,PD4M1=5
    python testing/probe_da_sheets.py --day 2026-10-21 --at PD3M1=10:00:00,PD4M1=10:00:00
"""
import argparse
import json
import os
import pickle
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

import main as pm  # noqa: E402

BASE = Path(os.environ.get("TEMP", "C:/Temp")) / "pulser_bench" / "fairness"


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


def hms(ns: int) -> str:
    return pm._ns_to_dt(ns).strftime("%H:%M:%S.%f")[:-3]


class Lister:
    """Hour listings of one camera, each hour listed once."""

    def __init__(self, cam: str):
        self.cam = cam
        self.hours: dict = {}

    def around(self, t: int) -> list:
        h = datetime.fromtimestamp(t / 1e9, tz=timezone.utc).replace(
            minute=0, second=0, microsecond=0)
        out = []
        for hh in (h - timedelta(hours=1), h, h + timedelta(hours=1)):
            if hh not in self.hours:
                s = int(hh.timestamp()) * pm._NS_PER_S
                self.hours[hh] = list_with_sizes(self.cam, s, s + 3600 * pm._NS_PER_S - 1,
                                                 None)
            out.extend(self.hours[hh])
        return sorted(out, key=lambda x: x[0])


def load(path: str) -> np.ndarray:
    with open(path, "rb") as f:
        with Image.open(f) as im:
            return np.asarray(im, dtype=np.float32)


def stretch(a: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(a, 1), np.percentile(a, 99.5)
    return np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1)


def sheet(cam: str, roi, frames: list, title: str, out: Path) -> None:
    """frames: [(label, ts, path)]."""
    fig, axes = plt.subplots(2, len(frames), figsize=(4.2 * len(frames), 8.4), dpi=110,
                             facecolor="white")
    axes = np.atleast_2d(axes)
    if axes.shape[0] != 2:
        axes = axes.T
    x, y, w, h = roi.x, roi.y, roi.w, roi.h
    for k, (lab, ts, p) in enumerate(frames):
        img = load(p)
        ax = axes[0, k]
        ax.imshow(stretch(img), cmap="gray", interpolation="nearest")
        ax.add_patch(Rectangle((x, y), w, h, fill=False, edgecolor="red", linewidth=1.5))
        ax.set_title(f"{lab}\n{hms(ts)}", fontsize=10, color="black")
        ax.axis("off")
        m = int(2.5 * max(w, h))
        x0, x1 = max(0, x - m), min(img.shape[1], x + w + m)
        y0, y1 = max(0, y - m), min(img.shape[0], y + h + m)
        crop = img[y0:y1, x0:x1]
        ax2 = axes[1, k]
        ax2.imshow(stretch(crop), cmap="gray", interpolation="nearest")
        ax2.add_patch(Rectangle((x - x0, y - y0), w, h, fill=False, edgecolor="red",
                                linewidth=2))
        ax2.set_title("close-up", fontsize=9, color="black")
        ax2.axis("off")
    fig.suptitle(title, fontsize=12, color="black")
    fig.tight_layout()
    fig.savefig(out, facecolor="white")
    plt.close(fig)


def pick(blinks: list, n: int, seed: int = 1) -> list:
    """n blinks spread over the pulsers (most-blinking first) and over the day."""
    by = defaultdict(list)
    for b in blinks:
        by[b["name"]].append(b)
    names = sorted(by, key=lambda k: -len(by[k]))
    rnd = random.Random(seed)
    out = []
    while len(out) < n and any(by[k] for k in names):
        for k in names:
            if by[k] and len(out) < n:
                out.append(by[k].pop(rnd.randrange(len(by[k]))))
    return sorted(out, key=lambda b: b["t"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="2026-10-22")
    ap.add_argument("--n", default="PD2M1=20,PD1M1=5,PD4M1=5")
    ap.add_argument("--at", default="")    # CAM=HH:MM:SS — plain frames at a time
    args = ap.parse_args()

    cfg = json.loads((Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json")
                     .read_text(encoding="utf-8"))
    out = BASE / args.day / "sheets"
    out.mkdir(parents=True, exist_ok=True)
    written = []

    if args.n:
        with open(BASE / f"{args.day}.pkl", "rb") as f:
            dump = pickle.load(f)
        for item in args.n.split(","):
            cam, n = item.split("=")
            got = dump["cams"].get(cam, {})
            bl = got.get("program") or got.get("every") or []
            rois = {r["name"]: pm.RoiDefinition.from_dict(r) for r in cfg["cameras"][cam]}
            lister = Lister(cam)
            for b in pick(bl, int(n)):
                files = lister.around(b["t"])
                ts = [t for t, _p, _s in files]
                i = int(np.argmin(np.abs(np.asarray(ts, dtype=np.int64) - b["t"])))
                if abs(ts[i] - b["t"]) > 50_000_000 or i == 0 or i + 1 >= len(files):
                    print(f"  {cam} {b['name']} {hms(b['t'])}: frame not found, skipped")
                    continue
                frames = [("before", files[i - 1][0], files[i - 1][1]),
                          ("DARK (program)", files[i][0], files[i][1]),
                          ("after", files[i + 1][0], files[i + 1][1])]
                kind = "partial" if b["partial"] else "full"
                title = (f"{pm._cam_label(cam)} pulser {b['name']}  {args.day} "
                         f"{hms(b['t'])}  -  score {b['score']:.2f} "
                         f"(drop {(1 - b['score']) * 100:.0f} %, {kind})")
                name = f"{pm._cam_label(cam)}_{b['name']}_{hms(b['t']).replace(':', '')}.png"
                sheet(cam, rois[b["name"]], frames, title, out / name)
                written.append(out / name)
                print(f"  wrote {name}")

    for item in [x for x in args.at.split(",") if x]:
        cam, hhmmss = item.split("=")
        d = datetime.fromisoformat(f"{args.day}T{hhmmss}").replace(tzinfo=pm.TZ_PRAGUE)
        t = int(d.timestamp()) * pm._NS_PER_S
        files = Lister(cam).around(t)
        ts = np.asarray([f[0] for f in files], dtype=np.int64)
        i = int(np.argmin(np.abs(ts - t)))
        frames = [(f"frame {k + 1}", files[j][0], files[j][1])
                  for k, j in enumerate(range(max(0, i - 1), min(len(files), i + 2)))]
        roi = pm.RoiDefinition.from_dict(cfg["cameras"][cam][0])
        name = f"{pm._cam_label(cam)}_{args.day}_{hhmmss.replace(':', '')}_frames.png"
        sheet(cam, roi, frames, f"{pm._cam_label(cam)} {args.day} around {hhmmss}",
              out / name)
        written.append(out / name)
        print(f"  wrote {name}")
    print(f"{len(written)} sheet(s) in {out}")


if __name__ == "__main__":
    main()
