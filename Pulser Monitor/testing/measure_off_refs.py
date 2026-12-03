"""
measure_off_refs.py — measure the "one pulser off" reference photos (Z:\\Diodes_references).

Each folder there is named after the pulser that was 100 % off while every other pulser ran
(PC1 = DA1, PC2 = DA2, PC3 = DA3, PC4 = DA4); it holds a frame of its own array's camera and
of the opposite one (DA1 <-> DA2, DA3 <-> DA4). This script measures every frame with the
program's own ROI boxes and contrast measure and derives, per pulser X:

  off[X]      the score X reads when X alone is off (its true zero)
  K[X -> Y]   how a lit pulser Y's score changes while X is off (neighbours, opposite array)

The score is the program's: contrast / same-session baseline, divided by the median of that
ratio over the pulsers well away from X (the program normalises every frame the same way).
The baseline of an array = per-pulser median over all its folders (each pulser is off in
only one of 40), so it is taken in the same session as the photos.

Usage (from the program folder):
    python testing/bench_off_refs_energy.py --drops # first: energy drops (optional)
    python testing/measure_off_refs.py              # measure, print, heat-map PNGs
    python testing/measure_off_refs.py --write      # ... and write off_levels.json
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
import pm_measure as M  # noqa: E402

REF_ROOT = Path(r"Z:\Diodes_references")
ROIS = Path(os.path.expandvars(r"%APPDATA%\PulserMonitor\rois.json"))
OUT_DIR = HERE / "out" / "off_refs"
JSON_OUT = APP / "off_levels.json"

ARRAY_CAMS = {1: ("PD1M1", "PD2M1"), 2: ("PD2M1", "PD1M1"),
              3: ("PD3M1", "PD4M1"), 4: ("PD4M1", "PD3M1")}
CAM_OF_ARRAY = {1: "PD1M1", 2: "PD2M1", 3: "PD3M1", 4: "PD4M1"}
PATTERN_MIN = 0.50
COLS = "ABCDE"

# Pulsers whose light is not trusted in a given folder (user, 3 Dec 2026): in
# "PC1B1 A1 partially down" switching B1 off took A1 half down too, so those folders count
# for B1 only.
FOLDER_ONLY_SELF = ("partially down",)
# Pulsers known dead while the photos were taken: DA4 D3 (user, 3 Dec 2026).
KNOWN_DEAD = {"PD4M1": ["D3"]}


def pos(name: str) -> tuple:
    return COLS.index(name[0]), int(name[1:]) - 1


def is_near(a: str, b: str, reach: int = 1) -> bool:
    (ca, ra), (cb, rb) = pos(a), pos(b)
    return max(abs(ca - cb), abs(ra - rb)) <= reach


def load_rois() -> dict:
    d = json.loads(ROIS.read_text(encoding="utf-8"))
    out = {}
    for cam, lst in d["cameras"].items():
        out[cam] = {"names": [r["name"] for r in lst],
                    "rects": [(int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"]))
                              for r in lst],
                    "ref": np.array([float(r.get("ref_contrast") or 0) for r in lst])}
    return out


def pattern_ok(con: np.ndarray, ref: np.ndarray) -> float:
    if np.std(con) <= 0 or np.std(ref) <= 0:
        return -1.0
    return float(np.corrcoef(con, ref)[0, 1])


def parse_folder(name: str):
    m = re.match(r"PC([1-4])([A-E][1-8])\b(.*)$", name)
    if not m:
        return None
    return int(m.group(1)), m.group(2), m.group(3).strip()


def frame_time(p: Path):
    m = re.search(r"(\d{4}-\d{2}-\d{2})__(\d{2}-\d{2}-\d{2})", p.name)
    if not m:
        return None
    return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H-%M-%S")


def measure_folder(folder: Path, rois: dict) -> dict:
    """{cam: {"con": mean contrasts, "n": frames used, "dropped": [names], "times": [...]}}"""
    res = {}
    for cam in ("PD1M1", "PD2M1", "PD3M1", "PD4M1"):
        files = sorted(folder.glob(f"{cam}_DF__*.png"))
        good, tiles, dropped, times = [], [], [], []
        for f in files:
            arr, _scale = M.read_gray(str(f))
            tc = [M.tile_floor_contrast(arr, *r) for r in rois[cam]["rects"]]
            con = np.array([t[2] for t in tc], dtype=np.float64)
            if pattern_ok(con, rois[cam]["ref"]) < PATTERN_MIN:
                dropped.append(f.name)
                continue
            good.append(con)
            # The tile's own pixels (75th percentile of the box) — what "how bright is it
            # there" means to a person looking at the picture.
            tiles.append(np.array([t[0] for t in tc], dtype=np.float64))
            times.append(frame_time(f))
        if good:
            res[cam] = {"con": np.mean(good, axis=0), "tile": np.mean(tiles, axis=0),
                        "n": len(good), "dropped": dropped, "times": times}
        elif dropped:
            res[cam] = {"con": None, "n": 0, "dropped": dropped, "times": []}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="write off_levels.json beside the program")
    args = ap.parse_args()

    rois = load_rois()
    folders = {}
    allnow = None
    for d in sorted(REF_ROOT.iterdir()):
        if not d.is_dir():
            continue
        if d.name == "all now":
            allnow = measure_folder(d, rois)
            continue
        p = parse_folder(d.name)
        if p is None:
            print("skip", d.name)
            continue
        folders[d.name] = (p, measure_folder(d, rois))
    print(f"{len(folders)} folders measured")

    # Baselines: per camera, per array session (which PC folders photographed it).
    base = {}
    for arr_k, (own, opp) in ARRAY_CAMS.items():
        pass
    sessions = {"PD1M1": (1, 2), "PD2M1": (1, 2), "PD3M1": (3, 4), "PD4M1": (3, 4)}
    # DA4 photos were taken on another day (3 Dec) than DA3's (1 Dec), so the DA3/DA4
    # cameras get one baseline per photo day.
    base_by = {}
    for name, ((k, pul, extra), res) in folders.items():
        for cam, r in res.items():
            if r["con"] is None:
                continue
            day = r["times"][0].date() if r["times"] and r["times"][0] else None
            base_by.setdefault((cam, day), []).append(r["con"])
    for key, lst in base_by.items():
        base[key] = np.median(np.array(lst), axis=0)
        print("baseline", key, len(lst), "frames")

    def ratios(cam, r):
        day = r["times"][0].date() if r["times"] and r["times"][0] else None
        b = base[(cam, day)]
        with np.errstate(divide="ignore", invalid="ignore"):
            return r["con"] / b

    off = {}          # cam -> pulser -> off score
    K = {}            # cam(X) -> X -> {cam(Y): {Y: k}}
    cam_level = {}    # cam(X) -> X -> {cam(Y): median raw ratio}
    meta = {}
    mismatch = []
    for name, ((k, pul, extra), res) in sorted(folders.items()):
        own = CAM_OF_ARRAY[k]
        only_self = any(s in extra for s in FOLDER_ONLY_SELF)
        if own not in res or res[own]["con"] is None:
            print("NO usable own frame:", name, res.get(own, {}).get("dropped"))
            continue
        for cam, r in res.items():
            # Only the array itself and its opposite one: the DA3/DA4 frames in a few PC1
            # folders were taken while those arrays were starting up.
            if r["con"] is None or cam not in ARRAY_CAMS[k]:
                continue
            names = rois[cam]["names"]
            q = ratios(cam, r)
            if cam == own:
                far = [i for i, n in enumerate(names) if not is_near(n, pul, 2)
                       and n not in KNOWN_DEAD.get(cam, [])]
            else:
                far = [i for i, n in enumerate(names) if n not in KNOWN_DEAD.get(cam, [])]
            med = float(np.nanmedian(q[far]))
            s = q / med
            if cam == own:
                i = names.index(pul)
                darkest = names[int(np.nanargmin(s))]
                if darkest != pul:
                    mismatch.append((name, pul, darkest, float(s[i]), float(np.nanmin(s))))
                prev = off.setdefault(cam, {}).get(pul)
                # A second folder of the same pulser: keep both, average below.
                off[cam].setdefault("_lists", {}).setdefault(pul, []).append(float(s[i]))
                meta.setdefault(cam, {}).setdefault(pul, []).append(
                    {"folder": name, "frames": r["n"],
                     "time": r["times"][0].isoformat() if r["times"][0] else None})
            if only_self and cam == own:
                continue
            if only_self:
                continue
            kk = K.setdefault(own, {}).setdefault(pul, {}).setdefault(cam, {})
            for j, n in enumerate(names):
                if cam == own and n == pul:
                    continue
                kk.setdefault(n, []).append(float(s[j]))
            cam_level.setdefault(own, {}).setdefault(pul, {})[cam] = med

    off_final = {cam: {p: float(np.mean(v)) for p, v in d["_lists"].items()}
                 for cam, d in off.items()}

    # The same in plain pixel brightness: the tile's pixels with the pulser off, against
    # the same tile with everything on (baseline per camera and photo day), divided by
    # the same ratio of the pulsers far from it (shot-to-shot brightness cancels).
    tile_by = {}
    for name, ((k, pul, extra), res) in folders.items():
        for cam, r in res.items():
            if r["con"] is not None and r["times"] and r["times"][0]:
                tile_by.setdefault((cam, r["times"][0].date()), []).append(r["tile"])
    tile_base = {kk: np.median(np.array(v), axis=0) for kk, v in tile_by.items()}
    pix_lists = {}
    for name, ((k, pul, extra), res) in folders.items():
        own = CAM_OF_ARRAY[k]
        r = res.get(own)
        if r is None or r["con"] is None:
            continue
        names = rois[own]["names"]
        q = r["tile"] / tile_base[(own, r["times"][0].date())]
        far = [i for i, n in enumerate(names) if not is_near(n, pul, 2)
               and n not in KNOWN_DEAD.get(own, [])]
        pix_lists.setdefault(own, {}).setdefault(pul, []).append(
            float(q[names.index(pul)] / np.nanmedian(q[far])))
    pix_final = {cam: {p: float(np.mean(v)) for p, v in d.items()}
                 for cam, d in pix_lists.items()}
    # DA4 D3: dead in all its photos — not measurable this way.
    for cam, dd in KNOWN_DEAD.items():
        for D in dd:
            pix_final.get(cam, {}).pop(D, None)
    K_final = {own: {X: {cam: {Y: float(np.mean(v)) for Y, v in ys.items()}
                         for cam, ys in cams.items()}
                     for X, cams in xs.items()}
               for own, xs in K.items()}

    # ── print ─────────────────────────────────────────────────────────────────────
    for cam in ("PD1M1", "PD2M1", "PD3M1", "PD4M1"):
        print(f"\n{cam} off level (score of the pulser alone off)")
        print("     " + "  ".join(f"  {c}  " for c in COLS))
        for row in range(1, 9):
            cells = []
            for c in COLS:
                v = off_final.get(cam, {}).get(f"{c}{row}")
                cells.append(f"{v:5.2f}" if v is not None else "  -  ")
            print(f"  {row}  " + "  ".join(cells))
    print("\nMismatches (darkest box is not the named pulser):")
    for m in mismatch:
        print("  ", m)

    # Neighbour summary: mean K over the 8 touching neighbours, and the opposite array.
    print("\nNeighbour effect (mean K of touching neighbours / min) and opposite-camera level")
    for own in ("PD1M1", "PD2M1", "PD3M1", "PD4M1"):
        for X in sorted(K_final.get(own, {}), key=lambda n: (n[1:], n[0])):
            ks = K_final[own][X].get(own, {})
            nb = [v for Y, v in ks.items() if is_near(X, Y, 1)]
            opp = [c for c in K_final[own][X] if c != own]
            ol = cam_level.get(own, {}).get(X, {})
            print(f"  {own} {X}: nb mean {np.mean(nb):.3f} min {np.min(nb):.3f}"
                  + "".join(f" | {c} min {min(K_final[own][X][c].values()):.3f}"
                            f" lvl {ol.get(c, float('nan')):.3f}" for c in opp))

    data = {"version": 1,
            "source": str(REF_ROOT),
            "made": datetime.now().isoformat(timespec="seconds"),
            "note": "off = score of the pulser alone off; K = score of a lit pulser while"
                    " the named pulser is off (1.0 = unaffected)",
            "known_dead_in_photos": KNOWN_DEAD,
            "off": off_final, "K": K_final, "meta": meta,
            "camera_level": cam_level,
            "mismatch": mismatch}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "measured.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    print("\nwritten", OUT_DIR / "measured.json")

    prog = program_levels(off_final, K_final, rois)
    for cam, d in pix_final.items():
        prog["cameras"][cam]["pixel_pct_when_off"] = {
            X: round(100.0 * v, 1) for X, v in sorted(d.items())}
    if args.write:
        JSON_OUT.write_text(json.dumps(prog, indent=1), encoding="utf-8")
        print("written", JSON_OUT)
    heatmaps(prog)


# ── what the program reads ──────────────────────────────────────────────────────────
# Light model (additive): a pulser's tile, in units of its all-lit contrast, holds its own
# light plus what its neighbours spill onto it. `off[X]` is that spill alone; neighbour D
# going out takes `w[D][X] = 1 − K[D→X]` away whether X is lit or not. So with the set S
# of pulsers out:   lit(X|S) = 1 − Σ w[D][X],   zero(X|S) = off[X] − Σ w[D][X].
# Only touching pulsers (one column/row away, diagonals too) with w ≥ W_MIN are kept;
# further away the measured K is noise around 1.
W_MIN = 0.02


def _offset_kernel(K_cam: dict) -> dict:
    """{(dc, dr): mean w} over every measured pulser of one camera — the stand-in for a
    pulser without photos of its own (DA4 D3)."""
    acc = {}
    for X, ys in K_cam.items():
        cx, rx = pos(X)
        for Y, k in ys.items():
            cy, ry = pos(Y)
            dc, dr = cy - cx, ry - rx
            if max(abs(dc), abs(dr)) == 1:
                acc.setdefault((dc, dr), []).append(1.0 - k)
    return {o: float(np.mean(v)) for o, v in acc.items()}


def program_levels(off_final: dict, K_final: dict, rois: dict) -> dict:
    cams = {}
    for cam in ("PD1M1", "PD2M1", "PD3M1", "PD4M1"):
        Kc = {X: v.get(cam, {}) for X, v in K_final.get(cam, {}).items()}
        kern = _offset_kernel(Kc)
        w = {}
        for X, ys in Kc.items():
            for Y, k in ys.items():
                if is_near(X, Y, 1) and 1.0 - k >= W_MIN:
                    w.setdefault(X, {})[Y] = round(1.0 - k, 3)
        off = {X: v for X, v in off_final.get(cam, {}).items()}
        for D in KNOWN_DEAD.get(cam, []):
            # Dead in every photo: its own zero comes from the February all-lit image
            # (`D3_OFF_FROM_FEB`), its effect on the neighbours from the camera's kernel,
            # and the neighbours' zeros — photographed with D3 already out — get its spill
            # back (`zero(X|{D3}) = off[X] − w[D3][X]`).
            cd, rd = pos(D)
            wd = {}
            for (dc, dr), v in kern.items():
                c, r = cd + dc, rd + dr
                if 0 <= c < 5 and 0 <= r < 8 and v >= W_MIN:
                    wd[f"{COLS[c]}{r + 1}"] = round(v, 3)
            w[D] = wd
            for X, v in wd.items():
                if X in off:
                    off[X] = off[X] + v
            if D in D3_OFF_FROM_FEB.get(cam, {}):
                off[D] = D3_OFF_FROM_FEB[cam][D]
            else:
                off.pop(D, None)
        cams[cam] = {"off": {X: round(float(v), 3) for X, v in sorted(off.items())},
                     "w": w}
    energy = {}
    ep = OUT_DIR / "energy_drops.json"
    if ep.exists():
        dr = json.loads(ep.read_text(encoding="utf-8"))
        # "PC1B1 A1 partially down" folders count for B1 here too: A1 alone takes ~0 %
        # of DA1's energy, so its half-down state does not move B1's figure. Two folders
        # of one pulser are averaged.
        for name, by_cam in dr.items():
            p = parse_folder(name)
            if p is None:
                continue
            cam = CAM_OF_ARRAY[p[0]]
            if cam in by_cam and p[1] not in KNOWN_DEAD.get(cam, []):
                energy.setdefault(cam, {}).setdefault(p[1], []).append(by_cam[cam])
    for cam, e in energy.items():
        cams[cam]["energy_drop_pct"] = {X: round(float(np.mean(v)), 2)
                                        for X, v in sorted(e.items())}
    return {"version": 1,
            "taken": "DA1-DA3 2026-12-01, DA4 2026-12-03",
            "source": str(REF_ROOT),
            "made": datetime.now().isoformat(timespec="seconds"),
            "model": "lit(X|S) = 1 - sum w[D][X]; zero(X|S) = off[X] - sum w[D][X]"
                     " (S = pulsers out, w only for touching pulsers)",
            "cameras": cams}


# DA4 D3 was dead in all its photos. Its zero is its reading on the 1 Dec "all now" frame
# (and on 3 Dec) against the February all-lit image, normalised like a score: 0.355 / 0.356.
D3_OFF_FROM_FEB = {"PD4M1": {"D3": 0.356}}


def heatmaps(prog: dict):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    labels = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
    for key, title, cmap, rng in (("off", "Zero of each pulser (score when it alone is off)",
                                   "viridis", (0.1, 0.8)),
                                  ("nb", "Strongest dimming of a neighbour when it is off (%)",
                                   "magma_r", (0, 20)),
                                  ("energy_drop_pct", "Array energy drop when it is off (%)",
                                   "magma", (-7, 0))):
        fig, axs = plt.subplots(1, 4, figsize=(13, 6.5))
        for ax, cam in zip(axs, ("PD1M1", "PD2M1", "PD3M1", "PD4M1")):
            c = prog["cameras"][cam]
            m = np.full((8, 5), np.nan)
            for ci, col in enumerate(COLS):
                for r in range(8):
                    X = f"{col}{r + 1}"
                    if key == "off":
                        v = c["off"].get(X)
                    elif key == "nb":
                        ws = c["w"].get(X, {})
                        v = 100 * max(ws.values()) if ws else 0.0
                    else:
                        v = c.get("energy_drop_pct", {}).get(X)
                    m[r, ci] = np.nan if v is None else v
            ax.imshow(m, cmap=cmap, vmin=rng[0], vmax=rng[1])
            for r in range(8):
                for ci in range(5):
                    if np.isfinite(m[r, ci]):
                        v = m[r, ci]
                        lum = (v - rng[0]) / (rng[1] - rng[0])
                        dark_bg = lum < 0.55 if cmap != "magma_r" else lum > 0.45
                        ax.text(ci, r, f"{v:.2f}" if key == "off" else f"{v:.1f}",
                                ha="center", va="center", fontsize=8,
                                color="white" if dark_bg else "black")
            ax.set_xticks(range(5), list(COLS))
            ax.set_yticks(range(8), [str(i) for i in range(1, 9)])
            ax.set_title(labels[cam])
        fig.suptitle(title)
        fig.tight_layout()
        p = OUT_DIR / f"heat_{key}.png"
        fig.savefig(p, dpi=110, facecolor="white")
        plt.close(fig)
        print("written", p)
    neighbour_map(prog)
    pixel_map(prog)


def pixel_map(prog: dict):
    """heat_pixels.png — how bright the place of a dead pulser still is, in % of its
    pixel brightness when it runs (the light there comes from its neighbours)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    labels = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
    fig, axs = plt.subplots(1, 4, figsize=(13, 6.5))
    lo, hi = 30, 80
    for ax, cam in zip(axs, ("PD1M1", "PD2M1", "PD3M1", "PD4M1")):
        d = prog["cameras"][cam].get("pixel_pct_when_off", {})
        m = np.full((8, 5), np.nan)
        for ci, col in enumerate(COLS):
            for r in range(8):
                v = d.get(f"{col}{r + 1}")
                m[r, ci] = np.nan if v is None else v
        # Same colours as heat_nb (magma_r: light = little, dark = much).
        ax.imshow(m, cmap="magma_r", vmin=lo, vmax=hi)
        for r in range(8):
            for ci in range(5):
                v = m[r, ci]
                if np.isfinite(v):
                    ax.text(ci, r, f"{v:.0f} %", ha="center", va="center", fontsize=9,
                            color="white" if (v - lo) / (hi - lo) > 0.45 else "black")
                else:
                    ax.text(ci, r, "dead\nalready", ha="center", va="center",
                            fontsize=7, color="black")
        ax.set_xticks(range(5), list(COLS))
        ax.set_yticks(range(8), [str(i) for i in range(1, 9)])
        ax.set_title(labels[cam])
    fig.suptitle("Pulser dead: how bright its place on the camera still is\n"
                 "(% of its pixel brightness when it runs — the light left comes from "
                 "its neighbours)")
    fig.tight_layout()
    p = OUT_DIR / "heat_pixels.png"
    fig.savefig(p, dpi=110, facecolor="white")
    plt.close(fig)
    print("written", p)


