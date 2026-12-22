"""The image settings window that a right-click on a picture opens.

    PYTHONIOENCODING=utf-8 python testing/test_image_settings_window.py

Checks:
  * a plain right-click on a picture opens it; a right-drag still zooms
  * the window and the left panel stay in step, both ways, for every kind of control
  * which cameras it acts on (the user's rule, 17.12.2026):
      nothing selected      -> the right-clicked camera (selected, unselected on close)
      one or more selected  -> the selected ones, wherever the click landed
  * Esc closes it
  * the name-bar menu is light

Offscreen: nothing is shown on screen, no window can take the keyboard focus.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_imgset_"))
os.environ["APPDATA"] = str(_TMP)

from PySide6.QtCore import Qt, QPoint                                # noqa: E402
from PySide6.QtGui import QColor                                     # noqa: E402
from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QSlider       # noqa: E402

import is_t                                                          # noqa: E402

FAILURES: "list[str]" = []

A, B, C = ("C03-081-CAMA-_-IMG", "C03-082-CAMB-_-IMG", "C03-083-CAMC-_-IMG")


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def twin_of(win, master):
    for t, m in win._bind._pairs:
        if m is master:
            return t
    return None


def right_click(app, iv, pos=QPoint(40, 40)):
    QTest.mousePress(iv, Qt.MouseButton.RightButton, pos=pos)
    QTest.mouseRelease(iv, Qt.MouseButton.RightButton, pos=pos)
    app.processEvents()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    v = is_t.Viewer()
    v.resize(1400, 900)
    v.show()
    app.processEvents()
    v._multi_grid._selected_set = set()
    v._setup_multi_cam([A, B, C], [])
    app.processEvents()
    grid = v._multi_grid
    ivs = [grid.get_img_view(i) for i in range(3)]
    for iv in ivs:
        iv.resize(300, 200)
        # A picture to click on: the right-click needs an image rectangle.
        from PySide6.QtGui import QPixmap
        pm = QPixmap(200, 120)
        pm.fill(QColor("#404040"))
        iv.set_pixmap(pm) if hasattr(iv, "set_pixmap") else setattr(iv, "_pixmap", pm)
    app.processEvents()

    print("opening")
    check("nothing open yet", v._image_settings_win is None)
    v._open_image_settings(1, QPoint(300, 300))
    app.processEvents()
    win = v._image_settings_win
    check("the window opened", win is not None and win.isVisible())
    check("nothing was selected -> the clicked camera is selected",
          grid.selected_cam_indices() == [1], str(grid.selected_cam_indices()))
    check("the title names it", "CAMB" in win.windowTitle(), win.windowTitle())

    print("\nwindow -> panel")
    t = twin_of(win, v.contrast_slider)
    t.setValue(37)
    app.processEvents()
    check("Con slider", v.contrast_slider.value() == 37, str(v.contrast_slider.value()))
    t = twin_of(win, v.rotation_sb)
    t.setValue(45)
    app.processEvents()
    check("Rot number", v.rotation_sb.value() == 45, str(v.rotation_sb.value()))
    t = twin_of(win, v.gradient_cb)
    want = 1 if v.gradient_cb.currentIndex() != 1 else 3
    t.setCurrentIndex(want)
    app.processEvents()
    check("Palette", v.gradient_cb.currentIndex() == want, str(v.gradient_cb.currentIndex()))
    t = twin_of(win, v.cb_cross)
    t.setChecked(not v.cb_cross.isChecked())
    app.processEvents()
    check("Cross tick box", v.cb_cross.isChecked() == t.isChecked())
    btn = twin_of(win, v._rot_preset_btns[1])            # 180°
    btn.click()
    app.processEvents()
    check("180° button", v.rotation_sb.value() == 180, str(v.rotation_sb.value()))

    print("\npanel -> window")
    v.brightness_slider.setValue(-20)
    app.processEvents()
    check("Bri slider", twin_of(win, v.brightness_slider).value() == -20)
    v.sub_threshold_sb.setValue(12)
    app.processEvents()
    check("Diff threshold", twin_of(win, v.sub_threshold_sb).value() == 12)
    win._bind.pull_all()
    check("Con readout text", twin_of(win, v.lbl_contrast_val).text()
          == v.lbl_contrast_val.text(), twin_of(win, v.lbl_contrast_val).text())
    for m in (v.contrast_slider, v.btn_set_ref, v.cb_gamma_auto, v.btn_cal_cross):
        check(f"enabled follows ({type(m).__name__})",
              twin_of(win, m).isEnabled() == m.isEnabled())
    check("no twin opened as a window of its own",
          all(t.parentWidget() is not None for t, _m in win._bind._pairs))

    print("\nwhich cameras")
    # Another camera while only the auto-selected one is selected -> moves over.
    v._open_image_settings(2, QPoint(300, 300))
    app.processEvents()
    check("auto-selected camera hands over to the newly clicked one",
          grid.selected_cam_indices() == [2], str(grid.selected_cam_indices()))
    win.close()
    app.processEvents()
    check("closing unselects the camera it selected", grid.selected_cam_indices() == [],
          str(grid.selected_cam_indices()))
    # One camera selected by the user, right-click on another -> stays on the selected.
    grid._on_cam_clicked(0)
    v._open_image_settings(2, QPoint(300, 300))
    app.processEvents()
    check("one selected: the selection is kept", grid.selected_cam_indices() == [0],
          str(grid.selected_cam_indices()))
    win.close()
    app.processEvents()
    check("closing keeps a selection the user made", grid.selected_cam_indices() == [0])
    grid._on_cam_clicked(1)
    v._open_image_settings(2, QPoint(300, 300))
    app.processEvents()
    check("several selected: kept", grid.selected_cam_indices() == [0, 1],
          str(grid.selected_cam_indices()))
    check("title counts them", "2 selected" in win.windowTitle(), win.windowTitle())

    print("\nEsc")
    QTest.keyClick(win, Qt.Key.Key_Escape)
    app.processEvents()
    check("Esc closes it", not win.isVisible())

    print("\nmouse on the picture")
    grid.set_selected_indices([])
    iv = ivs[0]
    ir = iv._img_rect()
    if ir is None or ir.width() <= 0:
        print("  (no image rectangle offscreen — mouse part skipped)")
    else:
        p = ir.center()
        right_click(app, iv, p)
        check("plain right-click opens the window", win.isVisible())
        win.close()
        app.processEvents()
        QTest.mousePress(iv, Qt.MouseButton.RightButton, pos=ir.topLeft() + QPoint(5, 5))
        QTest.mouseMove(iv, ir.center())
        QTest.mouseRelease(iv, Qt.MouseButton.RightButton, pos=ir.center())
        app.processEvents()
        check("right-drag still zooms", iv._zoom_norm is not None)
        check("right-drag does not open the window", not win.isVisible())

    print("\nname-bar menu")
    from PySide6.QtWidgets import QMenu
    m = QMenu(grid._cam_views[0])
    is_t._light_menu(m)
    check("menu ground is white",
          m.palette().window().color().name() == "#ffffff")
    check("menu rules set", "QMenu" in m.styleSheet())

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
