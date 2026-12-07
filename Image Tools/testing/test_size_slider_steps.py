"""Image Finder: every "Image size" step is ONE camera, and both sliders have arrows.

User, 03.11.2026: "one tick made the area bigger by 4 or 5 cameras in Day by day,
by 2 on the camera tabs — I want exactly one camera a tick"; "one row more and one
column more" in Day by day; the coloured part of the slider was on the wrong side;
arrows beside "Image size" and "Label size".

Pinned here:
  * Day by day (Horizontal and Vertical): each step is one column and one row more
    (until one direction shows everything); the tighter of the two fits exactly
  * every step changes the picture size (no dead steps)
  * the panel's arrows and a wheel notch on the slider are one step each, on the
    camera wall (one frame in a row) and on Day by day
  * the slider is never inverted, and moves right as the pictures grow
  * Label size arrows step 0.5 pt and stop at the ends

Runs offscreen, no share, no network:

    python testing/test_size_slider_steps.py
"""
import sys

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_day_wall import load_finder
from test_day_wall_vertical import make_wall, PANE_W, PANE_H

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def check_dd_steps(m, mode: str, n_cams: int, n_days: int):
    print(f"\n=== Day by day {mode}: {n_cams} cameras x {n_days} days ===")
    wall = make_wall(m, n_cams, n_days, mode=mode)
    steps = wall.dd_steps()
    check("there are steps", len(steps) >= 2, str(len(steps)))
    pws = [s[2] for s in steps]
    check("every step changes the size",
          all(a > b for a, b in zip(pws, pws[1:])), str([round(p) for p in pws]))
    check("each step adds at most one column and one row",
          all(0 <= c2 - c1 <= 1 and 0 <= r2 - r1 <= 1
              for (c1, r1, *_a), (c2, r2, *_b) in zip(steps, steps[1:])),
          str([(s[0], s[1]) for s in steps]))
    bad = []
    for i, (c, r, _pw, _k) in enumerate(steps):
        wall.set_dd_index(i)
        vc, vr = wall.dd_on_screen()
        if not (vc >= c and vr >= r and (vc == c or vr == r)):
            bad.append((i, (c, r), (vc, vr)))
    check("the tighter direction shows exactly its count", not bad, str(bad[:4]))
    wall.reset_zoom()
    check("Fit clears the step", wall.is_fit() and wall.dd_index() is None)
    check("a notch smaller from Fit takes a step", wall.zoom_by_notches(-1)
          and wall.dd_index() is not None)
    i0 = wall.dd_index()
    wall.zoom_by_notches(-1)
    check("the next notch is the next step", wall.dd_index() == min(i0 + 1, len(steps) - 1),
          f"{i0} -> {wall.dd_index()}")


def wheel(slider, dy: int):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, dy),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                     Qt.ScrollPhase.NoScrollPhase, False)
    slider.wheelEvent(ev)


def check_panel(m):
    print("\n=== the panel: arrows and slider wheel step once ===")
    w = m.ImageFinderWidget()
    w.resize(1400, 900)
    sl = w._zoom_slider

    # Day by day.
    dw = make_wall(m, 6, 8, mode="rows")
    w._wire_wall(dw)
    w._wall = dw
    w._sync_zoom_label()
    check("slider is not inverted", not sl.invertedAppearance())
    w._btn_zoom_less.click()
    i1 = dw.dd_index()
    check("Left arrow: leaves Fit for a smaller step", i1 is not None, str(i1))
    v1 = sl.value()
    w._btn_zoom_less.click()
    check("Left arrow: again: one step smaller", dw.dd_index() == i1 + 1, f"{i1} -> {dw.dd_index()}")
    check("the slider moves left as the pictures shrink", sl.value() == v1 - 1,
          f"{v1} -> {sl.value()}")
    w._btn_zoom_more.click()
    check("Right arrow:: one step bigger", dw.dd_index() == i1, str(dw.dd_index()))
    wheel(sl, -120)
    check("one wheel notch down on the slider = one step", dw.dd_index() == i1 + 1,
          str(dw.dd_index()))
    wheel(sl, 120)
    check("one wheel notch up = one step back", dw.dd_index() == i1, str(dw.dd_index()))
    sl.setValue(sl.maximum())
    check("slider at the right end = the biggest step", dw.dd_index() == 0,
          str(dw.dd_index()))
    check("Right arrow: is off at the biggest", not w._btn_zoom_more.isEnabled())
    w._fit_wall()
    check("Fit puts it back", dw.is_fit() and w._btn_fit.text() == "Fit", w._btn_fit.text())

    # The camera wall.
    print("\n=== camera wall: one frame in a row a step ===")
    gw = make_wall(m, 12, 1, mode="grid")
    w._wire_wall(gw)
    w._wall = gw
    w._sync_zoom_label()
    c0 = gw._grid_cols()
    v0 = sl.value()
    w._btn_zoom_less.click()
    check("Left arrow: one more in a row", gw._grid_cols() == c0 + 1, f"{c0} -> {gw._grid_cols()}")
    check("and the slider moves left by one", sl.value() == v0 - 1, f"{v0} -> {sl.value()}")
    wheel(sl, 120)
    check("a wheel notch up: one fewer in a row", gw._grid_cols() == c0,
          f"{gw._grid_cols()}")
    check("slider not inverted on the camera wall", not sl.invertedAppearance())

    print("\n=== Label size arrows ===")
    cs = w._cap_slider
    v = cs.value()
    if v == cs.maximum():
        w._btn_cap_less.click()
        v = cs.value()
    w._btn_cap_more.click()
    check("Right arrow: is 0.5 pt bigger", cs.value() == v + 1, f"{v} -> {cs.value()}")
    w._btn_cap_less.click()
    check("Left arrow: is 0.5 pt smaller", cs.value() == v, f"{cs.value()}")
    cs.setValue(cs.minimum())
    check("Left arrow: off at the smallest", not w._btn_cap_less.isEnabled())
    cs.setValue(cs.maximum())
    check("Right arrow: off at the biggest", not w._btn_cap_more.isEnabled())
    cs.setValue(v)


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    for mode in ("rows", "cols"):
        for n_cams, n_days in ((6, 8), (3, 2), (12, 3), (1, 10)):
            check_dd_steps(m, mode, n_cams, n_days)
    check_panel(m)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
