"""Measuring survives worker processes that die or hang (29 Oct 2026: every worker of a
scan vanished at 9.7 % and the scan waited for them forever).

Scripted with a fake job instead of real frames:
  - a frame that takes its worker down ONCE — measured again, nothing lost;
  - a frame that hangs its worker once — the stall is noticed, measured again;
  - a frame that takes its worker down EVERY time — the only frame left unread, named
    in the log;
  - every other frame measured exactly once and handed on in file order.

Uses two worker processes and no windows. Run from the program folder:
    python testing/test_worker_crash.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as pm  # noqa: E402

S = pm._NS_PER_S
T0 = 1_782_281_299_000_000_000
N = 200
FLAKY, HANG, CRASH = 50, 120, 170


def fake_job(rects: list, tasks: list) -> list:
    """Stands in for `pm_measure.measure_chunk`; runs in the worker processes."""
    out = []
    for ts, path in tasks:
        name = Path(path).name
        marker = Path(path).with_suffix(".done")
        if name.startswith("flaky") and not marker.exists():
            marker.write_text("x")
            os._exit(3)
        if name.startswith("hang") and not marker.exists():
            marker.write_text("x")
            time.sleep(120)
        if name.startswith("crash"):
            os._exit(3)
        out.append((ts, [1.0], 1.0, [1.0]))
    return out


class _Worker(pm._ScanWorker):
    _JOB = staticmethod(fake_job)
    _STALL_S = 5.0


failures = []


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def scan(names: dict) -> tuple:
    """(log lines, sample times, errors, finished) of one scan over N fake frames."""
    tmp = Path(tempfile.mkdtemp(prefix="pm_crash_"))
    files = [(T0 + i * S, tmp / f"{names.get(i, 'f')}{i:04d}.png") for i in range(N)]
    sig = pm._ScanSignals()
    logs, samples, errors, finished = [], [], [], []
    sig.log_msg.connect(logs.append)
    sig.samples.connect(samples.extend)
    sig.error.connect(errors.append)
    sig.finished.connect(lambda: finished.append(True))
    roi = pm.RoiDefinition(name="A1", x=0, y=0, w=1, h=1)
    w = _Worker(sig, files, [roi], [0], 0)
    w._MAX_WORKERS = 2
    t = time.monotonic()
    w.run()
    _say(f"  ({time.monotonic() - t:.1f} s)")
    for line in logs:
        _say("    log: " + line)
    return logs, [sp.ts_ns for sp in samples], errors, bool(finished)


def main():
    from PySide6.QtCore import QCoreApplication
    _app = QCoreApplication.instance() or QCoreApplication([])

    _say("A worker going down once, and a frame that takes it down every time")
    logs, got, errors, finished = scan({FLAKY: "flaky", CRASH: "crash"})
    check("finished, no error", (finished, errors), (True, []))
    want = [T0 + i * S for i in range(N) if i != CRASH]
    check("every frame but the always-crashing one, once, in order", got == want, True)
    check("the worker going down was logged",
          any("ended abruptly" in x for x in logs), True)
    check("the unread frame is named",
          any("left unread" in x and f"crash{CRASH:04d}" in x for x in logs), True)

    _say("\nA worker that hangs")
    logs, got, errors, finished = scan({HANG: "hang"})
    check("finished, no error", (finished, errors), (True, []))
    check("every frame, once, in order", got == [T0 + i * S for i in range(N)], True)
    check("the hang was logged", any("no frame finished" in x for x in logs), True)

    _say("\nStop ends the workers at once, also the ones busy with a frame")
    pool = pm._MeasurePool()
    ex = pool.get(2, light=False)
    futs = [ex.submit(time.sleep, 30) for _ in range(2)]
    t = time.monotonic()
    while not any(f.running() for f in futs) and time.monotonic() - t < 20:
        time.sleep(0.1)
    procs = list(getattr(ex, "_processes", {}).values())
    pool.close()          # what the end of a scan does …
    pool.stop()           # … and Stop afterwards must still end them
    t = time.monotonic()
    for pr in procs:
        pr.join(timeout=5)
    check("every worker gone within seconds", [pr.is_alive() for pr in procs],
          [False] * len(procs))
    check("...well before their 30 s job", time.monotonic() - t < 10, True)
    try:
        pool.get(2, light=False)
        refused = False
    except RuntimeError:
        refused = True
    check("a stopped pool starts no new workers", refused, True)

    _say("\nListing an hour folder: missing is empty, unreadable is said so")
    from datetime import datetime, timezone
    tmp = Path(tempfile.mkdtemp(prefix="pm_list_"))
    lister = pm._FileScanWorker(None, tmp, "CAM", 0, 2 ** 62, 0, [0], 0)
    lister._LIST_RETRY_S = 0.0
    hour = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
    lister._hour_folder = lambda _h: tmp / "missing"
    check("a missing folder: empty, no error", lister._list_hour(hour), ([], ""))
    ok_dir = tmp / "ok"
    ok_dir.mkdir()
    (ok_dir / f"x_{T0}.png").write_bytes(b"0" * 10)
    lister._hour_folder = lambda _h: ok_dir
    entries, err = lister._list_hour(hour)
    check("a folder with one frame", (len(entries), err), (1, ""))
    not_dir = tmp / "file_not_folder"
    not_dir.write_text("x")
    lister._hour_folder = lambda _h: not_dir
    entries, err = lister._list_hour(hour)
    check("a folder that cannot be listed: empty, WITH the reason",
          (entries, bool(err)), ([], True))
    _say("")
    _say("ALL PASS" if not failures else f"{len(failures)} FAILED: {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
