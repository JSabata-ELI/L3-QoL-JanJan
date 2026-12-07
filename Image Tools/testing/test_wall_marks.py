"""Assert a mark drawn on one frame lands on all of them, at the same point — and,
since 29.10.2026, that a frame holds as many marks as are drawn, that a click picks
one, Delete removes it and Ctrl+Z (Undo) brings it back.

Comparing beam position across days means putting a circle round the beam on one
frame and asking whether the others sit inside it. Drawing that circle ten times
by hand, ten times slightly differently, answers nothing — so one drawn mark is
mirrored onto every frame of the wall ("Same action on every frame").

A mark is stored as FRACTIONS of the frame it is drawn on (a circle is a centre and
two radii between 0 and 1), so "the same point on every frame" is copying those
numbers across. Each kind is a LIST of marks; copies of one mark share its number,
which is what lets Delete take it off every frame at once.

With the switch OFF, a mark drawn on one of the PICKED frames goes onto the other
picked frames only; drawn on any other frame, it stays on that frame.

Runs offscreen, no images, no share, no network:

    python testing/test_wall_marks.py
"""
import importlib.util
import sys
from datetime import date, timedelta

import bench_common as B      # sets the offscreen platform before Qt is imported

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def load_finder():
    B.load_slider()
    if "image_finder" in sys.modules:
        return sys.modules["image_finder"]
    argv, sys.argv = sys.argv, ["if_t.py"]
    try:
        spec = importlib.util.spec_from_file_location(
            "image_finder", str(B.HERE / "if_t.py"))
        m = importlib.util.module_from_spec(spec)
        sys.modules["image_finder"] = m
        spec.loader.exec_module(m)
        return m
    finally:
        sys.argv = argv


PANE_W, PANE_H = 1200, 800
N = 6


def make_wall(m):
    """Six frames of two different shapes — so "the same relative point" is being
    tested, not "the same pixel on identical frames"."""
    import numpy as np
    from pathlib import Path
    wall = m._DayWall()
    wall.resize(PANE_W, PANE_H)
    wall.set_canvas(PANE_W, PANE_H)
    day0 = date(2026, 8, 10)
    cells = []
    for i in range(N):
        p = Path(f"mark_{i}.png")
        h, w = (120, 160) if i % 2 == 0 else (200, 150)
        wall._shared.raw[p] = (np.zeros((h, w), dtype=np.float32), 4095.0)
        cells.append({"day": day0 + timedelta(days=i), "cam": "CAM",
                      "cam_folder": "CAM", "path": p, "ts_ns": 1,
                      "status": "found", "meta": {}})
    wall.set_cells(cells)
    wall._rects = []
    wall._relayout()
    # The image rectangles are worked out while painting, and the drag needs them.
    wall.grab()
    return wall


def drag(wall, idx: int, frm, to, shift: bool = False):
    """The real drag path — the same calls a mouse would make."""
    from PySide6.QtCore import QPointF
    wall._begin_overlay(idx, QPointF(*frm))
    wall._drag_overlay(QPointF(*to), shift)
    wall._drag_idx, wall._drag_kind, wall._drag_mark = -1, "", None


def frac_of(wall, idx: int, pt):
    """Where a point on tile `idx` sits as a fraction of that tile's picture."""
    ir = wall._img_rect_at(idx)
    return ((pt[0] - ir.left()) / ir.width(), (pt[1] - ir.top()) / ir.height())


def marks(m, wall, idx: int, kind: str) -> list:
    return m._marks_of(wall._shared.ov.get(wall.cells()[idx]["path"]), kind)


