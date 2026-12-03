"""Render the scan section (progress bar, status line, time table) mid-scan to a PNG.

Same platform as render_tabs.py: real fonts, nothing on screen, focus never taken.
    python testing/render_time_table.py      → %TEMP%/pulser_render/time_table.png
"""
import os
import sys
import time
from collections import deque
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
    w.show()
    app.processEvents()

    # A scan 12.5 min in: 12 000 of 29 000 frames, 55 frames/s over the last 30 s.
    w._prog.setVisible(True)
    w._total_frames = 29000
    w._prog.setRange(0, 29000)
    w._prog.setValue(12000)
    w._status_lbl.setText("[1/2] DA1: 12 000 / 29 000  ·  overall 12 000 / 29 000 (41.4 %)…")
    w._time_table_start()
    now = time.monotonic()
    w._scan_t0 = now - 754
    w._rate_hist = deque([(now - 30, 12000 - 55 * 30)])
    w._update_time_table()
    w._time_timer.stop()
    app.processEvents()

    # The section that holds the bar: walk up from it to a reasonably sized parent.
    box = w._time_box.parentWidget()
    pix = box.grab()
    path = out / "time_table.png"
    pix.save(str(path))
    print(path, {k: v.text() for k, v in w._time_vals.items()})


if __name__ == "__main__":
    main()
