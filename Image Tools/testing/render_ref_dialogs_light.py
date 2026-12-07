"""Renders the camera's settings windows the way the program opens them.

In the Image Slider these windows are children of a camera tile, and the camera
area is styled `* { background: #1a1a1a; }` — which used to reach into them and
paint the tick list of "Read from camera window" and the settings under the
"Reference frames" table black. This opens them under such a parent, with the
program's own application stylesheet (main.py), and checks that no part of the
window is near-black; the PNGs are kept for a look.

Shown without activating, nothing takes the keyboard focus.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"

import numpy as np                 # noqa: E402
import bench_common as B           # noqa: E402
from render_save_view_dialog import app_stylesheet   # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "render_out"
FAILURES: "list[str]" = []
PCW3 = "C03-081-PCW3NF-_-IMG"
DIODE = "L3-PDXM1-C302-_-IMG"


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def quiet(w):
    from PySide6.QtCore import Qt
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    return w


def dark_share(img, skip=None) -> float:
    """Share of the window's pixels that are near-black, outside `skip` (the
    camera picture preview, which is dark on purpose)."""
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), np.uint8, img.bytesPerLine() * h)
    arr = arr.reshape(h, img.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
    dark = arr.max(axis=2) < 60
    if skip is not None:
        x, y, sw, sh = skip
        dark[y:y + sh, x:x + sw] = False
    return float(dark.mean())


def shoot(app, dlg, name, skip_widget=None):
    dlg.show()
    app.processEvents()
    img = dlg.grab().toImage()
    OUT.mkdir(exist_ok=True)
    img.save(str(OUT / f"{name}.png"))
    skip = None
    if skip_widget is not None:
        p = skip_widget.mapTo(dlg, skip_widget.rect().topLeft())
        skip = (p.x(), p.y(), skip_widget.width(), skip_widget.height())
    share = dark_share(img, skip)
    check(f"{name}: no black areas", share < 0.01, f"{share * 100:.1f} % near-black")
    dlg.hide()


def main():
    m = B.load_slider()
    tmp = Path(tempfile.mkdtemp(prefix="ref_dialogs_render_"))
    m._CAM_REF_RECT_PATH = tmp / "cam_ref_rects.json"
    m._PDXM1_GRID_CONFIGS_PATH = tmp / "pdxm1_grid_configs.json"
    # Own camera names: a temp share and a temp local copy, never the real ones.
    st = m._cam_names()
    (tmp / "share").mkdir()
    st.SHARE_CANDIDATES = (str(tmp / "share"),)
    st.local_path = lambda: tmp / "camera_names.json"
    st._reset_for_tests()

    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout
    from PySide6.QtGui import QPixmap, QColor
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(app_stylesheet())

    # The camera area, as the Slider builds it.
    area = quiet(QWidget())
    area.setStyleSheet("* { background: #1a1a1a; }" + m.TOOLTIP_QSS)
    lay = QVBoxLayout(area)
    view = m.ImageView(area)
    lay.addWidget(view)
    area.resize(500, 500)
    pm = QPixmap(1024, 1024); pm.fill(QColor(8, 0, 0))
    view.set_pixmap(pm)
    view.pdxm1_cam_name = PCW3

    print("-- Reference frames --")
    dlg = quiet(m.CamRefRectDialog(PCW3, img_view=view, parent=view))
    dlg._add_by_hand()
    dlg._table.selectRow(0)
    shoot(app, dlg, "ref_frames_in_camera_area")

    print("-- Read from camera window --")
    W = m._import_window_read()
    img = np.full((600, 800, 3), 240, np.uint8)
    pic = np.zeros((512, 512, 3), np.uint8)
    pic[100:102, 100:400] = (255, 230, 0); pic[400:402, 100:400] = (255, 230, 0)
    pic[100:402, 100:102] = (255, 230, 0); pic[100:402, 400:402] = (255, 230, 0)
    img[40:552, 40:552] = pic
    res = W.read_image(img, 1024, 1024)
    pv = quiet(m.RefFrameReadDialog(res, 1024, 1024, "Camera C03-081 PCW3_NF - live",
                                    W, dlg))
    shoot(app, pv, "ref_read_in_camera_area", skip_widget=pv._view)

    print("-- Diode grid --")
    view.pdxm1_cam_name = DIODE
    gd = quiet(m.Pdxm1GridConfigDialog(DIODE, img_view=view, parent=view))
    shoot(app, gd, "diode_grid_in_camera_area", skip_widget=gd._preview)
    gd.reject()

    print("-- Own camera name --")
    view.pdxm1_cam_name = PCW3
    rn = quiet(m.CamRenameDialog(PCW3, parent=view))
    rn._row.edit.setText("PCW3 near field")
    shoot(app, rn, "rename_camera_in_camera_area")
    rn.save_config()
    check("name kept", m.cam_own_name(PCW3) == "PCW3 near field", m.cam_own_name(PCW3))
    dlg2 = quiet(m.CamRefRectDialog(PCW3, img_view=view, parent=view))
    check("reference window shows it", dlg2._name_row.text() == "PCW3 near field"
          and "PCW3 near field" in dlg2.windowTitle(), dlg2.windowTitle())
    shoot(app, dlg2, "ref_frames_with_name")
    dlg2.reject()

    tiles = quiet(QWidget())
    tiles.setStyleSheet("* { background: #1a1a1a; }" + m.TOOLTIP_QSS)
    tl = QVBoxLayout(tiles)
    other = "C03-040-PTM11WNF-_-IMG"
    cv1 = m.CameraView(0, PCW3, tiles)
    cv2 = m.CameraView(1, other, tiles)
    for cv in (cv1, cv2):
        cv.img_view.set_pixmap(pm)
        tl.addWidget(cv)
    tiles.resize(360, 520)
    tiles.show(); app.processEvents()
    check("tile shows the own name", cv1._name_lbl.text() == "PCW3 near field",
          cv1._name_lbl.text())
    check("tooltip has the folder name", "C03-081-PCW3NF" in cv1._name_lbl.toolTip(),
          cv1._name_lbl.toolTip())
    check("other tile keeps its folder name", cv2._name_lbl.text() == "C03-040-PTM11WNF",
          cv2._name_lbl.text())
    m.set_cam_own_name(other, "PTM11 wide near field, long name for the test")
    app.processEvents()
    check("rename reaches the tile at once",
          cv2._name_full == "PTM11 wide near field, long name for the test")
    tiles.grab().save(str(OUT / "tiles_with_own_names.png"))
    m.set_cam_own_name(other, "")
    app.processEvents()
    check("empty name gives the folder name back", cv2._name_full == "C03-040-PTM11WNF")
    tiles.hide()

    print("\n" + ("ALL PASS" if not FAILURES else f"{len(FAILURES)} FAILURE(S): "
                  + "; ".join(FAILURES)))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
