"""Pulser Monitor away from the lab network (operator, 17 Dec 2026: "at home, history only,
images not loading is fine — but nothing may shut the program down").

Runs the real window hidden (QT_QPA_PLATFORM=minimal:enable_fonts: nothing on screen, the
keyboard focus is never taken) with the lab network cut off:
  - every network connection (archiver, proxy archives) waits --net-delay s and fails,
    as an unreachable 10.x host does from home;
  - every file access on the image share (users-L3.tier0.lcs.local) waits --share-delay s
    and fails, as an unresolvable server does.
Then shows a window from the real library (only read), steps through every array and
every tab, and opens the playback of a stretch.

Reported:
  - every exception nobody caught (sys.excepthook, threading.excepthook) — these are the
    ones that could end the program;
  - every network / share access made on the WINDOW's thread (each one freezes the window
    for as long as the host takes to fail), with where it came from;
  - beats of a 20 ms heartbeat late by more than --gap s.

    python testing/test_offline_history.py --start "2026-12-01 07:00" --end "2026-12-01 12:00"
"""
import argparse
import collections
import os
import socket
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pm_library  # noqa: E402

os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(pm_library.default_folder()))

_OURS = ("main.py", "pm_library.py", "pm_measure.py", "pm_ptm1.py")
_MAIN_ID = threading.get_ident()
_LOG_LOCK = threading.Lock()
NET_CALLS: list = []        # (kind, on window thread, where)
UNCAUGHT: list = []         # text


def _where(depth: int = 5) -> str:
    out = []
    for fs in reversed(traceback.extract_stack()[:-2]):
        if os.path.basename(fs.filename) in _OURS:
            out.append(f"{fs.name}:{fs.lineno}")
            if len(out) >= depth:
                break
    return " < ".join(out) or "(not our code)"


def _note(kind: str) -> None:
    with _LOG_LOCK:
        NET_CALLS.append((kind, threading.get_ident() == _MAIN_ID, _where()))


def _is_share(p) -> bool:
    try:
        s = os.fsdecode(p) if not isinstance(p, int) else ""
    except Exception:
        return False
    return "users-l3" in s.lower().replace("\\", "/")


def _cut_network(net_delay: float, share_delay: float) -> None:
    real_connect = socket.socket.connect
    real_cc = socket.create_connection

    def connect(self, addr, *a, **k):
        host = addr[0] if isinstance(addr, tuple) else str(addr)
        if host in ("127.0.0.1", "localhost", "::1"):
            return real_connect(self, addr, *a, **k)
        _note(f"net {host}")
        time.sleep(net_delay)
        raise TimeoutError("timed out (offline test)")

    def create_connection(addr, *a, **k):
        if addr and addr[0] in ("127.0.0.1", "localhost", "::1"):
            return real_cc(addr, *a, **k)
        _note(f"net {addr[0]}")
        time.sleep(net_delay)
        raise TimeoutError("timed out (offline test)")

    socket.socket.connect = connect
    socket.create_connection = create_connection

    def wrap(mod, name):
        real = getattr(mod, name)

        def f(p, *a, **k):
            if _is_share(p):
                _note(f"share {name}")
                time.sleep(share_delay)
                raise FileNotFoundError(2, "The network path was not found (offline test)",
                                        os.fsdecode(p))
            return real(p, *a, **k)
        setattr(mod, name, f)

    for name in ("stat", "scandir", "listdir", "lstat", "open"):
        wrap(os, name)
    import builtins
    wrap(builtins, "open")
    from PIL import Image as _PI
    wrap(_PI, "open")


