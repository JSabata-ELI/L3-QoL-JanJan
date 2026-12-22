"""Comments under the pictures in the Image Finder (12.2026).

The user's own words under a frame — right-click a picture → "Comment" — with ONE
look for all of them ("Comment style": font, size, bold, italic, colour,
alignment). Pinned here:

  * the wall gives every tile the same comment box under the caption (and under
    the PV strip when that is on), only while some picture of the wall has a
    comment, and as tall as the longest comment;
  * the picture, the caption and the comment never overlap and stay inside the
    tile;
  * Undo takes a comment back;
  * a saved sheet (PNG / JPEG / PDF, the preview, the clipboard — all one
    composer) and a GIF frame carry the comment in a white box under the caption;
  * a pale colour can never be chosen to draw on white.

Runs on the `minimal` platform with real fonts: no window appears and nothing
takes the keyboard focus. Writes renders to C:\\Dev\\scripts\\Image Tools\\results:

    python testing/test_comments_under_images.py
"""
import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"

import bench_common as B                                            # noqa: E402,F401
from test_finder_moment import load_finder                          # noqa: E402
from test_save_frames import build_cells, frames_of, snapshot      # noqa: E402

FAILURES: "list[str]" = []
OUT = Path(r"C:\Dev\scripts\Image Tools\results")


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def make_wall(m, app, cells, shared, mode="grid"):
    wall = m._DayWall(shared=shared)
    wall.set_layout_mode(mode)
    wall.set_cells(cells)
    sc = m._WallScroll()
    sc.setWidgetResizable(True)
    sc.setWidget(wall)
    wall._scroll_host = sc
    sc.resize(1100, 640)
    sc.show()
    app.processEvents()
    wall._relayout()
    app.processEvents()
    return wall, sc


def white_share(img, rect) -> float:
    """Share of near-white pixels inside `rect` of a QImage."""
    n = white = 0
    for y in range(rect.top() + 2, rect.bottom() - 1, 2):
        for x in range(rect.left() + 2, rect.right() - 1, 2):
            c = img.pixelColor(x, y)
            n += 1
            if c.red() > 235 and c.green() > 235 and c.blue() > 235:
                white += 1
    return white / max(1, n)


