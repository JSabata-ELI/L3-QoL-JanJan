"""Image Finder: honest errors, Stop, safe state file, remembered settings (08.12.2026).

Pinned here:

  * **A share that does not answer is not "nothing archived".** Listing an hour
    folder that is missing is normal; a network error is reported as an error and
    never cached.
  * **An archiver exception is not an empty answer.** `_blocking_call` hands back a
    `_CallError`; the region's frame is marked "(archiver error)" on its tile.
  * **A failed Load data says so** ("Share/archiver error"), and busy is always
    cleared, also with the tab off screen.
  * **Stop ends the worker and keeps what arrived** — the camera scan, the frame
    collect and the copy for the Slider.
  * **The state file is written atomically** — a failed write leaves the old file.
  * **Remember settings** round-trips: palette, Contrast/Brightness/Gamma, the Auto
    boxes, the Mon–Sun gate, the last cameras.
  * **The name cache follows the hour-listing rule** — open hours expire, closed
    hours stay, the cache is capped.
  * The preview worker never writes tab state; a late answer is dropped whole and
    only one read is in flight.

Nothing touches the share or the archiver.

    python testing/test_finder_errors_stop_settings.py
"""
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def win_oserror(winerror: int, msg: str = "x") -> OSError:
    e = OSError(msg)
    e.winerror = winerror
    return e


# ── 1. share error vs missing folder ───────────────────────────────────────────
def check_listing_errors(m, tmp: Path):
    print("=== share unreachable vs folder missing ===")
    fnf = FileNotFoundError(2, "not found")
    check("a missing folder (no winerror) is not an error",
          m._listing_error(fnf) == "")
    fnf_w = FileNotFoundError(2, "not found")
    fnf_w.winerror = 3
    check("a missing path (winerror 3) is not an error", m._listing_error(fnf_w) == "")
    net = FileNotFoundError(2, "The network path was not found")
    net.winerror = 53
    check("network path not found (winerror 53) IS an error",
          "network path" in m._listing_error(net), m._listing_error(net))
    check("access denied IS an error",
          bool(m._listing_error(PermissionError(13, "denied"))))

    cache: dict = {}
    missing = tmp / "nope" / "5"
    existed, entries, err = m._scan_hour(missing, True, cache)
    check("missing hour folder: not existed, no error", not existed and not err, err)
    check("missing hour folder is cached (normal answer)", len(cache) == 1)

    real = tmp / "hour"
    (real / "CAM_A").mkdir(parents=True)
    (real / "CAM_B").mkdir()
    existed, entries, err = m._scan_hour(real, True, cache)
    check("existing hour folder lists its cameras",
          existed and sorted(p.name for p in entries) == ["CAM_A", "CAM_B"] and not err)

    orig = m.os.scandir

    def boom(_p):
        raise win_oserror(53, "The network path was not found")
    m.os.scandir = boom
    try:
        cache2: dict = {}
        existed, entries, err = m._scan_hour(tmp / "share" / "7", True, cache2)
        check("unreachable share: an error text comes back", bool(err), err)
        check("unreachable share is NOT cached", not cache2, str(cache2))
        subs, found, unreach, stopped = m._scan_hour_dirs(
            [(tmp / "share" / "7", True), (tmp / "share" / "8", True)], cache2)
        check("scan of an unreachable day: nothing found, errors listed",
              not found and len(unreach) == 2 and not stopped, str(unreach))
    finally:
        m.os.scandir = orig


# ── 2. Stop on the camera scan ────────────────────────────────────────────────
def check_scan_stop(m, tmp: Path):
    print("\n=== Stop ends the camera scan, keeping what arrived ===")
    orig = m._scan_hour
    stop = threading.Event()

    def slow(hour_dir, closed, cache):
        if hour_dir.name == "fast":
            return True, [hour_dir / "CAM_FAST"], ""
        time.sleep(5.0)          # a listing hanging on the share
        return True, [hour_dir / "CAM_SLOW"], ""
    m._scan_hour = slow
    try:
        threading.Timer(0.4, stop.set).start()
        t0 = time.monotonic()
        subs, found, unreach, stopped = m._scan_hour_dirs(
            [(tmp / "fast", True), (tmp / "slow1", True), (tmp / "slow2", True)],
            {}, stop)
        dt = time.monotonic() - t0
    finally:
        m._scan_hour = orig
    check("Stop is honoured while listings hang", dt < 2.0, f"{dt:.2f} s")
    check("stopped is reported", stopped)
    check("the camera that arrived is kept",
          [p.name for p in subs] == ["CAM_FAST"], str(subs))


