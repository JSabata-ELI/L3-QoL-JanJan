"""Live mode: a camera with no folder yet, an empty window, double delivery, a hung listing.

The report (2026-11-11): "sometimes live mode is on and the program does not read the
folder of some cameras, and I have to restart it — or I switch live on and it is not
really live". Four faults behind it, each reproduced here on a local fake archive:

  1. A camera that had not written anything yet in the picked window went into live
     mode with an EMPTY folder list (the scan keeps only folders that exist). Both
     discovery routes of the poll start from a known folder, so that camera never found
     its new hour folder — until the window was opened again.
  2. Live picked on a window where NO camera had a frame yet stopped at "No images
     found." with live mode off; ticking Live by hand then polled nothing.
  3. A dir-watcher push during a folder listing delivered the same frame twice.
  4. A folder listing that hung (share gone) held the camera's "poll running" flag for
     good: no other listing ever ran for it again.

    python testing/test_live_empty_cam_and_hung_poll.py
"""
import tempfile
import time
from pathlib import Path

import bench_common as B

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def pump(app, seconds: float):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def hour_folder(root: Path, cam: str) -> Path:
    """The archive folder a frame written right now lands in: root/Y/M/D/H/CAM (UTC)."""
    g = time.gmtime()
    return root / str(g.tm_year) / str(g.tm_mon) / str(g.tm_mday) / str(g.tm_hour) / cam


def write_frames(folder: Path, cam: str, n: int, start_ns: int, step_ns: int = 300_000_000):
    from PySide6.QtGui import QImage
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        ts = start_ns + i * step_ns
        p = folder / f"{cam}_{ts:019d}.png"
        img = QImage(16, 16, QImage.Format.Format_Grayscale8)
        img.fill(40 + i)
        img.save(str(p), "PNG")
        out.append(ts)
    return out


class HoldPool:
    """_poll_pool stand-in: runs tasks at once, or holds them while `hold` is set."""

    def __init__(self, real):
        self.real = real
        self.hold = False
        self.held = []

    def start(self, task, *a):
        if self.hold:
            self.held.append(task)
        else:
            self.real.start(task, *a)

    def __getattr__(self, name):
        return getattr(self.real, name)


class Sig:
    """Captures what a poll task emits."""

    class _F:
        def __init__(self):
            self.got = None

        def emit(self, *args):
            self.got = args

    def __init__(self):
        self.found = Sig._F()


