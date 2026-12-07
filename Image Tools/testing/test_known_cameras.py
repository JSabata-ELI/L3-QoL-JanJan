"""Every known camera in every camera list; the ones that did not record are red.

A camera that is down used to vanish from the pickers, so searching "pap" offered
PAP1DF alone and nobody could tell "PAP1FF is down" from "PAP1FF does not exist".
Now every camera that exists is listed (first walk: 62 days back; a camera is
forgotten after 180 days without an image), and the ones with no folder in the
picked window are light red, black text, and cannot be picked.

Claims:
  * the first refresh walks 62 days of a fake archive, records each camera's last
    day, skips today
  * a second refresh the same day walks nothing; the next day walks one day only
  * a camera stays listed until 180 days without an image
  * an unreachable archive keeps the cache as it was
  * Slider / Shot Finder picker: merged list, red rows, a red click picks nothing,
    "pap" shows FF / NF / DF, a preset leaves red cameras out
  * Finder picker: the same, plus Select all skips red rows

No share, no window shown:

    python testing/test_known_cameras.py
"""
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

os.environ.pop("IMAGE_TOOLS_NO_KNOWN_CAMERAS", None)   # this test IS about them

from PySide6.QtGui import QColor                       # noqa: E402
from PySide6.QtWidgets import QApplication             # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


app = QApplication.instance() or QApplication([])
m = load_finder()
sl = m._get_slider_module()

TMP = Path(tempfile.mkdtemp(prefix="eli_known_cams_"))
ROOT = TMP / "share"
sl.KNOWN_CAMERAS_PATH = TMP / "appdata" / "known_cameras.json"
sl.container_root_for_year = lambda y: ROOT / f"cpva-image-{y}"
TODAY = {"d": date(2026, 11, 9)}
sl._utc_today = lambda: TODAY["d"]

FF, NF, DF = "C03-030-PAP1FF-_-IMG", "C03-029-PAP1NF-_-IMG", "C03-032-PAP1DF-_-IMG"
OLD = "C03-013-PFM1NF-_-IMG"
WALKED: "list[date]" = []
_real_walk = sl._cameras_on_days


def _walk(days):
    WALKED.extend(days)
    return _real_walk(days)


sl._cameras_on_days = _walk


def make(day: date, hour: int, *cams):
    for c in cams:
        (ROOT / f"cpva-image-{day.year}" / str(day.year) / str(day.month)
         / str(day.day) / str(hour) / c).mkdir(parents=True, exist_ok=True)


# ── the cache ────────────────────────────────────────────────────────────────
print("known-camera cache")
make(date(2026, 9, 7), 8, "C03-012-TOOOLD-_-IMG")   # 63 days back: not walked
make(date(2026, 9, 8), 8, OLD)                   # 62 days back: the first day walked
make(date(2026, 11, 5), 8, FF, NF, DF)
make(date(2026, 11, 8), 9, DF)
make(date(2026, 11, 9), 7, "C03-099-TODAYONLY-_-IMG")   # today: never cached

check("first refresh writes the cache", sl.refresh_known_cameras())
k = sl.known_cameras()
check("last day per camera", k.get(FF) == "2026-11-05" and k.get(DF) == "2026-11-08",
      str(k))
check("first walked day is in", k.get(OLD) == "2026-09-08", str(k))
check("a day before the first walk is not", "C03-012-TOOOLD-_-IMG" not in k)
check("today is not cached", "C03-099-TODAYONLY-_-IMG" not in k)
check("first run walks 62 days", len(WALKED) == 62, str(len(WALKED)))

WALKED.clear()
check("same day: nothing to walk", not sl.refresh_known_cameras() and not WALKED)

TODAY["d"] = date(2026, 11, 10)
WALKED.clear()
sl.refresh_known_cameras()
check("next day walks one day", WALKED == [date(2026, 11, 9)], str(WALKED))
k = sl.known_cameras()
check("yesterday's new camera is in", "C03-099-TODAYONLY-_-IMG" in k)
check("a camera unseen for two months stays", OLD in k, str(sorted(k)))
TODAY["d"] = date(2027, 3, 7)                    # 180 days after 8.9.
check("kept until 180 days", OLD in sl.known_cameras())
TODAY["d"] = date(2027, 3, 8)
check("forgotten after 180 days", OLD not in sl.known_cameras())

TODAY["d"] = date(2026, 11, 12)
before = sl.KNOWN_CAMERAS_PATH.read_text(encoding="utf-8")
sl.container_root_for_year = lambda y: TMP / "unplugged" / "x"

# An unreachable share: every day folder raises OSError (not FileNotFoundError).
_orig_iterdir = Path.iterdir


def _raise(self):
    if "unplugged" in str(self):
        raise PermissionError("share unreachable")
    return _orig_iterdir(self)


Path.iterdir = _raise
try:
    check("unreachable archive: no write", not sl.refresh_known_cameras())
finally:
    Path.iterdir = _orig_iterdir
check("unreachable archive: cache unchanged",
      sl.KNOWN_CAMERAS_PATH.read_text(encoding="utf-8") == before)
sl.container_root_for_year = lambda y: ROOT / f"cpva-image-{y}"
TODAY["d"] = date(2026, 11, 10)