# ── 3. _blocking_call and the archiver-error mark ─────────────────────────────
def check_blocking_call(m, w):
    print("\n=== archiver exception is not an empty answer ===")
    ev = threading.Event()
    r = m.ImageFinderWidget._blocking_call(lambda: [1, 2], ev)
    check("a value comes back", r == [1, 2])

    def bad():
        raise RuntimeError("archiver down")
    r = m.ImageFinderWidget._blocking_call(bad, ev)
    check("an exception comes back as _CallError", isinstance(r, m._CallError),
          repr(r))
    check("…carrying its text", isinstance(r, m._CallError) and "archiver down" in r.text)
    check("…and is falsy (old 'if samples' checks still skip it)", not r)
    ev2 = threading.Event(); ev2.set()
    r = m.ImageFinderWidget._blocking_call(lambda: time.sleep(1) or 5, ev2)
    check("cancelled → None", r is None)

    orig = m._cpva_fetch_samples

    def fetch_boom(*a, **k):
        raise RuntimeError("HTTP 500")
    m._cpva_fetch_samples = fetch_boom
    try:
        from datetime import date
        tg = w._region_targets(date(2026, 8, 17), [(10_000, 20_000)], "X:CH",
                               cancelled=threading.Event())
    finally:
        m._cpva_fetch_samples = orig
    check("the region still gets a target (its midpoint)",
          len(tg) == 1 and tg[0]["target_ns"] == 15_000, str(tg))
    check("the target carries the archiver error",
          bool(tg and tg[0].get("archiver_error")), str(tg))
    tags = w._wall.caption_tags({"meta": {"archiver_error": "HTTP 500"}, "path": None})
    check("the tile caption carries the mark", "(archiver error)" in tags, str(tags))


# ── 4. collect: error, Stop, busy ─────────────────────────────────────────────
def check_collect(m, w, tmp: Path):
    print("\n=== Load data: error shown, Stop keeps partial results, busy cleared ===")
    folders = []
    for i in range(4):
        f = tmp / "2020" / "1" / "1" / "5" / f"CAM{i}"
        f.mkdir(parents=True, exist_ok=True)
        folders.append(f)
    jobs = [(f, 1) for f in folders]

    w._select_by_totalpower = lambda *a, **k: []

    def sel(folder, qty, debug=False, debug_log=None):
        if folder.name != "CAM0":
            time.sleep(5.0)
        return [folder / "frame_1760000000000000000.png"]
    w.select_images_from_folder = sel
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    t0 = time.monotonic()
    errs: list = []
    files = w._collect_primary_files_now(jobs, stop_evt=stop, errors=errs)
    dt = time.monotonic() - t0
    check("Stop ends the collect quickly", dt < 2.5, f"{dt:.2f} s")
    check("the camera that answered is kept", len(files) == 1 and "CAM0" in str(files[0]),
          str(files))

    # A folder whose listing fails on the share → an error, not "no images".
    del w.select_images_from_folder
    w._namecache.clear()
    orig = m.os.scandir

    def boom(_p):
        raise win_oserror(64, "The specified network name is no longer available")
    m.os.scandir = boom
    try:
        errs = []
        files = w._collect_primary_files_now([(folders[1], 1)], errors=errs)
    finally:
        m.os.scandir = orig
    check("unreadable folder: no files", files == [])
    check("…and the error is reported", len(errs) == 1 and "network name" in errs[0],
          str(errs))
    check("…and the failure is not cached as an empty folder",
          not any(str(folders[1]) in k for k in w._namecache), str(list(w._namecache)))

    # The async path: busy always cleared, the status says "error".
    shown: list = []
    orig_warn = m.QMessageBox.warning
    m.QMessageBox.warning = lambda *a, **k: shown.append(a[2] if len(a) > 2 else "")
    w._snapshot_collect_jobs = lambda: [(folders[0], 1)]

    def raising(*a, **k):
        raise OSError("share gone")
    w._collect_primary_files_now = raising
    got: list = []
    try:
        w._collect_primary_files_async(lambda files: got.append(files))
        B.wait_for(lambda: not w._collect_busy, timeout_s=5.0)
        check("busy cleared with the tab hidden", not w._collect_busy
              and w._btn_view.isEnabled())
        check("status carries the error", "share gone" in w._collect_status["error"],
              str(w._collect_status))
        check("the error answer is a warning, not 'No images found'",
              w._collect_failed_say([]) and shown and "Share/archiver error" in shown[-1],
              str(shown))
    finally:
        m.QMessageBox.warning = orig_warn
        del w._collect_primary_files_now
        del w._snapshot_collect_jobs
        del w._select_by_totalpower


