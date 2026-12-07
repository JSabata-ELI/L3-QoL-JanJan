"""Does the fast reading miss blinks? One day read EVERY frame, compared pulser by pulser.

The Scan reads only part of the frames:
  * DA1 / DA3 / DA4 with a densely archived energy: the frames around energy dips
    (+-1.5 s) plus one every 5 s ("Read only around energy dips");
  * DA2: the frames around dips in the PNG file size plus one every 5 s;
  * the year's library (Jan-Sep) also came partly from older builds that kept only every
    other 0.2 Hz frame.

This script reads every frame at full power of the given days (the truth) and compares
three readings of the SAME day with the SAME analysis:
  1. every frame                      (truth)
  2. the fast reading a Scan did      (a subset of the same measured frames)
  3. what the data library holds      (what the year's numbers were made from)

The fast reading was removed from the program after 3 Dec 2026 (every frame is read
now). Its reading plan is taken from the last commit that still had it (FAST_COMMIT):
that main.py is extracted once with `git show` next to the reports and loaded only for
`plan_reading`. The analysis is always this build's.

For every array it lists the blinks the fast reading / the library missed or added (same
pulser within +-3 s counts as the same blink), the dead pulsers and the stops.

It is a HEAVY job: a 3.3 Hz day is up to ~110 000 frames per array read from the share.
It can be stopped with Ctrl+C at any time and started again: every measured frame is kept
in the program's measure cache, so a re-run continues where it stopped.

Nothing is written to the data library or the History (the script runs without a screen).
Reports go to %LOCALAPPDATA%\\PulserMonitor\\full_reading_check (local disk), plus each
array's every-frame measurements as .npz, so they never have to be read from the share
again.

    python testing/check_full_reading.py                         (04.08. and 13.03.)
    python testing/check_full_reading.py --days 2026-08-04
    python testing/check_full_reading.py --days 2026-08-04 --cams PD2M1 --workers 6
    python testing/check_full_reading.py --days 2026-08-04 --hours 10-12   (part of a day)
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Read the real library (read only — nothing here saves to it).
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

import numpy as np  # noqa: E402

import main as pm  # noqa: E402
import pm_measure  # noqa: E402

# The days picked on 3 Dec 2026, in this order:
#   04.08. 3.3 Hz, energy-guided reading; PTM1 33 dropouts / 1000 shots, Pulser 7.8
#   20.05. 3.3 Hz, PTM1 20, Pulser 7.7
#   13.03. 0.2 Hz, library holds only every other frame
#   22.10. DA2 by file size, the other arrays already read in full
# Plan of 3 Dec: the first two are enough (the others can be named with --days).
DEFAULT_DAYS = "2026-08-04,2026-03-13"
MATCH_S = 3.0
OUT_ROOT = Path(os.environ.get("LOCALAPPDATA", "C:/Temp")) / "PulserMonitor" / \
    "full_reading_check"
# The last commit whose main.py still had the energy / file-size guided reading.
FAST_COMMIT = "a58c4ec"


def fast_module():
    """main.py of FAST_COMMIT as a module (for its `plan_reading` and params only)."""
    import importlib.util
    import subprocess
    path = OUT_ROOT / f"_main_fast_reading_{FAST_COMMIT}.py"
    if not path.exists():
        repo = HERE.parent.parent
        text = subprocess.run(["git", "show", f"{FAST_COMMIT}:Pulser Monitor/main.py"],
                              cwd=str(repo), capture_output=True, check=True).stdout
        path.write_bytes(text)
    spec = importlib.util.spec_from_file_location("main_fast_reading", str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["main_fast_reading"] = mod
    spec.loader.exec_module(mod)
    return mod


class Log:
    def __init__(self, path: Path):
        self.f = open(path, "a", encoding="utf-8")

    def __call__(self, text: str = "") -> None:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")
        sys.stdout.flush()
        self.f.write(text + "\n")
        self.f.flush()


def hms(ns: int) -> str:
    return pm._ns_to_dt(int(ns)).strftime("%H:%M:%S")


def list_files(cam: str, start_ns: int, end_ns: int, active, say) -> tuple:
    """([(ts_ns, path)], {ts_ns: bytes}) — the program's own hour-folder listing."""
    got: list = []
    sizes: dict = {}
    sig = pm._FileScanSignals()
    sig.files_ready.connect(lambda files: got.extend(files))
    sig.sizes.connect(lambda sz: sizes.update(sz))
    sig.error.connect(lambda msg: say(f"    listing error: {msg}"))
    pm._FileScanWorker(sig, pm.IMAGES_ROOT_OPTIONS["Lab"], pm.CAMERAS[cam], start_ns,
                       end_ns, pm.MIN_IMAGE_BYTES, [0], 0, active).run()
    got.sort(key=lambda x: x[0])
    return got, sizes


