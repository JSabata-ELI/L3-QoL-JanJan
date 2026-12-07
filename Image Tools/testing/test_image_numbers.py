"""The image numbers in the Workshop's Images table.

Checked:

  * **Numbers run 1 … N.** After images are removed, the rest close the gap, in the
    order they arrived — a Workshop that has seen hundreds of images come and go does
    not count on from 300.
  * **The "#" column shows the whole number.** It is at least as wide as the widest
    number in it, so "312" is never cut to "3…".

The window is never shown (no focus is taken).

Not shipped: the builder keeps test_* out of the bundle.

Usage:

    python testing/test_image_numbers.py

Exit code is 1 when a claim fails.
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_numbers_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtGui import QFontMetrics                          # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402


FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    QApplication.processEvents()

    print("Numbers 1 … N")
    for i in range(400):
        panel.receive_image(np.full((8, 8), i % 250, np.uint8), f"img{i}")
    QApplication.processEvents()
    # Take out the first 300 that arrived: the rest were 301 … 400.
    for s in [s for s in panel._slots if s.number <= 300]:
        panel._active = panel._slot_index(s)
        panel._remove_slot()
    QApplication.processEvents()
    nums = sorted(s.number for s in panel._slots)
    check(nums == list(range(1, 101)), "the 100 left are numbered 1 … 100",
          f"{nums[:3]} … {nums[-3:]}")
    labels = [s.label for s in sorted(panel._slots, key=lambda s: s.number)]
    check(labels[0] == "img300" and labels[-1] == "img399",
          "in the order they arrived", f"{labels[0]} … {labels[-1]}")
    panel.receive_image(np.zeros((8, 8), np.uint8), "new")
    QApplication.processEvents()
    check(panel._slots[-1].number == 101, "a new image gets 101",
          str(panel._slots[-1].number))

    print("The # column")
    for i in range(900):
        panel.receive_image(np.zeros((8, 8), np.uint8), f"more{i}")
    QApplication.processEvents()
    t = panel._img_table
    need = QFontMetrics(t.font()).horizontalAdvance("1001")
    got = t.columnWidth(panel._C_NUM)
    check(got >= need + 8, "wide enough for 1001", f"column {got} px, text {need} px")

    _ = app
    print()
    print("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
