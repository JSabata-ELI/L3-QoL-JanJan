"""Laser settings — group rows through the window, and the DM tick cell.

    python testing/test_group_rows.py

Offscreen, offline, the settings file in a temporary folder, the reading clock
never started. Nothing is shown on the screen.

  * "Add group" opens the group window; channels typed in it and limits for
    a hall are saved into ONE row, put on the list only on Save;
  * an empty window or a box that is not a number is refused, not saved;
  * the group's channels are read (`channels()`), the Limits table shows the
    group's line, the Overview shows "n of m in limits";
  * DM settings' High power / Low power cells tick on a click anywhere in
    the cell (10.12.2026), the Limits tab's only in the box.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

FAILED = []


def check(what, got, want):
    if got != want:
        FAILED.append(f"{what}: got {got!r}, wanted {want!r}")
        print(f"  FAIL  {what}: got {got!r}, wanted {want!r}")
    else:
        print(f"  ok    {what}")


class Reading:
    def __init__(self, value):
        self.value = value
        self.error = None
        self.newest_ns = 1
        self.recent_ns = ()
        self.recent_v = ()


def test_group_window(win):
    import ls_core as C
    import st_t

    tab = win._settings
    before = len(win.rows())
    print("Add group opens the window; nothing is on the list yet")
    tab._add_group()
    dlg = tab._group_dialog
    check("two empty lines to start with", len(dlg.line_widgets()), 2)
    check("the list is untouched", len(win.rows()), before)

    print("Save with no channel is refused")
    dlg._save()
    check("still open", dlg.result(), 0)
    check("the note says why", "at least one channel" in dlg._note.text(),
          True)

    print("a box that is not a number is refused")
    lines = dlg.line_widgets()
    lines[0]["pv"].setText("P:A")
    lines[0]["boxes"][("E2", "min")].setText("abc")
    dlg._save()
    check("still not saved", len(win.rows()), before)
    check("the box is red", "#ffd9d6" in
          lines[0]["boxes"][("E2", "min")].styleSheet(), True)

    print("two channels with limits are saved into one row")
    lines[0]["boxes"][("E2", "min")].setText("0")
    lines[0]["boxes"][("E2", "max")].setText("10")
    lines[1]["pv"].setText("P:B")
    lines[1]["boxes"][("Int", "max")].setText("2,5")
    dlg.line_widgets()[1]["find"]          # the Find button is there
    third = dlg._add_line()
    check("Add channel adds a line", len(dlg.line_widgets()), 3)
    dlg._drop_line(third)
    check("the cross takes it out", len(dlg.line_widgets()), 2)
    dlg._name.setText("Front end")
    dlg._join.setCurrentIndex(1)
    dlg._save()
    group = win.rows()[-1]
    check("one row more", len(win.rows()), before + 1)
    check("it is a group", C.is_group_row(group), True)
    check("its name", group["name"], "Front end")
    check("the join", group["join"], "any")
    check("its channels", [p["pv"] for p in group["parts"]], ["P:A", "P:B"])
    check("E2's limits", group["parts"][0]["limits"]["E2"],
          {"min": 0.0, "max": 10.0})
    check("a decimal comma", group["parts"][1]["limits"]["Int"]["max"], 2.5)
    check("the channels are read",
          all(pv in win.channels() for pv in ("P:A", "P:B")), True)
    check("nothing empty is read", "" in win.channels(), False)

    print("the Limits table shows the group's line")
    t = next(i for i, r in enumerate(tab._table_rows) if r is group)
    check("the channel cell", tab._table.item(t, st_t._C_PV).text(),
          "2 channels: P:A, P:B")
    check("Min is not typed into",
          bool(tab._table.item(t, st_t._C_MIN).flags()
               & st_t.Qt.ItemFlag.ItemIsEditable), False)

    print("double-click opens it again, with what was saved")
    tab._double_clicked(t, st_t._C_PV)
    again = tab._group_dialog
    check("its lines", [p["pv"] for p in again.part_lines()], ["P:A", "P:B"])
    again.line_widgets()[1]["pv"].setText("P:C")
    again._save()
    check("edited in place", [p["pv"] for p in group["parts"]],
          ["P:A", "P:C"])
    check("same row object", win.rows()[-1] is group, True)
    return group


def test_group_overview(win, group):
    import ls_core as C

    print("the Overview shows the group with its count")
    engine = win._engine
    now = time.time()
    readings = {"P:A": Reading(5.0), "P:C": Reading(1.0)}
    last_ok = {"P:A": now, "P:C": now}
    engine.readings = lambda: readings
    engine.last_ok = lambda: last_ok
    for part in group["parts"]:
        part["limits"]["Int"] = {"min": 0.0, "max": 10.0}
    win.rows_changed()
    win._overview.refresh()
    rows = win._overview._rows_on_screen
    i = next(k for k, r in enumerate(rows) if r is group)
    name, value = win._overview._row_widgets[i].texts()
    check("the name", name, "Front end")
    check("the count", value.replace(" ", " "), "2 of 2 in limits")


def test_dm_cell_click(win):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QStyleOptionViewItem

    import dm_t
    import ls_ui as U

    print("DM settings: a click anywhere in the High power cell ticks it")
    table = win._dm_tab._table
    table.resize(800, 300)
    delegate = table.itemDelegateForColumn(dm_t._C_HIGH)
    check("whole cell", delegate._whole_cell, True)
    row = 0
    item = table.item(row, dm_t._C_HIGH)
    was = item.checkState()
    option = QStyleOptionViewItem()
    option.rect = table.visualRect(table.indexFromItem(item))
    option.widget = table
    near_edge = QPointF(option.rect.left() + 2, option.rect.center().y())
    ev = QMouseEvent(QEvent.Type.MouseButtonRelease, near_edge, near_edge,
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    delegate.editorEvent(ev, table.model(), option,
                         table.indexFromItem(item))
    check("ticked / unticked by the edge click",
          item.checkState() != was, True)

    print("the Limits tab's Show cell still wants the box itself")
    plain = U.CenteredCheckDelegate(table)
    check("box only", plain._whole_cell, False)


def main():
    from PySide6.QtWidgets import QApplication

    import ls_core as C
    import ls_engine

    tmp = tempfile.TemporaryDirectory()
    C.config_path = lambda: Path(tmp.name) / "laser_settings.json"
    ls_engine.PollEngine.start = lambda self: None
    app = QApplication.instance() or QApplication(sys.argv)
    import ls_ui as U
    U.install_app_look(app)
    import main as program

    win = program.LaserSettingsWindow()
    # The DM table needs a row to click: the built-in set-ups.
    import ls_dm as D
    win._dm_tab._fill_table(D.with_references({}),
                            D.verdict(None, D.with_references({})))
    group = test_group_window(win)
    test_group_overview(win, group)
    test_dm_cell_click(win)
    app.processEvents()
    win._engine.stop() if hasattr(win._engine, "stop") else None
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED")
        for line in FAILED:
            print("  " + line)
        return 1
    print("all good")
    return 0


if __name__ == "__main__":
    sys.exit(main())
