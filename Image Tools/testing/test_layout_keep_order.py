"""Prefer: List order | Coverage — the automatic arrangement can keep the list order.

The complaint: nine PFM cameras, all Medium, picked in a set order, came out shuffled
on the Layout board. The arrangement was chosen for the most picture on screen, and
the order of the Selected cameras list only broke exact ties — which never happen
with cameras of different shapes.

What is pinned here:

  * **List order keeps the order.** With "List order" every camera sits after the one
    before it, read like text (rows top to bottom, left to right) — for equal sizes,
    for mixed sizes, on wide and tall canvases, from two to twelve cameras.
  * **The canvas is still cut edge to edge** — the tiles cover the whole canvas.
  * **Coverage is unchanged**: the default call gives exactly what it gave before.
  * **The choice is remembered** across a restart (layout_pref.json).
  * **The picker's buttons work**: pressing them switches the setting and re-arranges
    the board in list order at once.
  * **Twelve mixed cameras stay quick** (2048 row cuttings are scored).

Usage:

    python testing/test_layout_keep_order.py

Exit code is 1 when a claim fails.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = tempfile.mkdtemp(prefix="eli_keep_order_test_")
os.environ["APPDATA"] = _TMP
os.environ["IMAGE_TOOLS_NO_KNOWN_CAMERAS"] = "1"

import is_t as sl                                     # noqa: E402

# The reported set, in the order it was picked.
CAMS = ["C03-013-PFM1NF-_-IMG", "C03-014-PFM4NF-_-IMG", "C03-025-PFM5NF-_-IMG",
        "C03-022-PFM8NF-_-IMG", "C03-021-PFM8FF-_-IMG", "C03-026-PFM11NF-_-IMG",
        "C03-031-PFM11FF-_-IMG", "C03-040-PFM13NF-_-IMG", "C03-017-PFM10NF-_-IMG"]
ASPECTS = [1.33, 1.0, 1.0, 1.33, 1.33, 1.33, 1.33, 1.33, 1.33]
L = 28.0

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  - " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def cold():
    sl._LAYOUT_CACHE.clear()
    sl._LAYOUT_TREE_CACHE.clear()


def reading_order(entries, H):
    """Indices in the order a person reads the tiles: by row, then left to right."""
    row = H / 16.0
    return sorted(range(len(entries)),
                  key=lambda i: (int(entries[i].y * H / row + 1e-6), entries[i].x, i))


def covered(entries) -> float:
    return sum(e.w * e.h for e in entries)


def test_keeps_order():
    print("List order keeps the order")
    sets = [
        ("9 PFM, all Medium", ASPECTS, [8.0] * 9),
        ("9 PFM, mixed sizes", ASPECTS, [8.0, 16.0, 4.0, 8.0, 1.0, 12.0, 8.0, 4.0, 8.0]),
        ("2 cameras", [1.33, 0.5], [8.0, 8.0]),
        ("5 mixed shapes", [0.45, 1.78, 1.0, 1.33, 2.2], [8.0] * 5),
        ("12 cameras", [1.33, 1.0, 0.8, 1.6] * 3, [8.0, 4.0, 12.0] * 4),
    ]
    for name, a, wt in sets:
        for W, H in ((1424.0, 782.0), (700.0, 900.0)):
            cold()
            ent = sl.compute_camera_layout(a, W, H, L, wt, keep_order=True)
            ro = reading_order(ent, H)
            check(ro == list(range(len(a))), f"{name} at {int(W)}x{int(H)}: read in order",
                  " ".join(str(i) for i in ro))
            check(abs(covered(ent) - 1.0) < 1e-3, f"{name} at {int(W)}x{int(H)}: "
                  f"canvas cut edge to edge", f"{covered(ent) * 100:.2f} %")


def test_coverage_unchanged():
    print("Coverage is what it was")
    cold()
    a = sl.compute_camera_layout(ASPECTS, 1424, 782, L, [8.0] * 9)
    cold()
    b = sl.compute_camera_layout(ASPECTS, 1424, 782, L, [8.0] * 9, keep_order=False)
    same = all(abs(x.x - y.x) + abs(x.y - y.y) + abs(x.w - y.w) + abs(x.h - y.h) < 1e-12
               for x, y in zip(a, b))
    check(same, "the default call is the Coverage arrangement")


def test_pref_remembered():
    print("The choice is remembered")
    check(sl.layout_keeps_order() is False, "Coverage is the default")
    check(sl.set_layout_keeps_order(True), "switching to List order reports a change")
    sl._LAYOUT_KEEP_ORDER = None                       # as after a restart
    check(sl.layout_keeps_order() is True, "List order read back from the file")
    sl.set_layout_keeps_order(False)


def test_picker_buttons():
    print("The picker's Prefer buttons")
    from datetime import date                                   # noqa: PLC0415
    from PySide6.QtWidgets import QApplication                   # noqa: PLC0415
    app = QApplication.instance() or QApplication([])
    dlg = sl.CameraPickerDialog(
        date.today(), 8, 19, list(CAMS), None,
        preloaded_cameras=[(str(i + 1), c) for i, c in enumerate(CAMS)],
        multi_grid=None, windows=None, cam_area_px=(1424, 782),
        label_font_px=20, show_layout=True)
    dlg.show()
    for _ in range(6):
        app.processEvents()
    check(set(dlg._pref_btns) == {True, False}, "both buttons are there",
          ", ".join(b.text() for b in dlg._pref_btns.values()))
    dlg._pref_btns[True].click()
    for _ in range(4):
        app.processEvents()
    check(sl.layout_keeps_order() is True, "List order pressed → setting on")
    b = dlg._board
    ent = [sl.CamLayoutEntry(x=t[0], y=t[1], w=t[2], h=t[3]) for t in b._tiles]
    ro = [b._cam_names[i] for i in reading_order(ent, 782.0)]
    check(ro == list(dlg._selected_names), "the board reads in the Selected cameras order",
          " ".join(n.split("-")[2] for n in ro))
    check("#2d7dff" in dlg._pref_btns[True].styleSheet()
          and "#2d7dff" not in dlg._pref_btns[False].styleSheet(),
          "the button in force is the filled one")
    dlg._pref_btns[False].click()
    for _ in range(4):
        app.processEvents()
    check(sl.layout_keeps_order() is False, "Coverage pressed → setting off")
    dlg.close()


def test_speed():
    print("Twelve mixed cameras stay quick")
    a = [1.33, 1.0, 0.8, 1.6] * 3
    wt = [8.0, 4.0, 12.0, 16.0] * 3
    cold()
    t0 = time.perf_counter()
    sl.compute_camera_layout(a, 1424, 782, L, wt, keep_order=True)
    first = time.perf_counter() - t0
    sl._LAYOUT_CACHE.clear()                            # a window resize: trees kept
    t0 = time.perf_counter()
    sl.compute_camera_layout(a, 1400, 760, L, wt, keep_order=True)
    resize = time.perf_counter() - t0
    check(first < 3.0, "first arrangement", f"{first * 1000:.0f} ms")
    check(resize < 2.0, "after a resize", f"{resize * 1000:.0f} ms")


if __name__ == "__main__":
    test_keeps_order()
    test_coverage_unchanged()
    test_pref_remembered()
    test_picker_buttons()
    test_speed()
    print()
    print("FAILED: " + "; ".join(FAILURES) if FAILURES else "all passed")
    sys.exit(1 if FAILURES else 0)
