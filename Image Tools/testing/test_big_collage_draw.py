"""Drawing on a big collage in the Workshop.

A collage of ~50 frames made into an image of its own is tens of thousands of pixels
across. The canvas used to smooth-shrink that whole picture on every paint, and a
line being drawn repaints on every mouse move — seconds per move, so drawing looked
dead. Checked:

  * **A big image draws.** A line drawn on a 9000 × 7000 image is added, and a
    repaint while dragging is quick (the shrunk copy is reused).
  * **The shrunk copy matches.** Fitted and zoomed in, the screen shows the same
    picture as drawing the full image would.
  * **The collage view says what to do.** A click there draws nothing and the status
    line names "Collage as a new image".

The window is never shown (no focus is taken); widgets are rendered with grab().

Not shipped: the builder keeps test_* out of the bundle.

Usage:

    python testing/test_big_collage_draw.py

Exit code is 1 when a claim fails.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# A scratch APPDATA, so the test never touches the real Workshop settings.
_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_bigcollage_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtCore import Qt, QPointF                          # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent, QPainter         # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402


FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def _pump():
    QApplication.processEvents()


def _mouse(canvas, kind, x, y, buttons):
    btn = Qt.MouseButton.LeftButton
    ev = QMouseEvent(kind, QPointF(x, y), QPointF(x, y), btn, buttons,
                     Qt.KeyboardModifier.NoModifier)
    {QMouseEvent.Type.MouseButtonPress: canvas.mousePressEvent,
     QMouseEvent.Type.MouseMove: canvas.mouseMoveEvent,
     QMouseEvent.Type.MouseButtonRelease: canvas.mouseReleaseEvent}[kind](ev)


def _paint_ms(canvas) -> float:
    t0 = time.perf_counter()
    canvas.grab()
    return (time.perf_counter() - t0) * 1000.0


def _full_draw(canvas) -> QImage:
    """The canvas as the old code drew it: the whole image, smooth-scaled."""
    out = QImage(canvas.size(), QImage.Format.Format_RGB32)
    p = QPainter(out)
    p.fillRect(out.rect(), Qt.GlobalColor.black)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.drawImage(canvas._img_rect(), canvas.display_image())
    p.end()
    return out


def _shrunk_draw(canvas) -> QImage:
    out = QImage(canvas.size(), QImage.Format.Format_RGB32)
    p = QPainter(out)
    p.fillRect(out.rect(), Qt.GlobalColor.black)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    canvas._draw_shrunk(p, canvas.display_image())
    p.end()
    return out


def _mean_diff(a: QImage, b: QImage) -> float:
    def arr(img):
        img = img.convertToFormat(QImage.Format.Format_RGB32)
        rows = np.frombuffer(img.constBits(), np.uint8).reshape(
            img.height(), img.bytesPerLine())
        return rows[:, :img.width() * 4].astype(float)
    return float(np.abs(arr(a) - arr(b)).mean())


def test_big_image(panel):
    print("Drawing on a big image")
    h, w = 7000, 9000
    yy, xx = np.mgrid[0:h, 0:w]
    base = np.zeros((h, w, 3), np.uint8)
    base[..., 0] = (xx * 255 // w).astype(np.uint8)
    base[..., 1] = (yy * 255 // h).astype(np.uint8)
    base[..., 2] = ((xx // 500 + yy // 500) % 2 * 200).astype(np.uint8)
    del yy, xx
    panel._add_derived_slot(base, "Collage of 50 images", note="test")
    _pump()
    canvas = panel._canvas
    canvas.fit_to_view()
    check(canvas._zoom < 0.2, "the big image is shown fitted", f"zoom {canvas._zoom:.3f}")

    first = _paint_ms(canvas)
    canvas.tool = wk_t.TOOL_LINE
    slot = panel._slot()
    n = len(slot.annots)
    cx, cy = canvas.width() / 2, canvas.height() / 2
    _mouse(canvas, QMouseEvent.Type.MouseButtonPress, cx - 100, cy - 50,
           Qt.MouseButton.LeftButton)
    times = []
    for k in range(1, 11):
        _mouse(canvas, QMouseEvent.Type.MouseMove, cx - 100 + 20 * k, cy - 50 + 10 * k,
               Qt.MouseButton.LeftButton)
        times.append(_paint_ms(canvas))
    _mouse(canvas, QMouseEvent.Type.MouseButtonRelease, cx + 100, cy + 50,
           Qt.MouseButton.NoButton)
    _pump()
    worst = max(times)
    check(len(slot.annots) == n + 1, "the line is added to the big image")
    check(worst < 60.0, "a repaint while drawing is quick",
          f"first paint {first:.0f} ms, worst while drawing {worst:.0f} ms")

    # The shrunk copy shows the same picture as the full one.
    d = _mean_diff(_full_draw(canvas), _shrunk_draw(canvas))
    check(d < 3.0, "fitted: the shrunk copy matches the full drawing", f"mean diff {d:.2f}")
    canvas.set_zoom_percent(40.0)
    d = _mean_diff(_full_draw(canvas), _shrunk_draw(canvas))
    check(d < 3.0, "zoomed in (part on screen): the shrunk copy matches",
          f"mean diff {d:.2f}")
    levels = list(canvas._shrunk[1])
    canvas.grab()
    check([id(x) for x in canvas._shrunk[1]] == [id(x) for x in levels],
          "the shrunk copies are reused, not rebuilt")

    # Zooming and panning only pick a halving and draw from it: quick, no rescale.
    canvas.fit_to_view()
    canvas.grab()                       # every halving down to the fit made once
    made = len(canvas._shrunk[1])
    steps = []
    for k in range(10):
        canvas._zoom_at(QPointF(cx, cy), 1.15)
        steps.append(_paint_ms(canvas))
    check(max(steps) < 80.0, "a wheel zoom step repaints quickly",
          f"worst {max(steps):.0f} ms over 10 steps")
    pans = []
    for k in range(30):
        canvas._offset += QPointF(7, 3)
        pans.append(_paint_ms(canvas))
    check(max(pans) < 60.0, "panning repaints quickly", f"worst {max(pans):.0f} ms")
    check(len(canvas._shrunk[1]) == made, "zooming in made no new shrunk copies",
          f"{made} -> {len(canvas._shrunk[1])}")


def test_collage_view_message(panel):
    print("The collage view")
    for i in range(6):
        a = np.full((60, 80, 3), 40 + 30 * i, np.uint8)
        panel.receive_image(a, f"tile{i + 1}")
    _pump()
    # Every image in the collage, through the picker's own OK path.
    panel._apply_picks(list(panel._collage_order), [], None)
    _pump()
    canvas = panel._canvas
    check(canvas.comparing(), "the collage is on the canvas")
    said = []
    canvas.status.connect(said.append)
    before = [len(s.annots) for s in panel._slots]
    canvas.tool = wk_t.TOOL_LINE
    cx, cy = canvas.width() / 2, canvas.height() / 2
    _mouse(canvas, QMouseEvent.Type.MouseButtonPress, cx, cy, Qt.MouseButton.LeftButton)
    _mouse(canvas, QMouseEvent.Type.MouseButtonRelease, cx, cy, Qt.MouseButton.NoButton)
    _pump()
    check([len(s.annots) for s in panel._slots] == before, "nothing is drawn in the view")
    check(any("Collage as a new image" in s for s in said), "the status line says what to do",
          said[-1] if said else "(nothing said)")


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    # Never shown: grab() renders it without a window, so no focus is taken.
    _pump()
    test_big_image(panel)
    test_collage_view_message(panel)
    _ = app
    print()
    print("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
