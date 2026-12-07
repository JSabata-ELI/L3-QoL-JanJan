"""One camera, reference set, Subtraction OFF: the difference histogram stands still.

The report (11.11.2026): "with a reference set but Subtraction off, the histogram
appears at random and vanishes again straight away". The box was shown only for frames
that happened to carry measured numbers - a frame served from the pixmap cache (shared
with the plain render while Subtraction is off) brings none - and was dropped whenever
the reference could not be decoded for a render. Now it is up from the moment the
reference is set until the reference is removed, marked "not final" when the frame on
screen has no numbers.

Runs with real fonts and no window on screen:
    QT_QPA_PLATFORM=minimal:enable_fonts PYTHONIOENCODING=utf-8 python testing/test_single_ref_hist_steady.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_refhist_"))
os.environ["APPDATA"] = str(_TMP)

from PySide6.QtWidgets import QApplication                          # noqa: E402

import is_t                                                          # noqa: E402
from test_remove_ref import make_items, app_stylesheet               # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def box_up(v) -> bool:
    return (not v._diff_hist_box.isHidden()
            and any(not b.isHidden() for b in v._diff_hist_blocks))


def pump(app, v, ms: int, seen: list):
    end = time.perf_counter() + ms / 1000
    while time.perf_counter() < end:
        app.processEvents()
        seen.append(box_up(v))
        time.sleep(0.003)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    css = app_stylesheet()
    if css:
        app.setStyleSheet(css)
    v = is_t.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.resize(1500, 950)
    v.show()                       # minimal platform: nothing on screen, no focus
    app.processEvents()

    items = make_items(_TMP / "C03-081-ONECAM-_-IMG", [900, 2600, 1800, 1200, 2200])
    v.items = items
    v._cam_names = ["C03-081-ONECAM"]
    v.btn_set_ref.setEnabled(True)
    seen: list = []
    # Browse first, with no reference: the pixmap cache fills with plain renders that
    # Subtraction-off will reuse after the reference is set (no numbers on them).
    for i in range(len(items)):
        v._display_exact_index(i, items[i].ts_ns, update_slider=True)
        pump(app, v, 60, seen)
    check("no histogram before a reference is set", not any(seen))

    v.current_idx = 1
    v._set_reference_frame()
    check("Subtraction is off", not v.cb_subtract.isChecked())
    check("the histogram is up the moment the reference is set", box_up(v))

    seen = []
    for i in list(range(len(items))) * 2:
        v._display_exact_index(i, items[i].ts_ns, update_slider=True)
        pump(app, v, 60, seen)
    check("stepping through frames never hides it", all(seen),
          f"{seen.count(False)} hidden samples of {len(seen)}")

    print("  a frame with no numbers, and a render where the reference is missing")
    v._update_diff_stats(("never-measured", "m"))
    check("frame without numbers keeps the box", box_up(v))
    v._update_diff_stats(None)
    check("render without a decodable reference keeps the box", box_up(v))
    check("and the panel says the numbers are not final",
          all(b.hist._provisional for b in v._diff_hist_blocks if not b.isHidden()))

    print("  a new scan of the same camera brings the reference back")
    v._reset_ui_for_new_scan([items[0].path.parent], "C03-081-ONECAM")
    check("reference restored", v._ref_path is not None)
    check("histogram up straight away with it", box_up(v))

    print("  Remove ref")
    v._remove_reference_frame()
    app.processEvents()
    check("histogram gone with the reference", not box_up(v))

    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
