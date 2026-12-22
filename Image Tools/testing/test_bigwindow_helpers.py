"""Big-window speed-ups (12.2026): the pure helpers must give the same answers as before.

Covers, without opening any window:
  - Item: equality / hash case-blind on the path, pickles, stays immutable
  - filter_items_to_windows
  - new_items_not_known: a frame written late into an OLDER hour is still new
  - merge_sorted_items: append keeps indices, out-of-order goes in at the right place
  - merge_cam_timelines and build_shot_grouper equal the old sort-everything results
  - PixCache native-size cap
  - _dir_list_put item cap
  - _cam_drop_queued_reads keeps the slots of reads already running
  - fr/s playback speeds step at most ONE frame per tick, % speeds are unchanged
  - playback keeps wall-clock pace (late ticks skip ahead, stalls are capped)
  - Square "Cal" box detection on awkward frames, no box without a beam

  python testing/test_bigwindow_helpers.py
"""
import os
import pickle
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B

FAILS = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILS.append(what)


def _items(m, cam, ts_list, root="Z:\\cam"):
    return [m.Item(f"{root}{cam}\\{ts}.png", ts) for ts in ts_list]


def test_item(m):
    a = m.Item("Z:\\Cam\\A.png", 5)
    b = m.Item(Path("z:\\cam\\a.png"), 5)
    c = m.Item("Z:\\Cam\\A.png", 6)
    check(a == b and hash(a) == hash(b), "Item equal + same hash ignoring case")
    check(a != c, "Item differs on ts")
    check(a.name == "A.png" and a.path.name == "A.png", "Item.name / Item.path")
    check(pickle.loads(pickle.dumps(a)) == a, "Item pickles")
    try:
        a.ts_ns = 7
        check(False, "Item immutable")
    except AttributeError:
        check(True, "Item immutable")


def test_filter(m):
    its = _items(m, 0, range(0, 100))
    out = m.filter_items_to_windows(its, [(10, 20), (50, 52)])
    check([i.ts_ns for i in out] == list(range(10, 20)) + [50, 51], "filter two windows")
    check(m.filter_items_to_windows(its, None) is its, "no windows = everything")


def test_new_and_merge(m):
    known = _items(m, 0, [10, 20, 30, 40])
    found = _items(m, 0, [10, 15, 20, 30, 40, 50])   # 15 = late frame in an older hour
    new = m.new_items_not_known(found, known)
    check([i.ts_ns for i in new] == [15, 50], "late frame in older hour is still new")
    merged, app = m.merge_sorted_items(known, new)
    check(not app and [i.ts_ns for i in merged] == [10, 15, 20, 30, 40, 50],
          "out-of-order merge sorted, not append")
    merged2, app2 = m.merge_sorted_items(known, _items(m, 0, [45, 60]))
    check(app2 and [i.ts_ns for i in merged2][:4] == [10, 20, 30, 40],
          "pure append keeps indices")


def test_timelines_and_shots(m):
    rnd = random.Random(3)
    cams = []
    for c in range(3):
        ts = sorted({rnd.randrange(0, 10_000_000) * 1000 for _ in range(3000)})
        cams.append(_items(m, c, ts))
    # Old way: one big list sorted, dedup by ts keeping the earlier camera.
    flat = [(it.ts_ns, ci, it) for ci, cam in enumerate(cams) for it in cam]
    flat.sort(key=lambda t: (t[0], t[1]))
    old_items, last = [], None
    for t, _ci, it in flat:
        if t != last:
            old_items.append(it); last = t
    new_items, new_ts = m.merge_cam_timelines(cams)
    check(new_items == old_items and new_ts == [i.ts_ns for i in old_items],
          "merge_cam_timelines == old sort + dedup")
    ts_lists = [[it.ts_ns for it in cam] for cam in cams]
    g_old = m.ShotGrouper(m.shot_tolerance_ns(ts_lists))
    g_old.feed(sorted((t, ci) for ci, arr in enumerate(ts_lists) for t in arr))
    g_new = m.build_shot_grouper(ts_lists)
    check(g_old.n == g_new.n and g_old.shot_of_ts == g_new.shot_of_ts,
          f"build_shot_grouper == old grouping ({g_new.n} shots)")
    check(g_new.last_ts == max(max(a) for a in ts_lists), "grouper last_ts")


