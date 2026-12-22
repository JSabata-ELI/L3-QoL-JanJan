"""Spatial Contrast: the Image Slider and the Workshop give the same numbers.

A synthetic 16-bit beam is written to a PNG. The Slider's task measures the file;
the Workshop measures the same frame handed over in memory (raw counts, full scale
65535). SC = Max / Mean over the thresholded, hole-filled beam must agree, the
top-intensity circles must reach the canvas, and an edit of the picture must take
the old result off the panel. Also renders the panel group to
workshop_analysis_panel.png.

Run:  python testing/test_spatial_contrast.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# A scratch APPDATA (set after start-up, so the user's packages still load): the
# Workshop remembers its Spatial Contrast settings, and a test must not change them.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="eli_wk_sc_test_")

import numpy as np                                    # noqa: E402
from PIL import Image                                 # noqa: E402
from PySide6.QtCore import Qt                         # noqa: E402
from PySide6.QtWidgets import QApplication            # noqa: E402

import is_t                                           # noqa: E402
sys.modules.setdefault("image_slider", is_t)          # what main.py registers
import wk_t                                           # noqa: E402

FAILED: list = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILED.append(f"{name} {detail}")


def beam(h=240, w=320):
    y, x = np.mgrid[0:h, 0:w]
    g = 40000.0 * np.exp(-(((x - 170) / 45.0) ** 2 + ((y - 110) / 35.0) ** 2))
    g += 300.0 + 50.0 * np.sin(x / 7.0)          # background with some structure
    g[110, 170] = 52000.0                         # one hot pixel at the top
    return np.clip(g, 0, 65535).astype(np.uint16)


def wait(app, cond, timeout=10.0):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < timeout:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return cond()


def slider_result(path, thr):
    """The Slider's own task, run in this thread."""
    sig = is_t._SCSignals()
    got = {}
    sig.finished.connect(lambda r: got.setdefault("r", r))
    is_t._SCTask(path, thr, sig).run()
    return got.get("r")


