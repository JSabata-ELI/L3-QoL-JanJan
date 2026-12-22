"""Image Finder, the user's list of 03.11.2026.

  * Save sees what is on screen. Reproduced first, then fixed:
      - "Right 90°" turned a frame once PER WALL TAB (two camera tabs + Day by day
        = 270°, three camera tabs + Day by day = 360°, i.e. nothing);
      - Auto is one pooled pair per wall, and the saved file always took Day by
        day's — a camera tab's frames came out brighter/darker than on screen.
    Checked pixel by pixel against the tile on screen, on the Day-by-day wall AND
    on a camera tab: rotation, palette, contrast, brightness, gamma, Auto.
  * The caption's warnings ("(adjusted)", "(own palette)" …) are in the saved caption.
  * Save window: Layout (Cameras in rows / in columns, default = the wall's) and
    Images per row (empty = no break), honoured by `_save_grid`.
  * The wall does not wrap by itself (since 09.11.2026 it wraps when "Images per
    row" is set on the wall — test_finder_2026_11_09.py).
  * Detailed view: the mouse wheel steps the frames of the camera on screen; the
    camera changes only through the camera plate.
  * Vertical wall: the picture first — a row as tall as its own frame needs, no
    third-of-the-pane cap; the caption no longer repeats the day.
  * Send to Workshop: the turn is applied to the picture and the counts; the look
    goes over as `view=`.
  * Nothing loaded twice: the same cells keep the walls; an empty-frame answer is
    asked of the share once.
  * Finding: one listing per folder (no name guessing), Prague 00:00–01:59 is
    looked for in the previous UTC day's folder, a day's answer is remembered,
    discovery lists only the hours of the picked window.
  * PV graph: day/hour marks in one-day and All days mode.

Offscreen, frames in a temp folder, no share and no archiver:

    python testing/test_finder_2026_11_03.py
"""
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

# The Shot Finder module (borrowed for its folder cache) imports its siblings.
if str(B.HERE) not in sys.path:
    sys.path.insert(0, str(B.HERE))

