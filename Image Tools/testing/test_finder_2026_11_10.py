"""Image Finder, the user's follow-up of 10.11.2026 (Day by day wall).

  * "Image size" zooms out until the WHOLE wall is on screen. A picture narrower
    than its label no longer stops it: the label text shrinks with the picture,
    and below 6 pt the date and PV lines are hidden.
  * Changing "Images per row" keeps the picture size ("Image size" is not reset).
  * No false sideways scroll bar after "Images per row" — and where nothing lies
    to the right, the plain wheel scrolls the rows down.

Offscreen, no share and no archiver:

    python testing/test_finder_2026_11_10.py
"""
import sys

import bench_common as B      # sets the offscreen platform before Qt is imported  # noqa: F401
from test_finder_moment import load_finder
from test_finder_2026_11_03 import make_wall as _make_wall

FAILURES: "list[str]" = []
# Every wall is kept alive to the end: a wall garbage-collected while its
# background tile renders are still queued crashes the test process.
_KEEP: list = []


def make_wall(*a, **kw):
    wall = _make_wall(*a, **kw)
    _KEEP.append(wall)
    return wall


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def pv_on(wall):
    wall._shared.pv_on = True
    wall._shared.pv_text = lambda p: "PTM1: 71.36 J"
    wall._shared.cap_pt = 15.5
    wall.refresh_pv_strips()


def check_zoom_out_shows_all(m):
    print("\n=== the smallest step shows the whole wall ===")
    for mode in ("rows", "cols"):
        for wrap in (0, 7):
            wall = make_wall(m, 6, 51, mode)
            pv_on(wall)
            wall.set_wrap(wrap)
            steps = wall.dd_steps()
            wall.set_dd_index(len(steps) - 1)
            dims = wall._dd_dims()
            nc, nr = dims[0], dims[1]
            tag = f"{mode}, wrap {wrap}"
            check(f"{tag}: last step = every column and row",
                  steps[-1][:2] == (nc, nr), f"{steps[-1][:2]} vs {(nc, nr)}")
            check(f"{tag}: all of it on screen",
                  wall.dd_on_screen() == (nc, nr), f"{wall.dd_on_screen()} vs {(nc, nr)}")
            W, H = wall._avail()
            check(f"{tag}: no scrolling needed",
                  wall.minimumHeight() <= H + 1 and wall.minimumWidth() == 0,
                  f"min {wall.minimumWidth()}x{wall.minimumHeight()} pane {W}x{H}")
            ks = [s[3] for s in steps]
            check(f"{tag}: labels full size at the big steps", ks[0] == 1.0, str(ks[:3]))
            check(f"{tag}: label scale never grows as pictures shrink",
                  all(ks[i] >= ks[i + 1] - 1e-9 for i in range(len(ks) - 1)), str(ks))
            pws = [s[2] for s in steps]
            check(f"{tag}: every step smaller than the one before",
                  all(pws[i] > pws[i + 1] for i in range(len(pws) - 1)))
            need = wall._label_need_w()
            for c, r, pw, k in steps:
                if 0 < k < 1:
                    if pw + 0.5 < (need - 12) * k + 12:
                        check(f"{tag}: shrunk label fits its picture", False,
                              f"{pw:.0f} < {(need - 12) * k + 12:.0f}")
                        break
            if any(k == 0 for k in ks):
                wall.set_dd_index(len(steps) - 1)
                check(f"{tag}: hidden labels take no height",
                      wall._CAPTION_H == 0 and wall._k_now == 0.0, str(wall._CAPTION_H))


def check_wrap_keeps_size(m):
    print("\n=== Images per row keeps Image size ===")
    wall = make_wall(m, 6, 51, "rows")
    steps = wall.dd_steps()
    wall.set_dd_index(min(3, len(steps) - 1))
    pw0 = wall._dd_pw()
    wall.set_wrap(7)
    check("still on a step, not Fit", wall.dd_index() is not None, str(wall.dd_index()))
    pw1 = wall._dd_pw()
    gaps = sorted(abs(s[2] - pw0) for s in wall.dd_steps())
    check("nearest picture size kept", pw1 is not None and abs(pw1 - pw0) == gaps[0],
          f"{pw0:.0f} -> {pw1}")
    fit = make_wall(m, 6, 51, "rows")
    fit.set_wrap(7)
    check("Fit stays Fit", fit.is_fit())


def check_scroll_bar_and_wheel(m, app):
    print("\n=== no false sideways bar, wheel goes down ===")
    from PySide6.QtCore import Qt, QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    cases = [(mode, ncam, stepped) for mode in ("rows", "cols")
             for ncam in (6, 2) for stepped in (True, False)]
    for mode, ncam, stepped in cases:
        # Two cameras fit the pane without a vertical bar; broken into lines
        # of 7 they need one — the bar appears without the pane being resized.
        wall = make_wall(m, ncam, 51, mode)
        sc = m._WallScroll()
        sc.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        sc.setWidgetResizable(True)
        sc.setWidget(wall)
        wall._scroll_host = sc
        sc.resize(1200, 700)
        sc.show()
        app.processEvents()
        mode_tag = mode
        mode = f"{mode_tag} {ncam} cams{' stepped' if stepped else ' Fit'}"
        if stepped:
            # The user's path: a few steps smaller, then "Images per row" 7.
            steps = wall.dd_steps()
            wall.set_dd_index(min(len(steps) - 1, wall.dd_fit_index() + 3))
        app.processEvents()
        wall.set_wrap(7)
        for _ in range(3):
            app.processEvents()
        hb, vb = sc.horizontalScrollBar(), sc.verticalScrollBar()
        cols = len(wall.col_lefts()) if mode_tag == "rows" else 0
        content_w = (wall.row_col_width() * cols if mode_tag == "rows"
                     else wall.cols_col_width() * len(wall._col_blocks()[0])
                     * len(wall._col_blocks()[1]))
        vp_w = sc.viewport().width()
        fits = content_w <= vp_w + 2
        check(f"{mode}: no sideways bar when the columns fit",
              (not fits) or hb.maximum() == 0,
              f"content {content_w:.0f} viewport {vp_w} hbar max {hb.maximum()}"
              f" wall w {wall.width()} min {wall.minimumWidth()}")
        if vb.maximum() > 0:
            v0 = vb.value()
            ev = QWheelEvent(QPointF(100, 100), QPointF(100, 100), QPoint(0, 0),
                             QPoint(0, -120), Qt.MouseButton.NoButton,
                             Qt.KeyboardModifier.NoModifier,
                             Qt.ScrollPhase.NoScrollPhase, False)
            # Sideways through the days first (where there are any off the
            # pane), then on down the rows — never stuck at the right end.
            for _ in range(len(wall.col_lefts()) + 2):
                sc.wheelEvent(ev)
                if vb.value() > v0:
                    break
            check(f"{mode}: the wheel gets down to the next row", vb.value() > v0,
                  f"{v0} -> {vb.value()}, hbar {hb.value()}/{hb.maximum()}")
            if mode_tag == "rows" and hb.maximum() > 30:
                check(f"{mode}: the next row starts at its first day", hb.value() == 0,
                      str(hb.value()))
        # Kept alive, never deleteLater(): a wall torn down with its timers
        # still pending crashes the test process (seen with and without this
        # change), not the program.
        sc.hide()
        _KEEP.append(sc)


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    check_zoom_out_shows_all(m)
    check_wrap_keeps_size(m)
    check_scroll_bar_and_wheel(m, app)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    import os
    rc = main()
    sys.stdout.flush()
    os._exit(rc)        # no teardown of the kept-alive walls
