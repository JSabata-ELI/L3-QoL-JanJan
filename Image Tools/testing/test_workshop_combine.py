"""The Workshop's "Combine into a new image": which images, and Average minus Ref.

Checked:

  * No image that comes in is picked for Combine; the picked ones are what Average
    uses, and the line above the button names exactly them.
  * The result is a new image, not picked for Combine (it is not one of the shots).
  * Average minus Ref: the picked images averaged, the reference taken away,
    negatives cut to zero; the reference is left out even while picked.
  * The button is off with fewer than two picked (one for Average minus Ref, plus a
    reference).
  * A saved session keeps the Combine picks.

The window is never shown (no focus is taken); the combine runs on a worker and is
waited for.

Not shipped: the builder keeps test_* out of the bundle.

    python testing/test_workshop_combine.py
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

_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_combine_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog         # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def wait_jobs(panel, timeout=20.0):
    end = time.monotonic() + timeout
    while panel._jobs.busy() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def pick(panel, combine, ref=None):
    """What OK in the picker window hands over (the collage left as it is)."""
    panel._apply_picks(panel._collage_slots(), combine, ref)
    QApplication.processEvents()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    levels = (40, 100, 160, 30)
    for i, lv in enumerate(levels):
        panel.receive_image(np.full((50, 80), lv, np.uint8), f"img{i + 1}",
                            read_counts=False)
    app.processEvents()
    slots = list(panel._slots)

    print("Which images")
    check(not any(s.in_combine for s in slots), "no image that comes in is picked")
    check("No images picked" in panel._combine_lbl.text(), "the line says so",
          panel._combine_lbl.text())
    pick(panel, slots)
    # In the order of the Images table: the newest first.
    check("4 images picked: img4 … img1" in panel._combine_lbl.text(),
          "the line names them", panel._combine_lbl.text())
    pick(panel, [slots[0], slots[2], slots[3]])
    check(not slots[1].in_combine, "an image not picked is left out")
    check("3 images picked: img4, img3, img1" in panel._combine_lbl.text(),
          "the line follows", panel._combine_lbl.text())

    print("Average")
    panel._project_cb.setCurrentText("Average")
    panel._do_project()
    wait_jobs(panel)
    new = panel._slots[-1]
    want = round((40 + 160 + 30) / 3)
    check(len(panel._slots) == 5 and int(new.base[0, 0]) == want,
          "Average of the three ticked", f"{int(new.base[0, 0])} vs {want}")
    check(new.label == "Average of 3 images", "named after what went in", new.label)
    check(not new.in_combine, "the result starts not picked")

    print("Average minus Ref")
    panel._project_cb.setCurrentText(wk_t.MINUS_REF_MODE)
    check(not panel._btn_project.isEnabled(), "off without a reference")
    pick(panel, [slots[0], slots[2], slots[3]], slots[3])   # img4 (30) is the reference
    check(panel._btn_project.isEnabled(), "on once a reference is picked")
    check("(img3, img1) minus the reference img4" in panel._combine_lbl.text(),
          "the line names the reference and leaves it out", panel._combine_lbl.text())
    panel._do_project()
    wait_jobs(panel)
    new = panel._slots[-1]
    want = round((40 + 160) / 2 - 30)
    check(int(new.base[0, 0]) == want, "mean of #1, #3 minus #4",
          f"{int(new.base[0, 0])} vs {want}")
    check(new.label.startswith("Average of 2 images minus Ref"), "named", new.label)
    clipped = wk_t.subtract_reference([np.full((4, 4), 10, np.uint8)],
                                      np.full((4, 4), 50, np.uint8), np.uint8)
    check(int(clipped.max()) == 0, "negatives cut to zero")

    print("Enabling")
    panel._project_cb.setCurrentText("Average")
    pick(panel, [slots[0]])
    check(not panel._btn_project.isEnabled(), "Average with one picked: off")
    pick(panel, [slots[0], slots[2]])
    check(panel._btn_project.isEnabled(), "two picked: on")

    print("Session")
    sess = _TMP / "s.json"
    src = []
    for i, lv in enumerate(levels[:2]):
        p = _TMP / f"f{i}.png"
        from PIL import Image
        Image.fromarray(np.full((20, 30), lv, np.uint8)).save(p)
        src.append(p)
    p2 = wk_t.WorkshopWidget()
    p2.open_files([str(p) for p in src])
    p2._slots[1].in_combine = True
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(sess), ""))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(sess), ""))
    p2._save_session()
    data = json.loads(sess.read_text(encoding="utf-8"))
    check([e.get("combine") for e in data["images"]] == [False, True],
          "the session writes the ticks", f"{[e.get('combine') for e in data['images']]}")
    p3 = wk_t.WorkshopWidget()
    p3._load_session()
    check([s.in_combine for s in p3._slots] == [False, True], "and reads them back",
          f"{[s.in_combine for s in p3._slots]}")

    print("FAILED: " + ", ".join(FAILURES) if FAILURES else "all ok")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