FAILURES: "list[str]" = []
PANE_W, PANE_H = 1200, 700


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns_at(day, hour: int, minute: int = 0) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime(day.year, day.month, day.day, hour, minute,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


def write_frame(path: Path, peak: int, w: int = 80, h: int = 60) -> Path:
    import numpy as np
    from PIL import Image as PilImage, PngImagePlugin
    yy, xx = np.mgrid[0:h, 0:w]
    arr = (peak * (xx / (w - 1)) * (0.5 + 0.5 * yy / (h - 1))).astype(np.uint16)
    arr[: h // 6, : w // 6] = 0          # an asymmetric corner: turning shows
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("MaxValue", "4095")
    PilImage.fromarray(arr).save(str(path), pnginfo=meta)
    return path


def qimage_rgb(img):
    import numpy as np
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)
    return buf[:, : w * 3].reshape(h, w, 3).astype(np.int16)


def diff_tile_vs_saved(m, wall, idx, snap, frame) -> "tuple[float, str]":
    """Mean |tile − saved| per channel, the saved frame scaled to the tile."""
    from PySide6.QtCore import Qt
    pm = wall._tile_pixmap(idx, wall._rects[idx], hq=True)
    tile = pm.toImage()
    saved = m._save_frame_image(frame, snap)
    shape = f"tile {tile.width()}x{tile.height()} saved {saved.width()}x{saved.height()}"
    if (tile.width() > tile.height()) != (saved.width() > saved.height()):
        return 255.0, shape + " (turned differently)"
    saved = saved.scaled(tile.width(), tile.height(),
                         Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    a, b = qimage_rgb(tile), qimage_rgb(saved)
    return float(abs(a - b).mean()), shape


def wait_loaded(app, w, paths, secs=20):
    end = time.monotonic() + secs
    while (any(p not in w._wall_shared.raw for p in paths)
           and time.monotonic() < end):
        app.processEvents()
        time.sleep(0.02)
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)


def make_finder(m):
    m.ImageFinderWidget._auto_select_today = lambda self: None
    m.ImageFinderWidget._write_ui_state_file = lambda self, updates: None
    w = m.ImageFinderWidget()
    w.resize(1500, 950)
    return w


def results_for(cells):
    out: dict = {}
    for c in cells:
        out.setdefault(c["folder"], []).append(
            (c["day"], 10, c["path"], {"source": "pv"}, "found"))
    return out


def build_archive(root: Path, cams=(("CAMA", 3000), ("CAMB", 600)), n_days=3):
    cells = []
    d0 = date(2026, 9, 1)
    for di in range(n_days):
        day = d0 + timedelta(days=di)
        for ci, (cam, peak) in enumerate(cams):
            folder = f"C03-{ci:03d}-{cam}-_-IMG"
            ts = ns_at(day, 10) + ci
            p = write_frame(root / folder / f"{folder}_-_{ts}.png", peak)
            cells.append({"day": day, "folder": folder, "path": p, "cam": cam})
    return cells


# ──────────────────────────────────────────────────────────────────────────────
def check_save_matches_screen(m, app, tmp):
    print("\n=== Save sees what is on screen ===")
    cells = build_archive(tmp / "a")
    w = make_finder(m)
    w.fill_wall(results_for(cells))
    paths = [c["path"] for c in cells]
    wait_loaded(app, w, paths)
    walls = w._all_walls()
    check("two camera tabs + Day by day", len(walls) == 3, str(len(walls)))
    dw = w._day_wall
    cam_b = next(x for x in walls if x is not dw and "CAMB" in x.cells()[0]["cam"])
    p0 = next(c["path"] for c in dw.cells() if "CAMB" in c["cam"])

    # The old Rotate: one turn per wall, on the shared adjustments.
    old = {"rot": 0}
    w._wall_shared.adj[p0] = dict(old)
    for x in walls:
        x.rotate([p0], 90)
    check("REPRODUCED: the old turn-per-wall gave 270° for one 'Right 90°'",
          w._wall_shared.adj[p0]["rot"] == 270, str(w._wall_shared.adj[p0]))
    w._wall_shared.adj.clear()
    for x in walls:
        x.refresh_edits()
    w._wall_shared.sel = {p0}
    w._rotate_wall(+90)
    check("now 'Right 90°' turns it 90°", w._wall_shared.adj.get(p0, {}).get("rot")
          == 90, str(w._wall_shared.adj.get(p0)))

    def frame_of(p):
        return next(f for f in w._frames_on_the_wall() if f["path"] == p)

    def compare(label, wall, p, tol=3.0):
        wall._relayout()
        idx = next(i for i, c in enumerate(wall.cells()) if c["path"] == p)
        snap = w._save_snapshot()
        d, shape = diff_tile_vs_saved(m, wall, idx, snap, frame_of(p))
        check(f"{label}: saved = on screen", d <= tol, f"mean diff {d:.2f}  {shape}")
        return d

    for wall, where in ((dw, "Day by day"), (cam_b, "camera tab")):
        w._wall = wall
        compare(f"{where}, turned 90°", wall, p0)

    # A palette, contrast, brightness and gamma of this frame's own.
    cb = w._gradient_cb
    grads = [cb.itemText(i) for i in range(cb.count())]
    other = next((g for g in grads if g not in ("Grayscale", "Default",
                                                 cb.currentText())
                  and g in m._get_slider_module().GRADIENTS), grads[-1])
    w._gradient_cb.setCurrentText(other)
    w._contrast_slider.setValue(40)
    w._bright_slider.setValue(25)
    w._gamma_slider.setValue(150)
    w._bc_reshow_preview()
    adj = w._wall_shared.adj.get(p0, {})
    check("the marked frame got its own values", adj.get("grad") == other
          and adj.get("contrast") == 40 and adj.get("offset") == 25,
          f"{adj}  palette {other!r} of {grads[:6]}  now {cb.currentText()!r}")
    for wall, where in ((dw, "Day by day"), (cam_b, "camera tab")):
        w._wall = wall
        compare(f"{where}, palette + contrast + brightness + gamma", wall, p0)
    caps = m._save_caption_layout(frame_of(p0), 900)[1]
    check("the caption's '(adjusted)' is in the saved caption", "(adjusted)" in caps,
          caps)

    # The whole wall on Auto, nothing marked: each wall pools its OWN frames.
    w._wall_shared.sel = set()
    w._wall_shared.adj.clear()
    w._gradient_cb.setCurrentText("Grayscale")
    w._contrast_slider.setValue(0)
    w._bright_slider.setValue(0)
    w._gamma_slider.setValue(100)
    w._cb_auto_stretch.setChecked(True)
    w._cb_bright_auto.setChecked(True)
    w._bc_reshow_preview()
    for x in walls:
        x.refresh_edits()
    pair_day = dw._shared_auto_pair()
    pair_cam = cam_b._shared_auto_pair()
    check("Auto: the camera tab's pair differs from Day by day's",
          pair_day != pair_cam, f"{pair_day} vs {pair_cam}")
    w._wall = cam_b
    snap = w._save_snapshot()
    old_snap = dict(snap)
    old_snap.pop("disp_by_path")         # what saving did before: Day by day's pair
    idx = next(i for i, c in enumerate(cam_b.cells()) if c["path"] == p0)
    d_old, _ = diff_tile_vs_saved(m, cam_b, idx, old_snap, frame_of(p0))
    check("REPRODUCED: with Day by day's pair the camera tab's frame saves wrong",
          d_old > 3.0, f"mean diff {d_old:.2f}")
    compare("camera tab, Auto", cam_b, p0)
    w._wall = dw
    compare("Day by day, Auto", dw, p0)
    w._cb_gamma_auto.setChecked(True)
    w._bc_reshow_preview()
    compare("Day by day, Auto gamma too", dw, p0, tol=4.0)
    w._cb_auto_stretch.setChecked(False)
    w._cb_bright_auto.setChecked(False)
    w._cb_gamma_auto.setChecked(False)
    w._bc_reshow_preview()
    return w, cells


def check_save_layouts(m, app, tmp):
    print("\n=== Save: Layout and Images per row ===")
    fs = []
    d0 = date(2026, 9, 1)
    for di in range(10):
        for cam in ("CAMA", "CAMB"):
            fs.append({"path": Path(f"{cam}_{di}.png"), "cam": cam,
                       "day": d0 + timedelta(days=di), "pick": None, "ts_ns": di})
    g = m._save_grid(fs, "rows", 0)
    check("rows, no break: 2 rows × 10", (max(r for r, *_ in g) + 1,
                                          max(c for _, c, _ in g) + 1) == (2, 10))
    g = m._save_grid(fs, "rows", 4)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("rows, 4 per row: 3 blocks × 2 cameras, 4 across", dims == (6, 4), str(dims))
    day5 = {f["cam"]: (r, c) for r, c, f in g if f["day"] == d0 + timedelta(days=5)}
    # Grouped by days (22.12.2026): block 2 is rows 2 (CAMA) and 3 (CAMB).
    check("day 6 sits in block 2, the cameras on adjacent rows, 2nd column",
          day5 == {"CAMA": (2, 1), "CAMB": (3, 1)}, str(day5))
    order = [sorted({f["cam"] for r2, _c, f in g if r2 == r}) for r in range(6)]
    check("row order: A, B, A, B, A, B",
          order == [["CAMA"], ["CAMB"]] * 3, str(order))
    g = m._save_grid(fs, "cols", 0)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("columns, no break: 10 rows × 2", dims == (10, 2), str(dims))
    top = [f for r, _c, f in g if r == 0]
    check("columns: the newest day on top", all(f["day"] == d0 + timedelta(days=9)
                                                 for f in top))
    g = m._save_grid(fs, "cols", 4)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("columns, 4 per column: 4 rows, 3 blocks × 2 cameras", dims == (4, 6),
          str(dims))

    # One camera: the number asked for is the line length even when it is not
    # smaller than the count (user, 16.11.2026: 9 per row gave 4 + 4 + 1).
    one = [f for f in fs if f["cam"] == "CAMA"][:9]
    g = m._save_grid(one, "rows", 9)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("one camera, 9 images, 9 per row: one row of 9", dims == (1, 9), str(dims))
    g = m._save_grid(one, "rows", 12)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("one camera, 9 images, 12 per row: one row of 9", dims == (1, 9), str(dims))
    twelve = [f for f in fs if f["cam"] == "CAMA"] + \
        [f for f in fs if f["cam"] == "CAMB"][:2]
    g = m._save_grid([dict(f, cam="CAMA") for f in twelve], "rows", 9)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("one camera, 12 images, 9 per row: 9 + 3", dims == (2, 9), str(dims))
    g = m._save_grid(one, "rows", 0)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("one camera, no break: near-square grid", dims == (3, 4), str(dims))

    snap = {"raw": {}, "adj": {}, "ov": {}, "colors": {}, "pv_cols": [],
            "disp": {"grad": "Grayscale", "auto": 0, "gamma": None, "contrast": 0,
                     "offset": 0, "auto_pair": None},
            "pv_cache": {}, "pv_text": lambda *a, **k: ""}
    files = []
    for di in range(10):
        for ci, cam in enumerate(("CAMA", "CAMB")):
            folder = f"C03-{ci:03d}-{cam}-_-IMG"
            ts = ns_at(d0 + timedelta(days=di), 10) + ci
            p = write_frame(tmp / "lay" / folder / f"{folder}_-_{ts}.png", 2500)
            files.append({"path": p, "cam": cam, "day": d0 + timedelta(days=di),
                          "pick": None, "ts_ns": ts, "tags": []})
    group = m._save_groups(files, "all")[0]
    noodle = m._save_compose(group, snap, False, cell_max=200)
    wrapped = m._save_compose(group, snap, False, cell_max=200,
                              grid={"layout": "rows", "per_row": 5})
    cols = m._save_compose(group, snap, False, cell_max=200,
                           grid={"layout": "cols", "per_row": 5})
    check("wrapping turns the noodle into a sheet",
          noodle.width() > 1.8 * wrapped.width() and wrapped.height() > noodle.height(),
          f"{noodle.width()}x{noodle.height()} -> {wrapped.width()}x{wrapped.height()}")
    check("columns layout composes", cols is not None and cols.width() > 0)

    dlg = m._SaveWindow(files, snap, False, None, layout="cols", per_row=5)
    o = dlg.result_options()
    check("the Save window starts on the wall's layout and break",
          o["layout"] == "cols" and o["per_row"] == 5, str(o))
    check("and names what the number breaks", "column" in dlg._wrap_lbl.text(),
          dlg._wrap_lbl.text())
    dlg._lay_btns["rows"].setChecked(True)
    dlg._wrap_box.setText("")
    o = dlg.result_options()
    check("empty box = no break", o["per_row"] == 0 and o["layout"] == "rows", str(o))
    check("the box fits two digits, no roomy width", dlg._wrap_box.width() < 50,
          str(dlg._wrap_box.width()))
    dlg.reject()
    return wrapped, cols


def make_wall(m, n_cams, n_days, mode, shape=(1024, 1280)):
    import numpy as np
    wall = m._DayWall()
    wall.set_layout_mode(mode)
    wall.resize(PANE_W, PANE_H)
    wall.set_canvas(PANE_W, PANE_H)
    d0 = date(2026, 9, 1)
    cells = []
    for d in range(n_days):
        day = d0 + timedelta(days=d)
        for c in range(n_cams):
            p = Path(f"w_{mode}_{d}_{c}.png")
            wall._shared.raw[p] = (np.zeros(shape, dtype=np.float32), 4095.0)
            cells.append({"day": day, "cam": f"CAM{c:02d}", "path": p,
                          "ts_ns": ns_at(day, 8 + c), "status": "found", "meta": {}})
    wall.set_cells(cells)
    wall._relayout()
    return wall


def check_wall_never_wraps(m, app):
    """Without "Images per row" the wall never breaks a line. Four days fill the
    pane, the rest scrolls sideways. (Since 09.11.2026 the wall CAN wrap when the
    count is set — see testing/test_finder_2026_11_09.py.)"""
    print("\n=== the wall does not wrap by itself ===")
    wall = make_wall(m, 2, 10, "rows")
    cw = wall.row_col_width()
    check("four columns fill the pane", abs(cw - PANE_W / 4) < 1, f"{cw:.1f}")
    check("the other six scroll sideways",
          abs(wall.minimumWidth() - 10 * cw) <= 2, str(wall.minimumWidth()))
    check("one line per camera: 2 row edges", len(wall.row_tops()) == 2,
          str(wall.row_tops()))
    check("ten day stops sideways", len(wall.col_lefts()) == 10)
    check("no break unless asked", wall.wrap() == 0, str(wall.wrap()))

    col = make_wall(m, 2, 10, "cols", shape=(480, 640))
    check("vertical: 2 camera columns fill the pane",
          abs(col.cols_col_width() - PANE_W / 2) < 1, f"{col.cols_col_width():.1f}")
    check("two camera plates", len(col._row_heads) == 2, str(len(col._row_heads)))


def check_detail_wheel(m, app, w):
    """The wheel on the Detailed view steps the frames of the camera on screen;
    the camera is only ever changed with the camera plate."""
    print("\n=== Detailed view: the mouse wheel ===")
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    def notch(dy: int):
        ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0),
                         QPoint(0, dy), Qt.MouseButton.NoButton,
                         Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                         False)
        return w.eventFilter(w._detail_page, ev)

    w._view_tabs.setCurrentIndex(w._detail_tab_idx)
    app.processEvents()
    w._sync_detail_tab(entering=True)
    names = list(w._preview_cam_names)
    cam0 = names[w._preview_idx]
    same = w._cam_indices()
    check("the search has more than one camera", len(set(names)) > 1, str(set(names)))
    seen = [w._preview_idx]
    for _ in range(len(same)):
        ok = notch(-120)
        seen.append(w._preview_idx)
    check("the wheel is taken by the page", ok)
    check("wheel down walks this camera's frames in order and wraps",
          seen == same[same.index(seen[0]):] + same[:same.index(seen[0]) + 1],
          f"{seen} vs {same}")
    check("the camera never changes by the wheel",
          all(names[i] == cam0 for i in seen))
    before = w._preview_idx
    notch(+120)
    check("wheel up goes back one",
          w._preview_idx == same[(same.index(before) - 1) % len(same)])
    other = next(n for n in names if n != cam0)
    w._jump_to_camera(other)
    check("the camera plate changes the camera", names[w._preview_idx] == other)
    notch(-120)
    check("after the plate, the wheel stays on the new camera",
          names[w._preview_idx] == other)
    w._detail_wheel_acc = 0
    notch(-40)
    notch(-40)
    i_mid = w._preview_idx
    notch(-40)
    check("a fine-step mouse needs a whole notch (3 × 40)",
          i_mid != w._preview_idx or len(w._cam_indices()) == 1)


