"""Removing or adding a camera must not repaint the cameras that stay.

Each tile keeps its own palette / contrast / brightness / gamma. A change of the camera
set used to throw those away and give every tile what the panel was showing — and the
panel still showed the camera selected last, very often the one being removed. One
camera on False Colors, removed, turned all the others to False Colors.

    PYTHONIOENCODING=utf-8 python testing/test_cam_disp_carry.py

Offscreen: nothing is shown, no window can take the keyboard focus.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = Path(tempfile.mkdtemp(prefix="eli_is_dispcarry_"))
os.environ["APPDATA"] = str(_TMP)

from PySide6.QtWidgets import QApplication                           # noqa: E402

import is_t                                                          # noqa: E402

FAILURES: "list[str]" = []

FC = is_t.GRADIENT_NAMES.index("False Colors")
BASE = next(i for i, n in enumerate(is_t.GRADIENT_NAMES) if n != "False Colors")

A, B, C, D = ("C03-081-CAMA-_-IMG", "C03-082-CAMB-_-IMG",
              "C03-083-CAMC-_-IMG", "C03-084-CAMD-_-IMG")


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def gids(v) -> list:
    return [int(r["gid"]) for r in v._cam_disp]


def load(v, app, names):
    v._multi_grid._selected_set = set()
    v._setup_multi_cam(list(names), [])
    app.processEvents()


def set_palette(v, app, gid, selected):
    """The user selects cameras and picks a palette — the real handler runs."""
    v._multi_grid._selected_set = set(selected)
    v.gradient_cb.setCurrentIndex(gid)
    app.processEvents()


def start(v, app):
    """A, B, C on the base palette, then B alone put on False Colors and left
    selected — the panel shows False Colors."""
    v.gradient_cb.setCurrentIndex(BASE)
    v._cam_names = []
    v._cam_disp = []
    load(v, app, [A, B, C])
    set_palette(v, app, BASE, [])
    set_palette(v, app, FC, [1])
    check("set-up: only B is on False Colors", gids(v) == [BASE, FC, BASE], str(gids(v)))
    check("set-up: the panel shows False Colors", v.gradient_cb.currentIndex() == FC)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    v = is_t.Viewer()
    app.processEvents()

    print("remove the False Colors camera")
    start(v, app)
    load(v, app, [A, C])
    check("A and C keep their own palette", gids(v) == [BASE, BASE], str(gids(v)))
    check("the panel follows the tiles, not the removed camera",
          v.gradient_cb.currentIndex() == BASE, str(v.gradient_cb.currentIndex()))

    print("\nremove a camera on the base palette")
    start(v, app)
    load(v, app, [B, C])
    check("B keeps False Colors, C keeps the base palette",
          gids(v) == [FC, BASE], str(gids(v)))
    check("the panel says the cameras differ in palette",
          v._disp_diff_flags()["palette"])

    print("\nadd a camera")
    start(v, app)
    load(v, app, [A, B, C, D])
    dflt = v._disp_default_record()
    check("the three kept cameras are untouched, D starts on the defaults",
          gids(v) == [BASE, FC, BASE, dflt["gid"]], str(gids(v)))
    check("D takes no rows from the panel or from B",
          v._cam_disp[3]["ui"] == dflt["ui"] and v._cam_disp[3].get("rot", 0) == 0,
          str(v._cam_disp[3]["ui"]))

    print("\nadd a camera, selection kept")
    start(v, app)
    v._multi_grid._selected_set = {1}
    v._setup_multi_cam([A, B, C, D], [])
    app.processEvents()
    check("B is still the selected camera after the add",
          v._multi_grid.selected_cam_indices() == [1],
          str(v._multi_grid.selected_cam_indices()))
    v.gradient_cb.setCurrentIndex(BASE)
    app.processEvents()
    check("a palette change after the add hits only the selected camera",
          gids(v) == [BASE, BASE, BASE, dflt["gid"]], str(gids(v)))

    print("\none camera, adjusted, then a second added")
    v._cam_names = []
    v._cam_disp = []
    v._multi_grid._selected_set = set()
    v._cam_names = [A]                       # one camera on screen, no tile records
    v.gradient_cb.blockSignals(True)
    v.gradient_cb.setCurrentIndex(FC)
    v.gradient_cb.blockSignals(False)
    v.contrast_slider.setValue(17)
    v._set_rotation_preset(90)
    load(v, app, [A, B])
    check("A keeps its own palette, contrast and rotation",
          v._cam_disp[0]["gid"] == FC and v._cam_disp[0]["ui"]["con"] == 17
          and v._cam_disp[0]["rot"] == 90,
          str((v._cam_disp[0]["gid"], v._cam_disp[0]["ui"]["con"], v._cam_disp[0]["rot"])))
    check("B starts on the defaults",
          v._cam_disp[1]["gid"] == dflt["gid"] and v._cam_disp[1]["ui"] == dflt["ui"]
          and v._cam_disp[1]["rot"] == 0, str(v._cam_disp[1]))
    check("the tiles are painted at their own angles",
          [v._multi_grid.get_img_view(i)._rotation for i in range(2)] == [90, 0])

    print("\nrotation follows the selection")
    v._multi_grid._selected_set = {1}
    v._set_rotation_preset(270)
    app.processEvents()
    check("only the selected camera turns",
          [r["rot"] for r in v._cam_disp] == [90, 270],
          str([r["rot"] for r in v._cam_disp]))
    v._multi_grid._selected_set = set()
    v.rotation_slider.setValue(45)
    app.processEvents()
    check("nothing selected: every camera turns",
          [r["rot"] for r in v._cam_disp] == [45, 45]
          and [v._multi_grid.get_img_view(i)._rotation for i in range(2)] == [45, 45],
          str([r["rot"] for r in v._cam_disp]))
    v._set_rotation_preset(0)

    print("\nsame set loaded again (the second setup after the scan)")
    start(v, app)
    load(v, app, [A, B, C])
    check("nothing changes", gids(v) == [BASE, FC, BASE], str(gids(v)))

    print("\ndown to one camera")
    start(v, app)
    v.gradient_cb.blockSignals(True)
    v.gradient_cb.setCurrentIndex(FC)
    v.gradient_cb.blockSignals(False)
    v._panel_from_kept_tile([_TMP / C])
    check("the panel takes C's own palette", v.gradient_cb.currentIndex() == BASE,
          str(v.gradient_cb.currentIndex()))
    v._panel_from_kept_tile([_TMP / B])
    check("...or B's, when B is the one kept", v.gradient_cb.currentIndex() == FC,
          str(v.gradient_cb.currentIndex()))

    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
