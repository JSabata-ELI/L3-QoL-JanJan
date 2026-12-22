"""Image Slider, 13.11.2026: a red camera row over a real folder, and a live camera that
stays stuck on an old picture.

Red row (the folder held one image, the row said "not recorded"):
  1. one failing entry in an hour folder no longer drops every camera of that hour;
  2. the camera picker scans again behind a preloaded list and merges the result, so a
     camera whose folder appeared after the time was picked turns normal.
Stuck live camera ("it retries once and the slider stays on the old picture"):
  3. a camera that never painted but has frames is retried;
  4. a listed-but-thrown-away frame is listed again (seen names given back);
  5. a hung listing can be given up again once the earlier given-up one is long gone;
  6. a half-written non-PNG file is not kept in memory, and a failed decode forgets it;
  7. a lagging camera's late frame joins the shared timeline.

Offscreen, local files only.

    python testing/test_live_stuck_and_red_rows.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import bench_common as B

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def red_rows(m, app):
    print("\n[1] one bad entry does not drop the hour")
    tmp = Path(tempfile.mkdtemp(prefix="is_red_"))
    now_ns = time.time_ns()
    hd = m.hour_dirs_for_windows([(now_ns - 60 * 10**9, now_ns)])[0]
    root = tmp
    real_root = m.container_root_for_year
    m.container_root_for_year = lambda y: root
    hd = m.hour_dirs_for_windows([(now_ns - 60 * 10**9, now_ns)])[0]
    for cam in ("C03-001-AAA-_-IMG", "C03-002-BBB-_-IMG"):
        (hd / cam).mkdir(parents=True, exist_ok=True)
    (hd / "C03-002-BBB-_-IMG" / "x_1762999999000000000.png").write_bytes(b"x")
    real_scandir = os.scandir

    class BadEntry:
        def __init__(self, e):
            self._e = e
            self.name = e.name

        def is_dir(self):
            if self.name.startswith("C03-001"):
                raise OSError("SMB hiccup")
            return self._e.is_dir()

    class Wrap:
        def __init__(self, it):
            self._it = it

        def __enter__(self):
            return (BadEntry(e) for e in self._it.__enter__())

        def __exit__(self, *a):
            return self._it.__exit__(*a)

    m.os.scandir = lambda p: Wrap(real_scandir(p))
    try:
        cams, status = m.cameras_for_windows([(now_ns - 60 * 10**9, now_ns)])
    finally:
        m.os.scandir = real_scandir
    names = [n for _, n in cams]
    check("both cameras listed although one entry failed",
          names == ["C03-001-AAA-_-IMG", "C03-002-BBB-_-IMG"] and status == "",
          repr((names, status)))

    print("\n[2] the picker scans again behind a preloaded list")
    real_cfw = m.cameras_for_windows
    m.cameras_for_windows = lambda w: ([("001", "C03-001-AAA-_-IMG"),
                                        ("002", "C03-002-BBB-_-IMG")], "")
    try:
        dlg = m.CameraPickerDialog(
            None, 7, 21, [], None,
            preloaded_cameras=[("001", "C03-001-AAA-_-IMG")],
            windows=[(now_ns - 3600 * 10**9, now_ns)], show_layout=False)
        ok = B.wait_for(lambda: len(dlg._all_cam_data) >= 2, 10.0)
        names = [n for _, n in dlg._all_cam_data]
        check("the camera missing from the preload is listed after the rescan",
              ok and "C03-002-BBB-_-IMG" in names, repr(names))
        check("…and is not red", "C03-002-BBB-_-IMG" not in dlg._unrecorded)
        # A failed rescan keeps what is there.
        dlg._on_cameras_loaded([], "error")
        check("a failed rescan keeps the list",
              len(dlg._all_cam_data) >= 2, repr(len(dlg._all_cam_data)))
        dlg.deleteLater()
    finally:
        m.cameras_for_windows = real_cfw
        m.container_root_for_year = real_root


def stuck(m):
    V = m.Viewer
    print("\n[3] a camera that never painted but has frames is retried")
    fake = SimpleNamespace(
        _cam_folder_err=[None], _cam_shown_ts_ns=[0], _online_mode=True,
        _auto_follow=True, _cam_ts=[[111, 222]],
        _poll_hung_age=lambda i, now: 0.0,
        _cam_stuck_want_ts=lambda i: 222, _cam_target_ts_ns=[0])
    check("live, nothing shown, frames waiting → behind",
          V._cam_stuck_reason(fake, 0, time.monotonic()) == "behind")
    fake._cam_ts = [[]]
    check("no frames yet → not stuck", V._cam_stuck_reason(fake, 0, 1.0) == "")
    fake._cam_ts = [[111]]
    fake._online_mode = False
    check("browsing, nothing shown, nothing asked → not stuck",
          V._cam_stuck_reason(fake, 0, 1.0) == "")
    # Fast scrub over many images: the landing frame's one load was lost and the
    # tile stayed empty for good. Asked for and never shown IS stuck now.
    fake._cam_target_ts_ns = [111]
    check("browsing, asked for a frame, nothing shown → stale",
          V._cam_stuck_reason(fake, 0, 1.0) == "stale")
    # A preview neighbour standing in for the asked frame after the slider stopped.
    fake._cam_shown_ts_ns = [100]
    fake._cam_paint_preview = [True]
    fake._cam_is_stale = lambda i: False
    check("browsing, a preview stand-in still on screen → stale",
          V._cam_stuck_reason(fake, 0, 1.0) == "stale")
    fake._cam_paint_preview = [False]
    check("browsing, the exact frame on screen → not stuck",
          V._cam_stuck_reason(fake, 0, 1.0) == "")

    print("\n[3b] single camera, browsing: a lost settle load is asked for again")
    shown_calls = []
    s = SimpleNamespace(
        items=[m.Item(Path("a"), 100), m.Item(Path("b"), 200)], current_idx=1,
        _cam_folder_err=[None], _poll_hung_age=lambda i, now: 0.0,
        _cam_shown_ts_ns=[100], _cam_stuck_since=[0.0], _cam_stuck_tries=[0],
        _cam_stuck_next_mono=[0.0], _cam_stuck_paint_mono=[0.0],
        _cam_stuck_recoveries=0, _cam_read_fail=[0],
        load_pool=SimpleNamespace(clear=lambda: None), _inflight=set(),
        _want_display_req={}, _display_load_key="x")
    s._cam_stuck_clear = lambda i: V._cam_stuck_clear(s, i)
    s._cam_stuck_slot = lambda i: None
    s._display_exact_index = lambda idx, ts, update_slider: shown_calls.append(idx)
    V._cam_stuck_single_browse(s)
    check("first look only starts the latch", shown_calls == [], repr(shown_calls))
    s._cam_stuck_since[0] = time.monotonic() - 10.0
    V._cam_stuck_single_browse(s)
    check("after the latch the stopped-on frame is loaded again",
          shown_calls == [1], repr(shown_calls))
    V._cam_stuck_single_browse(s)
    check("…and not again before the backoff", shown_calls == [1], repr(shown_calls))
    s._cam_shown_ts_ns = [200]
    V._cam_stuck_single_browse(s)
    check("once the frame is on screen the retry stops",
          s._cam_stuck_since[0] == 0.0, repr(s._cam_stuck_since))

    print("\n[4] names of thrown-away frames are given back to the poll")
    folder = Path("C:/x/2026/11/13/10/CAM")
    seen = {str(folder): {"a.png", "b.png", "c.png"}}
    fake = SimpleNamespace(_poll_seen=seen)
    V._poll_unsee(fake, [m.Item(folder / "b.png", 2), m.Item(folder / "c.png", 3)])
    check("only the thrown-away names are forgotten", seen[str(folder)] == {"a.png"},
          repr(seen[str(folder)]))

    print("\n[5] a hung listing can be given up again later")
    lim = m.ONLINE_POLL_ABANDON_S
    check("none given up → may", V._may_abandon_again(False, 100.0))
    check("given up just now → not again", not V._may_abandon_again(100.0, 100.0 + lim))
    check("given up 3× the limit ago → again",
          V._may_abandon_again(100.0, 100.0 + 3 * lim + 1))

    print("\n[6] half-written non-PNG bytes are not kept")
    tmp = Path(tempfile.mkdtemp(prefix="is_bytes_"))
    p = tmp / "f_1762999999000000000.tif"
    p.write_bytes(b"II*\x00" + b"\x00" * 100)
    m._frame_bytes_forget(p)
    m._read_frame_bytes(p)
    check("a fresh TIFF is not kept in memory", m._frame_bytes_get(str(p)) is None)
    old = time.time() - 60
    os.utime(p, (old, old))
    m._read_frame_bytes(p)
    check("a settled TIFF is kept", m._frame_bytes_get(str(p)) is not None)
    m._frame_bytes_forget(p)
    check("a failed decode forgets it", m._frame_bytes_get(str(p)) is None)

    print("\n[7] a lagging camera's late frame joins the shared timeline")
    I = m.Item
    a = [I(Path(f"a{t}"), t) for t in (10, 20, 30, 40)]
    b = [I(Path(f"b{t}"), t) for t in (15, 25)]
    items = sorted(a + b, key=lambda it: it.ts_ns)
    fake = SimpleNamespace(
        _cam_items=[a, b], _cam_ts=[[it.ts_ns for it in a], [it.ts_ns for it in b]],
        items=list(items), ts_list=[it.ts_ns for it in items], current_idx=5,
        rebuilt=[], _rebuild_shared_items_from_cams=lambda: None)
    fake._rebuild_shots = lambda background=False: fake.rebuilt.append(1)
    # Camera B delivers 35 late (older than the shared end 40).
    b.append(I(Path("b35"), 35))
    fake._cam_ts[1].append(35)
    V._extend_shared_timeline_from_cams(fake)
    check("35 is on the shared timeline, in order",
          fake.ts_list == [10, 15, 20, 25, 30, 35, 40], repr(fake.ts_list))
    check("the shown index still points at 40", fake.ts_list[fake.current_idx] == 40,
          repr(fake.current_idx))
    check("shots rebuilt", fake.rebuilt == [1])
    V._extend_shared_timeline_from_cams(fake)
    check("calling again adds nothing", fake.ts_list == [10, 15, 20, 25, 30, 35, 40])


def main():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    m = B.load_slider()
    red_rows(m, app)
    stuck(m)
    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S):\n  "
          + "\n  ".join(FAILURES))
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