def dark_share(img, rect) -> float:
    n = dark = 0
    for y in range(rect.top() + 2, rect.bottom() - 1):
        for x in range(rect.left() + 2, rect.right() - 1):
            c = img.pixelColor(x, y)
            n += 1
            if c.lightness() < 110:
                dark += 1
    return dark / max(1, n)


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QRect
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="if_com_"))
    cells = [c for c in build_cells(tmp / "archive")
             if c["cam"].endswith(("CAM0", "CAM1"))][:6]
    p0, p1, p2 = cells[0]["path"], cells[1]["path"], cells[2]["path"]

    print("\n=== shared state and undo ===")
    sh = m._WallShared()
    check("no comment, no text", sh.comment(p0) == "")
    sh.push_undo()
    sh.set_comment(p0, "beam clipped on the left\nafter realignment")
    check("a comment is kept per picture",
          sh.comment(p0).startswith("beam clipped") and sh.comment(p1) == "")
    ver = sh.com_ver
    check("undo brings back no comment", sh.pop_undo() and sh.comment(p0) == ""
          and sh.com_ver != ver)
    sh.set_comment(p0, "beam clipped on the left\nafter realignment")
    sh.set_comment(p2, "reference shot")
    sh.set_comment(p1, "   ")
    check("an empty comment is no comment", p1 not in sh.comments)

    print("\n=== the wall ===")
    plain_sh = m._WallShared()
    wall0, sc0 = make_wall(m, app, cells, plain_sh)
    check("no comment on the wall → no box", wall0._COM_H == 0, str(wall0._COM_H))
    base_cap = wall0._CAPTION_H
    sc0.hide()

    wall, sc = make_wall(m, app, cells, sh)
    com_h = wall._COM_H
    check("a box for two lines", com_h >= 2 * 12, f"{com_h} px")
    check("the box is added under the caption", wall._CAPTION_H == base_cap + com_h,
          f"{wall._CAPTION_H} vs {base_cap} + {com_h}")
    # The tile of p0: the picture, then the caption, then the white box. The
    # frames are read in the background: paint until the picture is there.
    i0 = [c["path"] for c in wall._cells].index(p0)
    import time
    t_end = time.time() + 20
    shot = sc.grab().toImage()
    while time.time() < t_end and (len(wall._img_rects) <= i0
                                   or wall._img_rects[i0].height() <= 0):
        app.processEvents()
        time.sleep(0.05)
        shot = sc.grab().toImage()
    shot.save(str(OUT / "comments_wall.png"))
    r = wall._rects[i0]
    ir = wall._img_rects[i0]
    check("the picture is drawn", ir.height() > 10, str(ir))
    com_top = r.y() + r.height() - com_h
    check("picture, caption and comment fit in the tile",
          ir.bottom() < com_top - wall._CAP_ONLY_H + 2 and com_top >= r.y(),
          f"pic bottom {ir.bottom()}, comment top {com_top}, tile {r}")
    # Wall pixels → scroll-area pixels (the wall sits at the viewport's origin).
    vp = wall.mapTo(sc, wall.rect().topLeft())
    box = QRect(r.x() + vp.x() + 6, com_top + vp.y() + 2, r.width() - 12, com_h - 4)
    check("the comment box is white", white_share(shot, box) > 0.5,
          f"{white_share(shot, box):.2f}")
    check("with dark text in it", dark_share(shot, box) > 0.01,
          f"{dark_share(shot, box):.3f}")
    i1 = [c["path"] for c in wall._cells].index(p1)
    r1 = wall._rects[i1]
    box1 = QRect(r1.x() + vp.x() + 6, r1.y() + r1.height() - com_h + vp.y() + 2,
                 r1.width() - 12, com_h - 4)
    check("a picture without a comment has no white box",
          white_share(shot, box1) < 0.2, f"{white_share(shot, box1):.2f}")

    print("\n=== the style ===")
    sh.com_style.update({"bold": True, "italic": True, "pt": 14.0, "align": "left",
                         "color": "#9b1111"})
    sh.com_ver += 1
    wall.refresh_comments()
    app.processEvents()
    check("a bigger size makes the box taller", wall._COM_H > com_h,
          f"{wall._COM_H} vs {com_h}")
    sc.grab().save(str(OUT / "comments_wall_styled.png"))
    pale = dict(sh.com_style, color="#f0f0f0")
    check("a pale ink is drawn black", m._comment_ink(pale).lightness() < 60)
    sc.hide()

    print("\n=== the Comment style window ===")
    st = dict(m.COMMENT_STYLE_DEFAULT)
    dlg = m._CommentStyleDialog(st)
    seen = []
    dlg.changed.connect(lambda: seen.append(1))
    dlg.size_box.setValue(18)
    dlg.bold_btn.setChecked(True)
    dlg._on_align("right")
    dlg.colour_cb.setCurrentIndex(1)
    check("every control writes the shared style",
          st["pt"] == 18.0 and st["bold"] and st["align"] == "right"
          and st["color"] == m.COMMENT_COLOURS[1][1], str(st))
    check("and says so", len(seen) >= 4, str(len(seen)))
    dlg.adjustSize()
    dlg.grab().save(str(OUT / "comments_style_dialog.png"))
    check("no control wider than it needs: size box", dlg.size_box.width() < 110,
          str(dlg.size_box.width()))
    ed = m._CommentEditDialog("first line\nsecond", "Comment under this picture:")
    ed.adjustSize()
    ed.grab().save(str(OUT / "comments_edit_dialog.png"))
    check("the edit window keeps the lines", ed.text() == "first line\nsecond")

    print("\n=== saved sheet and GIF ===")
    frames = frames_of(m, cells)
    snap = snapshot(m)
    snap["comments"] = dict(sh.comments)
    snap["com_style"] = dict(sh.com_style)
    g = m._save_groups(frames, "all")[0]
    with_c = m._save_compose(g, snap, False)
    without = m._save_compose(g, snapshot(m), False)
    check("the sheet grows by the comment box", with_c.height() > without.height(),
          f"{with_c.height()} vs {without.height()}")
    with_c.save(str(OUT / "comments_saved_sheet.png"))
    gif_frames = [f for f in frames if f["path"] in (p0, p2, p1)]
    arrs = m._gif_compose(gif_frames, snap)
    arrs0 = m._gif_compose(gif_frames, snapshot(m))
    check("every GIF frame is drawn", len(arrs) == len(gif_frames), str(len(arrs)))
    if arrs and arrs0:
        check("a GIF frame grows by the comment box",
              arrs[0].shape[0] > arrs0[0].shape[0],
              f"{arrs[0].shape} vs {arrs0[0].shape}")
        from PySide6.QtGui import QImage
        a = arrs[[f["path"] for f in gif_frames].index(p0)]
        qi = QImage(a.data, a.shape[1], a.shape[0], a.strides[0],
                    QImage.Format.Format_RGB888).copy()
        qi.save(str(OUT / "comments_gif_frame.png"))

    print("\n=== the panel row ===")
    # Never touch the operator's own saved settings.
    m.ImageFinderWidget._PV_STATE_PATH = (
        Path(tempfile.mkdtemp(prefix="if_com_ui_")) / "finder_ui_state.json")
    w = m.ImageFinderWidget()
    w.resize(1500, 950)
    w.show()
    app.processEvents()
    w._set_day_layout("cols")          # the longer label: "Images per column:"
    app.processEvents()
    lbl = w._day_wrap_lbl
    check("the per-row label is not cut",
          lbl.width() >= lbl.sizeHint().width(), f"{lbl.width()} vs {lbl.sizeHint().width()}")
    # "Comment style" moved from the panel into the picture's right-click menu.
    check("no Comment style button left in the panel",
          not hasattr(w, "_btn_comment_style"))
    src = Path(m.__file__).read_text(encoding="utf-8")
    check("the right-click menu offers Comment style",
          'menu.addAction("Comment style")' in src
          and "chosen is act_com_style" in src)
    w._open_comment_style()
    app.processEvents()
    dlg = getattr(w, "_comment_style_dlg", None)
    check("Comment style opens its window", dlg is not None and dlg.isVisible())
    if dlg is not None:
        dlg.hide()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        for f in FAILURES:
            print("  -", f)
        os._exit(1)
    print("ALL PASS")
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
