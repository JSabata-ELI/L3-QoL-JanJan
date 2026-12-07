"""Live check of the unattended sign-in window: does it take the focus?

Runs edge_cdp.renew(quiet=True) once against the real portal and records the
foreground window every 0.1 s while it runs. Saves NOTHING (renew only returns
the cookie line; quiet_renew is the one that saves).

    python testing/probe_quiet_signin.py
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import edge_cdp  # noqa: E402
import okbase_menu as om  # noqa: E402

user32 = ctypes.windll.user32


def title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def main() -> int:
    before = user32.GetForegroundWindow()
    print(f"foreground before: {title(before)!r}")
    seen: dict[int, str] = {}
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            hwnd = user32.GetForegroundWindow()
            if hwnd != before and hwnd not in seen:
                seen[hwnd] = title(hwnd)
            time.sleep(0.1)

    threading.Thread(target=watch, daemon=True).start()
    account = str(om.load_user_settings().get("okbase_account") or "")
    t0 = time.monotonic()
    line, err = edge_cdp.renew(account=account, quiet=True,
                               timeout_s=edge_cdp.QUIET_TIMEOUT_S,
                               progress=lambda t: print(f"  {t}"))
    stop.set()
    print(f"took {time.monotonic() - t0:.1f} s")
    print(f"sign-in: {'got a cookie line' if line else 'none'}"
          f"{' — ' + err if err else ''}")
    if seen:
        print("FOCUS TAKEN by:", seen)
        return 1
    print("focus never left the window it was in")
    return 0


if __name__ == "__main__":
    sys.exit(main())