def measure_all(cam: str, rois: list, files: list, workers: int, say) -> list:
    """SamplePoints of every file; cached frames are not read again, newly measured ones
    are put in the cache after every few thousand (so Ctrl+C loses little)."""
    rects = [(r.x, r.y, r.w, r.h) for r in rois]
    cache = pm_measure.MeasureCache(pm.CAMERAS[cam], rects)
    res: dict = {}
    todo = []
    for ts, p in files:
        hit = cache.get(ts)
        if hit is not None:
            res[ts] = (str(p), hit[0], hit[1], hit[2])
        else:
            todo.append((ts, str(p)))
    say(f"    {len(files)} frames: {len(res)} already measured (cache), "
        f"{len(todo)} to read from the share")
    if todo:
        t0 = time.time()
        chunk = 32
        jobs = [todo[i:i + chunk] for i in range(0, len(todo), chunk)]
        done = failed = 0
        last_flush = time.time()
        with pm_measure.light_workers(True):
            ex = ProcessPoolExecutor(max_workers=workers)
        try:
            with pm_measure.light_workers(True):
                futs = [ex.submit(pm_measure.measure_chunk, rects, j) for j in jobs]
            for fut in as_completed(futs):
                for ts, means, fm, con in fut.result():
                    done += 1
                    if means is None:
                        failed += 1
                        continue
                    res[ts] = (None, means, fm, con)
                    cache.put(ts, means, fm, con)
                if time.time() - last_flush > 60:
                    cache.flush()
                    last_flush = time.time()
                    el = time.time() - t0
                    rate = done / max(el, 1e-9)
                    say(f"    read {done} / {len(todo)} ({rate:.0f} frames/s, "
                        f"~{(len(todo) - done) / max(rate, 1e-9) / 60:.0f} min left)")
        finally:
            cache.flush()
            # Ctrl+C: end the workers now, not after the frames they still hold.
            pm._ScanWorker._kill_pool(ex)
        say(f"    read {done} frames in {(time.time() - t0) / 60:.1f} min"
            + (f"; {failed} could not be read" if failed else ""))
    paths = {ts: str(p) for ts, p in files}
    out = [pm.SamplePoint(ts, Path(paths[ts]), v[1], v[2], roi_contrasts=v[3])
           for ts, v in sorted(res.items())]
    return out


def analyse(rois, samples, params, gate, cp, low_all, lo, hi):
    excluded, notes, hpe_failed = gate
    return pm.analyze_camera(rois, samples, params, excluded=excluded, gate_notes=notes,
                             gate_hpe_failed=hpe_failed, power=cp, low_power=low_all,
                             gate_power_failed=cp is None, window_ns=(lo, hi))


def blinks_of(an, rois) -> list:
    """[(pulser, start_ns, min_score, dark_frames, partial)] sorted by time."""
    out = []
    for r, st in zip(rois, an.stats):
        for ev in st.events:
            if ev.is_blink:
                out.append((r.name, int(ev.start_ns), float(ev.min_score),
                            int(ev.dark_frames), bool(ev.partial)))
    return sorted(out, key=lambda b: b[1])


def match(truth: list, other: list) -> tuple:
    """(missed: in truth only, extra: in other only) — same pulser within MATCH_S."""
    tol = int(MATCH_S * pm._NS_PER_S)
    used = set()
    by_p: dict = {}
    for i, b in enumerate(other):
        by_p.setdefault(b[0], []).append(i)
    missed = []
    for b in truth:
        best = None
        for i in by_p.get(b[0], []):
            if i in used:
                continue
            d = abs(other[i][1] - b[1])
            if d <= tol and (best is None or d < best[0]):
                best = (d, i)
        if best is None:
            missed.append(b)
        else:
            used.add(best[1])
    extra = [b for i, b in enumerate(other) if i not in used]
    return missed, extra


def dead_of(an) -> list:
    return sorted(pm._dead_label(s) for s in an.stats if s.is_dead)


def stops_of(an) -> list:
    return [(t.start_ns, t.kind, [n for n, _k in t.caused_by]) for t in an.trips]


def describe(label, an, rois, n_frames, say) -> list:
    bl = blinks_of(an, rois)
    shots = sum(b[3] for b in bl)
    say(f"    {label:<14} {n_frames:>7} frames  {len(bl):>5} blinks "
        f"({sum(b[4] for b in bl)} partial), {shots} dark frames; "
        f"{len(an.trips)} stops; dead {dead_of(an) or '-'}")
    return bl


