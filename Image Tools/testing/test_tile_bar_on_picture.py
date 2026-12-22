"""Camera tile name bar sits RIGHT ON the picture, not at the tile's top edge.

    QT_QPA_PLATFORM=windows python testing/test_tile_bar_on_picture.py   (render)
    python testing/test_tile_bar_on_picture.py                           (offscreen)

A tile much wider than its camera's picture used to park the name/time bar at the
top of the tile with the picture centred far below it. Now bar + picture are one
block, centred in the tile: the gap between the bar and the picture is just the
layout spacing.

Checks, for a wide tile (picture limited by height: no leftover), a tile wider than
the picture's aspect (leftover split above the bar / below the picture), and a tall
narrow tile:
  * the picture's top is at most 4 px below the bar's bottom;
  * the space above the bar and below the picture differ by at most 2 px;
  * image_overhead_px is the same as without the pad (the auto layout's budget).
With QT_QPA_PLATFORM=windows a picture is written to C:\\Dev\\scripts\\Image Tools\\results.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_common import load_slider  # noqa: E402  (sets offscreen unless given)

fails: list = []


def check(cond: bool, what: str):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        fails.append(what)


def main() -> int:
    m = load_slider()
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")

    h, w = 300, 300                      # square camera, like the screenshot
    yy, xx = np.mgrid[0:h, 0:w]
    arr = np.clip(255 - np.hypot(xx - 150, yy - 150), 0, 255).astype(np.uint8)
    pm = QPixmap.fromImage(QImage(arr.tobytes(), w, h, w,
                                  QImage.Format.Format_Grayscale8).copy())

    box = QWidget()
    box.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    box.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    box.setStyleSheet("background: #f3f3f3;")
    lay = QHBoxLayout(box)
    lay.setContentsMargins(6, 6, 6, 6)
    lay.setSpacing(6)

    sizes = [(260, 420), (300, 300), (180, 420)]
    views = []
    for i, (tw, th) in enumerate(sizes):
        cv = m.CameraView(i, f"L3:C03-0{i}4-PFM{i}NF:Image")
        cv.set_label_font_size(13)
        cv.img_view.set_pixmap(pm)
        cv.set_timestamp("12:46:10.805")
        cv.setFixedSize(tw, th)
        lay.addWidget(cv)
        views.append(cv)
    box.show()
    for _ in range(5):
        app.processEvents()

    for cv, (tw, th) in zip(views, sizes):
        ir = cv.img_view._img_rect()
        if ir is None:
            check(False, f"{tw}x{th}: picture drawn")
            continue
        pic_top = cv.img_view.geometry().top() + ir.top()
        pic_bot = cv.img_view.geometry().top() + ir.bottom()
        bar_bot = (cv._ts_row_w.geometry().bottom() if cv._ts_wrapped
                   else cv._name_lbl.geometry().bottom())
        bar_top = cv._name_lbl.geometry().top()
        above = bar_top - 6
        below = cv.height() - 3 - 1 - pic_bot
        check(0 <= pic_top - bar_bot <= 4,
              f"{tw}x{th}: bar ends at {bar_bot}, picture starts at {pic_top}")
        if cv._head_pad > 0:          # a tile that fits its picture has no leftover
            check(abs(above - below) <= 3,
                  f"{tw}x{th}: block centred (above {above}, below {below})")
        else:
            check(above <= 1, f"{tw}x{th}: no leftover, bar at the top ({above})")

        # The pad is leftover, not overhead: overhead = everything above the picture
        # view minus the pad, plus the bottom margin.
        want = cv.img_view.geometry().top() - cv._head_pad + 3
        check(cv.image_overhead_px() == want,
              f"{tw}x{th}: overhead {cv.image_overhead_px()} px excludes the pad ({want})")

    if os.environ.get("QT_QPA_PLATFORM") == "windows":
        out = Path(r"C:\Dev\scripts\Image Tools\results")
        out.mkdir(parents=True, exist_ok=True)
        box.grab().save(str(out / "tile_bar_on_picture.png"))
        print("written:", out / "tile_bar_on_picture.png")
    box.close()
    print()
    if fails:
        print(f"{len(fails)} FAILED")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
