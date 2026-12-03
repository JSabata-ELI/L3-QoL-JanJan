"""
bench_off_refs_energy.py — the arrays' output energy while the "one pulser off" reference
photos (Z:\\Diodes_references) were taken.

Step 1 (default): fetch HAPLS-ENER_IN_PD<k>M1_LT7_DIAG2:Energy for PD1/PD3/PD4 over the
photo sessions (1 Dec 10:10-11:15, 3 Dec 11:50-12:10, Prague time) into
testing/out/off_refs/energy.npz and draw one overview PNG per array with every folder's
photo time marked, so the shape of each "pulser off" episode can be seen.

Step 2 (--drops): per folder, the energy drop while its pulser was off (see `drops`).
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))

OUT = HERE / "out" / "off_refs"
REF_ROOT = Path(r"Z:\Diodes_references")
PRAGUE = ZoneInfo("Europe/Prague")
SESSIONS = [(datetime(2026, 12, 1, 10, 5), datetime(2026, 12, 1, 11, 20)),
            (datetime(2026, 12, 3, 11, 0), datetime(2026, 12, 3, 13, 30))]
CAMS = ("PD1M1", "PD2M1", "PD3M1", "PD4M1")


def ns(dt: datetime) -> int:
    return int(dt.replace(tzinfo=PRAGUE).timestamp() * 1e9)


def folder_times() -> list:
    """[(folder name, PC number, pulser, first photo time)] sorted by time."""
    out = []
    for d in REF_ROOT.iterdir():
        m = re.match(r"PC([1-4])([A-E][1-8])", d.name)
        if not d.is_dir() or not m:
            continue
        ts = []
        for f in d.glob("PD*M1_DF__*.png"):
            mm = re.search(r"(\d{4}-\d{2}-\d{2})__(\d{2}-\d{2}-\d{2})", f.name)
            if mm:
                ts.append(datetime.strptime(mm.group(1) + mm.group(2), "%Y-%m-%d%H-%M-%S"))
        if ts:
            out.append((d.name, int(m.group(1)), m.group(2), min(ts), max(ts)))
    return sorted(out, key=lambda r: r[3])


def fetch():
    import main as PM
    data = {}
    for cam in CAMS:
        ch = PM.ENERGY_CHANNEL.format(cam=cam)
        spans = [(ns(a), ns(b)) for a, b in SESSIONS]
        s = PM._cpva_samples_chunked(ch, spans, 900)
        arr = np.array(s, dtype=np.float64).reshape(-1, 2)
        data[cam] = arr
        print(cam, len(arr), "samples")
    for k in (1, 2, 3, 4):
        ch = PM.DUMPBUS_CHANNEL.format(k=k)
        spans = [(ns(a), ns(b)) for a, b in SESSIONS]
        try:
            s = PM._cpva_samples_chunked(ch, spans, 900)
        except Exception as e:
            print("dumpbus", k, e)
            s = []
        data[f"PC{k}"] = np.array(s, dtype=np.float64).reshape(-1, 2)
        print("PC", k, len(data[f"PC{k}"]), "samples")
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / "energy.npz", **data)


def overview():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    d = np.load(OUT / "energy.npz")
    ft = folder_times()
    for cam in ("PD1M1", "PD3M1", "PD4M1"):
        a = d[cam]
        if not len(a):
            continue
        for si, (s0, s1) in enumerate(SESSIONS):
            m = (a[:, 0] >= ns(s0)) & (a[:, 0] < ns(s1))
            if m.sum() < 10:
                continue
            t = [datetime.fromtimestamp(x / 1e9, PRAGUE).replace(tzinfo=None) for x in a[m, 0]]
            fig, ax = plt.subplots(figsize=(22, 6))
            ax.plot(t, a[m, 1], lw=0.6, color="#1f4e79")
            med = np.median(a[m, 1])
            ax.set_ylim(med * 0.85, med * 1.05)
            for name, k, pul, t0, t1 in ft:
                if s0 <= t0 < s1:
                    ax.axvline(t0, color="#c00000", lw=0.5)
                    ax.text(t0, med * 1.04, name[:6], rotation=90, fontsize=6,
                            va="top", ha="right")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
            ax.set_title(f"{cam} energy, session {si + 1}")
            fig.tight_layout()
            p = OUT / f"energy_{cam}_s{si + 1}.png"
            fig.savefig(p, dpi=110)
            plt.close(fig)
            print("written", p)


# Stretches with every pulser on (1 Dec, read off the overview plots): between the DA1 and
# DA2 rounds and after the DA3 round.
QUIET_1DEC = [(datetime(2026, 12, 1, 10, 32), datetime(2026, 12, 1, 10, 38)),
              (datetime(2026, 12, 1, 11, 12), datetime(2026, 12, 1, 11, 20))]


def _plateau(a: np.ndarray, t0: int, t1: int):
    """Values of the run of readings (no gap over 6 s, no near-zero reading) that overlaps
    or lies nearest to the photo span [t0, t1] — the array ran between two switch-overs
    with this one pulser off. None when no run lies within 15 s."""
    if not len(a):
        return None
    ok = a[:, 1] > 0.5 * np.nanmax(a[:, 1])
    runs, cur = [], []
    for i in range(len(a)):
        if ok[i] and cur and a[i, 0] - a[cur[-1], 0] <= 6e9:
            cur.append(i)
        else:
            if cur:
                runs.append(cur)
            cur = [i] if ok[i] else []
    if cur:
        runs.append(cur)
    best, best_d = None, None
    for r in runs:
        s, e = a[r[0], 0], a[r[-1], 0]
        dist = 0 if (s <= t1 and e >= t0) else min(abs(s - t1), abs(e - t0))
        if best_d is None or dist < best_d:
            best, best_d = r, dist
    if best is None or best_d > 15e9:
        return None
    return a[best, 1]


def drops() -> dict:
    """{folder: {cam: drop %}} — the median energy while the folder's photo was taken
    (from 12 s before its first photo to 4 s after its last) against the all-on level.

    All-on level: on 1 Dec the stretches in `QUIET_1DEC`; on 3 Dec there is none (and D3
    was dead anyway), so the level is the median of the five highest folder readings —
    pulsers whose loss the meter does not see — and DA4's drops are relative to that."""
    d = np.load(OUT / "energy.npz")
    by_folder = {}
    for name, k, pul, t0, t1 in folder_times_all():
        for cam in ("PD1M1", "PD3M1", "PD4M1"):
            v = _plateau(d[cam], ns(t0), ns(t1))
            if v is None:
                continue
            by_folder.setdefault(name, {})[cam] = (float(np.median(v)), int(len(v)), t0)
    base = {}
    for cam in ("PD1M1", "PD3M1", "PD4M1"):
        a = d[cam]
        m = np.zeros(len(a), bool)
        for q0, q1 in QUIET_1DEC:
            m |= (a[:, 0] >= ns(q0)) & (a[:, 0] < ns(q1))
        v = a[m, 1]
        v = v[v > 0.5 * np.median(v)] if len(v) else v
        base[(cam, 1)] = float(np.median(v)) if len(v) else float("nan")
        # 3 Dec: DA4 D3 was dead, so "D3 off" = every other pulser on.
        d3 = by_folder.get("PC4D3", {}).get(cam)
        base[(cam, 3)] = d3[0] if d3 else float("nan")
    print("all-on levels", base)
    out = {}
    for name, r in by_folder.items():
        for cam, (v, n, t0) in r.items():
            b = base[(cam, t0.day if t0.day == 3 else 1)]
            # A reading far below the all-on level is the array switched off / tripped
            # around the photo, not a pulser.
            if not np.isfinite(b) or v < 0.8 * b:
                continue
            out.setdefault(name, {})[cam] = round(100.0 * (v / b - 1.0), 2)
    return out