def compare(name, truth, other, an_t, an_o, say) -> dict:
    missed, extra = match(truth, other)
    say(f"    {name}: missed {len(missed)} of {len(truth)} blinks, "
        f"{len(extra)} not in the every-frame reading")
    for b in missed[:40]:
        say(f"        missed {b[0]:<4} {hms(b[1])} score {b[2]:.2f} "
            f"dark {b[3]} frame(s){' partial' if b[4] else ''}")
    if len(missed) > 40:
        say(f"        ... and {len(missed) - 40} more")
    for b in extra[:20]:
        say(f"        extra  {b[0]:<4} {hms(b[1])} score {b[2]:.2f} dark {b[3]} frame(s)")
    if dead_of(an_t) != dead_of(an_o):
        say(f"        DEAD PULSERS DIFFER: every frame {dead_of(an_t)}, {name} {dead_of(an_o)}")
    st, so = stops_of(an_t), stops_of(an_o)
    if [(k, c) for _t, k, c in st] != [(k, c) for _t, k, c in so]:
        say(f"        STOPS DIFFER: every frame "
            f"{[(hms(t), k, c) for t, k, c in st]}")
        say(f"                      {name} {[(hms(t), k, c) for t, k, c in so]}")
    per_p: dict = {}
    for b in missed:
        per_p[b[0]] = per_p.get(b[0], 0) + 1
    if per_p:
        say("        missed per pulser: " + ", ".join(
            f"{p} {n}" for p, n in sorted(per_p.items(), key=lambda x: -x[1])))
    return dict(missed=len(missed), extra=len(extra),
                dead_same=dead_of(an_t) == dead_of(an_o),
                stops_same=[(k, c) for _t, k, c in st] == [(k, c) for _t, k, c in so])


def energy_backing(truth, fast, cp, say) -> None:
    """Are the blinks only the every-frame reading found real? Where the array's energy is
    archived densely, count how many of them have an energy dip within +-1.5 s — a 1-frame
    blink with no dip at all may be camera noise that more frames gave more chances to."""
    if cp is None or not cp.has_energy:
        say("    energy backing: this array's energy is not archived densely enough")
        return
    missed, _extra = match(truth, fast)
    win = int(1.5 * pm._NS_PER_S)
    dips = [(a - win, b + win) for a, b, _d in (cp.dips or [])]

    def backed(t):
        return any(a <= t <= b for a, b in dips)

    for label, bl in (("all every-frame blinks", truth), ("only every-frame", missed)):
        one = [b for b in bl if b[3] <= 1]
        say(f"    energy backing, {label}: {sum(backed(b[1]) for b in bl)} of {len(bl)} "
            f"with an energy dip; 1-frame ones: {sum(backed(b[1]) for b in one)} of "
            f"{len(one)}")


def library_day(cam, lo, hi):
    lib = pm._library()
    res = lib.load_range([cam], lo, hi)
    c = res["cams"].get(cam)
    if c is None or not len(c["frames"]["ts"]):
        return None
    info, note = pm._power_from_head(res["head"] or {}, lo, hi, res["covered"])
    head = res["head"] or {}
    active = pm._merge_spans(head.get("active", [])) or [(lo, hi)]
    excluded = pm._SpanSet(pm._invert_spans(active, lo, hi))
    cp = info.cams.get(cam) if info is not None and not info.failed else None
    cp = None if cp is None or cp.failed else cp
    return dict(frames=c["frames"], rois=c["rois"], cp=cp,
                low_all=info.low_all if info is not None else None,
                gate=(excluded, list(head.get("gate_notes", [])),
                      bool(head.get("gate_hpe_failed", False))))


