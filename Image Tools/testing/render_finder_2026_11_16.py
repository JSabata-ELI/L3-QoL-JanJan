"""Renders of the 16.11.2026 changes, with real fonts and the program's look.

* the PV Search picks table with the "Images" box on a region row;
* a GIF frame of ten images of one day (strip labels = times only);
* the "Read from camera window" preview with a yellow square, a yellow circle,
  a green cross and a white frame;
* the Reference frames window with a cross selected (Shape + Centre rows).

Windows are shown WITHOUT taking the keyboard focus. PNGs go to the folder
given as the first argument (default: the system temp folder).
"""
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"

import numpy as np                 # noqa: E402
import bench_common as B           # noqa: E402
from test_finder_moment import load_finder      # noqa: E402
import test_pv_stats_and_formula as P            # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir())


def quiet(w):
    from PySide6.QtCore import Qt
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    return w


def app_look(app):
    """main.py's own look: Fusion and its application stylesheet."""
    src = (B.HERE / "main.py").read_text(encoding="utf-8")
    mo = re.search(r'app\.setStyleSheet\("""(.*?)"""\)', src, re.S)
    app.setStyle("Fusion")
    if mo:
        app.setStyleSheet(mo.group(1))


def pump(n=30):
    from PySide6.QtWidgets import QApplication
    import time
    for _ in range(n):
        QApplication.processEvents()
        time.sleep(0.02)


def render_picks(m):
    orig = P.install_stubs(m)
    try:
        P.ARCHIVE[P.ENERGY_CH] = [(P.ns_at(8) + i * 10_000_000_000, 10.0 + (i % 11) / 10.0)
                                  for i in range(1440)]
        dlg = quiet(P.make_dialog(m, checked=(P.ENERGY_CH,)))
        P.add_region(dlg, 9, 10)
        dlg._set_moment_from_x(dlg._ns_to_x(P.ns_at(10, 30), P.DAY))
        P.add_region(dlg, 11, 11)
        dlg._regions[-1]["t_end_ns"] = P.ns_at(11, 40)
        dlg._regions[0]["n_img"] = 12
        dlg._refresh_pick_table()
        dlg._sync_search_button()
        dlg.resize(1500, 950)
        dlg.show()
        pump()
        dlg._pick_table.parentWidget().grab().save(str(OUT / "r_picks_table.png"))
        dlg.grab().save(str(OUT / "r_pv_search.png"))
        dlg.hide()
        dlg.deleteLater()
    finally:
        P.restore_stubs(m, orig)


def render_gif(m):
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    from PySide6.QtGui import QImage, QColor
    from PIL import Image

    def fake_frame(f, snap):
        img = QImage(1024, 1024, QImage.Format.Format_RGB888)
        img.fill(QColor(f["level"], f["level"] // 2, 20))
        return img
    keep = m._save_frame_image
    m._save_frame_image = fake_frame
    try:
        d = date(2026, 11, 13)
        fr = [{"path": Path(f"a_{i}.png"), "cam": "C03-040-PTM11WNF", "day": d,
               "pick": None, "tags": [], "level": 40 + 20 * i,
               "ts_ns": int(datetime(2026, 11, 13, 14, 3 * i, 7,
                                     tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)}
              for i in range(10)]
        arrs = m._gif_compose(fr, {})
        Image.fromarray(arrs[3]).save(OUT / "r_gif_10_same_day.png")
        fr2 = [dict(f, day=date(2026, 11, 13 + (i // 4))) for i, f in enumerate(fr)]
        arrs = m._gif_compose(fr2, {})
        Image.fromarray(arrs[5]).save(OUT / "r_gif_10_three_days.png")
    finally:
        m._save_frame_image = keep


def render_ref(s):
    import test_ref_shapes_read as T
    W = s._import_window_read()
    img, area = T.base()
    T.draw_rect(img, area, (0.10, 0.10, 0.40, 0.35), T.YELLOW)
    T.draw_circle(img, area, 0.70, 0.30, 0.15, T.YELLOW)
    T.draw_cross(img, area, 0.30, 0.70, 0.08, T.GREEN)
    T.draw_rect(img, area, (0.55, 0.60, 0.90, 0.90), T.WHITE, line=1)
    res = W.read_image(img, 600, 600, area=area)
    tmp = Path(tempfile.mkdtemp(prefix="ref_render_"))
    s._CAM_REF_RECT_PATH = tmp / "cam_ref_rects.json"
    owner = quiet(s.CamRefRectDialog("C03-081-PCW3NF-_-IMG"))
    pv = quiet(s.RefFrameReadDialog(res, 600, 600, "Camera C03-081 PCW3_NF - live",
                                    W, owner))
    pv.show()
    pump()
    pv.grab().save(str(OUT / "r_ref_read.png"))
    pv.hide()
    f = s.CamRefRectConfig(left=0.2, top=0.3, right=0.6, bottom=0.8, color="#ffd600",
                           kind="cross", cx=0.42, cy=0.58, id="x1", name="Camera window",
                           source="window", read_at="16.11.2026 10:00")
    owner._frames.append(f)
    owner._fill_table(len(owner._frames) - 1)
    owner.show()
    pump()
    owner.grab().save(str(OUT / "r_ref_dialog_cross.png"))
    owner.hide()

    # The three shapes drawn on a camera tile.
    from PySide6.QtGui import QPixmap, QColor
    view = quiet(s.ImageView())
    view.resize(520, 520)
    pm = QPixmap(1024, 1024); pm.fill(QColor(10, 10, 14))
    view.set_pixmap(pm)
    view.ref_rect_cfg = [
        s.CamRefRectConfig(left=0.1, top=0.1, right=0.4, bottom=0.35, color="#ffd600",
                           width=2, id="a"),
        s.CamRefRectConfig(left=0.55, top=0.15, right=0.85, bottom=0.45,
                           color="#ffd600", width=2, kind="circle", id="b"),
        s.CamRefRectConfig(left=0.0, top=0.0, right=1.0, bottom=1.0, color="#00e63c",
                           width=1, kind="cross", cx=0.42, cy=0.58, id="c"),
        s.CamRefRectConfig(left=0.55, top=0.6, right=0.9, bottom=0.9, id="d")]
    view.show()
    pump()
    view.grab().save(str(OUT / "r_ref_on_tile.png"))
    view.hide()


def main():
    from PySide6.QtWidgets import QApplication
    m = load_finder()
    app = QApplication.instance() or QApplication(sys.argv)
    app_look(app)
    render_picks(m)
    render_gif(m)
    render_ref(B.load_slider())
    print("rendered to", OUT)
    os._exit(0)


if __name__ == "__main__":
    main()