def check_vertical_picture_first(m):
    print("\n=== vertical: the picture first ===")
    import numpy as np
    wall = make_wall(m, 2, 4, "cols")
    r = wall._rects[0]
    pic_w = wall.cols_col_width() - 2 * wall._GAP
    want = pic_w / 1.25 + wall._CAPTION_H + 2 * wall._GAP
    check("a row is as tall as the picture needs at the column width",
          abs(r.height() - want) <= 2, f"{r.height()} vs {want:.0f}")
    old_cap = (PANE_H - wall._DAY_HDR_H) / 3.0 - wall._DAY_BAND_H
    check("no third-of-the-pane cap any more", r.height() > old_cap + 50,
          f"{r.height()} vs old cap {old_cap:.0f}")
    room = wall._tile_room(r)
    check("the picture fills its column's width",
          room[0] / max(1, room[1]) <= 1.26, f"room {room}")
    # One tall frame (the diode array) on one day only: only that row grows.
    tall_i = next(i for i, c in enumerate(wall._cells)
                  if c["day"] == date(2026, 9, 2) and c["cam"] == "CAM00")
    wall._shared.raw[wall._cells[tall_i]["path"]] = (np.zeros((2048, 1024), np.float32),
                                                     4095.0)
    wall._relayout()
    h_tall = wall._rects[tall_i].height()
    h_other = wall._rects[next(i for i, c in enumerate(wall._cells)
                               if c["day"] == date(2026, 9, 3))].height()
    check("each row takes its own tallest frame", h_tall > h_other + 50,
          f"{h_tall} vs {h_other}")
    check("and no row is taller than the pane", h_tall <= PANE_H, str(h_tall))
    cap = wall._caption(wall._cells[0])
    check("the caption does not repeat the day (the day band says it)",
          "01.09." not in cap and cap.strip() != "", repr(cap))