def test_pixcache(m):
    pc = m.PixCache(10, native_keep=2)
    full = m.FULL_RES_SIDE
    for i in range(5):
        pc.put((i, full), object())
    for i in range(3):
        pc.put((100 + i, 400), object())
    nat = [k for k in pc._d if k[1] == full]
    check(nat == [(3, full), (4, full)], "PixCache keeps the 2 newest native")
    check(len(pc._d) == 5 and len(pc._native) == 2, "PixCache sizes")
    for i in range(20):
        pc.put((200 + i, 400), object())
    check(len(pc._d) == 10 and len(pc._native) == 0, "LRU eviction clears native index")


def test_dir_list_cap(m):
    old_max = m._DIR_LIST_MAX_ITEMS
    try:
        m._DIR_LIST_CACHE.clear(); m._dir_list_items_total = 0
        m._DIR_LIST_MAX_ITEMS = 100
        old_mtime = time.time_ns() - 3600 * 1_000_000_000
        for k in range(5):
            m._dir_list_put(Path(f"C:\\x{k}"), old_mtime, list(range(40)))
        check(m._dir_list_items_total <= 100, f"item total capped ({m._dir_list_items_total})")
        check(list(m._DIR_LIST_CACHE)[-1] == "C:\\x4", "newest listing kept")
        m._dir_list_put(Path("C:\\big"), old_mtime, list(range(500)))
        check("C:\\big" not in m._DIR_LIST_CACHE, "over-cap listing not remembered")
        m._dir_list_put(Path("C:\\fresh"), time.time_ns(), [1])
        check("C:\\fresh" not in m._DIR_LIST_CACHE, "busy folder not remembered")
    finally:
        m._DIR_LIST_MAX_ITEMS = old_max
        m._DIR_LIST_CACHE.clear(); m._dir_list_items_total = 0


def test_drop_queued(m):
    stub = SimpleNamespace(
        _cam_pool=SimpleNamespace(clear=lambda: None),
        _cam_tasks={1: SimpleNamespace(started=True), 2: SimpleNamespace(started=False),
                    3: SimpleNamespace(started=False)},
        _cam_inflight_at=[{1: 0.0, 2: 0.0}, {3: 0.0}],
    )
    m.Viewer._cam_drop_queued_reads(stub)
    check(stub._cam_inflight_at == [{1: 0.0}, {}], "running read keeps its slot")
    check(set(stub._cam_tasks) == {1}, "not-started tasks forgotten")


def test_playback(m):
    def run(data, tick_ms, n, ticks):
        # Playback is paced by the wall clock (22.12.2026): the fake clock moves one
        # tick per call, so a slow tick is simulated exactly.
        clock = {"t": 100.0}
        s = SimpleNamespace(speed_cb=SimpleNamespace(currentData=lambda: data),
                            play_timer=SimpleNamespace(interval=lambda: tick_ms),
                            _play_frame_acc=0.0, _play_t0=None, _play_rate=0.0,
                            _play_clock=lambda: clock["t"])
        s._current_play_fps = lambda: m.Viewer._current_play_fps(s)
        s._current_play_pct_per_s = lambda: m.Viewer._current_play_pct_per_s(s)
        steps = []
        for _ in range(ticks):
            clock["t"] += tick_ms / 1000.0
            steps.append(m.Viewer._play_advance(s, n))
        return steps, s

    for fps in m.PLAY_FPS_SPEEDS:
        for tick in (16, 33, 200):      # 200 ms = a slow, overrunning tick
            steps, _s = run(-float(fps), tick, 700_000, 300)
            elapsed = 299 * tick / 1000     # the first tick only anchors the clock
            want = fps * elapsed
            check(abs(sum(steps) - want) <= 2,
                  f"{fps} fr/s @ {tick} ms keeps the pace: {sum(steps)} ~ {want:.0f} frames")
            if tick * fps <= 1000:
                check(max(steps) <= 1, f"{fps} fr/s @ {tick} ms: step <= 1")
            else:
                check(max(steps) >= 2, f"{fps} fr/s @ {tick} ms: a late tick skips ahead")
    steps, s = run(1.0, 33, 10_000, 30)
    want = 0.01 * 10_000 * 0.033 * 29
    check(abs(sum(steps) - want) <= 1, f"1 %/s keeps the pace: {sum(steps)} ~ {want:.1f}")
    # A stall is not made up by a jump across the run.
    clock_steps, s3 = run(-30.0, 33, 700_000, 2)
    s3._play_clock = lambda: 1000.0
    big = m.Viewer._play_advance(s3, 700_000)
    check(big <= int(30 * m.PLAY_MAX_CATCHUP_S),
          f"a 900 s stall steps at most {int(30 * m.PLAY_MAX_CATCHUP_S)} frames ({big})")
    check(m.Viewer._play_is_exact(s) is False, "1 %/s not exact")
    _st, s2 = run(-5.0, 33, 10, 1)
    check(m.Viewer._play_is_exact(s2) is True, "fr/s counts as exact")


