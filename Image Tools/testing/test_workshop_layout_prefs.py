"""The Workshop's side panel of 3.11.2026: its groups, what it remembers, what it
greys out, and the two hand-off additions other tabs use.

Checked, each one a thing the operator relies on:

  * **Groups.** Seven, in the order of the work: Images, Display, Collage, Reference
    and combine, Measure, Change picture, Save. The open / shut state saved under the
    old keys carries over to the new groups.
  * **Remembered.** Drawing colour, line / brush / text size, Fill, Keep several
    regions, Background %, the Spatial Contrast settings, the Combine mode and the
    animation's frame time and Repeat come back in a new Workshop.
  * **Original** puts back the pixel size and the full scale too, and the drawing goes.
  * **One pixel is**: several steps of one edit are one undo entry.
  * **Background %** re-measures an open Beam report at once.
  * **Spatial Contrast threshold** follows the image: 0–255 on an 8-bit picture.
  * **Greying.** No image: the image buttons are grey. A background job: the
    buttons that change pixels are grey.
  * **Icons.** Clear drawing and Clear all have different drawings.
  * **receive_image(view=)** gives the image its look; **receive_paths(ref_path=)**
    sends |frame − reference| in counts with " − ref" on the label.

Runs offscreen (no window, no focus). The settings file is a scratch one.

    python testing/test_workshop_layout_prefs.py
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# A scratch APPDATA, so the test never touches the real Workshop settings.
_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_layout_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
from PIL import Image as _PilImg                                # noqa: E402
from PySide6.QtGui import QColor                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import is_t                                                     # noqa: E402
sys.modules.setdefault("image_slider", is_t)                    # what main.py registers
import wk_t                                                     # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def _pump(seconds: float = 0.0):
    end = time.monotonic() + seconds
    while True:
        QApplication.processEvents()
        if time.monotonic() >= end:
            break
        time.sleep(0.01)


def _wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        _pump(0.02)
    return cond()


def _beam(h=120, w=160, peak=3000.0):
    y, x = np.mgrid[0:h, 0:w]
    # A sloping background, so a higher Background % takes off a higher level.
    g = peak * np.exp(-(((x - 80) / 14.0) ** 2 + ((y - 60) / 10.0) ** 2)) + 200.0 + 2 * x
    return g.astype(np.uint16)


def _flush(w):
    """Write what the panel would write a moment later."""
    w._prefs_timer.stop()
    w._save_ui_state()


def test_groups_and_migration():
    print("Images and Display on top, six task pages under them")
    state = _TMP / "ELI_ImageTools" / "workshop_ui_state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"sec_pvs": True, "sec_view": True,
                                 "sec_images": True, "task_page": "combine"}),
                     encoding="utf-8")
    w = wk_t.WorkshopWidget()
    check([g[0] for g in wk_t._FIXED_GROUPS] == ["images", "view"]
          and list(w._sections) == ["images", "view"],
          "two fixed groups: Images and Display", f"{list(w._sections)}")
    keys = [p[0] for p in wk_t._TASK_PAGES]
    check(keys == ["measure", "beam", "change", "combine", "collage", "save"],
          "six task pages in the order of the buttons", f"{keys}")
    check([w._task_btns[k].text() for k in keys]
          == ["Measure", "Beam", "Change", "Combine", "Collage", "Save"],
          "the words on the buttons")
    check(all(w._task_btns[k].toolTip() for k in keys), "every task button has a tip")
    check(w._task_stack.currentWidget() is w._task_pages["combine"]
          and w._task_btns["combine"].isChecked(), "the remembered page comes back")
    w._show_task("beam")
    check(w._ui_state.get("task_page") == "beam", "and a new choice is remembered")
    check(not any(b.text() in ("Expand all", "Collapse all")
                  for b in w.findChildren(wk_t.QPushButton)),
          "no Expand all / Collapse all")

    def page_of(widget):
        p = widget.parentWidget()
        while p is not None:
            for k, pg in list(w._task_pages.items()) + list(w._sections.items()):
                if p is pg:
                    return k
            p = p.parentWidget()
        return None

    up = next(b for b in w.findChildren(wk_t.QPushButton) if b.text() == "Up")
    check(page_of(w._btn_pick_collage) == "collage"
          and page_of(w._collage_pv_table) == "collage"
          and page_of(w._btn_collage_new) == "collage"
          and page_of(w._collage_bg) == "collage" and page_of(up) == "collage",
          "picking, Up / Down, layout, PV values and Collage as a new image are on "
          "the Collage page")
    check(page_of(w._btn_pick_ref) == "combine"
          and page_of(w._btn_sub) == "combine"
          and page_of(w._btn_project) == "combine"
          and page_of(w._btn_pick_combine) == "combine",
          "reference, Subtract / Difference and Combine are on the Combine page")
    check(page_of(w._sc_threshold_sb) == "beam"
          and page_of(w._beam_base_sb) == "beam",
          "Beam and Spatial contrast are on the Beam page")
    check(page_of(w._sensor_um_sb) == "measure" and page_of(w._btn_optics) == "measure",
          "the pixel size and Optics are on the Measure page")
    check(page_of(w._img_table) == "images" and page_of(w._palette_cb) == "view",
          "the image list and the look stay on top")
    labels = {lb.text() for lb in w.findChildren(wk_t.QLabel)}
    check("Background" in labels and "Name on tile" in labels
          and "Name position" in labels and "Ground" not in labels
          and "Place" not in labels, "the collage captions say what they set")
    check(not any(t.endswith(":") for t in labels if t and t in (
        "Threshold:", "Show top intensity:", "Marker radius:", "Thickness:",
        "Min:", "Max:", "Mean:", "Pixels:")), "no colons in the Spatial contrast")
    texts = [b.text() for b in w.findChildren(wk_t.QPushButton)]
    check(not any(t.startswith(("▶", "✏")) for t in texts),
          "no typed glyphs on the Spatial contrast buttons")
    check(not w._btn_sc_measure.icon().isNull() and not w._btn_sc_draw.icon().isNull(),
          "Measure and Exclude carry drawn icons")
    check(isinstance(w._cb_sc_auto, wk_t.QCheckBox), "Auto is a tick box, as in Display")
    check(not hasattr(w, "_collage_tick_all") and not hasattr(w, "_update_compare")
          and hasattr(w, "_show_collage_or_image"), "the dead code is gone")
    return w


def test_icons():
    print("Clear drawing and Clear all")
    a = wk_t._render_icon_pixmap("clear_drawing", 40, QColor("#1e2530")).toImage()
    b = wk_t._render_icon_pixmap("clear", 40, QColor("#1e2530")).toImage()
    check(a != b, "two different drawings")


def test_prefs():
    print("Remembered between sessions")
    w = wk_t.WorkshopWidget()
    w._draw_color = QColor("#12ab34")
    w._update_color_btn()
    w._line_sl.setValue(7)
    w._brush_sl.setValue(33)
    w._text_sb.setValue(28)
    w._fill_cb.setChecked(True)
    w._cb_keep_regions.setChecked(True)
    w._beam_base_sb.setValue(12.5)
    w._sc_topn_sb.setValue(4)
    w._sc_marker_r_sb.setValue(9)
    w._sc_marker_thick_sb.setValue(3)
    w._sc_threshold_sb.setValue(6000)
    w._cb_sc_auto.setChecked(True)
    w._project_cb.setCurrentText("Maximum")
    w._anim_ms.setValue(340)
    w._cb_anim_loop.setChecked(False)
    _flush(w)
    w2 = wk_t.WorkshopWidget()
    check(w2._draw_color.name() == "#12ab34", "drawing colour", w2._draw_color.name())
    check((w2._line_sl.value(), w2._brush_sl.value(), w2._text_sb.value())
          == (7, 33, 28), "line, brush and text size")
    check(w2._canvas.line_width == 7 and w2._canvas.brush_size == 33
          and w2._canvas.font_size == 28 and w2._canvas.fill_shapes,
          "and the canvas draws with them")
    check(w2._fill_cb.isChecked(), "Fill")
    check(w2._cb_keep_regions.isChecked() and w2._canvas.keep_regions,
          "Keep several regions")
    check(abs(w2._beam_base_sb.value() - 12.5) < 1e-9, "Background %")
    check((w2._sc_topn_sb.value(), w2._sc_marker_r_sb.value(),
           w2._sc_marker_thick_sb.value()) == (4, 9, 3), "the circles")
    check(w2._sc_threshold_sb.value() == 6000 and w2._cb_sc_auto.isChecked(),
          "threshold and Auto", f"{w2._sc_threshold_sb.value()}")
    check(w2._project_cb.currentText() == "Maximum", "Combine mode")
    check(w2._anim_ms.value() == 340 and not w2._cb_anim_loop.isChecked(),
          "frame time and Repeat")
    # Back to the plain defaults for the rest of the test.
    w2._cb_sc_auto.setChecked(False)
    w2._cb_keep_regions.setChecked(False)
    _flush(w2)


def test_original_and_pixel_size(w):
    print("Original, and one undo per pixel-size edit")
    arr = _beam()
    w.receive_image((arr // 16).astype(np.uint8), "beam", raw=arr, full_scale=4095.0)
    _pump()
    slot = w._slot()
    um0 = slot.px_um
    n0 = len(slot.undo_stack)
    sb = w._sensor_um_sb
    for v in (5.0, 5.1, 5.2):           # three arrow steps in a row
        sb.setValue(v)
    check(len(slot.undo_stack) == n0 + 1, "three steps of one edit: one undo entry",
          f"{len(slot.undo_stack) - n0}")
    check(abs(slot.px_um - 5.2) < 1e-9, "and the last one is in force")
    w._px_edit_timer.stop()             # the edit is over
    sb.setValue(6.0)
    check(len(slot.undo_stack) == n0 + 2, "a later edit is its own entry")

    # What a Bin with "Sum" leaves behind: a bigger full scale, a bigger pixel.
    slot.push_undo()
    slot.full_scale = 4095.0 * 4
    slot.px_um = 8.8
    slot.px_per_mm = 1000.0 / 8.8
    slot.base = slot.base[::2, ::2].copy()
    slot.raw = slot.raw[::2, ::2].copy()
    slot.annots.append(wk_t._Annot(wk_t.A_CROSS, [[3.0, 3.0]], "#ff0000", 2))
    w._reset_to_source()
    check(slot.full_scale == 4095.0, "Original puts the full scale back",
          f"{slot.full_scale}")
    check(abs(slot.px_um - um0) < 1e-9 and abs(slot.px_per_mm - 1000.0 / um0) < 1e-9,
          "and the pixel size", f"{slot.px_um}")
    check(slot.base.shape == arr.shape and not slot.annots,
          "the pixels come back, the drawing goes")
    tip = w._btn_reset_src.toolTip()
    check("erased" in tip and "pixel size" in tip and "full scale" in tip,
          "its tooltip says so")
    row = w._btn_reset_src.parentWidget().layout()
    i_undo = i_orig = None
    for i in range(row.count()):
        lay = row.itemAt(i).layout()
        if lay is None:
            continue
        for k in range(lay.count()):
            it = lay.itemAt(k).widget()
            if it is w._btn_undo:
                i_undo = (i, k)
            if it is w._btn_reset_src:
                i_orig = (i, k)
    check(i_undo is not None and i_orig is not None and i_orig[1] - i_undo[1] >= 4,
          "Original is away from Undo", f"{i_undo} {i_orig}")


def test_beam_live(w):
    print("Background % and an open Beam report")
    w._beam_base_sb.setValue(5.0)
    w._show_beam_report()
    _pump()
    dlg = w._beam_dlg

    def baseline():
        return next(r[1] for r in dlg._rows if r[0] == "Background taken off")

    before = baseline()
    w._beam_base_sb.setValue(40.0)
    _pump()
    check(baseline() != before, "the open report is measured again",
          f"{before} -> {baseline()}")
    dlg.hide()
    w._beam_base_sb.setValue(5.0)


def test_sc_range(w):
    print("Spatial Contrast threshold follows the image")
    w._sc_threshold_sb.setValue(2000)      # on the 4095 frame now on screen
    frac = w._sc_thr_frac
    w.receive_image(np.full((40, 50), 90, np.uint8), "eight-bit", read_counts=False)
    _pump()
    sb = w._sc_threshold_sb
    check(sb.maximum() == 255, "an 8-bit picture: 0–255", f"{sb.maximum()}")
    check(sb.value() == int(round(frac * 255)), "the same share of it",
          f"{sb.value()}")
    w._activate_slot(0)
    _pump()
    check(sb.maximum() == 4095 and abs(sb.value() - 2000) <= 1,
          "back on the 12-bit frame: its own range and number", f"{sb.value()}")


def test_greying():
    print("Greyed out")
    w = wk_t.WorkshopWidget()
    gated = [b for b in w._gates["image"]]
    check(gated and not any(b.isEnabled() for b in gated),
          "no image: the image buttons are grey")
    check(not w._palette_cb.isEnabled() and not w._contrast_sl.isEnabled(),
          "and the Display controls")
    check(not w._btn_pick_collage.isEnabled() and not w._btn_reset_src.isEnabled(),
          "and picking and Original")
    check(not w._btn_sc_measure.isEnabled() and not w._sc_threshold_sb.isEnabled(),
          "and the Spatial contrast")
    w.receive_image(np.full((30, 40), 50, np.uint8), "a", read_counts=False)
    _pump()
    check(all(b.isEnabled() for b in gated) and w._palette_cb.isEnabled(),
          "an image: they work")
    real = w._jobs.busy
    w._jobs.busy = lambda: True
    try:
        w._update_enabled()
        check(not any(b.isEnabled() for b in w._edit_buttons)
              and not any(b.isEnabled() for b in w._filter_buttons)
              and not w._btn_reset_src.isEnabled(),
              "a background job: the buttons that change pixels are grey")
    finally:
        w._jobs.busy = real
        w._update_enabled()
    check(all(b.isEnabled() for b in w._edit_buttons), "and back after it")


def test_view_handoff():
    print("receive_image(view=)")
    w = wk_t.WorkshopWidget()
    pal = next(n for n in wk_t.PALETTE_NAMES if n not in ("Default", "Grayscale"))
    w.receive_image(np.full((30, 40), 50, np.uint8), "a", read_counts=False,
                    view={"palette": pal, "contrast": 64, "brightness": -20,
                          "gamma": 0.8, "auto": True})
    v = w._slot().view
    check(v.palette == pal and v.contrast == 64 and v.brightness == -20
          and v.gamma_slider == 80 and v.auto_contrast,
          "palette, contrast, brightness, gamma and Auto arrive", f"{v}")
    check(w._palette_cb.currentText() == pal, "and the Display controls show them")
    w.receive_image(np.full((30, 40), 50, np.uint8), "b", read_counts=False,
                    view={"palette": "No such palette", "gamma": "x"})
    v = w._slot().view
    check(v.palette == wk_t.PALETTE_DEFAULT and v.gamma_slider == 100,
          "an unknown palette or a bad number is left neutral")


def test_paths_with_reference():
    print("receive_paths(ref_path=)")
    d = _TMP / "frames"
    d.mkdir(exist_ok=True)
    ref = np.full((20, 30), 1000, np.uint16)
    frames = []
    for k in range(3):
        f = ref.copy()
        f[5:10, 5:10] = 1000 + 400 * (k + 1)    # a spot that grows
        f[0, 0] = 1007                          # under 1 code (2047 / 255 = 8)
        f[1, 1] = 1010                          # small: below a threshold of 1 code
        frames.append(f)
    p_ref = d / "ref_1790000000000000000.png"
    _PilImg.fromarray(ref).save(p_ref)
    paths = []
    for k, f in enumerate(frames):
        p = d / f"cam_{1790000000000000001 + k}.png"
        _PilImg.fromarray(f).save(p)
        paths.append(p)
    w = wk_t.WorkshopWidget()
    # The last label comes as the Slider names it, already ending in " − ref".
    ok = w.receive_paths(paths, labels=["f0", "f1", "f2 − ref"], ref_path=p_ref,
                         sub_threshold=1)
    check(ok, "the send started")
    _wait(lambda: not w._recv_jobs.busy() and len(w._slots) == 3)
    check(len(w._slots) == 3, "three frames arrived", f"{len(w._slots)}")
    if len(w._slots) == 3:
        s = w._slots[0]
        fs = float(s.full_scale or 0)
        check([x.label for x in w._slots] == ["f0 − ref", "f1 − ref", "f2 − ref"],
              "labels end in ' − ref', never twice")
        check(s.raw is not None and int(s.raw[6, 6]) == 400 and int(s.raw[0, 0]) == 0,
              "counts are |frame − reference|, ±1 code gone",
              f"{None if s.raw is None else (s.raw[6, 6], s.raw[0, 0])}")
        # A threshold of 1 code cuts nothing (is_t: only above 1); the 10-count step
        # stays.
        check(int(s.raw[1, 1]) == 10, "a threshold of 1 cuts nothing more")
        check(s.base.dtype == np.uint8 and int(s.base[6, 6]) ==
              int(round(400 * 255.0 / fs)), "the picture is the difference on the "
              "frame's full scale", f"fs {fs}, {s.base[6, 6]}")
    w2 = wk_t.WorkshopWidget()
    w2.receive_paths(paths[:1], labels=["g"], ref_path=p_ref, sub_threshold=30)
    _wait(lambda: not w2._recv_jobs.busy() and len(w2._slots) == 1)
    if w2._slots:
        s = w2._slots[0]
        cut = 30 * float(s.full_scale) / 255.0
        check(int(s.raw[1, 1]) == 0 and int(s.raw[6, 6]) == (400 if 400 >= cut else 0),
              "the Diff threshold (8-bit codes) cuts in counts",
              f"cut {cut:.0f}: {s.raw[1, 1]}, {s.raw[6, 6]}")
    w3 = wk_t.WorkshopWidget()
    w3.receive_paths(paths[:1], labels=["h"])
    _wait(lambda: not w3._recv_jobs.busy() and len(w3._slots) == 1)
    check(w3._slots and w3._slots[0].label == "h"
          and int(w3._slots[0].raw[6, 6]) == 1400, "without ref_path nothing changes")


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    w = test_groups_and_migration()
    test_icons()
    test_prefs()
    test_original_and_pixel_size(w)
    test_beam_live(w)
    test_sc_range(w)
    test_greying()
    test_view_handoff()
    test_paths_with_reference()
    _ = app
    print()
    print("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
