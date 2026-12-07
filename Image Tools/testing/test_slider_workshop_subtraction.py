"""Image Slider ➤ Workshop with Subtraction on sends the difference (03.11.2026).

Checked:
  * one frame, one camera: the picture is the viewer's own difference render (Offset
    left out), the counts are |frame − reference| in the camera's counts, zero where
    the viewer's difference is zero, with the frame's own full scale; label "… − ref";
    the Workshop is told not to read the file again;
  * Subtraction off: the plain frame, on the frame's OWN full scale (its bracket), not
    the plain 16-bit one;
  * a From–To stretch hands the reference and the threshold to receive_paths;
  * several cameras: the selected tile's own reference; a stretch over two cameras
    with Subtraction on is refused with a message rather than sent unsubtracted.

    QT_QPA_PLATFORM=minimal:enable_fonts PYTHONIOENCODING=utf-8 python testing/test_slider_workshop_subtraction.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_wksub_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                                   # noqa: E402
from PIL import Image                                                # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox              # noqa: E402

import img_scale                                                     # noqa: E402
import is_t                                                          # noqa: E402
from test_remove_ref import make_items                               # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


class FakeWorkshop:
    def __init__(self):
        self.images = []
        self.paths = []

    def receive_image(self, arr, label="", **kw):
        self.images.append((arr, label, kw))

    def receive_paths(self, paths, labels=None, **kw):
        self.paths.append((list(paths), list(labels or []), kw))
        return True


def counts_of(p: Path) -> "tuple[np.ndarray, float]":
    with Image.open(str(p)) as im:
        arr = np.array(im)
        mv = img_scale.max_value_from_info(im.info)
    fb = img_scale.bits_from_max_value(mv)
    c, fs = img_scale.measure_counts(arr, fb, img_scale.reference_bits(None, fb))
    return c.astype(np.int32), fs


def test_single(v, app):
    items = make_items(_TMP / "C03-081-ONECAM-_-IMG", [900, 2600, 1800])
    v.items = items
    v.ts_list = [it.ts_ns for it in items]
    v._cam_name = "C03-081-ONECAM"
    v.current_idx = 0
    v.cb_subtract.setChecked(True)
    v._set_reference_frame()
    v.current_idx = 1
    v.sub_threshold_sb.setValue(3)
    v.sub_offset_sb.setValue(40)
    app.processEvents()
    wk = FakeWorkshop()
    v._workshop_ref = wk
    v.mark_a_ns = v.mark_b_ns = None
    v._send_to_workshop()
    check("one image sent", len(wk.images) == 1, str(len(wk.images)))
    arr8, label, kw = wk.images[-1]
    check("label says it is the difference", label.endswith(" − ref"), label)
    check("the Workshop does not read the file again", kw.get("read_counts") is False)
    cur, fs = counts_of(items[1].path)
    ref, _ = counts_of(items[0].path)
    raw = kw.get("raw")
    check("counts handed over", raw is not None)
    want = np.abs(cur - ref)
    if raw is not None:
        nz = raw > 0
        check("counts = |frame − reference| where the difference counts",
              np.array_equal(raw[nz].astype(np.int32), want[nz]))
        check("and zero where the viewer's difference is zero (±1, threshold)",
              int(nz.sum()) < int((want > 0).sum()),
              f"{int(nz.sum())} of {int((want > 0).sum())}")
    check("full scale is the frame's own counts range", kw.get("full_scale") == fs,
          f"{kw.get('full_scale')} vs {fs}")
    # The picture: the viewer's difference render with Offset 0.
    ref8 = v._ref_arr_for(is_t.FULL_RES_SIDE)
    gid = v.gradient_cb.currentIndex()
    rgid = is_t.GRADIENT_ID_DEFAULT if gid == is_t.GRADIENT_ID_DEFAULT \
        else is_t.GRADIENT_ID_GRAYSCALE
    bc = v._bc_for(gid)
    img = is_t.load_image_scaled(items[1].path, is_t.FULL_RES_SIDE,
                                 bool(0 if v._is_view_only_palette(gid) else v._render_brighten()),
                                 rgid, bc.offset, ref8, 3, bc.contrast, bc.auto, 0,
                                 None, bc.gamma, True)
    exp = is_t._gray_plane(img).astype(np.uint8)
    check("picture = the viewer's difference, Offset left out",
          arr8.shape == exp.shape and np.array_equal(arr8, exp),
          f"{arr8.shape} {exp.shape}")
    img_off = is_t.load_image_scaled(items[1].path, is_t.FULL_RES_SIDE, False, rgid, 0,
                                     ref8, 3, 0, 0, 40, None, img_scale.GAMMA_SLIDER_NEUTRAL,
                                     True)
    check("(the Offset really would have changed it)",
          not np.array_equal(is_t._gray_plane(img_off).astype(np.uint8), exp))

    print("  Subtraction off")
    v.cb_subtract.setChecked(False)
    app.processEvents()
    v.current_idx = 0          # the dim frame: a 10-bit bracket on a 12-bit sensor
    v._send_to_workshop()
    arr8, label, kw = wk.images[-1]
    check("plain label", not label.endswith("− ref"), label)
    with Image.open(str(items[0].path)) as im:
        a16 = np.array(im)
        fs16 = img_scale.full_scale_for_pil(items[0].path, im.info, im.mode)
    check("(this frame's bracket is not the plain 16-bit range)", fs16 != 65535.0,
          str(fs16))
    check("plain frame on its own full scale",
          np.array_equal(arr8, is_t._norm16_to8_full_scale(a16, full_scale=fs16)))
    check("no counts forced on the Workshop (it reads the file)", "raw" not in kw)

    print("  a From–To stretch")
    v.cb_subtract.setChecked(True)
    app.processEvents()
    v.mark_a_ns, v.mark_b_ns = items[0].ts_ns, items[2].ts_ns
    v._send_to_workshop()
    paths, labels, kw = wk.paths[-1]
    check("all three frames", len(paths) == 3, str(len(paths)))
    check("with the reference", Path(kw.get("ref_path")) == Path(items[0].path),
          str(kw.get("ref_path")))
    check("and the threshold", kw.get("sub_threshold") == 3, str(kw.get("sub_threshold")))
    check("labels say difference", all(lb.endswith(" − ref") for lb in labels))
    v.cb_subtract.setChecked(False)
    app.processEvents()
    v._send_to_workshop()
    paths, labels, kw = wk.paths[-1]
    check("Subtraction off: no reference handed over", "ref_path" not in kw, str(kw))
    v.mark_a_ns = v.mark_b_ns = None
    v._remove_reference_frame()


def test_multi(v, app):
    names = ["C03-081-CAMA", "C03-082-CAMB"]
    folders = [_TMP / f"{n}-_-IMG" for n in names]
    items = [make_items(f, pk) for f, pk in zip(folders, ([900, 2600], [1500, 700]))]
    v._setup_multi_cam(list(names), folders)
    v._multi_grid.setup_cameras(names)
    v._cam_items = items
    v._cam_ts = [[it.ts_ns for it in c] for c in items]
    v._cam_current_idx = [0, 0]
    v._cam_disp_reset(len(names))
    v._multi_grid._selected_set = {0, 1}
    v._set_reference_frame()
    v.cb_subtract.setChecked(True)
    v._cam_current_idx = [1, 1]
    app.processEvents()
    wk = FakeWorkshop()
    v._workshop_ref = wk
    v.mark_a_ns = v.mark_b_ns = None
    v._multi_grid._selected_set = {1}
    v._multi_grid.selected_cam_index = lambda: 1
    v._send_to_workshop()
    arr8, label, kw = wk.images[-1]
    cur, fs = counts_of(items[1][1].path)
    ref, _ = counts_of(items[1][0].path)
    raw = kw.get("raw")
    check("selected tile: its own reference",
          raw is not None and np.array_equal(raw[raw > 0].astype(np.int32),
                                             np.abs(cur - ref)[raw > 0])
          and int((raw > 0).sum()) > 0)
    check("selected tile: label is that camera's", label.startswith("C03-082-CAMB")
          and label.endswith(" − ref"), label)

    print("  a stretch over two cameras with Subtraction on")
    told = []
    real = QMessageBox.information
    QMessageBox.information = staticmethod(lambda *a, **k: told.append(a[2]))
    try:
        v._multi_grid._selected_set = {0, 1}
        v.mark_a_ns, v.mark_b_ns = items[0][0].ts_ns, items[0][1].ts_ns
        n0 = len(wk.paths)
        v._send_to_workshop()
    finally:
        QMessageBox.information = real
    check("refused with a message, nothing sent", told and len(wk.paths) == n0,
          told[0] if told else "")
    v._multi_grid._selected_set = {0}
    v._send_to_workshop()
    paths, labels, kw = wk.paths[-1]
    check("one camera: sent with that camera's reference",
          Path(kw.get("ref_path")) == Path(items[0][0].path), str(kw.get("ref_path")))


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    v = is_t.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.resize(1500, 950)
    v.show()                       # minimal platform: nothing on screen, no focus
    app.processEvents()
    print("one camera")
    test_single(v, app)
    print("\nseveral cameras")
    test_multi(v, app)
    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
