"""Image Slider: rotation and ➤ Workshop with several cameras (10.12.2026).

Checked:
  * rotate_frame_u8: same size; 90/180/270 on a square frame equal np.rot90; 45° cuts
    the corners to black; rotate_array_nearest matches for counts;
  * ➤ Workshop with two cameras selected sends TWO images, one per camera, each that
    camera's frame; with none selected every camera is sent; with one selected, one;
  * a turned camera is sent turned, with its counts turned the same way;
  * a From–To stretch hands each frame's rotation to receive_paths.

    QT_QPA_PLATFORM=minimal:enable_fonts PYTHONIOENCODING=utf-8 python testing/test_slider_rotation_and_multi_send.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_rotsend_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                                   # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

import is_t                                                          # noqa: E402
from test_remove_ref import make_items                               # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


class FakeWorkshop:
    __module__ = "wk_t"          # _send_one_to_workshop finds _read_native through it

    def __init__(self):
        self.images = []
        self.paths = []

    def receive_image(self, arr, label="", **kw):
        self.images.append((arr, label, kw))

    def receive_paths(self, paths, labels=None, **kw):
        self.paths.append((list(paths), list(labels or []), kw))
        return True


def test_helpers():
    rng = np.random.default_rng(1)
    sq = rng.integers(0, 256, (64, 64), dtype=np.uint8)
    for deg, k in ((90, -1), (180, 2), (270, 1)):
        out = is_t.rotate_frame_u8(sq, deg)
        check(f"{deg}° on a square frame = np.rot90", np.array_equal(out, np.rot90(sq, k)))
        cnt = sq.astype(np.uint16) * 50
        check(f"{deg}° counts = np.rot90",
              np.array_equal(is_t.rotate_array_nearest(cnt, deg), np.rot90(cnt, k)))
    wide = np.full((40, 80), 200, np.uint8)
    out = is_t.rotate_frame_u8(wide, 45)
    check("45°: same size", out.shape == wide.shape, str(out.shape))
    check("45°: the corners are cut to black",
          out[0, 0] == 0 and out[-1, -1] == 0 and out[0, -1] == 0 and out[-1, 0] == 0)
    check("45°: the middle is still the picture", out[20, 40] == 200, str(out[20, 40]))
    cnt = is_t.rotate_array_nearest(wide.astype(np.uint16), 45)
    check("45° counts: same size, corners 0, middle kept",
          cnt.shape == wide.shape and cnt[0, 0] == 0 and cnt[20, 40] == 200)
    check("0° leaves the frame alone", is_t.rotate_frame_u8(wide, 0) is wide)


def test_multi_send(v, app):
    names = ["C03-081-CAMA", "C03-082-CAMB", "C03-083-CAMC"]
    folders = [_TMP / f"{n}-_-IMG" for n in names]
    items = [make_items(f, pk) for f, pk in
             zip(folders, ([900, 2600], [1500, 700], [1200, 1300]))]
    v._setup_multi_cam(list(names), folders)
    v._cam_items = items
    v._cam_ts = [[it.ts_ns for it in c] for c in items]
    v._cam_current_idx = [1, 0, 1]
    v.cb_subtract.setChecked(False)
    v.mark_a_ns = v.mark_b_ns = None
    app.processEvents()
    wk = FakeWorkshop()
    v._workshop_ref = wk

    v._multi_grid._selected_set = {0, 2}
    v._send_to_workshop()
    check("two cameras selected: two images", len(wk.images) == 2, str(len(wk.images)))
    labels = [lb for _a, lb, _k in wk.images]
    check("one per selected camera, in order",
          len(labels) == 2 and labels[0].startswith("C03-081-CAMA")
          and labels[1].startswith("C03-083-CAMC"), str(labels))
    srcs = [Path(k.get("source_path")) for _a, _l, k in wk.images]
    check("each camera's own frame on screen",
          srcs == [items[0][1].path, items[2][1].path], str(srcs))
    acts = [k.get("activate", True) for _a, _l, k in wk.images]
    check("the list is rebuilt once: only the last one activates",
          acts == [False, True], str(acts))

    wk.images.clear()
    v._multi_grid._selected_set = set()
    v._send_to_workshop()
    check("nothing selected: every camera", len(wk.images) == 3, str(len(wk.images)))

    wk.images.clear()
    v._multi_grid._selected_set = {1}
    v._send_to_workshop()
    check("one selected: one image", len(wk.images) == 1
          and wk.images[0][1].startswith("C03-082-CAMB"), str(len(wk.images)))

    print("  a turned camera")
    wk.images.clear()
    v._multi_grid._selected_set = {1}
    v._set_rotation_preset(180)
    v._multi_grid._selected_set = {0, 1}
    v._send_to_workshop()
    plain, turned = wk.images[0], wk.images[1]
    check("the unturned camera goes as before (Workshop reads its counts)",
          "raw" not in plain[2] and "↻" not in plain[1], plain[1])
    check("the turned camera says so in its label", "↻180°" in turned[1], turned[1])
    from PIL import Image
    with Image.open(str(items[1][0].path)) as im:
        a16 = np.array(im)
        fs = is_t.img_scale.full_scale_for_pil(items[1][0].path, im.info, im.mode)
    exp8 = is_t._norm16_to8_full_scale(a16, full_scale=fs)
    check("its picture is the frame turned 180°",
          np.array_equal(turned[0], exp8[::-1, ::-1]))
    raw = turned[2].get("raw")
    import wk_t
    with Image.open(str(items[1][0].path)) as im:
        counts, _fs, _cam, _note, _ = wk_t._read_native(im, items[1][0].path)
    check("its counts are the Workshop's own reading, turned the same way",
          raw is not None and counts is not None
          and np.array_equal(raw, counts[::-1, ::-1]),
          str(None if raw is None else raw.shape))
    check("the Workshop is told not to read the file again",
          turned[2].get("read_counts") is False)

    print("  a From–To stretch")
    v._multi_grid._selected_set = {0, 1}
    v.mark_a_ns = min(items[0][0].ts_ns, items[1][0].ts_ns)
    v.mark_b_ns = max(items[0][1].ts_ns, items[1][1].ts_ns)
    v._send_to_workshop()
    paths, labels, kw = wk.paths[-1]
    rots = kw.get("rotations")
    want = [180 if lb.startswith("C03-082-CAMB") else 0 for lb in labels]
    check("each frame carries its camera's rotation", rots == want, f"{rots} vs {want}")
    v.mark_a_ns = v.mark_b_ns = None
    v._multi_grid._selected_set = set()
    v._set_rotation_preset(0)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    print("rotation helpers")
    test_helpers()
    v = is_t.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.resize(1500, 950)
    v.show()                       # minimal platform: nothing on screen, no focus
    app.processEvents()
    print("\n➤ Workshop with several cameras")
    test_multi_send(v, app)
    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
