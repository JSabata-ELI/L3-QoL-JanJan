"""The Workshop's pixel size comes from each camera's Optics (18.11.2026).

Every camera has its own optics — near or far field, pixel, M, f — set in the Image
Slider's Pointing "Optics" window. The Workshop uses the same table:

  * a frame of a camera WITH optics set arrives with that camera's size:
    near field = pixel / M (the size at the experiment), far field = the pixel on
    the chip; the Scale line names the camera and the equation;
  * a camera with NO optics set keeps the size typed in "One pixel is";
  * an image from the computer (no archive camera) keeps it too;
  * editing the optics (here, or in the Slider) re-scales every open image of that
    camera, one undo step each; a size measured with a ruler is left alone;
  * "Camera" goes back to the optics, not to the bare 4.4 µm.

Runs offscreen; the settings folder is a scratch one.

    python testing/test_workshop_camera_scale.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_optics_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import is_t                                                     # noqa: E402
sys.modules.setdefault("image_slider", is_t)
import wk_t                                                     # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def frame():
    a = np.full((60, 80), 300, np.uint16)
    a[20:40, 30:50] = 3000
    return a


def send(w, cam, label):
    a = frame()
    w.receive_image((a // 16).astype(np.uint8), label, raw=a, full_scale=4095.0,
                    camera=cam, read_counts=False)
    QApplication.processEvents()
    return w._slots[-1]


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    near = "C03-039-PAM10NF"
    far = "C03-081-PCW3FF"
    is_t.pointing_optics_put(near, {"field": "near", "pixel_um": 4.4, "m": "1/66",
                                    "f_mm": 300.0})
    is_t.pointing_optics_put(far, {"field": "far", "pixel_um": 4.5, "m": "1/66",
                                   "f_mm": 300.0})
    w = wk_t.WorkshopWidget()

    print("Arriving")
    s_near = send(w, near, "near")
    check(abs(s_near.px_um - 4.4 * 66) < 1e-6, "near field: pixel ÷ M",
          f"{s_near.px_um}")
    txt = w._scale_text(s_near)
    check(near in txt and "near field" in txt, "the Scale line names camera and "
          "equation", txt)
    s_far = send(w, far, "far")
    check(abs(s_far.px_um - 4.5) < 1e-9 and "µrad" in w._scale_text(s_far),
          "far field: the chip pixel, with the angle", w._scale_text(s_far))
    s_none = send(w, "C03-099-NOOPTICS", "no optics")
    check(abs(s_none.px_um - wk_t.BASLER_PIXEL_UM) < 1e-9
          and "camera pixel size" in w._scale_text(s_none),
          "no optics set: the typed default", f"{s_none.px_um}")
    s_file = send(w, "", "from disk")
    check(abs(s_file.px_um - wk_t.BASLER_PIXEL_UM) < 1e-9, "no camera: the default")

    print("Editing the optics")
    s_ruler = send(w, near, "ruler")
    s_ruler.px_um, s_ruler.px_per_mm, s_ruler.px_um_measured = 2.0, 500.0, True
    n_undo = len(s_near.undo_stack)
    is_t.pointing_optics_put(near, {"field": "near", "pixel_um": 4.4, "m": "1/33",
                                    "f_mm": 300.0})
    QApplication.processEvents()
    check(abs(s_near.px_um - 4.4 * 33) < 1e-6, "the open image re-scales",
          f"{s_near.px_um}")
    check(len(s_near.undo_stack) == n_undo + 1, "as one undo step")
    check(s_ruler.px_um == 2.0, "a ruler-measured size is left alone")
    check(abs(s_far.px_um - 4.5) < 1e-9, "another camera's image is untouched")
    s_near.undo()
    check(abs(s_near.px_um - 4.4 * 66) < 1e-6 and "1/66" in s_near.px_note,
          "Undo puts the old size and its note back", s_near.px_note)

    print("Camera button")
    w._activate_slot(w._slots.index(s_near))
    s_near.px_um, s_near.px_per_mm, s_near.px_note_um = 7.0, 1000 / 7.0, None
    w._clear_scale()
    check(abs(s_near.px_um - 4.4 * 33) < 1e-6, "goes back to the camera's optics",
          f"{s_near.px_um}")

    print("The Optics window")
    w._open_optics()
    dlg = w._optics_dlg
    check(dlg is not None and near in dlg.windowTitle(), "opens on the image's camera")
    dlg._m.setText("1/11")
    dlg._edited()
    QApplication.processEvents()
    check(abs(s_near.px_um - 4.4 * 11) < 1e-6, "an edit there re-scales the image",
          f"{s_near.px_um}")
    check(is_t.pointing_optics_saved(near)["m"] == "1/11",
          "and is the Slider's number too")
    dlg._m.setText("nonsense")
    dlg._edited()
    check(dlg._m.text() == "1/11", "a bad M is put back")
    dlg.close()
    _ = app
    print()
    print("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
