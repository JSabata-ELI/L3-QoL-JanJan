"""A new live shot must not flash a provisional difference histogram (03.11.2026).

The report: with a reference set and Subtraction OFF, every new shot briefly showed a
different histogram before the right one. Cause: the tiles decoded at the small tile
size whenever Subtraction was off (`_cam_tile_side` asked the checkbox, not the
reference), so each live shot was measured on a shrunken frame first — grey bars,
"not final", a lower maximum — and the native read replaced it a moment later.

Also pinned here:
  - a finished tile decode that is NOT painted (older than the frame on screen) leaves
    the numbers alone — they used to be written before the "may this paint?" check;
  - the param-race path looks the numbers up at the WANTED render's size.

    QT_QPA_PLATFORM=minimal:enable_fonts PYTHONIOENCODING=utf-8 python testing/test_live_diff_no_flash.py
"""
import os
import sys
import time
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_noflash_"))
os.environ["APPDATA"] = str(_TMP)

from PySide6.QtGui import QImage                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

import is_t                                                          # noqa: E402
from test_remove_ref import make_items, write_frame                  # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def spin(app, s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def setup(v, app, sub_on: bool):
    names = ["C03-081-CAMA", "C03-082-CAMB"]
    folders = [_TMP / f"{n}-{int(sub_on)}-_-IMG" for n in names]
    items = [make_items(f, [900, 2600]) for f in folders]
    v._setup_multi_cam(list(names), folders)
    v._multi_grid.setup_cameras(names)
    v._cam_items = items
    v._cam_ts = [[it.ts_ns for it in c] for c in items]
    v._cam_current_idx = [0, 0]
    v._cam_disp_reset(len(names))
    v._multi_grid._selected_set = {0, 1}
    v._set_reference_frame()
    v.cb_subtract.setChecked(sub_on)
    spin(app, 0.4)
    return folders


def test_live_shots(v, app, log, sub_on: bool):
    folders = setup(v, app, sub_on)
    check("not navigating, a reference set: tiles decode native",
          v._cam_tile_side(2) == is_t.HQ_SIDE, str(v._cam_tile_side(2)))
    v._online_mode = True
    v._auto_follow = True
    v._per_cam_master_idx = -1
    for c in range(2):
        v._per_cam_display_one(c, v._cam_items[c][1].ts_ns)
    spin(app, 1.5)
    for k, pk in enumerate([1800, 3000, 1200, 2200]):
        ts = v._cam_items[0][-1].ts_ns + 500_000_000
        for c in range(2):
            p = write_frame(folders[c], ts, pk)
            v._cam_items[c].append(is_t.Item(p, ts))
            v._cam_ts[c].append(ts)
            # A fast camera: shots closer together than LIVE_NATIVE_MIN_GAP_S, which is
            # the cadence that took the small first read.
            now = time.time()
            v._cam_prev_update_ts[c] = now - 0.1
            v._cam_last_update_ts[c] = now
        log.clear()
        for c in range(2):
            v._live_advance_cam(c, ts, True)
        spin(app, 0.8)
        prov = [s for _t, s in log if any(p for _n, _m, _sd, p in s)]
        check(f"shot {k}: no provisional histogram on the way", not prov,
              str(prov[:2]))
        last = log[-1][1] if log else []
        check(f"shot {k}: ends on measured numbers for both cameras",
              len(last) == 2 and all(not p for *_r, p in last), str(last))


def test_refused_decode_leaves_numbers(v, app):
    """A decode the tile refuses must not write its frame's numbers."""
    setup(v, app, sub_on=False)
    v._online_mode = False
    v._auto_follow = False
    v._is_scrubbing = False
    v._is_playing = False
    cam = 0
    side = v._cam_tile_side(2)
    d = v._cam_disp_get(cam)
    ck_b = v._cam_ck(cam, 1)
    rr_b = v._cam_ref_render_for(cam, ck_b, side)
    key_b = (ck_b, side, d["brighten"], d["gid"], d["bc"]) + rr_b.key_parts
    v._cam_set_shown_key(cam, key_b)
    st_b = {"max": 77.0, "mean": 9.0, "min": 0.0, "above": 500, "count": 500,
            "side": is_t.FULL_RES_SIDE, "hist": [1] * 10, "levels": []}
    is_t._diff_stats_put(rr_b.mkey, st_b)
    v._update_cam_diff_stats(cam, rr_b.mkey)
    before = v._cam_diff_stats.get(cam)
    # A leftover decode of frame 0 at the same params finishing while parked on frame 1.
    ck_a = v._cam_ck(cam, 0)
    rr_a = v._cam_ref_render_for(cam, ck_a, side)
    key_a = (ck_a, side, d["brighten"], d["gid"], d["bc"]) + rr_a.key_parts
    is_t._diff_stats_put(rr_a.mkey, dict(st_b, max=5.0, above=3))
    img = QImage(8, 8, QImage.Format.Format_Grayscale8)
    img.fill(0)
    v._cam_inflight_at[cam][999] = time.monotonic()
    v._on_cam_loaded(cam, v._gen, 999, 0, side, d["brighten"], d["gid"], d["bc"],
                     img, key_a)
    after = v._cam_diff_stats.get(cam)
    check("a refused decode leaves the tile's numbers on the frame shown",
          after is not None and before is not None and after[0] == before[0] == ck_b,
          f"{before and before[0]} -> {after and after[0]}")


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    v = is_t.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.resize(1500, 950)
    v.show()                       # minimal platform: nothing on screen, no focus
    app.processEvents()

    log: list = []
    orig = v._show_diff_blocks

    def spy(items):
        log.append((time.monotonic(),
                    [(it[0], (it[1] or {}).get("max"), (it[1] or {}).get("side"),
                      bool(it[2]) if len(it) > 2 else False) for it in items]))
        return orig(items)
    v._show_diff_blocks = spy

    print("live shots, reference set, Subtraction OFF")
    test_live_shots(v, app, log, sub_on=False)
    print("\nlive shots, reference set, Subtraction ON")
    test_live_shots(v, app, log, sub_on=True)
    print("\na decode the tile refuses")
    test_refused_decode_leaves_numbers(v, app)

    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
