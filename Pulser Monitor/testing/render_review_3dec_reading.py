"""Render what changed with the every-frame reading and PTM1 (3 Dec 2026): the sidebar
without the three fast-reading settings, the Time window calendar with an orange (thin)
day and its legend, the Map's event table with the PTM1 column, and the Statistics
"Arrays side by side" table with dark shots and frames read per shot.

QT_QPA_PLATFORM=minimal:enable_fonts — real fonts, nothing on screen, focus never taken.
Nothing is written but the PNGs.

    python testing/render_review_3dec_reading.py [--out DIR]
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
from PySide6.QtCore import QDate  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as pm  # noqa: E402
import pm_ptm1  # noqa: E402
from render_review_3dec import _two_arrays  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "pulser_review_reading"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)

    # Sidebar: the full-power box without the fast-reading settings under it.
    w = pm.PulserMonitorWidget()
    w.resize(1900, 1050)
    w.show()
    w._set_all_sections(True)               # "Analysed time" open: where the settings were
    app.processEvents()
    w.grab().save(str(out / "window_sidebar.png"))

    # Calendar: today full, yesterday part, the day before thin.
    today = QDate.currentDate()

    def day_state(d: QDate):
        k = today.daysTo(d)
        if k == 0:
            return "full", "DA1 07:00–21:00"
        if k == -1:
            return "part", "DA1 07:00–12:00"
        if k in (-2, -3):
            return "thin", ("DA1 07:00–21:00 — only 15 % of the frames read: scan again")
        return "none", ""

    dlg = pm._TimeWindowDialog(None, None, w, day_state=day_state)
    dlg.show()
    app.processEvents()
    dlg.grab().save(str(out / "time_window_calendar.png"))
    dlg.hide()

    # Map: a pulser's events with PTM1 checks of every kind.
    # A real library day (read only), so the Map has every field a pulser carries.
    os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))
    from probe_ptm1_day import analyse_day
    data, _lo, _hi = analyse_day("2026-11-06")
    cam = "PD1M1"
    a = data[cam]
    st = max(a.stats, key=lambda s: len([e for e in s.events if e.is_blink]))
    kinds = [pm_ptm1.BlinkCheck(pm_ptm1.ST_DIP, -2.3, 1, "shot log"),
             pm_ptm1.BlinkCheck(pm_ptm1.ST_WEAK, -0.6, 1, "archiver"),
             pm_ptm1.BlinkCheck(pm_ptm1.ST_NO_SHOT)]
    for i, ev in enumerate([e for e in st.events if e.is_blink]):
        ev.ptm1 = kinds[i % len(kinds)]
    m = pm._MapTab()
    m.resize(1500, 900)
    rois = [pm.RoiDefinition(name=s.name, x=10 * i, y=0, w=8, h=8)
            for i, s in enumerate(a.stats)]
    m.update_data(cam, rois, a, int(a.times_ns[0]), int(a.times_ns[-1]))
    m.show()
    app.processEvents()
    m._select_pulser([s.name for s in a.stats].index(st.name))
    app.processEvents()
    m.grab().save(str(out / "map_events_ptm1.png"))

    # Statistics: Arrays side by side with dark shots and frames read per shot.
    s = pm._StatsTab()
    s.resize(1700, 1000)
    s.update_all(data)
    s.show()
    app.processEvents()
    s._logs.setCurrentWidget(s._tbl_cmp)
    app.processEvents()
    s.grab().save(str(out / "stats_arrays_side_by_side.png"))
    print(out)


if __name__ == "__main__":
    main()