def folder_times_all() -> list:
    """`folder_times` with each folder's photo span on ONE day: PC4A1 holds a 1 Dec
    (diodes off) and a 3 Dec set — the later one is the reference."""
    out = []
    for d in REF_ROOT.iterdir():
        m = re.match(r"PC([1-4])([A-E][1-8])", d.name)
        if not d.is_dir() or not m:
            continue
        ts = []
        for f in d.glob("PD*M1_DF__*.png"):
            mm = re.search(r"(\d{4}-\d{2}-\d{2})__(\d{2}-\d{2}-\d{2})", f.name)
            if mm:
                ts.append(datetime.strptime(mm.group(1) + mm.group(2), "%Y-%m-%d%H-%M-%S"))
        if not ts:
            continue
        last_day = max(ts).date()
        ts = [t for t in ts if t.date() == last_day]
        out.append((d.name, int(m.group(1)), m.group(2), min(ts), max(ts)))
    return sorted(out, key=lambda r: r[3])


def print_drops(dr: dict):
    cols = "ABCDE"
    own = {1: "PD1M1", 3: "PD3M1", 4: "PD4M1"}
    for k, cam in own.items():
        print(f"\nDA{k} energy drop % (own meter {cam}) with the pulser off")
        print("       " + "      ".join(cols))
        for row in range(1, 9):
            cells = []
            for c in cols:
                v = dr.get(f"PC{k}{c}{row}", {}).get(cam)
                cells.append(f"{v:6.1f}" if v is not None else "   -  ")
            print(f"  {row}  " + " ".join(cells))
    for k, cam in ((2, "PD1M1"), (3, "PD4M1"), (4, "PD3M1")):
        vals = [r[cam] for n, r in dr.items() if n.startswith(f"PC{k}") and cam in r]
        if vals:
            print(f"\nopposite: PC{k} folders seen on {cam}: n={len(vals)} median "
                  f"{np.median(vals):.2f} % min {min(vals):.2f} max {max(vals):.2f}")


if __name__ == "__main__":
    if "--drops" in sys.argv:
        dr = drops()
        print_drops(dr)
        import json
        (OUT / "energy_drops.json").write_text(json.dumps(dr, indent=1), encoding="utf-8")
        sys.exit(0)
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--plot", action="store_true")
    a = ap.parse_args()
    if a.fetch or not (OUT / "energy.npz").exists():
        fetch()
    if a.plot:
        overview()