def main():
    global OUT_ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", default=DEFAULT_DAYS)
    ap.add_argument("--cams", default="PD1M1,PD2M1,PD3M1,PD4M1")
    # Half the cores by default: the PC stays usable. The program's Scan uses all but one.
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--hours", default="0-24")
    ap.add_argument("--out", default=str(OUT_ROOT))
    # Another measure cache (a test of the reading itself, nothing cached yet).
    ap.add_argument("--cache-dir", default="")
    args = ap.parse_args()
    if args.cache_dir:
        pm_measure.CACHE_DIR = Path(args.cache_dir)

    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    OUT_ROOT = Path(args.out)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    say = Log(OUT_ROOT / "report.txt")
    cfg = json.loads((Path(os.environ["APPDATA"]) / "PulserMonitor" / "rois.json")
                     .read_text(encoding="utf-8"))
    summary_path = OUT_ROOT / "summary.csv"
    if not summary_path.exists():
        summary_path.write_text(
            "day,array,frames_every,frames_fast,frames_library,blinks_every,"
            "fast_missed,fast_extra,fast_dead_same,fast_stops_same,"
            "library_missed,library_extra,library_dead_same,library_stops_same\n",
            encoding="utf-8")

    say(f"fast reading plan from commit {FAST_COMMIT}")
    fm = fast_module()
    tz = pm.TZ_PRAGUE
    h0, h1 = (int(x) for x in args.hours.split("-"))
    t_all = time.time()
    for day in [d.strip() for d in args.days.split(",") if d.strip()]:
        d = datetime.fromisoformat(day)
        lo = int(datetime(d.year, d.month, d.day, h0, tzinfo=tz).timestamp()) * pm._NS_PER_S
        hi = (int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()) + h1 * 3600 - 1) \
            * pm._NS_PER_S
        say(f"\n######## {day} (hours {args.hours}) — started {datetime.now():%d.%m. %H:%M}")
        # The analysis: this build's (every frame). The plans: FAST_COMMIT's.
        every = pm.AnalysisParams(gate_hours=True, gate_high_power=True,
                                  gate_full_power=True)
        fast = every
        p_fast = fm.AnalysisParams(gate_hours=True, gate_high_power=True,
                                   gate_full_power=True)       # what a Scan did
        p_all = fm.AnalysisParams(gate_hours=True, gate_high_power=True,
                                  gate_full_power=True, energy_guided=False,
                                  size_guided=False)
        active, excluded, notes, hpe_failed = pm.active_spans(lo, hi)
        gate = (excluded, notes, hpe_failed)
        power = pm.full_power_info(lo, hi, every, active)
        for n in power.notes:
            say(f"  {n}")
        for cam in [c.strip() for c in args.cams.split(",") if c.strip()]:
            lab = pm._cam_label(cam)
            say(f"\n  === {lab} {day}")
            lib = library_day(cam, lo, hi)
            # Measure with the library's boxes when it holds the day: then only the
            # reading differs between the three.
            roi_dicts = lib["rois"] if lib is not None else cfg["cameras"][cam]
            rois = [pm.RoiDefinition.from_dict(r) for r in roi_dicts]
            cp = power.cams.get(cam)
            cp = None if cp is None or cp.failed else cp
            files, sizes = list_files(cam, lo, hi, active, say)
            if not files:
                say("    no frames listed — skipped")
                continue
            kept_all, note_all = fm.plan_reading(files, cp, p_all)
            kept_fast, note_fast = fm.plan_reading(files, cp, p_fast, sizes)
            say(f"    every frame: {note_all}")
            say(f"    fast:        {note_fast}")
            samples = measure_all(cam, rois, kept_all, args.workers, say)
            np.savez_compressed(OUT_ROOT / f"{day}_{cam}_every_frame.npz",
                                **pm._frames_from_samples(samples, len(rois)))
            an_t = analyse(rois, samples, every, gate, cp, power.low_all, lo, hi)
            fast_ts = {t for t, _p in kept_fast}
            s_fast = [s for s in samples if s.ts_ns in fast_ts]
            an_f = analyse(rois, s_fast, fast, gate, cp, power.low_all, lo, hi)
            truth = describe("every frame", an_t, rois, len(samples), say)
            b_fast = describe("fast", an_f, rois, len(s_fast), say)
            r_fast = compare("fast", truth, b_fast, an_t, an_f, say)
            energy_backing(truth, b_fast, cp, say)
            r_lib = dict(missed="", extra="", dead_same="", stops_same="")
            n_lib = ""
            if lib is not None:
                s_lib = pm._samples_from_frames(lib["frames"])
                n_lib = len(s_lib)
                an_l = analyse(rois, s_lib, fast, lib["gate"], lib["cp"], lib["low_all"],
                               lo, hi)
                b_lib = describe("library", an_l, rois, n_lib, say)
                r_lib = compare("library", truth, b_lib, an_t, an_l, say)
            else:
                say("    library: this day is not held")
            with open(summary_path, "a", encoding="utf-8") as f:
                f.write(",".join(str(x) for x in (
                    day, lab, len(samples), len(s_fast), n_lib, len(truth),
                    r_fast["missed"], r_fast["extra"], r_fast["dead_same"],
                    r_fast["stops_same"], r_lib["missed"], r_lib["extra"],
                    r_lib["dead_same"], r_lib["stops_same"])) + "\n")
            samples = s_fast = an_t = an_f = None
    say(f"\nall done in {(time.time() - t_all) / 60:.0f} min -> {OUT_ROOT}")


if __name__ == "__main__":
    main()
