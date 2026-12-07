"""PTM1 against the blinks of the every-frame reading saved by check_full_reading.py.

For each day: the same analysis as "Show from library", once on the library's frames and
once on every frame (`<day>_<cam>_every_frame.npz`), then `_ptm1_job` on both. Answers:
- do the blinks only the every-frame reading finds dip PTM1 (real) or not (noise)?
- how many PTM1 dips stay unexplained once every frame is read?

    python testing/probe_every_frame_ptm1.py 2026-08-04 2026-03-13
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import main as pm  # noqa: E402
import pm_ptm1  # noqa: E402
from probe_ptm1_day import analyse_day  # noqa: E402

EVERY_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "full_reading_check"


def analyse_every(day: str, lib_an: dict, lo: int, hi: int) -> dict:
    """The library day's analysis inputs, with every frame in place of the library's."""
    lib = pm._library()
    res = lib.load_range(list(pm.CAMERAS), lo, hi)
    head = res["head"] or {}
    info, _n = pm._power_from_head(head, lo, hi, res["covered"])
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = pm._SpanSet(pm._invert_spans(active, lo, hi))
    out = {}
    for cam, c in res["cams"].items():
        p = EVERY_DIR / f"{day}_{cam}_every_frame.npz"
        if not p.exists():
            continue
        with np.load(p, allow_pickle=False) as z:
            fr = {k: z[k] for k in z.files}
        rois = [pm.RoiDefinition.from_dict(r) for r in c["rois"]]
        cp = info.cams.get(cam) if info is not None and not info.failed else None
        cp = None if cp is None or cp.failed else cp
        a = pm.analyze_camera(rois, pm._samples_from_frames(fr), pm.AnalysisParams(),
                              power=cp, excluded=excluded, gate_notes=["x"],
                              low_power=info.low_all if info is not None else None,
                              window_ns=(lo, hi), gate_power_failed=cp is None)
        pm._apply_out_levels(cam, a)
        out[cam] = a
    return out


def blinks(an: dict) -> dict:
    """{(cam, pulser): [event, ...]}"""
    out = {}
    for cam, a in an.items():
        for st in a.stats:
            for ev in st.events:
                if ev.is_blink:
                    out.setdefault((cam, st.name), []).append(ev)
    return out


def look_at(an: dict, res: dict, dips: list) -> None:
    """Per array, around each unexplained dip: the darkest pulser on the frames within
    ±0.6 s of the shot, and whether those frames were judged at all (full power, not
    warming, not gated). Deep dips first, then a sample of the shallow ones."""
    off = {}
    for d in res.get("days", {}).values():
        off.update(d.get("offsets", {}))
    deep = [u for u in dips if u[1] <= -5][:6]
    shallow = [u for u in dips if u[1] > -2][::max(1, len([u for u in dips
                                                           if u[1] > -2]) // 6)][:6]
    judged_n = {"all judged": 0, "some not judged": 0}
    for u in dips:
        ok = True
        for cam, a in an.items():
            t = np.asarray(a.times_ns, np.int64)
            o = off.get(cam, 0)
            k = np.nonzero(np.abs(t - (u[0] + o)) <= 0.6 * pm._NS_PER_S)[0]
            if k.size and not all(a.frame_judge[i] for i in k.tolist()):
                ok = False
        judged_n["all judged" if ok else "some not judged"] += 1
    print("    frames on those shots: " + ", ".join(f"{k} {v}" for k, v in judged_n.items()))
    for title, group in (("deep", deep), ("shallow", shallow)):
        for u in group:
            parts = []
            for cam, a in an.items():
                t = np.asarray(a.times_ns, np.int64)
                o = off.get(cam, 0)
                k = np.nonzero(np.abs(t - (u[0] + o)) <= 0.6 * pm._NS_PER_S)[0]
                if not k.size or a.score_matrix is None:
                    parts.append(f"{pm._cam_label(cam)} -")
                    continue
                sm = np.array(a.score_matrix[k], float)
                dead = [i for i, s in enumerate(a.stats) if s.is_dead]
                sm[:, dead] = np.nan          # dead pulsers are dark all day
                j =np.unravel_index(int(np.nanargmin(sm)), sm.shape)
                name = a.stats[j[1]].name
                judged = all(a.frame_judge[i] for i in k.tolist())
                lvl = (f" lvl {np.nanmin([a.array_level[i] for i in k.tolist()]):.2f}"
                       if a.array_level else "")
                parts.append(f"{pm._cam_label(cam)} {name} {float(sm[j]):.2f}"
                             f"{'' if judged else ' NOT JUDGED'}{lvl}")
            print(f"    {title} {pm._fmt_ms(u[0])} {u[1]:+.1f} %: " + "; ".join(parts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("days", nargs="+")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")
    cache =Path(tempfile.mkdtemp(prefix="pm_ptm1_"))
    for day in args.days:
        lib_an, lo, hi = analyse_day(day)
        ev_an = analyse_every(day, lib_an, lo, hi)
        if not ev_an:
            print(f"\n== {day}: no every-frame files")
            continue
        for label, an in (("library", lib_an), ("every frame", ev_an)):
            print(f"\n== {day} {label}: " + ", ".join(
                f"{pm._cam_label(c)} {len(a.times_ns)} frames" for c, a in an.items()))
            res = pm._ptm1_job(an, lo, hi, cache)
            for line in res["lines"]:
                print("  " + line)
            judged = max(pm._frames_read(a, lo, hi) for a in an.values())
            dark = pm._dark_shots_together(list(an.items()), lo, hi)
            print(f"  pulser dark shots, all arrays together: {dark} of {judged} judged "
                  f"frames ({1000 * dark / max(1, judged):.1f} per 1000)")
            if label == "every frame":
                read_all = [u for u in res["unexplained"] if not u[3]]
                d = np.asarray([u[1] for u in read_all], float)
                if d.size:
                    print(f"  dips with every array read and no blink: {d.size}; depth "
                          f"1-2 %: {int(((d > -2)).sum())}, 2-5 %: "
                          f"{int(((d <= -2) & (d > -5)).sum())}, 5 % or more: "
                          f"{int((d <= -5).sum())}")
                    per_h = {}
                    for u in read_all:
                        h = pm._fmt_ms(u[0])[11:13]
                        per_h[h] = per_h.get(h, 0) + 1
                    print("    per hour: " + ", ".join(f"{h}h {n}" for h, n in
                                                       sorted(per_h.items())))
                    # Runs: dips closer than 10 s to the previous one belong together.
                    ts = np.sort(np.asarray([u[0] for u in read_all], np.int64))
                    runs = 1 + int((np.diff(ts) > 10 * pm._NS_PER_S).sum())
                    print(f"    in {runs} separate run(s) (dips <10 s apart joined)")
                    look_at(an, res, read_all)
                chk ={id(ev): c for ev, c in res["checks"]}
                lib_b = blinks(lib_an)
                tol = 2 * pm._NS_PER_S
                new = []
                for key, evs in blinks(an).items():
                    old = [e.start_ns for e in lib_b.get(key, [])]
                    for e in evs:
                        if not any(abs(e.start_ns - t) <= tol for t in old):
                            new.append((e.start_ns, key, e))
                print(f"  blinks only in the every-frame reading: {len(new)}")
                tally = {}
                for t, (cam, name), e in sorted(new, key=lambda x: x[0]):
                    c = chk.get(id(e))
                    txt = c.text() if c is not None else "PTM1: not checked"
                    st = c.status if c is not None else "?"
                    tally[st] = tally.get(st, 0) + 1
                    print(f"    {pm._fmt_ms(t)} {pm._cam_label(cam)} {name:<3} "
                          f"score {e.min_score:.2f} {pm._event_kind_str(e):<26} {txt}")
                print("  their PTM1: " + ", ".join(f"{k} {v}" for k, v in tally.items()))


if __name__ == "__main__":
    main()
