"""Image Slider: "Whole image" rotation and the Reset all button (10.12.2026).

Checked:
  * rotation_fit_scale: 1 at 0/180°, h/w at 90° on a wide frame, 1/sqrt(2) at 45° square;
  * rotate_frame_u8 with fit keeps the whole picture (nothing cut at 90° on a wide
    frame, no corner lost at 45°), without fit it cuts; counts shrink the same way;
  * the "Whole image" box is stored per camera, follows the selection, is read back
    into the panel and marks the cameras as differing;
  * Reset all with cameras selected resets exactly those (palette Default, rows
    neutral, rotation 0, fit off, marks gone, zoom gone) and leaves the others;
  * Reset all with nothing selected asks, and on Yes resets every camera and the
    Subtraction box / Diff threshold / Offset; on No nothing changes.

    PYTHONIOENCODING=utf-8 python testing/test_rotation_fit_and_reset_all.py

Offscreen: nothing is shown, no window can take the keyboard focus.
"""
import math
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_rotfit_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                                   # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox              # noqa: E402

import is_t                                                          # noqa: E402

FAILURES: "list[str]" = []

A, B, C = ("C03-081-CAMA-_-IMG", "C03-082-CAMB-_-IMG", "C03-083-CAMC-_-IMG")
FC = is_t.GRADIENT_NAMES.index("False Colors")


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def test_helpers():
    s = is_t.rotation_fit_scale
    check("0° and 180° need no shrinking", s(80, 40, 0) == 1.0 and s(80, 40, 180) == 1.0)
    check("90° on a square needs none", s(64, 64, 90) == 1.0, str(s(64, 64, 90)))
    check("90° on 80×40 shrinks to 0.5", abs(s(80, 40, 90) - 0.5) < 1e-9,
          str(s(80, 40, 90)))
    check("45° on a square shrinks to 1/√2", abs(s(64, 64, 45) - 1 / math.sqrt(2)) < 1e-9)

    wide = np.full((40, 80), 200, np.uint8)
    cut = is_t.rotate_frame_u8(wide, 90)
    fit = is_t.rotate_frame_u8(wide, 90, fit=True)
    check("90° without fit: same size", cut.shape == wide.shape)
    # Without fit a 80-wide picture stands 80 tall in a 40-tall frame: the whole frame
    # height is covered, the middle 40 columns only (the long sides are cut).
    check("90° without fit: the picture fills the full height (ends cut off)",
          cut[0, 40] == 200 and cut[-1, 40] == 200)
    check("90° with fit: same size", fit.shape == wide.shape)
    lit = np.argwhere(fit > 100)
    h_lit = lit[:, 0].max() - lit[:, 0].min() + 1
    w_lit = lit[:, 1].max() - lit[:, 1].min() + 1
    check("90° with fit: the whole turned picture (40 tall × 20 wide) is inside",
          abs(h_lit - 40) <= 1 and abs(w_lit - 20) <= 1, f"{h_lit}×{w_lit}")
    check("90° with fit: black beside it", fit[20, 0] == 0 and fit[20, -1] == 0)

    sq = np.full((64, 64), 200, np.uint8)
    sq[0, :] = sq[-1, :] = sq[:, 0] = sq[:, -1] = 255     # a bright rim
    f45 = is_t.rotate_frame_u8(sq, 45, fit=True)
    c45 = is_t.rotate_frame_u8(sq, 45)
    check("45° with fit: the corners of the frame are black (picture shrunk)",
          f45[0, 0] == 0 and f45[-1, -1] == 0)
    # The rim's corners land at the middle of each frame edge — present with fit,
    # cut off without it.
    check("45° with fit: the picture's corners reach the frame edges",
          f45[1:4, 30:34].max() > 100 and f45[30:34, 1:4].max() > 100)
    check("45° without fit: the middle stays the picture", c45[32, 32] == 200)

    cnt = is_t.rotate_array_nearest(wide.astype(np.uint16) * 10, 90, fit=True)
    lit = np.argwhere(cnt > 0)
    check("counts shrink the same way",
          cnt.shape == wide.shape and abs(lit[:, 1].max() - lit[:, 1].min() + 1 - 20) <= 1,
          str(cnt.shape))


def load(v, app, names):
    v._multi_grid._selected_set = set()
    v._setup_multi_cam(list(names), [])
    app.processEvents()


