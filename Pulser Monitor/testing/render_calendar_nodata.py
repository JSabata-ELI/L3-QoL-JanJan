"""Render the Time window dialog over the real library (May 2026): days read in full but
with camera images missing while the diodes ran come out purple, the legend names it.
Read only — nothing is written to the library.

    python testing/render_calendar_nodata.py [yyyy-mm-dd start] [yyyy-mm-dd end]

Real Windows fonts (QT_QPA_PLATFORM=windows), the dialog is never shown: grabbed off
screen, so nothing takes the keyboard focus. Picture: testing/gui_out/calendar_nodata.png
"""
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
import pm_library as pl  # noqa: E402
from PySide6.QtCore import QDate  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    s = sys.argv[1] if len(sys.argv) > 1 else "2026-05-01"
    e = sys.argv[2] if len(sys.argv) > 2 else "2026-07-31"
    lib = pl.DayLibrary(labels=dict(pm.CAM_LABEL))
    cams = list(pm.CAMERAS)

    def day_state(d: QDate) -> tuple:
        return lib.day_state(d.toString("yyyy-MM-dd"), cams, 7, 21)

    tz = pm.TZ_PRAGUE
    dlg = pm._TimeWindowDialog(datetime.fromisoformat(s).replace(hour=7, tzinfo=tz),
                               datetime.fromisoformat(e).replace(hour=21, tzinfo=tz),
                               None, day_state=day_state, describe=lambda a, b: "")
    dlg.resize(dlg.sizeHint())
    path = OUT / "calendar_nodata.png"
    dlg.grab().save(str(path))
    lo, hi = pl.day_bounds(s)[0], pl.day_bounds(e)[1]
    for day in pl.days_between(lo, hi):
        st, txt = lib.day_state(day, cams, 7, 21)
        if st in ("nodata", "thin"):
            print(day, st, txt.replace("\n", " | "))
    print(f"picture: {path}")
    dlg.deleteLater()


if __name__ == "__main__":
    main()
