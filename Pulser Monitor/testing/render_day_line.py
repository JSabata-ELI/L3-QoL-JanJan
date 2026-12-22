"""Render the scan panel with the "Day k of n" line of a several-day scan, to be looked at.

Uses QT_QPA_PLATFORM=minimal:enable_fonts (real fonts, nothing on screen, no focus taken).
    python testing/render_day_line.py      -> %TEMP%/pulser_render/day_line.png
"""
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    out = Path(os.environ.get("TEMP", "C:/Temp")) / "pulser_render"
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    w = pm.PulserMonitorWidget()
    w.resize(1600, 950)
    s, e = datetime(2026, 1, 14, 7, 0), datetime(2026, 1, 14, 21, 0)
    w._day_lbl.setText(f"Day 12 of 45:  {s:%a %d.%m.%Y}  {s:%H:%M}–{e:%H:%M}")
    w._day_lbl.setVisible(True)
    w._prog.setRange(0, 100)
    w._prog.setValue(40)
    w._prog.setVisible(True)
    w._status_lbl.setText("[2/4] DA2: 9 526 / 14 465  ·  overall 26 615 / 65 464 (40.7 %)…")
    w._time_box.setVisible(True)
    for k, v in (("started", "12:27:39"), ("elapsed", "6:40"),
                 ("data", "26 615 of 65 464 frames"), ("speed", "43 frames/s"),
                 ("left", "~9:31"), ("all", "~7:48:10  (33 more days)")):
        w._time_vals[k].setText(v)
    w._show_all_days(True)
    w.show()
    app.processEvents()
    panel = w._prog.parentWidget()
    r = w._day_lbl.geometry().united(w._status_lbl.geometry()).adjusted(-6, -90, 6, 120)
    panel.grab(r).save(str(out / "day_line.png"))
    print(out / "day_line.png")
    # The reference switch under "Use reference baselines" (its section opened).
    chk = w._ref_period_chk
    sec = chk.parentWidget()
    sec.setVisible(True)
    p = sec
    while p is not None and not p.isVisible():
        p.setVisible(True)
        p = p.parentWidget()
    app.processEvents()
    g = w._use_ref_chk.geometry().united(chk.geometry()).adjusted(-6, -60, 6, 10)
    sec.grab(g).save(str(out / "ref_switch.png"))
    print(out / "ref_switch.png")


if __name__ == "__main__":
    main()