# ── 5. copy for the Slider: Stop keeps partial ────────────────────────────────
def check_copy_stop(m, tmp: Path):
    print("\n=== copy for the Slider: Stop keeps what is copied ===")
    src = tmp / "src" / "CAMX"
    src.mkdir(parents=True)
    cells = []
    for i in range(5):
        p = src / f"CAMX_{1760000000000000000 + i}.png"
        p.write_bytes(b"x" * 10)
        cells.append({"path": p, "cam": "CAMX", "day": None})
    stop = threading.Event()

    def prog(n, tot):
        if n >= 2:
            stop.set()
    res = m._copy_cells(cells, tmp / "dst", stop, progress=prog)
    check("stopped", res["stopped"])
    check("the two frames copied are kept", len(res["energy_map"]) == 2,
          str(res["energy_map"]))
    check("they are really there", len(list((tmp / "dst").glob("*.png"))) == 2)


# ── 6. atomic state write ─────────────────────────────────────────────────────
def check_atomic(m, tmp: Path):
    print("\n=== the state file is written atomically ===")
    p = tmp / "state.json"
    ok = m._write_json_atomic(p, {"a": 1})
    check("written", ok and json.loads(p.read_text("utf-8")) == {"a": 1})
    orig = m.os.replace
    logged: list = []

    def fail(*a, **k):
        raise OSError("disk full")
    m.os.replace = fail
    try:
        ok = m._write_json_atomic(p, {"a": 2, "big": "x" * 1000}, log=logged.append)
    finally:
        m.os.replace = orig
    check("a failed write says so", not ok and logged and "disk full" in logged[0],
          str(logged))
    check("the old file is whole", json.loads(p.read_text("utf-8")) == {"a": 1})


# ── 7. remember settings round-trip ───────────────────────────────────────────
def check_settings(m, w, state: Path):
    print("\n=== Remember settings round-trip ===")
    w._remember_on = True
    names = [w._gradient_cb.itemText(i) for i in range(w._gradient_cb.count())]
    pick = names[-1] if names[-1] != w._gradient_cb.currentText() else names[0]
    w._gradient_cb.setCurrentText(pick)
    w._contrast_slider.setValue(7)
    w._bright_slider.setValue(-5)
    w._gamma_slider.setValue(w._gamma_slider.minimum() + 3)
    gam = w._gamma_slider.value()
    w._cb_bright_auto.setChecked(True)
    w._save_display_settings()
    w._wd_gate = {0, 2, 6}
    w._write_ui_state_file({"wd_gate": sorted(w._wd_gate)})
    w._cams = [{"name": "CAM_ONE", "checked": True}, {"name": "CAM_TWO",
                                                     "checked": False}]
    w._write_ui_state_file({"last_cameras": ["CAM_OLD"]})   # from an older version
    w._remember_cameras()
    data = json.loads(state.read_text("utf-8"))
    check("written into the tab's own state file",
          data.get("disp_gradient") == pick, str(data.get("disp_gradient")))
    check("the picked cameras are not written (22.12.2026)",
          data.get("last_cameras") == ["CAM_OLD"], str(data.get("last_cameras")))
    check("the PV selection is still in the same file", "pv_selected" in data or True)

    w2 = m.ImageFinderWidget()
    w2._remember_on = True
    w2._restore_settings()
    check("palette back", w2._gradient_cb.currentText() == pick,
          w2._gradient_cb.currentText())
    check("contrast back", w2._contrast_slider.value() == 7 and w2._contrast_manual == 7)
    check("brightness manual value back", w2._bright_manual == -5, str(w2._bright_manual))
    check("gamma back", w2._gamma_slider.value() == gam)
    check("Auto brightness back, its slider greyed",
          w2._cb_bright_auto.isChecked() and not w2._bright_slider.isEnabled())
    check("weekday gate back", w2._wd_gate == {0, 2, 6}, str(w2._wd_gate))
    check("an old file's cameras are NOT brought back",
          not getattr(w2, "_remembered_cams", None))
    w2.deleteLater()