def check_workshop_and_reuse(m, app, w, cells):
    print("\n=== Send to Workshop carries the turn and the look ===")
    import numpy as np

    class FakeWk:
        def __init__(self):
            self.got = []

        def receive_image(self, arr, label="", source_path=None, raw=None,
                          full_scale=None, camera="", raw_note="", ts_ns="x",
                          activate=True, read_counts=True, view=None):
            self.got.append({"arr": arr, "raw": raw, "view": view,
                             "read_counts": read_counts, "path": source_path})

    wk = FakeWk()
    w._workshop_ref = wk
    p0 = cells[1]["path"]
    w._wall_shared.adj[p0] = {"rot": 90, "grad": "Grayscale", "contrast": 30,
                              "offset": 10, "gamma": 120}
    w._send_paths_to_workshop([p0])
    got = wk.got[-1] if wk.got else {}
    arr = got.get("arr")
    check("the picture arrives turned", arr is not None and arr.shape[:2] == (80, 60),
          str(None if arr is None else arr.shape))
    raw = got.get("raw")
    check("and so do the counts", raw is not None and raw.shape[:2] == (80, 60),
          str(None if raw is None else raw.shape))
    v = got.get("view") or {}
    check("the look goes as view= (palette, contrast, brightness, gamma, auto)",
          v.get("palette") == "Grayscale" and v.get("contrast") == 30
          and v.get("brightness") == 10 and abs((v.get("gamma") or 0) - 1.2) < 1e-6
          and v.get("auto") is False, str(v))
    w._wall_shared.adj.clear()

    print("\n=== nothing loaded twice ===")
    before = {k: id(x) for k, x in w._wall_pages.items()}
    w.fill_wall(results_for(cells))
    after = {k: id(x) for k, x in w._wall_pages.items()}
    check("the same cells keep the walls (and their rendered tiles)",
          before == after, f"{before} vs {after}")
    # The pixel test (21.12.2026: TotalPower first when a camera is named, the
    # pixels otherwise — MaxValue alone is no longer trusted).
    calls = []
    w._pixels_say_blank = lambda p: calls.append(p) or False
    try:
        w._frame_is_blank(cells[0]["path"])
        w._frame_is_blank(cells[0]["path"])
    finally:
        del w._pixels_say_blank
    check("an empty-frame answer is asked of the share once", len(calls) == 1,
          str(len(calls)))
    # A frame that could not be CHECKED is not blank, and is not remembered:
    # the next look asks again (14.12.2026).
    calls.clear()
    w._pixels_say_blank = lambda p: calls.append(p) or None
    try:
        unk = Path(str(cells[0]["path"]) + ".unknown.png")
        a = w._frame_is_blank(unk)
        b = w._frame_is_blank(unk)
    finally:
        del w._pixels_say_blank
    check("an unreadable frame counts as usable and is asked again",
          a is False and b is False and len(calls) == 2, f"{a} {b} {len(calls)}")


