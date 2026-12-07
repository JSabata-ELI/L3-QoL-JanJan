"""The Workshop: a drawn item keeps the colour it was drawn with.

Checked:

  * Draw a red rectangle, then change the drawing colour to blue: the rectangle
    stays red, and the next rectangle comes out blue.
  * Pick the first rectangle with the selection tool and change the colour: now
    the picked rectangle does take the new colour (restyling a chosen item still
    works).

The window is never shown (no focus is taken). The colour dialog is replaced by a
stand-in that returns a fixed colour.

Not shipped: the builder keeps test_* out of the bundle.

Usage:

    python testing/test_drawn_item_keeps_colour.py

Exit code is 1 when a claim fails.
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# A scratch APPDATA, so the test never touches the real Workshop settings.
_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_colour_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtCore import QPointF                              # noqa: E402
from PySide6.QtGui import QColor                                # noqa: E402
from PySide6.QtWidgets import QApplication, QColorDialog        # noqa: E402


FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def _set_colour(panel, name: str):
    """Change the drawing colour the way the colour button does."""
    QColorDialog.getColor = staticmethod(lambda *a, **k: QColor(name))
    panel._pick_draw_color()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    panel = wk_t.WorkshopWidget()
    panel.resize(1200, 800)
    panel.receive_image(np.full((100, 160), 60, np.uint8), "img")
    app.processEvents()
    c = panel._canvas

    _set_colour(panel, "#ff0000")
    c.add_annot(wk_t._Annot(wk_t.A_RECT, [[10, 10], [40, 40]],
                            c.draw_color.name(), 2))
    first = c.selected()
    check(first is not None and first.color == "#ff0000", "first rectangle drawn red")

    _set_colour(panel, "#0000ff")
    check(first.color == "#ff0000", "changing the colour leaves the drawn rectangle red",
          first.color)
    check(c.draw_color.name() == "#0000ff", "the drawing colour is now blue")

    c.add_annot(wk_t._Annot(wk_t.A_RECT, [[60, 10], [90, 40]],
                            c.draw_color.name(), 2))
    second = c.selected()
    check(second.color == "#0000ff", "the next rectangle comes out blue", second.color)

    # A deliberate pick with the selection tool still restyles.
    c.set_tool(wk_t.TOOL_SELECT)
    c._set_sel(0)
    _set_colour(panel, "#00aa00")
    check(first.color == "#00aa00", "a picked rectangle takes the new colour", first.color)
    check(second.color == "#0000ff", "the other rectangle is untouched", second.color)

    print("FAILED: " + ", ".join(FAILURES) if FAILURES else "all ok")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
