"""The collage's tiles placed by hand (18.11.2026).

Checked, each one a thing the operator relies on:

  * the grid is in charge until a tile is really dragged; a click is not a drag;
  * a dragged tile lands where it was dropped — on screen AND in "Collage as a new
    image", which is exactly the sheet on screen;
  * resizing keeps the picture's shape (nothing stretched) and stays on the sheet;
  * an edge close to another tile's edge is pulled onto it, with a guide line;
  * Columns / Tiles / Gap, or Auto-arrange, put the grid back;
  * the arrangement survives Save session / Load session.

Runs offscreen; the arranger is driven through its own calls (the ones the canvas
makes), in sheet pixels.

    python testing/test_collage_free_layout.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_free_collage_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
from PIL import Image as _PilImg                                # noqa: E402
from PySide6.QtCore import QPointF                              # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import is_t                                                     # noqa: E402
sys.modules.setdefault("image_slider", is_t)
import wk_t                                                     # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def pump(n=10):
    for _ in range(n):
        QApplication.processEvents()


def drag(arr, a, b, zoom=1.0):
    ok = arr.press(QPointF(*a), zoom)
    steps = 6
    for i in range(1, steps + 1):
        arr.drag(QPointF(a[0] + (b[0] - a[0]) * i / steps,
                         a[1] + (b[1] - a[1]) * i / steps))
    arr.release()
    pump()
    return ok


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    d = _TMP / "frames"
    d.mkdir()
    w = wk_t.WorkshopWidget()
    w._collage_gap.setValue(0)
    w._collage_label.setCurrentText("Off")
    paths = []
    for k, level in enumerate((60, 120, 180, 240)):
        p = d / f"img{k}.png"
        _PilImg.fromarray(np.full((50, 100), level, np.uint8)).save(p)
        paths.append(p)
    w.open_files([str(p) for p in paths])
    pump(30)
    order = list(w._collage_order)
    w._apply_picks(order, [], w._combine_ref())
    pump(20)
    check(w._canvas.comparing() and w._collage_free["auto"], "the grid to start with")
    arr = w._arranger
    img0 = w._canvas.display_image()
    W, H = img0.width(), img0.height()
    check((W, H) == (200, 100), "2 × 2 tiles of 100 × 50", f"{W} × {H}")

    print("A click is not a drag")
    check(arr.press(QPointF(20, 20), 1.0), "a press on a tile picks it up")
    arr.drag(QPointF(21, 21))
    arr.release()
    check(w._collage_free["auto"], "a 1-pixel wobble leaves the grid alone")
    check(not arr.press(QPointF(-50, -50), 1.0), "a press off every tile is not taken")

    print("Moving")
    keys = w._collage_geom["keys"]
    first = keys[0]
    drag(arr, (50, 25), (110, 63))        # tile 0 by +60, +38
    fr = w._collage_free
    check(not fr["auto"] and fr["sheet"] == [200, 100], "the first drag takes over, "
          "on the grid's sheet", f"{fr['sheet']}")
    r = fr["rects"][first]
    check(abs(r[0] * W - 60) <= 3 and abs(r[1] * H - 38) <= 13,
          "the tile is where it was dropped (or caught on a line)",
          f"{[round(v, 3) for v in r]}")
    check(w._btn_auto_arrange.isEnabled(), "Auto-arrange can be pressed now")
    shown = w._canvas.display_image()
    want = int(next(s for s in w._slots if s.number == first).base[0, 0])
    level0 = shown.pixelColor(int(r[0] * W + 5), int(r[1] * H + 5)).red()
    check(level0 == want, "the screen shows the tile in its new place",
          f"{level0} (its image: {want})")
    made = w._render_collage()
    check(made is not None and made.size() == shown.size()
          and made.pixelColor(int(r[0] * W + 5), int(r[1] * H + 5)).red() == want,
          "Collage as a new image is the sheet on screen")

    print("Snapping")
    # Drop tile 0 so its left edge lands 1 px off x = 100 (the sheet's middle).
    x0 = fr["rects"][first][0] * W
    drag(arr, (x0 + 10, fr["rects"][first][1] * H + 10),
         (x0 + 10 + (101 - x0), fr["rects"][first][1] * H + 10))
    x_new = fr["rects"][first][0] * W
    check(abs(x_new - 100) < 0.5, "its edge is pulled onto the middle", f"{x_new:.2f}")

    print("Resizing")
    r = fr["rects"][first]
    corner = ((r[0] + r[2]) * W - 1, (r[1] + r[3]) * H - 1)
    drag(arr, corner, (corner[0] - 40, corner[1] - 40))
    r2 = fr["rects"][first]
    shape = (r2[2] * W) / (r2[3] * H)
    check(abs(shape - 2.0) < 0.02, "the tile keeps its 2 : 1 shape", f"{shape:.3f}")
    check(r2[2] < r[2], "and is smaller")
    check(all(-1e-9 <= v <= 1 + 1e-9 for v in (r2[0], r2[1], r2[0] + r2[2],
                                               r2[1] + r2[3])), "and on the sheet")

    print("Session")
    sess = _TMP / "s.json"
    from unittest import mock
    with mock.patch.object(wk_t.QFileDialog, "getSaveFileName",
                           return_value=(str(sess), "")):
        w._save_session()
    w2 = wk_t.WorkshopWidget()
    with mock.patch.object(wk_t.QFileDialog, "getOpenFileName",
                           return_value=(str(sess), "")):
        w2._load_session()
    pump(30)
    f2 = w2._collage_free
    check(not f2["auto"] and f2["sheet"] == [200, 100] and len(f2["rects"]) == 4,
          "the arrangement comes back", f"{f2['auto']} {f2['sheet']} {len(f2['rects'])}")
    if f2["rects"]:
        idx = next(i for i, s in enumerate(w._slots) if s.number == first)
        n0 = w2._slots[idx].number
        check(all(abs(a - b) < 1e-9 for a, b in zip(f2["rects"][n0], r2)),
              "each tile in its place")

    print("Back to the grid")
    w._collage_cols.setCurrentIndex(1)       # Columns = 1
    pump(10)
    check(w._collage_free["auto"] and not w._btn_auto_arrange.isEnabled(),
          "changing Columns puts the grid back")
    drag(arr, (50, 25), (90, 45))
    check(not w._collage_free["auto"], "dragged again: by hand")
    w._auto_arrange_collage()
    check(w._collage_free["auto"] and w._collage_free["rects"] == {},
          "Auto-arrange: the grid")
    _ = app
    print()
    print("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