RED = QColor(sl.UNRECORDED_CAM_BG).name()


# ── Slider / Shot Finder picker ──────────────────────────────────────────────
print("Slider / Shot Finder picker")
dlg = sl.CameraPickerDialog(date(2026, 11, 10), 8, 19, [], None,
                            preloaded_cameras=[("032", DF)], show_layout=False)
dlg._on_cameras_loaded([("032", DF)])
names = [dlg._cam_list.item(r, 1).text() for r in range(dlg._cam_list.rowCount())]
check("known cameras listed", FF in names and NF in names and DF in names, str(names))
check("FF / NF / DF next to each other", names.index(NF) + 1 == names.index(FF),
      str(names))


def row_of(table, name, col=1, role=None):
    for r in range(table.rowCount()):
        it = table.item(r, col)
        txt = it.data(role) if role is not None else it.text()
        if txt == name:
            return r
    return -1


r_ff = row_of(dlg._cam_list, FF)
cell = dlg._cam_list.item(r_ff, 1)
check("red row", cell.background().color().name() == RED,
      cell.background().color().name())
check("black text on the red row", cell.foreground().color().name() == "#111111")
check("red row tells when it last recorded", "5.11.2026" in cell.toolTip(), cell.toolTip())
check("recorded row is white",
      dlg._cam_list.item(row_of(dlg._cam_list, DF), 1).background().color().name()
      == "#ffffff")
dlg._on_cam_clicked(r_ff, 1)
check("red click picks nothing", dlg.selected_camera_names() == [])
dlg._on_cam_clicked(row_of(dlg._cam_list, DF), 1)
check("recorded click picks", dlg.selected_camera_names() == [DF])
dlg._search_edit.setText("pap")
names = [dlg._cam_list.item(r, 1).text() for r in range(dlg._cam_list.rowCount())]
check('"pap" shows FF / NF / DF', sorted(names) == sorted([FF, NF, DF]), str(names))
check("status counts the red ones", "not recorded" in dlg._status_lbl.text(),
      dlg._status_lbl.text())
dlg._presets["t"] = {"cameras": [FF, DF], "auto": True}
dlg._refresh_preset_list()
dlg._preset_list.selectRow(row_of(dlg._preset_list, "t", col=0))
check("preset leaves red cameras out", dlg.selected_camera_names() == [DF],
      str(dlg.selected_camera_names()))
dlg.deleteLater()

# ── Finder picker ────────────────────────────────────────────────────────────
print("Finder picker")
from PySide6.QtCore import Qt                           # noqa: E402
UR = Qt.ItemDataRole.UserRole
fd = m._CameraPickDialog([{"name": DF, "num": "032", "label": "PAP1DF"}])
fnames = [fd._list.item(r, 1).data(UR) for r in range(fd._list.rowCount())]
check("known cameras listed", FF in fnames and NF in fnames, str(fnames))
r = row_of(fd._list, FF, role=UR)
check("red row", fd._list.item(r, 1).background().color().name() == RED)
check("black text on the red row", fd._list.item(r, 1).foreground().color().name() == "#111111")
fd._on_row_clicked(r, 1)
check("red click picks nothing", fd.selected_names() == [])
fd._search.setText("pap")
fd._select_all_shown()
check("Select all skips red rows", fd.selected_names() == [DF], str(fd.selected_names()))
check("status counts the red ones", "not recorded" in fd._status.text(), fd._status.text())
fd.deleteLater()

# ── a picker opened while the first walk is still running ───────────────────
# The bug of 9.11.: the 62-day walk was still reading when the picker opened, so
# "pap1" showed PAP1DF alone and nothing ever added the other two.
print("picker opened during the walk")
import time                                              # noqa: E402
saved = sl.KNOWN_CAMERAS_PATH.read_text(encoding="utf-8")
sl.KNOWN_CAMERAS_PATH.unlink()
sl._known_cams_scanning.set()
dlg = sl.CameraPickerDialog(date(2026, 11, 10), 8, 19, [], None,
                            preloaded_cameras=[("032", DF)], show_layout=False)
dlg._on_cameras_loaded([("032", DF)])
dlg._search_edit.setText("pap1")
fd = m._CameraPickDialog([{"name": DF, "num": "032", "label": "PAP1DF"}])
fd._search.setText("pap1")
check("during the walk: only the window's camera", dlg._cam_list.rowCount() == 1)
check("status says it is still looking", "looking" in dlg._status_lbl.text(),
      dlg._status_lbl.text())
sl.KNOWN_CAMERAS_PATH.write_text(saved, encoding="utf-8")   # the walk is done
sl._known_cams_scanning.clear()
end = time.time() + 3
while time.time() < end:
    app.processEvents()
    time.sleep(0.05)
names = [dlg._cam_list.item(r, 1).text() for r in range(dlg._cam_list.rowCount())]
check("Slider picker fills in by itself, search kept",
      sorted(names) == sorted([FF, NF, DF]), str(names))
fnames = [fd._list.item(r, 1).data(UR) for r in range(fd._list.rowCount())]
check("Finder picker fills in by itself, search kept",
      sorted(fnames) == sorted([FF, NF, DF]), str(fnames))

print()
if FAILURES:
    print(f"{len(FAILURES)} FAILED:")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("all passed")