def test_square_cal(m):
    """Square "Cal" (detect_beam_rect): box within 1 % of the true beam edges on
    awkward frames, and NO box on a frame without a beam."""
    import numpy as np
    rng = np.random.default_rng(7)
    H, W = 600, 800
    truth = (0.30, 0.25, 0.70, 0.80)          # left, top, right, bottom fractions

    def beam(level=3000.0, bg=100.0, noise=20.0, soft=0.0, corner=0.0):
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        xx = (xx + 0.5) / W
        yy = (yy + 0.5) / H
        l, t, r, b = truth
        if soft > 0:
            fx = (0.5 * (np.tanh((xx - l) / soft) - np.tanh((xx - r) / soft)))
            fy = (0.5 * (np.tanh((yy - t) / soft) - np.tanh((yy - b) / soft)))
            f = fx * fy
        else:
            f = ((xx >= l) & (xx < r) & (yy >= t) & (yy < b)).astype(np.float32)
        if corner > 0:                          # rounded corners: cut the four corners
            cx = np.clip(np.maximum(l + corner - xx, xx - (r - corner)), 0, None)
            cy = np.clip(np.maximum(t + corner - yy, yy - (b - corner)), 0, None)
            f = f * ((cx * cx + cy * cy) <= corner * corner)
        a = bg + level * f + rng.normal(0, noise, (H, W)).astype(np.float32)
        return a

    def close(got, what):
        ok = isinstance(got, tuple) and all(abs(g - t) <= 0.01 for g, t in zip(got, truth))
        check(ok, f"{what}: box {tuple(round(g, 3) for g in got) if isinstance(got, tuple) else got}")

    fs = 4095.0
    close(m.detect_beam_rect(beam(), fs), "sharp square")
    close(m.detect_beam_rect(beam(soft=0.02), fs), "soft edge")
    close(m.detect_beam_rect(beam(corner=0.08), fs), "rounded corners")
    hot = beam()
    idx = rng.integers(0, H * W, 400)
    hot.ravel()[idx] = fs                      # 400 hot pixels anywhere
    close(m.detect_beam_rect(hot, fs), "hot pixels")
    close(m.detect_beam_rect(beam(noise=120.0, level=1500.0), fs), "noisy background")
    close(m.detect_beam_rect(beam(level=300.0, noise=10.0), fs), "dim beam")
    framed = beam()
    framed[:6, :] = framed[-6:, :] = 2500.0    # bright frame border (thin)
    framed[:, :6] = framed[:, -6:] = 2500.0
    close(m.detect_beam_rect(framed, fs), "bright frame border")
    thick = beam()
    thick[:45, :] = thick[-45:, :] = 2500.0    # wide lit ring, more pixels than the beam
    thick[:, :45] = thick[:, -45:] = 2500.0
    close(m.detect_beam_rect(thick, fs), "wide bright ring around the frame")
    rgb = np.zeros((H, W, 3), np.float32)      # red beam on the shown 8-bit image
    rgb[..., 0] = np.clip(beam(level=120.0, bg=5.0, noise=3.0), 0, 255)
    close(m.detect_beam_rect(rgb, 255.0), "red 8-bit beam")
    black = rng.normal(100.0, 20.0, (H, W)).astype(np.float32)
    check(isinstance(m.detect_beam_rect(black, fs), str), "noise only: no box")
    check(isinstance(m.detect_beam_rect(np.zeros((H, W), np.float32), fs), str),
          "all black: no box")
    spot = beam(level=3000.0)
    spot[:] = 100.0
    spot[290:300, 390:400] = 3000.0            # a tiny hot spot is not a beam
    check(isinstance(m.detect_beam_rect(spot, fs), str), "tiny spot: no box")


def main():
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    for fn in (test_item, test_filter, test_new_and_merge, test_timelines_and_shots,
               test_pixcache, test_dir_list_cap, test_drop_queued, test_playback,
               test_square_cal):
        print(fn.__name__)
        fn(m)
    print("\nFAILED: %d" % len(FAILS) if FAILS else "\nALL OK")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