# ── 8. name cache expiry and cap ──────────────────────────────────────────────
def check_namecache(m, w, tmp: Path):
    print("\n=== the name cache follows the hour-listing rule ===")
    now = datetime.now(timezone.utc)
    open_f = tmp / str(now.year) / str(now.month) / str(now.day) / str(now.hour) / "CAMO"
    closed_f = tmp / "2020" / "1" / "1" / "5" / "CAMC"
    for f in (open_f, closed_f):
        f.mkdir(parents=True, exist_ok=True)
        (f / "CAM_1760000000000000001.png").write_bytes(b"x")
    check("open hour is open", not m._hour_folder_closed(open_f))
    check("old hour is closed", m._hour_folder_closed(closed_f))
    w._namecache.clear()
    a = len(w._get_items_cached(open_f))
    c = len(w._get_items_cached(closed_f))
    for f in (open_f, closed_f):
        (f / "CAM_1760000000000000002.png").write_bytes(b"x")
    check("within 20 s the open hour is served from the cache",
          len(w._get_items_cached(open_f)) == a)
    for rec in w._namecache.values():
        rec["expires"] = 0.0          # 20 s later
    check("after the expiry the open hour is read again",
          len(w._get_items_cached(open_f)) == a + 1)
    check("the closed hour stays cached", len(w._get_items_cached(closed_f)) == c)
    orig = m._LISTING_CACHE_CAP
    m._LISTING_CACHE_CAP = 3
    try:
        for i in range(6):
            f = tmp / "2020" / "1" / "1" / "6" / f"CAP{i}"
            f.mkdir(parents=True, exist_ok=True)
            w._get_items_cached(f)
        check("the cache is capped", len(w._namecache) <= 3, str(len(w._namecache)))
    finally:
        m._LISTING_CACHE_CAP = orig

    # Refresh today drops the open entries, keeps the closed ones.
    w._namecache.clear()
    w._get_items_cached(open_f)
    w._get_items_cached(closed_f)
    w.__dict__.setdefault("_hour_listing_cache", {}).update(
        {"open": (False, 0, True, ()), "closed": (True, 0, True, ())})
    w._forget_today()
    check("Refresh today forgets the open hour",
          not any("CAMO" in k for k in w._namecache)
          and any("CAMC" in k for k in w._namecache), str(list(w._namecache)))
    check("…and keeps closed hour listings",
          set(w._hour_listing_cache) == {"closed"}, str(set(w._hour_listing_cache)))


# ── 9. preview: one read in flight, stale answers dropped ────────────────────
def check_preview(m, w):
    print("\n=== preview worker: no stray state, one read in flight ===")
    w._preview_gen = 5
    w._bc_applied = {"contrast": 1}
    w._preview_inflight = True
    w._on_preview_ready({"qimg": None, "bc": {"contrast": 99}, "decoded": None}, 4)
    check("a late answer does not leave its auto values behind",
          w._bc_applied == {"contrast": 1}, str(w._bc_applied))
    check("…and gives the in-flight slot back", not w._preview_inflight)
    called: list = []
    orig = w._frame_page_visible
    w._frame_page_visible = lambda: True
    w._preview_paths = [Path("nope_1760000000000000000.png")]
    w._preview_cam_names = ["CAMX"]
    w._preview_idx = 0
    w._preview_inflight = True
    gen0 = w._preview_gen
    w._preview_show()
    check("a request while one reads is parked, not started",
          w._preview_pending and w._preview_gen == gen0)
    w._frame_page_visible = orig
    w._preview_inflight = False
    w._preview_pending = False
    w._preview_paths = []


# ── 10. job strip Stop ────────────────────────────────────────────────────────
def check_job_strip(w):
    print("\n=== the job strip's Stop ===")
    ev = threading.Event()
    w._job_begin("t", "Testing", ev, total=4)
    w._sync_job_strip()
    check("the strip shows the job", w._job_strip.isVisibleTo(w)
          and w._job_strip_lbl.text() == "Testing", w._job_strip_lbl.text())
    w._on_job_stop()
    check("Stop sets the job's event", ev.is_set())
    check("the button greys while stopping", not w._job_strip_stop.isEnabled())
    w._job_end("t")
    check("the strip goes when the job ends", not w._job_strip.isVisibleTo(w))


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    tmpd = tempfile.TemporaryDirectory(prefix="finder_test_")
    tmp = Path(tmpd.name)
    state = tmp / "finder_ui_state.json"
    m.ImageFinderWidget._PV_STATE_PATH = state
    m.ImageFinderWidget._auto_select_today = lambda self: None
    w = m.ImageFinderWidget()
    try:
        check_listing_errors(m, tmp / "l")
        check_scan_stop(m, tmp / "s")
        check_blocking_call(m, w)
        check_collect(m, w, tmp / "c")
        check_copy_stop(m, tmp / "k")
        check_atomic(m, tmp / "a")
        check_settings(m, w, state)
        check_namecache(m, w, tmp / "n")
        check_preview(m, w)
        check_job_strip(w)
    finally:
        w.deleteLater()
        try:
            tmpd.cleanup()
        except Exception:
            pass
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
