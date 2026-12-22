"""Synthetic big-window bench (12.2026): GUI-thread costs before vs after.

Builds N frames over 3 cameras in memory (no share, no files) and times:
  - building the frame list: old frozen dataclass with a Path vs the slots Item
  - one full garbage-collector pass with that list alive, and after gc.freeze()
  - merging the camera timelines: old sort-everything vs merge_cam_timelines
  - shot counting: old sort of (ts, cam) pairs vs build_shot_grouper
  - de-duplicating a refresh: old set of Paths vs new_items_not_known

Keep N modest (default 100k); 700k is the real window but needs ~2 GB.

  python testing/bench_bigwindow.py [N]
"""
import gc
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B


@dataclass(frozen=True)
class OldItem:
    path: Path
    ts_ns: int


def t(fn):
    t0 = time.perf_counter()
    r = fn()
    return (time.perf_counter() - t0) * 1000.0, r


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
    m = B.load_slider()
    cams = 3
    per = n // cams
    base = 1_765_000_000_000_000_000
    ts_lists = [[base + k * 300_000_000 + c * 1_000_000 for k in range(per)] for c in range(cams)]
    names = [[(f"\\\\share\\cam{c}\\2026-12-11\\10\\{ts}.png", ts) for ts in tl]
             for c, tl in enumerate(ts_lists)]
    rows = []

    gc.collect()
    ms_old, old_cams = t(lambda: [[OldItem(Path(p), ts) for p, ts in cam] for cam in names])
    gc_old, _ = t(lambda: gc.collect())
    del old_cams; gc.collect()
    ms_new, new_cams = t(lambda: [[m.Item(p, ts) for p, ts in cam] for cam in names])
    gc_new, _ = t(lambda: gc.collect())
    gc.freeze()
    gc_frz, _ = t(lambda: gc.collect())
    gc.unfreeze()
    rows.append(("build frame list", ms_old, ms_new))
    rows.append(("full GC pass (list alive)", gc_old, gc_new))
    rows.append(("full GC pass after freeze", gc_new, gc_frz))

    def old_merge():
        flat = [(it.ts_ns, ci, it) for ci, cam in enumerate(new_cams) for it in cam]
        flat.sort(key=lambda x: (x[0], x[1]))
        out, last = [], None
        for ts, _ci, it in flat:
            if ts != last:
                out.append(it); last = ts
        return out
    ms_a, a = t(old_merge)
    ms_b, (b, _ts) = t(lambda: m.merge_cam_timelines(new_cams))
    assert a == b
    rows.append(("merge camera timelines", ms_a, ms_b))

    def old_shots():
        g = m.ShotGrouper(m.shot_tolerance_ns(ts_lists))
        g.feed(sorted((ts, ci) for ci, arr in enumerate(ts_lists) for ts in arr))
        return g
    ms_a, ga = t(old_shots)
    ms_b, gb = t(lambda: m.build_shot_grouper(ts_lists))
    assert ga.n == gb.n and ga.shot_of_ts == gb.shot_of_ts
    rows.append(("shot counting (now off GUI thread)", ms_a, ms_b))

    known = new_cams[0]
    found = known + [m.Item(f"\\\\share\\cam0\\x\\{base - k}.png", base - k) for k in range(10)]
    def old_dedup():
        seen = {it.path for it in known}
        return [it for it in found if it.path not in seen]
    def new_dedup():
        return m.new_items_not_known(found, known)
    ms_a, ra = t(old_dedup)
    ms_b, rb = t(new_dedup)
    assert len(ra) == len(rb) == 10
    rows.append(("refresh de-duplicate (now off GUI thread)", ms_a, ms_b))

    print(f"\nN = {n} frames, {cams} cameras")
    print(f"{'step':44s} {'before ms':>10s} {'after ms':>10s}")
    for name, a, b in rows:
        print(f"{name:44s} {a:10.1f} {b:10.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
