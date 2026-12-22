"""Marks follow the CAMERA NAME, Shift makes true circles/squares, and the search
clock adds up (21.12.2026).

1. With nothing picked, a mark drawn on a PFM13NF frame lands on
   every PFM13NF frame of every wall (other days, other tabs) and on NO other
   camera. A PFM13NF frame loaded later gets the same marks on arrival.
2. Shift + drag gives a circle whose radii are equal in PIXELS (not as fractions
   of a 4:3 frame, which made an ellipse), and a square with equal sides, also
   near an edge.
3. cpva_client.SearchClock sums stages, names the slowest units, and
   append_search_log writes and trims search_log.txt.

Runs offscreen, no images, no share, no network:

    python testing/test_marks_by_camera_and_shift.py
"""
import importlib.util
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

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


def fname(cam: str, i: int) -> Path:
    return Path(f"C03-040-{cam}-_-IMG_-_17882{i:02d}000000000000.png")


def make_wall(m, shared, paths, shape=(1200, 1600), pane=(1200, 800)):
    import numpy as np
    wall = m._DayWall(shared=shared)
    wall.resize(*pane)
    wall.set_canvas(*pane)
    day0 = date(2026, 8, 10)
    cells = []
    for i, p in enumerate(paths):
        shared.raw[p] = (np.zeros(shape, dtype=np.float32), 4095.0)
        cells.append({"day": day0 + timedelta(days=i), "cam": "X",
                      "cam_folder": "X", "path": p, "ts_ns": 1,
                      "status": "found", "meta": {}})
    wall.set_cells(cells)
    wall._rects = []
    wall._relayout()
    wall.grab()
    return wall


def drag(wall, idx, frm, to, shift=False):
    from PySide6.QtCore import QPointF
    wall._begin_overlay(idx, QPointF(*frm))
    wall._drag_overlay(QPointF(*to), shift)
    wall._drag_idx, wall._drag_kind, wall._drag_mark = -1, "", None


def n_marks(m, shared, p, kind):
    return len(m._marks_of(shared.ov.get(p), kind))


def check_by_camera(m):
    print("\n=== the camera is read from the file name ===")
    check("C03-040-PFM13NF-_-IMG_… is PFM13NF",
          m._WallShared.cam_key(fname("PFM13NF", 1)) == "PFM13NF",
          m._WallShared.cam_key(fname("PFM13NF", 1)))
    check("lower case is the same camera",
          m._WallShared.cam_key(Path("pfm13nf-_-img_-_1.png")) == "PFM13NF")

    print("\n=== a mark goes onto the same camera only, on every wall ===")
    shared = m._WallShared()
    a = [fname("PFM13NF", i) for i in range(3)]
    b = [fname("PCW3", i) for i in range(3)]
    other = [fname("PFM13NF", 10 + i) for i in range(2)]
    day_wall = make_wall(m, shared, [a[0], b[0], a[1], b[1]])
    tab_wall = make_wall(m, shared, other + [b[2]])
    day_wall.set_draw_mode("cross")
    ir = day_wall._img_rect_at(0)
    c = (ir.center().x(), ir.center().y())
    drag(day_wall, 0, c, c)
    marked = sorted(p.name.split("-")[2] + "/" + p.name[-24:-20]
                    for p in shared.ov if n_marks(m, shared, p, "cross"))
    check("every PFM13NF frame on both walls carries it",
          all(n_marks(m, shared, p, "cross") == 1 for p in [a[0], a[1]] + other),
          str(marked))
    check("no PCW3 frame does",
          all(n_marks(m, shared, p, "cross") == 0 for p in b), str(marked))

    print("\n=== a PFM13NF frame loaded later gets the marks on arrival ===")
    make_wall(m, shared, [a[2], fname("PCW3", 20)])
    check("the new PFM13NF frame has the cross", n_marks(m, shared, a[2], "cross") == 1)
    check("the new PCW3 frame has nothing",
          n_marks(m, shared, fname("PCW3", 20), "cross") == 0)

    print("\n=== clearing clears that camera only ===")
    tab_wall.set_draw_mode("cross")
    ir = tab_wall._img_rect_at(2)
    c = (ir.center().x(), ir.center().y())
    drag(tab_wall, 2, c, c)
    check("PCW3 marked now", n_marks(m, shared, b[0], "cross") == 1)
    day_wall.clear_overlays([a[0]])
    check("every PFM13NF frame cleared",
          all(n_marks(m, shared, p, "cross") == 0 for p in a + other))
    check("PCW3 keeps its mark",
          all(n_marks(m, shared, p, "cross") == 1 for p in b))

    print("\n=== frames of TWO cameras picked: the mark stays on its own camera ===")
    shared = m._WallShared()
    a = [fname("PFM13NF", 30 + i) for i in range(3)]
    b = [fname("PCW3", 30 + i) for i in range(3)]
    wall = make_wall(m, shared, [a[0], b[0], a[1], b[1], a[2], b[2]])
    for p in (a[0], a[1], b[0], b[1]):
        shared.sel.add(p)
    wall.set_draw_mode("cross")
    ir = wall._img_rect_at(0)
    c = (ir.center().x(), ir.center().y())
    drag(wall, 0, c, c)
    check("the picked PFM13NF frames carry it",
          n_marks(m, shared, a[0], "cross") == 1 and n_marks(m, shared, a[1], "cross") == 1)
    check("the unpicked PFM13NF frame does not",
          n_marks(m, shared, a[2], "cross") == 0)
    check("no PCW3 frame does, picked or not",
          all(n_marks(m, shared, p, "cross") == 0 for p in b))
    check("a mark drawn on picked frames does not spread to later days",
          "PFM13NF" not in shared.wide_cams, str(shared.wide_cams))