def main():
    app = QApplication([])
    # The look main.py gives the whole program.
    app.setStyle("Fusion")
    app.setStyleSheet("QWidget { background: #f3f3f3; color: #111; }"
                      "QLabel { background: transparent; }"
                      "QPushButton { padding: 5px 8px; }")
    arr16 = beam()
    tmp = Path(tempfile.mkdtemp()) / "beam16.png"
    Image.fromarray(arr16).save(str(tmp))
    thr = 5000

    print("\nThe shared maths")
    r_fn, a8, mask = is_t.spatial_contrast(arr16, thr)
    check("SC = Max / Mean", abs(r_fn["sc"] - r_fn["max"] / r_fn["mean"]) < 1e-9,
          f"{r_fn['sc']:.4f}")
    check("the hot pixel is the first of the top list",
          (r_fn["top_xs"][0], r_fn["top_ys"][0]) == (170, 110))
    r_none, _a, _m = is_t.spatial_contrast(arr16, 60000)
    check("a threshold above everything says so", r_none["error"] is not None
          and r_none["sc"] is None)
    excl = np.zeros(arr16.shape, bool)
    excl[100:121, 160:181] = True
    r_ex, _a, _m = is_t.spatial_contrast(arr16, thr, excl)
    check("an excluded hot spot lowers the max", r_ex["max"] < r_fn["max"],
          f"{r_ex['max']:.0f} < {r_fn['max']:.0f}")

    print("\nImage Slider (file) and Workshop (memory) agree")
    r_sl = slider_result(tmp, thr)
    check("the Slider measured the file", r_sl is not None and not r_sl["error"])
    check("same as the shared function", abs(r_sl["sc"] - r_fn["sc"]) < 1e-9)

    w = wk_t.WorkshopWidget()
    w.resize(1300, 850)
    rgb8 = np.repeat((arr16 / 257).astype(np.uint8)[..., None], 3, axis=2)
    w.receive_image(rgb8, "beam16", raw=arr16.astype(np.float32),
                    full_scale=65535.0)
    app.processEvents()
    w._sc_threshold_sb.setValue(thr)
    w._sc_topn_sb.setValue(5)
    w._run_spatial_contrast()
    check("the Workshop finished", wait(app, lambda: not w._sc_running))
    sc_txt = w._sc_val_sc.text()
    check("same SC on the panel", sc_txt == f"{r_sl['sc']:.4f}",
          f"{sc_txt} vs {r_sl['sc']:.4f}")
    check("same pixel count", w._sc_val_beam.text().startswith(f"{r_sl['n_beam']:,}"),
          w._sc_val_beam.text())
    marks = w._canvas.sc_marks
    check("five circles handed to the canvas", marks is not None and len(marks[1]) == 5)
    check("the preview is shown", w._sc_preview_pixmap is not None)

    print("\nAuto threshold")
    w._run_sc_auto_threshold()
    wait(app, lambda: not w._sc_running)
    otsu = is_t._SCTask.otsu_threshold_raw(arr16.astype(np.float32), 65535.0)
    check("Otsu value set", w._sc_threshold_sb.value() == otsu,
          f"{w._sc_threshold_sb.value()} vs {otsu}")

    print("\nExclude: Hide bright pixels (22.12.2026)")
    # A 12-bit camera: 99 % of ITS range (4095), not of 65535, and the result is
    # added to what was painted by hand.
    from PySide6.QtGui import QPixmap
    a12 = np.full((100, 100), 300.0, np.float32)
    a12[10:12, 80:82] = 4095.0                       # a saturated spot
    a12[60:62, 20:22] = 4060.0                       # 99.1 % — over the 99 % cutoff
    pm = QPixmap(100, 100)
    pm.fill(Qt.GlobalColor.black)
    ed = is_t._SCExclusionEditor(pm, (100, 100), arr=a12, bit_depth=4095.0)
    ed._canvas.resize(100, 100)
    ed._canvas._ensure_mask(100, 100)
    ed._canvas._mask_arr[40:50, 40:50] = True        # painted by hand
    ed._auto_detect_hot()
    msk = ed._canvas._mask_arr
    check("12-bit saturated spot marked", bool(msk[10:12, 80:82].all()))
    check("99.1 % spot marked at 99 %", bool(msk[60:62, 20:22].all()))
    check("the hand-painted part stays", bool(msk[40:50, 40:50].all()))
    check("background untouched", not bool(msk[0:5, 0:5].any()))
    ed._hot_pct_sb.setValue(99.9)
    ed._auto_detect_hot()
    msk = ed._canvas._mask_arr
    check("a higher cutoff replaces the previous bright marks",
          bool(msk[10:12, 80:82].all()) and not bool(msk[60:62, 20:22].any())
          and bool(msk[40:50, 40:50].all()))
    ed.deleteLater()

    # Auto dark on a 12-bit frame: the image's own range, not 1/16 of the bins.
    a = np.full((64, 64), 200.0, np.float32)
    a[20:40, 20:40] = 1800.0
    t = is_t._SCTask.otsu_threshold_raw(a, 65535.0)
    check("Otsu falls between background and beam on a 12-bit frame",
          200 <= t < 1800, f"{t}")

    print("\nAn edit takes the old answer away")
    w._flip(1)
    app.processEvents()
    check("SC cleared", w._sc_val_sc.text() == "—", w._sc_val_sc.text())
    check("circles gone", w._canvas.sc_marks is None)
    check("and the panel says why", "changed" in w._sc_status_lbl.text(),
          w._sc_status_lbl.text())

    # Render the group itself, shown without taking the focus.
    w._run_spatial_contrast()
    wait(app, lambda: not w._sc_running)
    sec = w._sc_val_sc.parentWidget()
    while sec is not None and not hasattr(sec, "set_expanded"):
        sec = sec.parentWidget()
    if sec is not None:
        sec.set_expanded(True)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
    w.move(-3000, 0)
    w.show()
    for _ in range(10):
        app.processEvents()
    if sec is not None:
        out = HERE / "workshop_analysis_panel.png"
        sec.grab().save(str(out))
        print(f"\nscreenshot: {out}")
        out2 = HERE / "workshop_analysis_canvas.png"
        w._canvas.grab().save(str(out2))
        print(f"screenshot: {out2}")
    w.hide()

    if FAILED:
        print(f"\n{len(FAILED)} FAILED:")
        for f in FAILED:
            print(f"  - {f}")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
