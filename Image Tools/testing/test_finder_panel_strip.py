"""Image Finder and Shot Finder, the user's list of 22.12.2026.

1. Both tabs have the Image Slider's strip beside the left panel: a click hides
   the panel, a click brings it back. Each tab remembers it in ITS OWN state file
   ("left_panel_hidden"); the Image Slider's state file is never touched.
2. Save → Everything together, cameras in rows, 5 images per row: the lines are
   grouped by days — cam 1, cam 2, cam 3 for days 1–5, then the same for 6–10 …
3. Image Finder: the Day by day strip has a clone of "Images per row"; both boxes
   hold the same number.
4. Neither tab brings back last session's cameras.

Offscreen, no share, no archiver, no window shown:

    python testing/test_finder_panel_strip.py
"""
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def read(p: Path) -> dict:
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:
        return {}


def check_strip(name, w, cls, state: Path, slider_state: Path):
    print(f"\n=== {name}: the strip beside the left panel ===")
    check("the strip is there", hasattr(w, "_panel_strip"))
    check("panel shown to begin with", not w._left_scroll.isHidden())
    w._panel_strip.click()
    check("a click hides the panel", w._left_scroll.isHidden())
    check("the strip offers Show panel", w._panel_strip.toolTip() == "Show panel")
    check("written to the tab's own file",
          read(state).get("left_panel_hidden") is True, str(read(state)))
    check("the Image Slider's file untouched", not slider_state.exists())
    w2 = cls()
    check("a new start comes up hidden", w2._left_scroll.isHidden())
    w2._panel_strip.click()
    check("and a click brings it back", not w2._left_scroll.isHidden()
          and read(state).get("left_panel_hidden") is False)
    w2.deleteLater()


def check_save_grid(m):
    print("\n=== Save: cameras in rows, 5 per row, grouped by days ===")
    d0 = date(2026, 12, 1)
    fs = [{"path": Path(f"{c}_{d}.png"), "cam": c, "day": d0 + timedelta(days=d),
           "pick": None, "ts_ns": d}
          for d in range(13) for c in ("CAM1", "CAM2", "CAM3")]
    g = m._save_grid(fs, "rows", 5)
    rows = max(r for r, *_ in g) + 1
    check("9 lines: 3 blocks × 3 cameras", rows == 9, str(rows))
    order = [sorted({f["cam"] for r2, _c, f in g if r2 == r}) for r in range(rows)]
    check("cam1, cam2, cam3, cam1, …", order == [["CAM1"], ["CAM2"], ["CAM3"]] * 3,
          str(order))
    per = [len([1 for r2, *_ in g if r2 == r]) for r in range(0, rows, 3)]
    check("5 + 5 + 3 days per block", per == [5, 5, 3], str(per))
    days_r0 = sorted(f["day"] for r2, _c, f in g if r2 == 0)
    days_r1 = sorted(f["day"] for r2, _c, f in g if r2 == 1)
    check("the cameras of a block show the same days", days_r0 == days_r1)
    g = m._save_grid(fs, "cols", 5)
    dims = (max(r for r, *_ in g) + 1, max(c for _, c, _ in g) + 1)
    check("cameras in columns unchanged: 5 rows, 3 blocks × 3", dims == (5, 9),
          str(dims))


def check_wrap_clone(w):
    print("\n=== Image Finder: the clone of Images per row ===")
    check("a second box in the Day by day strip", hasattr(w, "_day_wrap_box2"))
    w._day_wrap_box2.setText("5")
    check("typing in the clone fills the panel's box", w._day_wrap_box.value() == 5)
    w._day_wrap_box.setText("7")
    check("and the other way", w._day_wrap_box2.value() == 7)
    w._set_day_layout("cols")
    check("both labels follow the layout",
          w._day_wrap_lbl.text() == w._day_wrap_lbl2.text() == "Images per column:")
    w._set_day_layout("rows")
    check("rows again", w._day_wrap_lbl2.text() == "Images per row:")
    w._day_wrap_box.setText("")


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    tmp = Path(tempfile.mkdtemp(prefix="panel_strip_"))
    sl = sys.modules.get("image_slider") or m._get_slider_module()
    slider_state = tmp / "slider_ui_state.json"
    sl.Viewer._UI_STATE_PATH = slider_state

    # ── Image Finder ──
    if_state = tmp / "finder_ui_state.json"
    if_state.write_text(json.dumps({"last_cameras": ["CAM_OLD"]}), "utf-8")
    m.ImageFinderWidget._PV_STATE_PATH = if_state
    m.ImageFinderWidget._auto_select_today = lambda self: None
    w = m.ImageFinderWidget()
    check("Image Finder: an old file's cameras are not brought back",
          not getattr(w, "_remembered_cams", None))
    check_strip("Image Finder", w, m.ImageFinderWidget, if_state, slider_state)
    check_wrap_clone(w)
    w.deleteLater()

    check_save_grid(m)

    # ── Shot Finder ──
    sys.path.insert(0, str(B.HERE))
    import sf_t
    sf_state = tmp / "shotfinder_ui_state.json"
    sf_state.write_text(json.dumps({"cameras": ["CAM_OLD"]}), "utf-8")
    sf_t.ShotFinderWidget._UI_STATE_PATH = sf_state
    s = sf_t.ShotFinderWidget()
    check("Shot Finder: an old file's cameras are not brought back",
          not s._selected_cameras, str(s._selected_cameras))
    check_strip("Shot Finder", s, sf_t.ShotFinderWidget, sf_state, slider_state)
    s._set_selected_cameras(["CAM_NEW"])
    check("Shot Finder: picked cameras are not written",
          read(sf_state).get("cameras") == ["CAM_OLD"], str(read(sf_state).get("cameras")))
    s.deleteLater()

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
