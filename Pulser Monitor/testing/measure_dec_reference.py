"""
measure_dec_reference.py — the all-lit reference levels of December 2026, for frames from
1 Dec 2026 on (`reference_epochs.json`; the February reference stays for everything before).

Each pulser's all-lit contrast (and brightness, for pulsers whose box is read by brightness)
= median, over the photos in Z:\\Diodes_references of its own
array's session (DA1/DA2 1 Dec, DA3 1 Dec, DA4 3 Dec), of the frames in which neither it nor
a touching neighbour was off. Measured exactly as a scan measures (`pm_measure.measure_image`,
0..1 scale) with the program's boxes. A pulser dark in every photo (DA4 D3) gets no December
value; the program keeps its February one, scaled by the camera's overall change.

Check printed first: the same function on the bundled February all-good images must give
the `ref_contrast` stored in rois.json (else the two references are not comparable).

Usage (from the program folder):
    python testing/measure_dec_reference.py            # measure and print
    python testing/measure_dec_reference.py --write    # ... and write reference_epochs.json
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
OUT = APP / "reference_epochs.json"
CAM_OF_ARRAY = {1: "PD1M1", 2: "PD2M1", 3: "PD3M1", 4: "PD4M1"}
LABEL = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}
KNOWN_DEAD = {"PD4M1": ["D3"]}
EPOCH_FROM = "2026-12-01"
PATTERN_MIN = 0.5
DIM_BELOW = 0.80     # December/February under 0.80 of the camera's median change = dimmer
OFF_LEVELS = APP / "off_levels.json"
LIT_ZERO_MAX = 0.90  # its own off photo read below this of its lit level = it was lit
COLS = "ABCDE"


def near(a: str, b: str) -> bool:
    return (max(abs(COLS.index(a[0]) - COLS.index(b[0])), abs(int(a[1:]) - int(b[1:])))
            <= 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    rois = json.loads(ROIS.read_text(encoding="utf-8"))["cameras"]

    out = {}
    for cam, lst in rois.items():
        names = [r["name"] for r in lst]
        rects = [(int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"])) for r in lst]
        feb_ref = np.array([float(r.get("ref_contrast") or 0) for r in lst])
        feb_bri = np.array([float(r.get("ref_brightness") or 0) for r in lst])
        # Check: February image measured now vs rois.json.
        ag = sorted(APP.glob(f"C03-*-{cam}DF-*allgood.png"))
        bri_now, feb_now, _f = M.measure_image(str(ag[0]), rects)
        dev = np.abs(np.array(feb_now) / feb_ref - 1)
        print(f"{LABEL[cam]}: February image re-measured vs rois.json: max deviation "
              f"{dev.max():.1%}")
        ok_b = feb_bri > 0
        if ok_b.any():
            dev_b = np.abs(np.array(bri_now)[ok_b] / feb_bri[ok_b] - 1)
            print(f"   brightness: max deviation {dev_b.max():.1%}")

        k = [a for a, c in CAM_OF_ARRAY.items() if c == cam][0]
        per = {n: [] for n in names}
        per_b = {n: [] for n in names}
        n_frames = 0
        for d in sorted(REF_ROOT.iterdir()):
            m = re.match(r"PC([1-4])([A-E][1-8])", d.name)
            if not d.is_dir() or not m or int(m.group(1)) != k:
                continue
            off = m.group(2)
            only_self = "partially down" in d.name
            for f in d.glob(f"{cam}_DF__*.png"):
                bri, con, _f = M.measure_image(str(f), rects)
                con = np.array(con, np.float64)
                if np.corrcoef(con, feb_ref)[0, 1] < PATTERN_MIN:
                    continue
                n_frames += 1
                for j, n in enumerate(names):
                    if near(n, off) or (only_self and near(n, "A1")):
                        continue
                    per[n].append(con[j])
                    per_b[n].append(float(bri[j]))
        dec = {}
        dec_b = {}
        for j, n in enumerate(names):
            if n in KNOWN_DEAD.get(cam, []) or not per[n]:
                continue
            dec[n] = float(np.median(per[n]))
            # rois.json's ref_brightness is taken another way than measure_image's mean
            # (8 Dec 2026: up to 24 % apart on the same February image) — so December is
            # put in rois.json's units: December × (rois.json / February measured here).
            # The program's factor rois.json / this is then February / December measured
            # the same way.
            if feb_bri[j] > 0 and bri_now[j] > 0:
                dec_b[n] = float(np.median(per_b[n])) * float(feb_bri[j]) / float(bri_now[j])
        ratio = np.array([dec[n] / feb_ref[j] for j, n in enumerate(names) if n in dec])
        rel = ratio / np.median(ratio)
        odd = [(n, round(float(r), 3)) for n, r in zip([n for n in names if n in dec], rel)
               if abs(r - 1) > 0.10]
        if odd:
            print(f"   more than 10 % off the camera's median change: {odd}")
        # Dimmer than the camera's median change is NOT "not lit" (10 Dec 2026: DA1 A1,
        # DA2 A5 and B7 read 59-69 % of February in December, were lit — repaired or
        # weaker — and were left out, so the program judged them on February and kept them
        # dead for days). Proof of lit is its own off photo: switched off, its reading fell
        # (off_levels.json zero clearly under 1). Only a pulser with no such drop is left out.
        zeros = ((json.loads(OFF_LEVELS.read_text(encoding="utf-8")).get("cameras") or {})
                 .get(cam, {}).get("off") or {}) if OFF_LEVELS.is_file() else {}
        dim = [n for n, r in zip([n for n in names if n in dec], rel) if r < DIM_BELOW]
        if dim:
            print(f"   dimmer than the camera (kept when its off photo shows a drop): {dim}")
        gone = [n for n in dim if not (zeros.get(n) is not None and zeros[n] < LIT_ZERO_MAX)]
        for n in gone:
            dec.pop(n)
            dec_b.pop(n, None)
        if gone:
            print(f"   left out (no drop when switched off — not lit in the photos): {gone}")
        ratio = np.array([dec[n] / feb_ref[j] for j, n in enumerate(names) if n in dec])
        print(f"   {n_frames} photos; December / February per pulser: median "
              f"{np.median(ratio):.3f}, range {ratio.min():.3f}–{ratio.max():.3f}; "
              f"no December value: {[n for n in names if n not in dec]}")
        out[cam] = dict(ref_contrast=dec, ref_brightness=dec_b, rects={n: list(r) for n, r in zip(names, rects)},
                        photos=n_frames)

    data = {"version": 1,
            "note": "All-lit reference levels by period. A frame from 'from' on is scaled "
                    "to the February reference (rois.json ref_contrast / ref_brightness) "
                    "by feb / this, per pulser; pulsers without a value use the camera's "
                    "median factor. Applied only where the box (rects) is unchanged.",
            "made": datetime.now().isoformat(timespec="seconds"),
            "epochs": [{"from": EPOCH_FROM,
                        "source": f"{REF_ROOT} (DA1-DA3 2026-12-01, DA4 2026-12-03)",
                        "cameras": out}]}
    if args.write:
        OUT.write_text(json.dumps(data, indent=1), encoding="utf-8")
        print("written", OUT)


if __name__ == "__main__":
    main()