def neighbour_map(prog: dict):
    """heat_nb_dir.png — WHICH neighbour dims, and by how much. Every pulser is drawn as a
    3×3 block: the black centre is the pulser switched off (its name in it), the 8 squares
    around it are its neighbours in their real directions, coloured by how much each one's
    reading fell (%). Blank = under 2 % (noise) or no neighbour there (edge)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    labels = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
    cmap = plt.get_cmap("magma_r")
    vmax = 20.0
    fig, axs = plt.subplots(1, 4, figsize=(22, 10.2))
    for ax, cam in zip(axs, ("PD1M1", "PD2M1", "PD3M1", "PD4M1")):
        w = prog["cameras"][cam]["w"]
        for ci, col in enumerate(COLS):
            for r in range(8):
                X = f"{col}{r + 1}"
                x0, y0 = ci * 3.4, r * 3.4          # block origin (gap 0.4)
                for dc in (-1, 0, 1):
                    for dr in (-1, 0, 1):
                        cx, cy = x0 + 1 + dc, y0 + 1 + dr
                        if dc == 0 and dr == 0:
                            ax.add_patch(Rectangle((cx, cy), 1, 1, color="#202020"))
                            ax.text(cx + 0.5, cy + 0.5, X, ha="center", va="center",
                                    fontsize=9.5, color="white", weight="bold")
                            continue
                        nc, nr = ci + dc, r + dr
                        if not (0 <= nc < 5 and 0 <= nr < 8):
                            ax.add_patch(Rectangle((cx, cy), 1, 1, facecolor="white",
                                                   edgecolor="#e0e0e0", lw=0.4,
                                                   hatch="///"))
                            continue
                        Y = f"{COLS[nc]}{nr + 1}"
                        v = 100.0 * float((w.get(X) or {}).get(Y, 0.0))
                        if v <= 0:
                            ax.add_patch(Rectangle((cx, cy), 1, 1, facecolor="white",
                                                   edgecolor="#c8c8c8", lw=0.4))
                            continue
                        f = min(1.0, v / vmax)
                        ax.add_patch(Rectangle((cx, cy), 1, 1, facecolor=cmap(f),
                                               edgecolor="#c8c8c8", lw=0.4))
                        ax.text(cx + 0.5, cy + 0.5, f"{v:.0f}", ha="center",
                                va="center", fontsize=10,
                                color="white" if f > 0.45 else "black")
        ax.set_xlim(-0.2, 5 * 3.4)
        ax.set_ylim(8 * 3.4, -0.2)
        ax.set_aspect("equal")
        ax.set_xticks([ci * 3.4 + 1.5 for ci in range(5)], list(COLS), fontsize=12)
        ax.set_yticks([r * 3.4 + 1.5 for r in range(8)], [str(i) for i in range(1, 9)],
                      fontsize=12)
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(labels[cam], fontsize=15)
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(0, vmax))
    cb = fig.colorbar(sm, cax=fig.add_axes([0.3, 0.035, 0.4, 0.02]),
                      orientation="horizontal")
    cb.set_label("how much the neighbour's reading fell (%)  —  blank: under 2 %,"
                 "  hatched: edge of the array", fontsize=11)
    fig.subplots_adjust(left=0.03, right=0.99, top=0.92, bottom=0.13, wspace=0.08)
    fig.suptitle("Black square = the pulser switched off.  The 8 squares around it = its "
                 "neighbours, in their real directions (by pulser name).", fontsize=15,
                 y=0.985)
    p = OUT_DIR / "heat_nb_dir.png"
    fig.savefig(p, dpi=100, facecolor="white", bbox_inches="tight")
    plt.close(fig)
    print("written", p)


if __name__ == "__main__":
    main()
