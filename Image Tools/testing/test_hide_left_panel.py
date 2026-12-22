"""The strip beside the Image Slider's left panel hides and shows the panel.

What is pinned here:

  * The strip sits flush against the panel (same wrapper, no layout gap).
  * A click hides the panel and the cameras get the width; a second brings it back.
  * The choice is remembered in slider_ui_state.json and a new Slider starts with it.
  * The strip's arrow and tooltip follow the state.

Usage:

    python testing/test_hide_left_panel.py

Exit code is 1 when a claim fails.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = tempfile.mkdtemp(prefix="eli_hide_panel_test_")
os.environ["APPDATA"] = _TMP
os.environ["IMAGE_TOOLS_NO_KNOWN_CAMERAS"] = "1"

import is_t as sl                                     # noqa: E402
from PySide6.QtWidgets import QApplication            # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  - " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def settle(app, n=10):
    for _ in range(n):
        app.processEvents()


def new_viewer(app):
    sl.Viewer._UI_STATE_SHARED = None          # as after a restart
    v = sl.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.resize(1400, 900)
    v.show()
    settle(app)
    return v


def main():
    app = QApplication.instance() or QApplication([])
    v = new_viewer(app)
    strip = v._panel_strip
    print("The strip")
    check(strip.parentWidget() is v._left_wrap
          and v._left_col.parentWidget() is v._left_wrap, "strip and panel share a wrapper")
    gap = strip.x() - (v._left_col.x() + v._left_col.width())
    check(gap == 0, "strip flush against the panel", f"gap {gap} px")
    check(strip.toolTip() == "Hide panel", "tooltip says Hide panel")
    check(v._left_col.isVisible(), "panel shown by default")

    print("Hide")
    w_before = v._right_panel.width()
    strip.click()
    settle(app)
    check(not v._left_col.isVisible(), "panel hidden")
    check(strip.isVisible(), "the strip stays to bring it back")
    check(strip.toolTip() == "Show panel", "tooltip says Show panel")
    gained = v._right_panel.width() - w_before
    check(gained >= 250, "cameras got the width", f"+{gained} px")
    path = sl.Viewer._UI_STATE_PATH
    saved = json.loads(path.read_text(encoding="utf-8"))
    check(saved.get("left_panel_hidden") is True, "remembered as hidden")
    v.close()

    print("Restart")
    v2 = new_viewer(app)
    check(not v2._left_col.isVisible(), "a new Slider starts with the panel hidden")
    check(v2._panel_strip.toolTip() == "Show panel", "its strip offers Show panel")
    v2._panel_strip.click()
    settle(app)
    check(v2._left_col.isVisible(), "a click brings it back")
    saved = json.loads(path.read_text(encoding="utf-8"))
    check(saved.get("left_panel_hidden") is False, "remembered as shown")
    v2.close()


if __name__ == "__main__":
    main()
    print()
    print("FAILED: " + "; ".join(FAILURES) if FAILURES else "all passed")
    sys.exit(1 if FAILURES else 0)