def check_finding(m, w, tmp):
    print("\n=== finding: listings, the night hours, memory ===")
    root = tmp / "share"
    m.IMAGES_ROOT_BASE = str(root)
    day = date(2026, 9, 2)                      # CEST: Prague = UTC + 2
    t_night = ns_at(day, 0, 30)                 # = 01.09. 22:30 UTC
    u = datetime.fromtimestamp(t_night / 1e9, tz=timezone.utc)
    hour_dir = (root / "cpva-image-2026" / "2026" / str(u.month) / str(u.day)
                / str(u.hour))
    cam = "C03-007-CAMX-_-IMG"
    # A clear beam (20000 counts): a 16-bit frame is judged against the 16-bit
    # sensor range, where 2000 counts fall under the empty-frame floor (3 %).
    frames = [write_frame(hour_dir / cam / f"{cam}_-_{t_night + k * 7_000_000_000}.png",
                          20000) for k in range(-2, 3)]
    check("the frame of Prague 00:30 sits in the PREVIOUS UTC day's folder",
          u.day == 1 and u.hour == 22, f"{u}")
    w._scan_cache = None
    scan = w._ensure_scan_cache()
    got = w._nearest_file_for_ns(hour_dir / cam, t_night + 1_000_000_000)
    n1 = scan.stats()[0]
    got2 = w._nearest_file_for_ns(hour_dir / cam, t_night + 8_000_000_000)
    n2 = scan.stats()[0]
    check("the nearest frame, from one folder listing", got == frames[2]
          and got2 == frames[3] and n1 == 1 and n2 == 1, f"{got} {got2} {n1} {n2}")

    real_shots = m._energy_shots_ranked
    real_tp = m._cam_totalpower_channel
    m._cam_totalpower_channel = lambda c: None
    w._energy_rows_for_day_cached = lambda *a: []
    try:
        m._energy_shots_ranked = (lambda ch, key, s, e, **k:
                                  [(t_night, 5.0)] if ch == m.CPVA_SBW4_CHANNEL else [])
        w._day_find_cache = {}
        path, h, meta, status = w._find_image_for_day_cam(day, cam, 0, 1)
        check("an SBW4 shot at 00:30 Prague finds its frame",
              status == "found" and path == frames[2] and h == 0,
              f"{status} {path} h={h}")
        m._energy_shots_ranked = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("asked the archiver again"))
        try:
            again = w._find_image_for_day_cam(day, cam, 0, 1)
            ok = again[0] == frames[2]
        except AssertionError:
            ok = False
        check("the same day, camera and hours come from memory", ok)
        m._energy_shots_ranked = lambda *a, **k: []
        w._day_find_cache = {}
        path, h, meta, status = w._find_image_for_day_cam(day, cam, 0, 1)
        check("the blind scan looks in Prague 00:00–01:59 too",
              status == "found" and path is not None and meta.get("source") == "blind",
              f"{status} {path} {meta}")
        check("a blind pick is not remembered", not w._day_find_cache,
              str(list(w._day_find_cache)))
    finally:
        m._energy_shots_ranked = real_shots
        m._cam_totalpower_channel = real_tp

    w._segments = [m.daypicker.PickSeg(day, 0, 0, 3, 0)]
    dirs = [str(p) for p, _c in w._window_hour_dirs([day])]
    check("discovery lists only the window's hours, from the day before at night",
          len(dirs) == 4 and dirs[0].endswith(str(Path("2026/9/1/22"))), str(dirs))


