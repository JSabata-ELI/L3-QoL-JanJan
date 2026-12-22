"""A new Time window keeps the cameras where they are on screen.

The complaint (16.12.2026): six PFM cameras in a 3 + 3 grid; after picking a new time
window the tiles came back in a different order (013 026 014 / 025 017 022 instead of
013 017 025 / 022 014 026). The reload asked the layout store, which says "arrange
automatically" for a set never dragged by hand, and the automatic packer re-searched
the order from name-hint aspects.

What is pinned here:

  * on_screen_config() freezes exactly the arrangement on screen, for the same set.
  * Rebuilding the grid with it puts every tile back on its own rectangle.
  * It is refused for a different camera set (that one asks the store as before).
  * "Reset layout" keeps the base the cameras were first opened with.
  * The reload uses it (source check of Viewer._reload_with_last_cameras).
  * The live automatic packer honours "List order" like the picker's board.

Usage:

    python testing/test_time_window_keeps_camera_order.py

Exit code is 1 when a claim fails.
"""

import inspect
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

_TMP = tempfile.mkdtemp(prefix="eli_tw_order_test_")
os.environ["APPDATA"] = _TMP
os.environ["IMAGE_TOOLS_NO_KNOWN_CAMERAS"] = "1"

import is_t as sl                                     # noqa: E402
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget   # noqa: E402

CAMS = ["C03-013-PFM1NF-_-IMG", "C03-017-PFM10NF-_-IMG", "C03-025-PFM5NF-_-IMG",
        "C03-022-PFM8NF-_-IMG", "C03-014-PFM4NF-_-IMG", "C03-026-PFM11NF-_-IMG"]

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  - " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def settle(app, n=8):
    for _ in range(n):
        app.processEvents()


def rects(grid):
    return {cv.cam_name: (cv.x(), cv.y(), cv.width(), cv.height())
            for cv in grid._cam_views}


def worst_off(a, b):
    return max(abs(p - q) for k in a for p, q in zip(a[k], b[k]))


def test_grid(app):
    print("Same cameras, new window: tiles stay put")
    host = QWidget()
    host.resize(1600, 800)
    hl = QVBoxLayout(host)
    hl.setContentsMargins(0, 0, 0, 0)
    grid = sl.MultiCameraGrid(host)
    hl.addWidget(grid)
    host.show()
    settle(app)
    grid.setup_cameras(list(CAMS), layout_config=None)      # automatic, like the report
    settle(app, 12)
    before = rects(grid)
    check(grid._layout_opened is None, "opened automatic")

    cfg = grid.on_screen_config(list(CAMS))
    check(cfg is not None and len(cfg.entries) == len(CAMS), "the screen is frozen")
    check(grid.on_screen_config(list(reversed(CAMS))) is None,
          "a different order is not the same set")
    check(grid.on_screen_config(CAMS[:5]) is None, "a different set is refused")

    grid.setup_cameras(list(CAMS), layout_config=cfg)       # what the reload does
    settle(app, 12)
    after = rects(grid)
    off = worst_off(before, after)
    check(off <= 2, "every tile is back on its own rectangle", f"worst {off} px")
    check(grid._layout_opened is None, "Reset layout still lands on automatic")

    # The scan-done rebuild hands the live config back in — still the same place.
    grid.setup_cameras(list(CAMS), layout_config=grid._layout_config)
    settle(app, 12)
    off = worst_off(before, rects(grid))
    check(off <= 2, "the rebuild after the scan keeps it too", f"worst {off} px")
    host.close()


def test_reload_uses_it():
    print("The reload asks the screen first")
    src = inspect.getsource(sl.Viewer._reload_with_last_cameras)
    i_screen = src.find("on_screen_config(")
    i_store = src.find("load_config_for_names(")
    check(i_screen >= 0, "on_screen_config is called")
    check(0 <= i_screen < i_store, "before the store is asked")


def test_auto_packer_keeps_order():
    print("The live packer honours List order")
    src = inspect.getsource(sl._AutoLayoutContainer._apply)
    check("keep_order=layout_keeps_order()" in src, "keep_order passed")


if __name__ == "__main__":
    app = QApplication.instance() or QApplication([])
    test_grid(app)
    test_reload_uses_it()
    test_auto_packer_keeps_order()
    print()
    print("FAILED: " + "; ".join(FAILURES) if FAILURES else "all passed")
    sys.exit(1 if FAILURES else 0)