def main():
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    tmp = Path(tempfile.mkdtemp(prefix="is_live_empty_"))
    # The whole archive lives under tmp; no real share is touched.
    m.container_root_for_year = lambda year: tmp
    m._DIRWATCH_AVAILABLE = False          # deterministic: arrivals only via the poll
    now_ns = time.time_ns()

    # ── 1a: the helper alone ─────────────────────────────────────────────────────────
    print("\n[1a] clock candidates for a camera with no known folder")
    cands = m.clock_hour_folders_for_cam("CAMB")
    check("first candidate is the current UTC hour folder",
          bool(cands) and cands[0] == hour_folder(tmp, "CAMB"), f"{cands[:1]}")
    check("nothing for a nameless camera", m.clock_hour_folders_for_cam("") == [])

    # ── 1b: the poll task with an empty folder list ─────────────────────────────────
    print("\n[1b] a poll task with NO folders finds the camera's new hour folder")
    fb = hour_folder(tmp, "CAMB")
    tsb = write_frames(fb, "CAMB", 3, now_ns - 2_000_000_000)
    sig = Sig()
    m._CamPollTask(1, [], 0, "CAMB", sig, {}).run()
    got = sig.found.got
    check("the task answered", got is not None)
    if got:
        _ci, items, new_folders, _err = got
        check("the hour folder was discovered", fb in new_folders, f"{new_folders}")
        check("its frames were delivered", [it.ts_ns for it in items] == tsb,
              f"{len(items)} items")

    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    pool = HoldPool(v._poll_pool)
    v._poll_pool = pool

    try:
        # ── 1c: in the real viewer, one camera with frames, one without a folder ─────
        print("\n[1c] live with one camera still blank: it starts following once it writes")
        fa = hour_folder(tmp, "CAMA")
        write_frames(fa, "CAMA", 5, now_ns - 4_000_000_000)
        empty_b = tmp / "nowhere" / "CAMC"          # a folder that does not exist
        v._ts_windows = []
        v._start_multi_cam_scan(["CAMA", "CAMC"], [[fa], [empty_b]], None, True, None)
        ok = B.wait_for(lambda: v._online_mode and len(v._cam_ts) == 2
                        and len(v._cam_ts[0]) == 5, 30.0)
        check("scan finished and live mode is on", ok,
              f"online={v._online_mode} counts={[len(c) for c in v._cam_ts]}")
        check("the blank camera has no folder", v._cam_folder_lists[1] == [],
              f"{v._cam_folder_lists[1]}")
        fc = hour_folder(tmp, "CAMC")
        tsc = write_frames(fc, "CAMC", 2, time.time_ns() - 500_000_000)
        ok = B.wait_for(lambda: len(v._cam_ts[1]) == 2, 20.0)
        check("the blank camera's new folder was found and read", ok,
              f"frames={len(v._cam_ts[1])}")
        check("its folder is now polled", fc in v._cam_folder_lists[1])

        # ── 3: a frame delivered twice (watcher push during a listing) ───────────────
        print("\n[3] a frame pushed by the watcher during a listing is kept once")
        v._cam_last_full_poll_ts = [0.0, 0.0]       # both cameras due now
        v._cam_poll_interval = [m.ONLINE_POLL_MIN_INTERVAL_S] * 2
        pool.hold = True
        new_ts = write_frames(fa, "CAMA", 1, time.time_ns())[0]
        v._online_timer.stop()
        v._online_poll_multi()                      # listing launched, held
        check("a listing for camera A is out", any(t._cam_i == 0 for t in pool.held))
        # The watcher delivers the same file first (called directly — the dir-watcher
        # handler only runs in live mode, and the module flag only gates the threads).
        v._on_dir_watch_new_file(0, str(fa), f"CAMA_{new_ts:019d}.png")
        n_before = len(v._cam_ts[0])
        held, pool.held = pool.held, []
        for t in held:
            t.run()
        pump(app, 0.3)
        check("the frame is on camera A's list once",
              v._cam_ts[0].count(new_ts) == 1, f"count={v._cam_ts[0].count(new_ts)}")
        check("no frame was added by the late listing", len(v._cam_ts[0]) == n_before,
              f"{n_before} -> {len(v._cam_ts[0])}")

        # ── 4: a hung listing is given up and replaced ───────────────────────────────
        print("\n[4] a listing hung for a minute is given up, a fresh one starts")
        now = time.monotonic()
        v._cam_poll_running[0] = True
        v._cam_last_full_poll_ts[0] = now - m.ONLINE_POLL_ABANDON_S - 1
        tok_before = v._cam_poll_token[0]
        v._online_poll_multi()
        check("a fresh listing was launched for camera A",
              any(t._cam_i == 0 for t in pool.held), f"held={len(pool.held)}")
        check("the given-up listing is remembered", bool(v._cam_poll_abandoned[0]))
        check("the token moved on", v._cam_poll_token[0] == tok_before + 1)
        # A second hang soon after does not give up again while the first is still out…
        v._cam_last_full_poll_ts[0] = time.monotonic() - m.ONLINE_POLL_ABANDON_S - 1
        n_held = len(pool.held)
        v._online_poll_multi()
        check("no third listing while one given-up listing is fresh",
              sum(1 for t in pool.held if t._cam_i == 0) == 1,
              f"held={len(pool.held)} (was {n_held})")
        # …but once the given-up one has been out 3 × the limit (it may never come
        # back), a further hang IS given up — the camera must never stop being polled.
        v._cam_poll_abandoned[0] = time.monotonic() - 3 * m.ONLINE_POLL_ABANDON_S - 1
        v._cam_poll_running[0] = True
        v._cam_last_full_poll_ts[0] = time.monotonic() - m.ONLINE_POLL_ABANDON_S - 1
        v._online_poll_multi()
        check("a long-gone given-up listing does not block the camera forever",
              sum(1 for t in pool.held if t._cam_i == 0) == 2,
              f"held={sum(1 for t in pool.held if t._cam_i == 0)}")
        pool.held = [t for t in pool.held if t._cam_i != 0] + \
            [t for t in pool.held if t._cam_i == 0][-1:]
        # The fresh listing answers: it — and only it — clears the flag.
        fresh = [t for t in pool.held if t._cam_i == 0]
        pool.held = [t for t in pool.held if t._cam_i != 0]
        for t in fresh:
            t.run()
        pump(app, 0.2)
        check("the fresh listing cleared the running flag", v._cam_poll_running[0] is False)
        pool.hold = False
        pool.held = []

        # ── 2: live picked on a window where nobody has a frame yet ──────────────────
        print("\n[2] live on a completely empty window waits, then follows")
        e1, e2 = tmp / "nowhere" / "CAME1", tmp / "nowhere" / "CAME2"
        v._start_multi_cam_scan(["CAME1", "CAME2"], [[e1], [e2]], None, True, None)
        ok = B.wait_for(lambda: v._online_mode, 20.0)
        check("live mode is ON although nothing was found", ok)
        check("it says it is waiting, uncut",
              v.lbl_filename.text() == "Waiting for images", repr(v.lbl_filename.text()))
        check("the Live button is usable", v._btn_auto_follow.isEnabled())
        check("the slider is still off (nothing to show)", not v.slider.isEnabled())
        fe = hour_folder(tmp, "CAME2")
        write_frames(fe, "CAME2", 3, time.time_ns() - 900_000_000)
        ok = B.wait_for(lambda: len(v.items) == 3, 20.0)
        check("the first frames arrived", ok, f"items={len(v.items)}")
        pump(app, 0.3)
        check("the setup finished: slider on", v.slider.isEnabled())
        check("no longer waiting", not getattr(v, "_live_waiting_first", True))
        check("still live", v._online_mode and v._btn_auto_follow.isChecked())
    finally:
        try:
            v._stop_online_mode()
            v.close()
        except Exception:
            pass

    print("\n" + ("ALL PASS" if not FAILURES else f"{len(FAILURES)} FAILURE(S):"))
    for f in FAILURES:
        print("  -", f)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
