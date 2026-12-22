"""Image Slider: honest scan errors, Stop on saves, the Save-range frame pick, tab close.

  1. cam_range_indices — the frames Save range takes for From..To, with 0 / 1 / 2
     frames inside. The old code used a raw unix-ns timestamp as the "frame gap"
     when fewer than two frames lay up to To, so ANY next frame was taken, however
     far past To.
  2. ScanTask / RefreshScanTask — a folder that cannot be listed is reported
     (errors signal), the other folders still load.
  3. The Viewer shows the red "Incomplete — share error" mark after such a scan.
  4. SaveRangeTask / MultiCamSaveRangeTask — Stop ends the save between images and
     keeps every image already written.
  5. The Viewer's save: Stop button visible while saving, the Saved box says
     "Stopped".
  6. The "Loading PV values" wait has a Cancel that ends the wait (None back).
  7. Closing a layout tab frees the page only once its worker pools are idle, and
     queued tasks never run.

Offscreen; nothing is shown on the real screen.

  python testing/test_slider_save_scan_range.py
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))   # slider_tabs.py

import bench_common as B

FAILS = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILS.append(what)


S = 1_000_000_000
T0 = 1_760_000_000_000_000_000


def test_cam_range(m):
    print("cam_range_indices")
    f = m.cam_range_indices
    MS = S // 1000
    # Camera at 1 frame / s.
    ts = [T0 + i * S for i in range(6)]               # 0,1,2,3,4,5 s
    # 0 frames in range, next frame 5 h away: nothing taken (the old bug took it).
    sparse = [T0, T0 + 5 * 3600 * S]
    i0, i1 = f(sparse, T0 + S, T0 + 2 * S)
    check((i0, i1) == (1, 1), f"0 in range, next frame hours past To → none ({i0},{i1})")
    # 0 frames in range, the next one 0.5 s past To (spacing 1 s): taken.
    i0, i1 = f(ts, T0 + 200 * MS, T0 + 500 * MS)
    check((i0, i1) == (1, 2), f"0 in range, next within spacing → that one ({i0},{i1})")
    # 1 frame in range, the next one hours past To: only the one.
    i0, i1 = f(sparse, T0, T0 + S)
    check((i0, i1) == (0, 1), f"1 in range, next hours away → just it ({i0},{i1})")
    # 1 frame in range, the next 0.7 s past To: within spacing → 2.
    i0, i1 = f(ts, T0, T0 + 300 * MS)
    check((i0, i1) == (0, 2), f"1 in range, next within spacing → 2 ({i0},{i1})")
    # 2 frames in range, the next 1 s on: gap before To = 1 s → included.
    i0, i1 = f(ts, T0, T0 + S)
    check((i0, i1) == (0, 3), f"2 in range + one within spacing ({i0},{i1})")
    # 2 frames in range on a camera that then pauses an hour: nothing extra.
    pause = [T0, T0 + S, T0 + 3600 * S]
    i0, i1 = f(pause, T0, T0 + S)
    check((i0, i1) == (0, 2), f"2 in range, next an hour later → 2 ({i0},{i1})")
    # A 10 s camera: the next frame 9 s past To is a later shot (cap 2 s).
    slow = [T0 + i * 10 * S for i in range(4)]
    i0, i1 = f(slow, T0, T0 + 11 * S)
    check((i0, i1) == (0, 2), f"slow camera, next 9 s past To → not taken ({i0},{i1})")
    # Empty camera.
    check(f([], T0, T0 + S) == (0, 0), "no frames at all → (0, 0)")


def test_scan_errors(m, root: Path):
    print("ScanTask / RefreshScanTask report unreadable folders")
    names, lists = B.make_synthetic_set(root / "scan", cams=2, frames=5, w=16, h=12)
    good, bad = lists[0][0], lists[1][0]
    real_scandir = m.os.scandir

    def failing_scandir(p):
        if Path(p) == bad:
            raise PermissionError(13, "Access is denied", str(p))
        return real_scandir(p)

    m.os.scandir = failing_scandir
    try:
        for cls in (m.ScanTask, m.RefreshScanTask):
            t = cls(7, [good, bad])
            got = {}
            t.signals.errors.connect(lambda g, n, e: got.update(err=(g, n, e)))
            t.signals.finished.connect(lambda g, items: got.update(items=items))
            t.run()
            err = got.get("err")
            check(err is not None and err[0] == 7 and err[1] == 1
                  and "PermissionError" in err[2] and str(bad) in err[2],
                  f"{cls.__name__}: error reported ({err})")
            check(len(got.get("items") or []) == 5,
                  f"{cls.__name__}: the good folder still loaded "
                  f"({len(got.get('items') or [])} frames)")
            # A clean run reports nothing.
            t2 = cls(8, [good])
            got2 = {}
            t2.signals.errors.connect(lambda g, n, e: got2.update(err=1))
            t2.run()
            check("err" not in got2, f"{cls.__name__}: clean scan sends no error")
    finally:
        m.os.scandir = real_scandir
    return good, bad


def test_viewer_mark(m, v, good, bad):
    print("Viewer: incomplete mark after a scan with an unreadable folder")
    real_scandir = m.os.scandir

    def failing_scandir(p):
        if Path(p) == bad:
            raise OSError(64, "The specified network name is no longer available")
        return real_scandir(p)

    m.os.scandir = failing_scandir
    try:
        v._start_scan([good, bad], None, "two")
        B.wait_for(lambda: v._scan_task is None and bool(v.items), 20.0)
    finally:
        m.os.scandir = real_scandir
    txt = v.lbl_scan_progress.text()
    check(len(v.items) == 5, f"frames of the readable folder loaded ({len(v.items)})")
    check(m.Viewer.SCAN_ERROR_MARK in txt, f"mark in the status line: {txt!r}")
    check(v.lbl_scan_progress.isVisibleTo(v), "mark is visible")
    check("network name" in v.lbl_scan_progress.toolTip(), "tooltip names the error")
    # A clean scan afterwards takes the mark away.
    v._start_scan([good], None, "one")
    B.wait_for(lambda: v._scan_task is None and bool(v.items), 20.0)
    check(m.Viewer.SCAN_ERROR_MARK not in v.lbl_scan_progress.text(),
          "clean scan: no mark")
    # Everything unreadable: says so instead of "no images found".
    m._DIR_LIST_CACHE.clear()      # a remembered listing would skip the share read
    m.os.scandir = lambda p: (_ for _ in ()).throw(OSError(53, "path not found"))
    try:
        v._start_scan([good], None, "none")
        B.wait_for(lambda: v._scan_task is None, 20.0)
    finally:
        m.os.scandir = real_scandir
    check("share error" in v.lbl_filename._full_text,
          f"all failed → share error, not 'no images': {v.lbl_filename._full_text!r}")

    print("Viewer: the same mark after a multi-camera scan")
    m._DIR_LIST_CACHE.clear()
    m.os.scandir = failing_scandir
    try:
        v._start_multi_cam_scan(["BENCHCAM0", "BENCHCAM1"], [[good], [bad]], None,
                                online=False)
        B.wait_for(lambda: v._multi_scan_stop is None and bool(v.items), 20.0)
    finally:
        m.os.scandir = real_scandir
    check(len(v._cam_items[0]) == 5 and not v._cam_items[1],
          f"readable camera loaded ({[len(c) for c in v._cam_items]})")
    check(m.Viewer.SCAN_ERROR_MARK in v.lbl_scan_progress.text(),
          f"multi-camera mark: {v.lbl_scan_progress.text()!r}")


def _items(m, folder: Path):
    out = []
    for p in sorted(folder.glob("*.png")):
        out.append(m.Item(p, m.parse_unix_ns_from_name(p)))
    return out


def test_task_stop(m, root: Path):
    print("SaveRangeTask / MultiCamSaveRangeTask: Stop keeps what was written")
    names, lists = B.make_synthetic_set(root / "save", cams=1, frames=8, w=16, h=12)
    items = _items(m, lists[0][0])
    out = root / "out_single"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()        # files this test wrote on an earlier run
    t = m.SaveRangeTask(items, out, lambda it: it.path.name)
    t.signals.progress.connect(lambda d, tot, name: t.cancel() if d == 3 else None)
    res = {}
    t.signals.finished.connect(lambda n, e: res.update(n=n, e=e))
    t.run()
    on_disk = sorted(out.glob("*.png"))
    check(t.stopped, "SaveRangeTask: stopped flag set")
    check(res.get("n") == 3 and len(t.written) == 3 and len(on_disk) == 3,
          f"SaveRangeTask: 3 of 8 written and kept (n={res.get('n')}, "
          f"disk={len(on_disk)})")

    out2 = root / "out_multi"
    out2.mkdir(parents=True, exist_ok=True)
    for f in out2.glob("*"):
        f.unlink()
    jobs = [(it, f"cam_{i}", 1 if i % 2 else m.GRADIENT_ID_DEFAULT, False)
            for i, it in enumerate(items)]
    t2 = m.MultiCamSaveRangeTask(jobs, out2, pv_texts={}, save_txt=False)
    t2.signals.progress.connect(lambda d, tot, name: t2.cancel() if d == 4 else None)
    res2 = {}
    t2.signals.finished.connect(lambda n, e: res2.update(n=n, e=e))
    t2.run()
    disk2 = sorted(out2.glob("*"))
    check(t2.stopped and res2.get("n") == 4 and len(disk2) == 4,
          f"MultiCamSaveRangeTask: 4 of 8 kept (n={res2.get('n')}, disk={len(disk2)}, "
          f"errors={res2.get('e')})")
    check(any(p.suffix == ".png" and p.stem == "cam_1" for p in disk2),
          "recoloured frame written as PNG")
    # Not stopped: everything.
    t3 = m.MultiCamSaveRangeTask(jobs[:2], out2, pv_texts={})
    res3 = {}
    t3.signals.finished.connect(lambda n, e: res3.update(n=n, e=e))
    t3.run()
    check(not t3.stopped and res3.get("n") == 2, "MultiCamSaveRangeTask: full run")
    return items


def test_viewer_stop(m, v, items, root: Path):
    print("Viewer: Stop saving during a running save")
    shown = []
    real_box = m.show_saved_box
    real_meta = m._copy_metadata_into_png
    m.show_saved_box = lambda parent, title, text, paths=(): shown.append((title, text))
    m._copy_metadata_into_png = lambda *a, **k: time.sleep(0.15)
    out = root / "out_viewer"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    try:
        t = m.SaveRangeTask(items, out, lambda it: it.path.name)
        v._start_save_task(t, len(items), "Saving range…", items[0].ts_ns,
                           items[-1].ts_ns)
        check(v.btn_stop_save.isVisibleTo(v) and v.btn_stop_save.isEnabled(),
              "Stop saving button shown and live")
        dlg = v._save_progress_dlg
        check(dlg is not None and dlg._btn_stop.text() == "■ Stop",
              "progress box has its Stop button")
        B.wait_for(lambda: len(t.written) >= 2, 10.0)
        dlg._btn_stop.click()
        check(not v.btn_stop_save.isEnabled(), "Stop buttons disabled after a click")
        B.wait_for(lambda: bool(shown), 10.0)
    finally:
        m.show_saved_box = real_box
        m._copy_metadata_into_png = real_meta
    check(bool(shown) and shown[0][1].startswith("Stopped"),
          f"Saved box says Stopped: {shown[0][1][:60] if shown else None!r}")
    n_disk = len(list(out.glob("*.png")))
    check(0 < n_disk < len(items), f"partial output kept ({n_disk} of {len(items)})")
    check(not v.btn_stop_save.isVisibleTo(v), "Stop saving hidden after the save")
    check(v._save_task is None, "no save left in flight")


def test_pv_cancel(m, v):
    print("Loading PV values: Cancel ends the wait")
    saved = (m.pv_source_channels, m.pv_warm_days, m.pv_text_for_ts)
    m.pv_source_channels = lambda names: ["CH:1"]
    m.pv_warm_days = lambda chans, ts: time.sleep(3.0)
    m.pv_text_for_ts = lambda t, names, frame_ts=None: "PV1: 1.0"
    v._pv_enabled = ["PV1"]
    v.cb_save_overlay.setChecked(True)
    real_names = v._pv_visible_names
    v._pv_visible_names = lambda: ["PV1"]

    class _FakeDlg:
        def __init__(self, cancel_after):
            self.n = 0; self.cancel_after = cancel_after
        def wasCanceled(self):
            self.n += 1
            return self.cancel_after is not None and self.n >= self.cancel_after
        def close(self):
            pass

    real_make = v._make_pv_wait_dialog
    try:
        v._make_pv_wait_dialog = lambda: _FakeDlg(3)
        t0 = time.monotonic()
        r = v._pv_prefetch_texts([T0, T0 + S])
        dt = time.monotonic() - t0
        check(r is None and dt < 1.5, f"Cancel → None, returned after {dt:.2f} s")
        m.pv_warm_days = lambda chans, ts: None
        v._make_pv_wait_dialog = lambda: _FakeDlg(None)
        r = v._pv_prefetch_texts([T0])
        check(isinstance(r, dict) and r.get(T0) == "PV1: 1.0", f"no Cancel → texts ({r})")
        # The real dialog: English text and a Cancel button.
        d = real_make()
        from PySide6.QtWidgets import QPushButton
        btns = [b.text() for b in d.findChildren(QPushButton)]
        check(d.labelText() == "Loading PV values…" and "Cancel" in btns,
              f"real dialog has Cancel ({btns})")
        d.close()
    finally:
        m.pv_source_channels, m.pv_warm_days, m.pv_text_for_ts = saved
        v._make_pv_wait_dialog = real_make
        v._pv_visible_names = real_names


def test_retire_page():
    print("Closing a layout tab waits for its worker pools")
    import slider_tabs as st
    from PySide6.QtCore import QObject, QThreadPool, QRunnable, QCoreApplication, QEvent
    from PySide6.QtWidgets import QWidget

    page = QWidget()
    owner = QObject(page)
    page.viewer = owner
    pool = QThreadPool(owner)
    pool.setMaxThreadCount(1)
    ran = []
    gate = threading.Event()

    class _Slow(QRunnable):
        def run(self):
            gate.wait(5.0)
            ran.append("slow")

    class _Queued(QRunnable):
        def run(self):
            ran.append("queued")

    pool.start(_Slow())
    for _ in range(5):
        pool.start(_Queued())
    time.sleep(0.1)
    gone = []
    page.destroyed.connect(lambda *_: gone.append(1))

    def pump():
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return bool(gone)

    t0 = time.monotonic()
    st._retire_page(page)
    check(time.monotonic() - t0 < 0.5, "close returns at once (no freeze)")
    B.wait_for(pump, 0.6)
    check(not gone, "page kept while a worker still runs")
    gate.set()
    ok = B.wait_for(pump, 5.0)
    check(ok, "page freed once the pool is idle")
    check(ran == ["slow"], f"queued tasks dropped ({ran})")


def main():
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    root = Path(tempfile.gettempdir()) / "image_tools_test_slider_save_scan"

    # Never touch the user's real remembered settings.
    m.Viewer._UI_STATE_PATH = root / "slider_ui_state.json"
    m.Viewer._UI_STATE_SHARED = None

    test_cam_range(m)
    good, bad = test_scan_errors(m, root)
    items = test_task_stop(m, root)

    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v._ts_windows = None
    v._clear_pending_landing()
    test_viewer_mark(m, v, good, bad)
    test_viewer_stop(m, v, items, root)
    test_pv_cancel(m, v)
    test_retire_page()

    B.wait_for(lambda: False, 0.5)
    print("\nPASS" if not FAILS else f"\nFAILED: {len(FAILS)}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