def check_shift(m):
    print("\n=== Shift: a true circle on a 4:3 frame ===")
    shared = m._WallShared()
    p = fname("PFM13NF", 50)
    wall = make_wall(m, shared, [p], shape=(1200, 1600))
    wall.set_draw_mode("circle")
    ir = wall._img_rect_at(0)
    W, H = ir.width(), ir.height()
    c = (ir.center().x(), ir.center().y())
    drag(wall, 0, c, (c[0] + 60, c[1] + 25), shift=True)
    circ = m._marks_of(shared.ov[p], "circle")[0]
    rx_px, ry_px = circ["rx"] * W, circ["ry"] * H
    check("radii equal in pixels", abs(rx_px - ry_px) < 0.5,
          f"{rx_px:.1f} px vs {ry_px:.1f} px on {W}×{H}")
    check("the larger of the two pulls wins", abs(rx_px - 60) < 1.5, f"{rx_px:.1f}")

    print("\n=== Shift: a square with equal sides, also near an edge ===")
    shared = m._WallShared()
    wall = make_wall(m, shared, [p], shape=(1200, 1600))
    wall.set_draw_mode("square")
    ir = wall._img_rect_at(0)
    W, H = ir.width(), ir.height()
    c = (ir.center().x(), ir.center().y())
    drag(wall, 0, c, (c[0] + 50, c[1] + 20), shift=True)
    sq = m._marks_of(shared.ov[p], "square")[0]
    w_px = (sq["r"] - sq["l"]) * W if "r" in sq else None
    keys = sorted(sq.keys())
    if w_px is None:
        check("square stored with corners", False, str(keys))
        return
    h_px = (sq["b"] - sq["t"]) * H
    check("sides equal in pixels", abs(abs(w_px) - abs(h_px)) < 0.5,
          f"{w_px:.1f} vs {h_px:.1f}")
    shared = m._WallShared()
    wall = make_wall(m, shared, [p], shape=(1200, 1600))
    wall.set_draw_mode("square")
    ir = wall._img_rect_at(0)
    near = (ir.left() + 15, ir.center().y())
    drag(wall, 0, near, (near[0] + 80, near[1] + 40), shift=True)
    sq = m._marks_of(shared.ov[p], "square")[0]
    w_px = (sq["r"] - sq["l"]) * W
    h_px = (sq["b"] - sq["t"]) * H
    check("near the left edge: still square", abs(abs(w_px) - abs(h_px)) < 0.5,
          f"{w_px:.1f} vs {h_px:.1f}")
    check("and inside the frame", min(sq["l"], sq["r"]) >= -1e-9
          and max(sq["l"], sq["r"]) <= 1 + 1e-9)


def check_clock():
    import cpva_client as cpva
    print("\n=== the search clock ===")
    check("0:07", cpva.fmt_elapsed(7.9) == "0:07", cpva.fmt_elapsed(7.9))
    check("1:23", cpva.fmt_elapsed(83) == "1:23")
    check("1:02:05", cpva.fmt_elapsed(3725) == "1:02:05")
    clk = cpva.search_clock_start("Test search")
    cpva.search_clock_note("archiver requests", 2.0)
    cpva.search_clock_note("archiver requests", 3.0)
    cpva.search_clock_note("share: hour folder listings", 1.0)
    for i, s in enumerate((4.0, 1.0, 9.0, 2.0, 7.0, 3.0)):
        cpva.search_clock_item(s, f"day{i}")
    cpva.search_clock_stop(clk)
    cpva.search_clock_note("archiver requests", 100.0)   # after stop: ignored
    st = clk.stages["archiver requests"]
    check("stages summed", st[0] == 5.0 and st[1] == 2 and st[2] == 3.0, str(st))
    check("the five slowest kept, slowest first",
          [t for _, t in clk.items] == ["day2", "day4", "day0", "day5", "day3"],
          str(clk.items))
    s = clk.summary()
    check("summary names the search and its time", s.startswith("Test search: took 0:0"), s)
    check("summary lists the stages, biggest first",
          s.index("archiver requests 5.0 s") < s.index("share: hour folder listings"), s)
    check("summary names the slowest day", "day2 9.0 s" in s)

    print("\n=== search_log.txt ===")
    with tempfile.TemporaryDirectory() as tmp:
        old = os.environ.get("APPDATA")
        os.environ["APPDATA"] = tmp
        try:
            cpva.append_search_log("first entry")
            p = Path(tmp) / "ELI_ImageTools" / "search_log.txt"
            check("the log file is written", p.exists() and "first entry" in
                  p.read_text(encoding="utf-8"))
            for i in range(60):
                cpva.append_search_log(f"entry {i} " + "x" * 400, max_bytes=8000)
            txt = p.read_text(encoding="utf-8")
            check("trimmed under the cap", p.stat().st_size <= 8000 + 600,
                  f"{p.stat().st_size} B")
            check("the newest entry kept", "entry 59 " in txt)
            check("starts at a whole entry", txt.startswith("──"), repr(txt[:20]))
        finally:
            if old is None:
                os.environ.pop("APPDATA", None)
            else:
                os.environ["APPDATA"] = old


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    check_by_camera(m)
    check_shift(m)
    check_clock()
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
