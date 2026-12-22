"""Laser settings — pictures of the group rows (10.12.2026), nothing on screen.

    python testing/render_group_rows.py

Writes, beside this file:
    group_dialog.png          the group window with two channels
    group_limits.png          the Limits tab with the group's line
    group_overview_E2.png     the Overview, shooting into E2: green / red /
                              grey / white groups and a plain row
    group_overview_idle.png   the same, idle: orange where green was
    dm_tab_cell_click.png     DM settings after a click near a cell's edge

`windows` platform for real fonts, `WA_DontShowOnScreen` so no window ever
reaches the screen or takes the focus; the clock is never started.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402


class Reading:
    def __init__(self, value):
        self.value = value
        self.error = None
        self.newest_ns = 1
        self.recent_ns = ()
        self.recent_v = ()


def grab(widget, path, size=None):
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    if size:
        widget.resize(*size)
    widget.show()                       # never reaches the screen
    QApplication.processEvents()
    QApplication.processEvents()
    widget.grab().save(str(path), "PNG")
    widget.hide()
    print(f"wrote {path.name}  ({widget.width()}x{widget.height()})")


def main():
    import ls_core as C
    import ls_engine
    tmp = tempfile.TemporaryDirectory()
    C.config_path = lambda: Path(tmp.name) / "laser_settings.json"
    ls_engine.PollEngine.start = lambda self: None
    app = QApplication.instance() or QApplication(sys.argv)
    import ls_ui as U
    U.install_app_look(app)
    import main as program
    import ov_t
    import st_t

    win = program.LaserSettingsWindow()
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    engine = win._engine
    now = time.time()
    readings = {pv: Reading(v) for pv, v in (
        ("L3-FE-PULSER:Delay", 15.0), ("L3-SBW4:Energy", 12.4),
        ("L3-PC1:Temp", 21.3), ("L3-PC2:Temp", 26.8),
        ("L3-AMP:Pump", 1.0))}
    last_ok = {pv: now for pv in readings}
    engine.readings = lambda: readings
    engine.last_ok = lambda: last_ok

    def part(pv, lo, hi):
        p = C.new_part(pv)
        for hall in C.HALLS:
            p["limits"][hall] = {"min": lo, "max": hi}
        return p

    rows = win.rows()
    plain = C.new_row(C.next_id(rows), "L3-FE-PULSER:Delay", "Front end delay",
                      "ns")
    for hall in C.HALLS:
        plain["limits"][hall] = {"min": 10.0, "max": 20.0}
    rows.append(plain)
    rows.append(C.new_group_row(C.next_id(rows), "Front end ready", [
        part("L3-FE-PULSER:Delay", 10, 20), part("L3-AMP:Pump", 1, 1)]))
    rows.append(C.new_group_row(C.next_id(rows), "Chillers", [
        part("L3-PC1:Temp", 18, 24), part("L3-PC2:Temp", 18, 24)]))
    rows.append(C.new_group_row(C.next_id(rows), "Energy chain", [
        part("L3-SBW4:Energy", 10, 15), part("L3-MISSING:X", 0, 1)]))
    rows.append(C.new_group_row(C.next_id(rows), "Not limited", [
        part("L3-PC1:Temp", None, None)]))
    win.settings_changed(rebuild=True)

    # The group window.
    tab = win._settings
    tab._edit_group(rows[-3])
    grab(tab._group_dialog, HERE / "group_dialog.png")
    tab._group_dialog.reject()

    # The Limits tab.
    win._tabs.setCurrentWidget(win._tabs.widget(1))
    grab(win, HERE / "group_limits.png", (1400, 640))

    # The Overview, shooting into E2 and idle.
    real = ov_t.C.beam_state
    for name, shooting in (("E2", True), ("idle", False)):
        ov_t.C.beam_state = (lambda *a, s=shooting, **k: C.BeamState(
            C.MODE_HIGH, s, "E2", "E2", C.MODE_HIGH, "rendered"))
        win._tabs.setCurrentWidget(win._tabs.widget(0))
        win._overview.refresh()
        grab(win, HERE / f"group_overview_{name}.png", (1000, 640))
    ov_t.C.beam_state = real

    # DM settings.
    import ls_dm as D
    setups = D.with_references({})
    win._dm_tab._fill_table(setups, D.verdict(None, setups))
    win._tabs.setCurrentWidget(win._tabs.widget(2))
    grab(win, HERE / "dm_tab_cell_click.png", (1100, 900))
    _ = st_t
    return 0


if __name__ == "__main__":
    sys.exit(main())