def n_marked(m, wall) -> int:
    return sum(1 for o in wall._shared.ov.values()
               if any(m._marks_of(o, k) for k in m._MARK_KINDS))


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QPointF
    QApplication.instance() or QApplication(sys.argv)

    print("\n=== a circle drawn on one frame appears on all of them ===")
    wall = make_wall(m)
    wall.set_draw_mode("circle")
    ir = wall._img_rect_at(0)
    centre = (ir.center().x(), ir.center().y())
    edge = (ir.center().x() + ir.width() // 5, ir.center().y() + ir.height() // 5)
    drag(wall, 0, centre, edge)
    check("every frame carries one circle",
          all(len(marks(m, wall, i, "circle")) == 1 for i in range(N)),
          str([len(marks(m, wall, i, "circle")) for i in range(N)]))
    src = marks(m, wall, 0, "circle")[0]
    same = all(abs(marks(m, wall, i, "circle")[0][k] - src[k]) < 1e-9
               for i in range(N) for k in ("x", "y", "rx", "ry"))
    check("at exactly the same relative point", same,
          f"first {[round(src[k], 4) for k in ('x', 'y', 'rx', 'ry')]}")
    check("the circle really is centred where the drag started",
          abs(src["x"] - frac_of(wall, 0, centre)[0]) < 0.01
          and abs(src["y"] - frac_of(wall, 0, centre)[1]) < 0.01)
    check("the copies share the mark's number",
          len({marks(m, wall, i, "circle")[0]["id"] for i in range(N)}) == 1)

    print("\n=== dragging the circle on ANY tile moves them all ===")
    before = dict(marks(m, wall, 3, "circle")[0])
    ir3 = wall._img_rect_at(3)
    drag(wall, 3, (ir3.center().x(), ir3.center().y()),
         (ir3.center().x() + 20, ir3.center().y()))
    after0 = marks(m, wall, 0, "circle")[0]
    after3 = marks(m, wall, 3, "circle")[0]
    check("the tile that was dragged moved", after3["x"] != before["x"],
          f"{before['x']:.3f} -> {after3['x']:.3f}")
    check("and the first tile followed it", abs(after0["x"] - after3["x"]) < 1e-9)
    check("still ONE circle (a drag on a circle moves it, makes no new one)",
          len(marks(m, wall, 3, "circle")) == 1)

    print("\n=== the mark grows on all tiles DURING the drag ===")
    wall = make_wall(m)
    wall.set_draw_mode("circle")
    ir = wall._img_rect_at(0)
    c0 = (ir.center().x(), ir.center().y())
    wall._begin_overlay(0, QPointF(*c0))
    radii = []
    for step in (10, 25, 45):
        wall._drag_overlay(QPointF(c0[0] + step, c0[1] + step), False)
        radii.append(round(marks(m, wall, N - 1, "circle")[0]["rx"], 4))
    check("the LAST tile's circle grows on every step",
          all(b > a for a, b in zip(radii, radii[1:])), str(radii))

    print("\n=== undo takes it off every frame in one step ===")
    check("something is marked", n_marked(m, wall) == N, f"{n_marked(m, wall)} of {N}")
    ok = wall._shared.pop_undo()
    wall.refresh_edits()
    check("one undo is enough", ok and n_marked(m, wall) == 0,
          f"{n_marked(m, wall)} frames still marked")

    print("\n=== several crosses on one frame ===")
    wall = make_wall(m)
    wall.set_draw_mode("cross")
    ir = wall._img_rect_at(2)
    p1 = (ir.left() + ir.width() * 0.25, ir.top() + ir.height() * 0.25)
    p2 = (ir.left() + ir.width() * 0.75, ir.top() + ir.height() * 0.70)
    drag(wall, 2, p1, p1)
    drag(wall, 2, p2, p2)
    check("two crosses on the frame drawn on", len(marks(m, wall, 2, "cross")) == 2,
          str(len(marks(m, wall, 2, "cross"))))
    check("and on every other frame",
          all(len(marks(m, wall, i, "cross")) == 2 for i in range(N)))
    wall.set_draw_mode("square")
    drag(wall, 2, (ir.left() + 5, ir.top() + 5), (ir.left() + 30, ir.top() + 25))
    drag(wall, 2, (ir.right() - 40, ir.bottom() - 40), (ir.right() - 10, ir.bottom() - 15))
    check("two squares as well", len(marks(m, wall, 2, "square")) == 2)

    print("\n=== a click on a mark picks it, Delete removes it, Undo brings it back ===")
    wall.set_draw_mode("")
    wall.grab()
    ir = wall._img_rect_at(2)
    hit = wall._mark_at(2, QPointF(*p2), m._MARK_KINDS)
    check("the second cross is found under the click",
          hit is not None and hit[0] == "cross"
          and hit[1]["id"] == marks(m, wall, 2, "cross")[1]["id"])
    wall._start_mark_drag(2, QPointF(*p2), *hit)
    wall._drag_idx = -1
    check("it is the picked mark", wall._shared.sel_mark == ("cross", hit[1]["id"]))
    gone = wall.delete_selected_mark()
    check("Delete removes it", gone and len(marks(m, wall, 2, "cross")) == 1)
    check("from every frame", all(len(marks(m, wall, i, "cross")) == 1 for i in range(N)))
    check("the other cross and the squares stay",
          len(marks(m, wall, 2, "square")) == 2)
    wall._shared.pop_undo()
    check("Undo brings it back", len(marks(m, wall, 2, "cross")) == 2)

    print("\n=== clearing one clears all, while they are linked ===")
    wall.clear_overlays([wall.cells()[2]["path"]])
    check("clearing one frame cleared them all", n_marked(m, wall) == 0,
          f"{n_marked(m, wall)} still marked")

    print("\n=== unlinked, a mark stays on its own frame ===")
    wall = make_wall(m)
    wall._shared.link_marks = False
    wall.set_draw_mode("square")
    ir = wall._img_rect_at(1)
    drag(wall, 1, (ir.left() + 10, ir.top() + 10), (ir.left() + 60, ir.top() + 50))
    marked = [i for i in range(N) if marks(m, wall, i, "square")]
    check("only the frame drawn on is marked", marked == [1], str(marked))
    wall.clear_overlays([wall.cells()[1]["path"]])
    check("and clearing it clears only that one", n_marked(m, wall) == 0)

    print("\n=== unlinked with frames PICKED: the mark goes onto the picked ones ===")
    wall = make_wall(m)
    wall._shared.link_marks = False
    for i in (1, 3, 4):
        wall._shared.sel.add(wall.cells()[i]["path"])
    wall.set_draw_mode("cross")
    ir = wall._img_rect_at(3)
    drag(wall, 3, (ir.center().x(), ir.center().y()), (ir.center().x(), ir.center().y()))
    marked = [i for i in range(N) if marks(m, wall, i, "cross")]
    check("exactly the picked frames carry it", marked == [1, 3, 4], str(marked))
    ir = wall._img_rect_at(0)
    drag(wall, 0, (ir.center().x(), ir.center().y()), (ir.center().x(), ir.center().y()))
    check("a mark on an UNpicked frame stays on it alone",
          len(marks(m, wall, 0, "cross")) == 1
          and len(marks(m, wall, 3, "cross")) == 1)

    print("\n=== the switch is on to begin with ===")
    fresh = m._WallShared()
    check("linked by default", fresh.link_marks is True)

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
