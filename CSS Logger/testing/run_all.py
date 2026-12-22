"""Run every CSS Logger test, one at a time, each in its own process.

Most test files here are scripts (they print PASS/FAIL and end with a non-zero
exit code on a failure), so pytest finds nothing in them, or reports green
while a check failed. This runner judges each file by its exit code instead.

    python testing/run_all.py               all offline tests
    python testing/run_all.py smoke spectra only files whose name contains a word
    python testing/run_all.py --network     also the probes that ask the real archiver
    python testing/run_all.py --render      also the tests that draw a real window

Every test runs with QT_QPA_PLATFORM=offscreen (no window, nothing takes the
keyboard focus), one after another — never in parallel, they are heavy. A test
that hard-sets the Windows backend draws a real window and is skipped unless
--render is given. Each one gets TIMEOUT_S seconds.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
TIMEOUT_S = 600

# Probes that ask the real archiver: their result depends on the network.
NETWORK = {"test_count_param.py"}

_RENDER_MARK = 'os.environ["QT_QPA_PLATFORM"] = "windows"'


def _tests(words):
    files = sorted(HERE.glob("test_*.py"))
    if words:
        files = [f for f in files if any(w.lower() in f.name.lower() for w in words)]
    return files


def main(argv) -> int:
    network = "--network" in argv
    render = "--render" in argv
    words = [a for a in argv if not a.startswith("--")]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
    passed, failed, skipped = [], [], []
    t_all = time.time()
    for f in _tests(words):
        if f.name in NETWORK and not network:
            skipped.append((f.name, "network"))
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if _RENDER_MARK in text and not render:
            skipped.append((f.name, "draws a real window"))
            continue
        t0 = time.time()
        try:
            r = subprocess.run([sys.executable, str(f)], cwd=str(APP), env=env,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=TIMEOUT_S)
            ok, tail = r.returncode == 0, (r.stdout + r.stderr)[-1500:]
        except subprocess.TimeoutExpired:
            ok, tail = False, f"timed out after {TIMEOUT_S} s"
        dt = time.time() - t0
        print(f"{'PASS' if ok else 'FAIL'}  {f.name}  ({dt:.0f} s)", flush=True)
        (passed if ok else failed).append((f.name, tail))
    print()
    for name, why in skipped:
        print(f"skipped  {name}  ({why})")
    for name, tail in failed:
        print(f"\n===== {name} =====\n{tail}")
    print(f"\n{len(passed)} passed, {len(failed)} failed, {len(skipped)} skipped "
          f"in {time.time() - t_all:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
