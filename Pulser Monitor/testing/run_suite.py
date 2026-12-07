"""Run every test_*.py in this folder, each in its own process, without a screen.

    python testing/run_suite.py              (all)
    python testing/run_suite.py blinks rates (only files whose name contains a word)

Prints one line per file and the tail of the output of each failure. Exit code 1 when
any file fails. No window is ever shown (QT_QPA_PLATFORM=offscreen for every file).
"""
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    try:                    # the console may be cp1250: never fail on an arrow in a test
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    words = sys.argv[1:]
    files = sorted(p for p in HERE.glob("test_*.py")
                   if not words or any(w in p.stem for w in words))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
    env.pop("PULSER_MONITOR_HISTORY_DIR", None)
    env.pop("PULSER_MONITOR_LIBRARY_DIR", None)
    failed = []
    t_all = time.time()
    for p in files:
        t0 = time.time()
        try:
            r = subprocess.run([sys.executable, str(p)], cwd=str(HERE.parent), env=env,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=1800)
            ok, out = r.returncode == 0, (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired:
            ok, out = False, "TIMEOUT after 30 min"
        print(f"{'ok  ' if ok else 'FAIL'} {p.name:<40} {time.time() - t0:6.1f} s", flush=True)
        if not ok:
            failed.append((p.name, out))
    for name, out in failed:
        print(f"\n===== {name}")
        print("\n".join(out.strip().splitlines()[-25:]))
    print(f"\n{len(files) - len(failed)} of {len(files)} passed in "
          f"{(time.time() - t_all) / 60:.1f} min")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