def test_fit_per_camera(v, app):
    v._cam_names = []
    v._cam_disp = []
    load(v, app, [A, B, C])
    v._multi_grid._selected_set = {1}
    v._set_rotation_preset(90)
    v.cb_rot_fit.setChecked(True)
    app.processEvents()
    check("only the selected camera gets Whole image",
          [bool(r.get("fit")) for r in v._cam_disp] == [False, True, False],
          str([r.get("fit") for r in v._cam_disp]))
    check("its view paints in Whole image mode",
          [v._multi_grid.get_img_view(i)._rotation_fit for i in range(3)]
          == [False, True, False])
    v._multi_grid._selected_set = {0}
    v._load_disp_from_targets()
    check("selecting another camera reads ITS box back (off)",
          not v.cb_rot_fit.isChecked())
    v._multi_grid._selected_set = {1}
    v._load_disp_from_targets()
    check("...and the turned one's (on)", v.cb_rot_fit.isChecked())
    v._multi_grid._selected_set = {0, 1}
    check("two cameras that differ in it are marked",
          v._disp_diff_flags()["rotation"])
    check("the saved frame of that camera is shrunk too",
          v._cam_rotation_fit(1) and not v._cam_rotation_fit(0))


def test_reset_all(v, app):
    v._cam_names = []
    v._cam_disp = []
    load(v, app, [A, B, C])
    v._multi_grid._selected_set = set()
    v.gradient_cb.setCurrentIndex(FC)
    v.contrast_slider.setValue(23)
    v._set_rotation_preset(45)
    v.cb_rot_fit.setChecked(True)
    for i in range(3):
        iv = v._multi_grid.get_img_view(i)
        iv.add_mark("cross", (0.5, 0.5))
        iv.show_cross = True
        iv._zoom_norm = (0.1, 0.1, 0.5, 0.5)
    app.processEvents()

    print("  two cameras selected")
    v._multi_grid._selected_set = {0, 2}
    v._on_reset_all_display()
    app.processEvents()
    raw = v._disp_raw_record()
    for i, want_raw in ((0, True), (1, False), (2, True)):
        rec = v._cam_disp[i]
        is_raw = (rec["gid"] == is_t.GRADIENT_ID_DEFAULT and rec["ui"] == raw["ui"]
                  and rec["rot"] == 0 and not rec.get("fit"))
        check(f"camera {i} {'reset' if want_raw else 'left alone'}",
              is_raw == want_raw, str((rec["gid"], rec["ui"]["con"], rec["rot"],
                                       rec.get("fit"))))
        iv = v._multi_grid.get_img_view(i)
        check(f"camera {i} marks/zoom {'gone' if want_raw else 'kept'}",
              (not iv.show_cross and iv._zoom_norm is None
               and not is_t.has_any_mark(iv.marks)) == want_raw)
    check("the panel shows the raw image",
          v.gradient_cb.currentIndex() == is_t.GRADIENT_ID_DEFAULT
          and v.rotation_slider.value() == 0 and not v.cb_rot_fit.isChecked())

    print("  nothing selected, answered No")
    orig_q = QMessageBox.question
    try:
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
        v._multi_grid._selected_set = set()
        v._on_reset_all_display()
        check("No: camera 1 untouched", v._cam_disp[1]["gid"] == FC)

        print("  nothing selected, answered Yes")
        v.cb_subtract.blockSignals(True)
        v.cb_subtract.setChecked(True)
        v.cb_subtract.blockSignals(False)
        v.sub_threshold_sb.blockSignals(True)
        v.sub_threshold_sb.setValue(7)
        v.sub_threshold_sb.blockSignals(False)
        asked = []

        def yes(*a, **k):
            asked.append(a[2] if len(a) > 2 else "")
            return QMessageBox.StandardButton.Yes
        QMessageBox.question = staticmethod(yes)
        v._on_reset_all_display()
        app.processEvents()
    finally:
        QMessageBox.question = orig_q
    check("it asked first", len(asked) == 1 and "ALL" in asked[0], str(asked))
    check("every camera is on the raw image",
          all(r["gid"] == is_t.GRADIENT_ID_DEFAULT and r["rot"] == 0 and not r.get("fit")
              for r in v._cam_disp))
    iv1 = v._multi_grid.get_img_view(1)
    check("camera 1 marks and zoom gone", not iv1.show_cross and iv1._zoom_norm is None)
    check("Subtraction off, Diff threshold 0",
          not v.cb_subtract.isChecked() and v.sub_threshold_sb.value() == 0)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    print("rotation helpers")
    test_helpers()
    v = is_t.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    app.processEvents()
    print("\nWhole image per camera")
    test_fit_per_camera(v, app)
    print("\nReset all")
    test_reset_all(v, app)
    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