def _hooks() -> None:
    def hook(t, v, tb):
        UNCAUGHT.append("".join(traceback.format_exception(t, v, tb)))
    sys.excepthook = hook

    def thook(args):
        UNCAUGHT.append(f"[thread {args.thread.name}] " + "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    threading.excepthook = thook


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--net-delay", type=float, default=3.0)
    ap.add_argument("--share-delay", type=float, default=1.0)
    ap.add_argument("--gap", type=float, default=0.5)
    ap.add_argument("--max-min", type=float, default=20.0)
    args = ap.parse_args()

    def _dt(s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M" if " " in s else "%Y-%m-%d")

    _cut_network(args.net_delay, args.share_delay)
    _hooks()

    import main as pm
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QTabWidget, QDialog

    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    msgs: list = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a, **k: msgs.append(("INFO", a[1:3])))
    QMessageBox.warning = staticmethod(lambda *a, **k: msgs.append(("WARNING", a[1:3])))
    QMessageBox.critical = staticmethod(lambda *a, **k: msgs.append(("CRITICAL", a[1:3])))
    QDialog.exec = lambda self: msgs.append(("DIALOG", self.windowTitle())) or 0

    t0 = time.perf_counter()
    w = pm.PulserMonitorWidget()
    print(f"window built in {time.perf_counter() - t0:.1f} s")
    w.resize(1600, 950)
    w.show()
    app.processEvents()
    w._start_dt, w._end_dt = _dt(args.start), _dt(args.end)

    st = dict(beat=time.perf_counter(), done=False)
    gaps: list = []

    def _beat():
        st["beat"] = time.perf_counter()
    hb = QTimer()
    hb.setInterval(20)
    hb.timeout.connect(_beat)
    hb.start()

    def _watch():
        cur = None
        while not st["done"]:
            time.sleep(0.05)
            late = time.perf_counter() - st["beat"]
            if late > args.gap:
                if cur is None:
                    f = sys._current_frames().get(_MAIN_ID)
                    wh = ""
                    if f is not None:
                        wh = " < ".join(f"{x.name}:{x.lineno}" for x in reversed(
                            traceback.extract_stack(f))
                            if os.path.basename(x.filename) in _OURS)
                    cur = [st["beat"] - t0, 0.0, wh[:200]]
                cur[1] = late
            elif cur is not None:
                gaps.append(tuple(cur))
                cur = None
    threading.Thread(target=_watch, daemon=True).start()

    def _busy():
        return (getattr(w, "_scanning", False) or getattr(w, "_report_busy", False)
                or bool(getattr(w, "_prebuild", None))
                or getattr(w, "_prebuild_ticking", False))

    def _wait_quiet(limit_s: float, quiet_s: float = 2.0):
        end = time.perf_counter() + limit_s
        since = None
        while time.perf_counter() < end:
            app.processEvents()
            time.sleep(0.02)
            if _busy():
                since = None
            elif since is None:
                since = time.perf_counter()
            elif time.perf_counter() - since > quiet_s:
                return True
        return False

    _wait_quiet(30)
    print("showing from library …")
    w._show_from_library()
    ok = _wait_quiet(args.max_min * 60, 3.0)
    print(f"library shown ({'quiet' if ok else 'STILL BUSY'}) at "
          f"{time.perf_counter() - t0:.0f} s")

    # Every tab of every tab bar, for every array page shown.
    tabs = [t for t in w.findChildren(QTabWidget)]
    print(f"stepping through {len(tabs)} tab bars …")
    for tw in tabs:
        try:
            for i in range(tw.count()):
                tw.setCurrentIndex(i)
                _wait_quiet(60, 0.5)
        except RuntimeError:
            pass
    # Every array the (hidden) array chooser offers, each with every tab.
    keys = list(w._results_by_camera)
    combo = w._result_cam_combo
    for i in range(combo.count()):
        print(f"  array {combo.itemText(i)}")
        combo.setCurrentIndex(i)
        _wait_quiet(120, 0.5)
        for tw in [t for t in w.findChildren(QTabWidget)]:
            try:
                for j in range(tw.count()):
                    tw.setCurrentIndex(j)
                    _wait_quiet(60, 0.5)
            except RuntimeError:
                pass
    # The images of events and stops (from the share), on every evidence panel.
    shown = 0
    for panel in w.findChildren(pm._EvidencePanel):
        a = getattr(panel, "_analysis", None)
        if a is None:
            continue
        try:
            for r, st_ in enumerate(a.stats):
                if st_.events:
                    panel.show_event(r, st_.events, 0)
                    shown += 1
                    _wait_quiet(30, 1.5)
                    break
            if a.trips:
                panel.show_stop(a.trips, 0)
                shown += 1
                _wait_quiet(30, 1.5)
        except Exception as exc:
            UNCAUGHT.append(f"evidence panel raised: {traceback.format_exc()}")
    print(f"event/stop images asked for: {shown}")
    # Playback of a stretch (images from the share).
    if keys:
        lo, hi = w._window_ns()
        print("opening playback …")
        try:
            w._open_playback(keys[0], lo + 3600 * 10**9, lo + 3660 * 10**9)
        except Exception as exc:
            UNCAUGHT.append(f"_open_playback raised: {exc!r}")
        _wait_quiet(60, 3.0)
        if w._play_win is not None:
            w._play_win.close()
            _wait_quiet(10, 1.0)

    st["done"] = True
    print(f"\nwhole run {time.perf_counter() - t0:.0f} s")
    print(f"\nUNCAUGHT exceptions: {len(UNCAUGHT)}")
    for u in UNCAUGHT[:20]:
        print(u)
    print(f"\nmessage boxes / dialogs: {len(msgs)}")
    for m in msgs[:20]:
        print("  ", m)
    gui = collections.Counter((k, wh) for k, on, wh in NET_CALLS if on)
    bg = collections.Counter(k for k, on, wh in NET_CALLS if not on)
    print(f"\nnetwork/share on the WINDOW thread: {sum(gui.values())}")
    for (k, wh), n in gui.most_common(30):
        print(f"  x{n:<4} {k:22s} {wh}")
    print(f"\nnetwork/share on other threads: {dict(bg)}")
    print(f"\nwindow not answering > {args.gap} s: {len(gaps)} times")
    for s, d, wh in sorted(gaps, key=lambda g: -g[1])[:15]:
        print(f"  at {s:7.1f} s  {d:5.1f} s  {wh}")
    print("\nRESULT:", "PASS" if not UNCAUGHT and not gui else "PROBLEMS")


if __name__ == "__main__":
    main()