def check_pv_marks(m, app, w):
    print("\n=== PV graph: day and hour marks ===")
    from PySide6.QtCore import QDate
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    m.PVRegionSearchDialog._fetch_window = staticmethod(
        lambda channel, start_ns, end_ns: ([], "ok", ""))
    dlg = m.PVRegionSearchDialog([("CAMA-_-IMG", "CAMA", Path("x"))],
                                 [QDate(2026, 10, 30), QDate(2026, 10, 31),
                                  QDate(2026, 11, 2)], w)
    ax = dlg._ax
    dlg._mode = "all"
    base = dlg._base_num()
    ax.set_xlim(base, base + len(dlg._days))
    dlg._paint_time_marks()
    arts = ax.__dict__.get("_finder_day_marks") or []
    tints = [a for a in arts if isinstance(a, Rectangle)]
    ticks = [a for a in arts if isinstance(a, Line2D)]
    check("All days: the Saturday block is tinted", len(tints) == 1
          and abs(tints[0].get_x() - (base + 1)) < 1e-6, str([t.get_x() for t in tints]))
    check("All days: hour marks inside the day blocks", ticks and sum(
        len(t.get_xdata()) for t in ticks) >= 3 * 14, str(len(ticks)))
    dlg._mode = "one"
    import matplotlib.dates as mdates
    s, e = dlg._day_bounds_for(dlg._days[1])
    ax.set_xlim(mdates.date2num(datetime.fromtimestamp(s / 1e9, tz=timezone.utc)),
                mdates.date2num(datetime.fromtimestamp(e / 1e9, tz=timezone.utc)))
    dlg._paint_time_marks()
    store = ax.__dict__.get("_time_axis_marks") or {}
    check("one day: the Shot Finder's marks (weekend tint, tick levels)",
          store.get("ticks") and store.get("days"), str({k: len(v)
                                                          for k, v in store.items()}))
    dlg.deleteLater()


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = Path(tempfile.mkdtemp(prefix="if_1103_"))
    try:
        w, cells = check_save_matches_screen(m, app, tmp)
        check_save_layouts(m, app, tmp)
        check_wall_never_wraps(m, app)
        check_vertical_picture_first(m)
        check_detail_wheel(m, app, w)
        check_workshop_and_reuse(m, app, w, cells)
        check_finding(m, w, tmp)
        check_pv_marks(m, app, w)
        w.deleteLater()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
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
