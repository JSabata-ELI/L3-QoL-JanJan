"""The Workshop's Images table under real mouse clicks.

Checked:

  * **The table: marks, name, number.** No tick columns; the collage is chosen in
    the picker window, and two picked images add the Collage row at the top (one
    cell over the whole row) and show the collage. The newest image is the top row.
  * **A clicked row is on screen, whole, and the edit is seen.** A click on an image
    row shows that image fitted to the canvas (not at the collage's zoom);
    Brightness changes the picture. The collage and each image keep their own zoom.
  * **On the collage, a display setting goes to every image in it** — only that
    setting.

Runs on the offscreen platform: the window is never on screen, no focus is taken.

Not shipped: the builder keeps test_* out of the bundle.

Usage:

    python testing/test_images_table_pick.py

Exit code is 1 when a claim fails.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# A scratch APPDATA, so the test never touches the real Workshop settings.
_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_table_pick_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402


FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def _pump(seconds: float = 0.0):
    end = time.monotonic() + seconds
    while True:
        QApplication.processEvents()
        if time.monotonic() >= end:
            break
        time.sleep(0.01)


def _img(level):
    a = np.zeros((60, 80, 3), np.uint8)
    a[:, :] = level
    return a


def _click(t, row, col):
    """Press, let the event loop run (as between a real press and release), release."""
    pos = t.visualItemRect(t.item(row, col)).center()
    QTest.mousePress(t.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, pos)
    _pump(0.05)
    QTest.mouseRelease(t.viewport(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, pos)
    _pump(0.1)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    panel.show()                     # offscreen: nothing on screen, no focus taken
    _pump(0.1)

    for i in range(12):
        panel.receive_image(_img(40 + 5 * i), f"img{i + 1}")
    _pump(0.1)
    t = panel._img_table
    cv = panel._canvas

    def ticked():
        """Images in the collage by their place in the list (0 = first image)."""
        return [i for i, s in enumerate(panel._collage_order) if s.in_collage]

    def row_of(i):
        return i + panel._row_offset()

    print("Marks, name and number; the collage picked in the picker")
    check(t.columnCount() == 3, "the table has three columns", f"{t.columnCount()}")
    check(panel._active == 11 and ticked() == [], "the newest image is active, none picked",
          f"active {panel._active}, picked {ticked()}")
    check(panel._collage_order[0] is panel._slots[11] and t.currentRow() == 0,
          "the newest image is the top row, and marked")
    sb = t.verticalScrollBar()
    check(sb.maximum() > 0, "the list is longer than the table", f"max {sb.maximum()}")
    o = panel._collage_order
    panel._apply_picks([o[0]], [], None)
    _pump()
    check(ticked() == [0] and not cv.comparing() and t.rowCount() == 12,
          "one picked: no collage row yet")
    panel._apply_picks([o[0], o[11]], [], None)
    _pump()
    check(ticked() == [0, 11], "two picked", f"picked {ticked()}")
    check(t.rowCount() == 13 and "Collage" in t.item(0, panel._C_MARKS).text(),
          "two picked: the collage is the first row")
    check(cv.comparing() and t.currentRow() == 0,
          "a changed collage is shown, its row marked")

    print("A clicked row is on screen, whole, with its own zoom")
    sb.setValue(0)
    _pump()
    cv._zoom_at(cv.rect().center(), 2.0)            # the collage zoomed in
    coll_zoom = cv.zoom_percent()
    _click(t, row_of(4), panel._C_NAME)
    k = panel._slot_index(o[4])                     # the fifth row: img8
    check(panel._active == k and not cv.comparing(), "the fifth row alone on screen",
          f"active {panel._active}")
    check(ticked() == [0, 11], "the Collage ticks are kept", f"ticked {ticked()}")
    w, h = cv._img_size()
    r = cv._img_rect()
    check(r.width() <= cv.width() + 1 and r.height() <= cv.height() + 1
          and r.left() >= -1 and r.top() >= -1,
          "the image fits the canvas whole, not the collage's zoom",
          f"{r.width():.0f}×{r.height():.0f} in {cv.width()}×{cv.height()}")
    before = cv.display_image().pixelColor(10, 10).name()
    panel._bright_sl.setValue(80)
    _pump(0.2)
    after = cv.display_image().pixelColor(10, 10).name()
    check(before != after, "Brightness changes the picture on screen",
          f"{before} -> {after}")
    check(panel._slots[k].view.brightness == 80 and
          all(s.view.brightness == 0 for i, s in enumerate(panel._slots) if i != k),
          "only the edited image got the brightness")
    cv._zoom_at(cv.rect().center(), 1.5)
    img_zoom = cv.zoom_percent()

    _click(t, 0, panel._C_MARKS)            # the collage row: one cell
    check(cv.comparing(), "the collage row shows the collage")
    check(abs(cv.zoom_percent() - coll_zoom) < 0.01,
          "the collage comes back at its own zoom",
          f"{cv.zoom_percent():.1f} vs {coll_zoom:.1f}")
    _click(t, row_of(4), panel._C_NAME)
    check(abs(cv.zoom_percent() - img_zoom) < 0.01,
          "the image comes back at its own zoom",
          f"{cv.zoom_percent():.1f} vs {img_zoom:.1f}")

    print("A display setting on the collage goes to every image in it")
    _click(t, 0, panel._C_MARKS)
    panel._contrast_sl.setValue(40)
    _pump(0.2)
    check([panel._slots[i].view.contrast for i in (0, 11)] == [40, 40]
          and panel._slots[k].view.contrast == 0,
          "Contrast: both collage images, not the others")
    check(panel._slots[0].view.brightness == 0,
          "the other settings of each image are left as they were")

    _ = app
    print()
    print("FAILED: " + ", ".join(FAILURES) if FAILURES else "All checks passed.")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
