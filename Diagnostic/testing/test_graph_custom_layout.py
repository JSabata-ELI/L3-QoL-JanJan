"""Custom graphs (graph right-click → Graphs → Choose graphs and PVs), and
number boxes that read "22,5" as 22.5.

1. Switching to custom graphs keeps the picture on screen (each PV stays in
   the graph it was drawn in).
2. The number of graphs is the operator's: empty graphs are drawn, with a note.
3. Each PV goes into the graph chosen for it; two PVs with the same unit can
   sit in different graphs; two units in one graph get a right-hand axis.
4. A Y range set on one graph's axis stays on that graph only.
5. The choices are saved and read back by a new panel.
6. The Graphs window lists the PVs and changes the graph at once.
7. The axis-range boxes take "22,500" as 22.5, never 22500.

Offscreen Qt, nothing is shown:
    python testing/test_graph_custom_layout.py
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QLocale                                # noqa: E402
from PySide6.QtTest import QTest                                  # noqa: E402
from PySide6.QtWidgets import QApplication                        # noqa: E402

import monitor_tab as mt                                          # noqa: E402
from test_graph_split_and_grid import _panel                      # noqa: E402

OK = True


def check(name, cond):
    global OK
    OK = OK and bool(cond)
    print(("  ok   " if cond else "  FAIL ") + name)


def _names(panel, gi):
    return sorted(lbl for (n, lbl, _c, ln) in panel._curve_rows
                  if any(ln in a.get_lines() for a in
                         [panel._graphs[gi]["ax"]] + panel._graphs[gi]["extra"]))


def test_custom():
    print("custom graphs")
    win, panel = _panel()
    panel._set_split(True)                      # °C | psi | Torr
    panel._set_custom()
    check("still three graphs after the switch", len(panel._graphs) == 3)
    check("PVs kept their graphs",
          _names(panel, 0) == ["T1", "T2"] and _names(panel, 1) == ["He"]
          and _names(panel, 2) == ["Vac"])
    check("saved as custom", win.settings["graph_split"] == "custom")

    panel._set_graph_count(4)
    check("four graphs", len(panel._graphs) == 4)
    check("graph 4 empty with a note",
          not _names(panel, 3)
          and any("no PV" in t.get_text()
                  for t in panel._graphs[3]["ax"].texts))

    # T2 into its own graph although it shares T1's unit.
    panel._set_pv_slot("T2", 4)
    check("T1 alone in graph 1", _names(panel, 0) == ["T1"])
    check("T2 in graph 4", _names(panel, 3) == ["T2"])

    # Torr next to psi in graph 2: a right-hand axis there.
    panel._set_pv_slot("Vac", 2)
    check("He + Vac in graph 2", _names(panel, 1) == ["He", "Vac"])
    check("graph 2 has one right-hand axis",
          len(panel._graphs[1]["extra"]) == 1)
    check("graph 3 now empty", not _names(panel, 2))

    # A Y range belongs to its graph's axis.
    panel._extra_yaxis["4:degc"] = (0.0, 100.0)
    panel.redraw()
    check("graph 4 has the fixed range",
          panel._axis_of_key("4:degc").get_ylim() == (0.0, 100.0))
    check("graph 1 keeps autoscale",
          panel._graphs[0]["ax"].get_ylim() != (0.0, 100.0))

    # Fewer graphs: a PV beyond the count goes into the last graph.
    panel._set_graph_count(2)
    check("two graphs", len(panel._graphs) == 2)
    check("T2 folded into graph 2", "T2" in _names(panel, 1))
    check("every curve still drawn", len(panel._curve_rows) == 4)

    _w2, panel2 = _panel(dict(win.settings))
    check("custom read back", panel2._custom and len(panel2._graphs) == 2)
    check("PV choice read back", panel2._pv_slot.get("T2") == 4)

    panel._set_split(False)
    check("All in one graph again", len(panel._graphs) == 1
          and win.settings["graph_split"] == "one")


def test_window():
    print("Graphs window")
    _win, panel = _panel()
    panel.open_graphs_window()
    dlg = panel._graphs_dlg
    check("window open, not modal", dlg is not None and not dlg.isModal())
    check("one row per shown PV", dlg.table.rowCount() == 4)
    dlg.count.setValue(3)
    check("count box changes the graphs", len(panel._graphs) == 3)
    check("graph choice offers 1-3", dlg._combos["He"].count() == 3)
    dlg._combos["He"].setCurrentIndex(2)
    check("choice moves the PV", _names(panel, 2)[:1] == ["He"]
          or "He" in _names(panel, 2))
    panel.open_graphs_window()
    check("second open reuses the window", panel._graphs_dlg is dlg)
    dlg.close()


def test_comma():
    print("decimal comma")
    for typed, want in (("22,500", 22.5), ("22.5", 22.5), ("-1,25", -1.25),
                        ("1000", 1000.0)):
        d = mt._AxisRangeDialog(None, "Y", 0.0, 1.0)
        d.lo.lineEdit().selectAll()
        QTest.keyClicks(d.lo, typed)
        d.lo.interpretText()
        d.hi.lineEdit().setText(typed)          # pasted text
        d.hi.interpretText()
        check(f"{typed!r} -> {want}",
              d.lo.value() == want and d.hi.value() == want)


def main() -> int:
    # The PC this was reported on reads a comma as thousands (US English).
    QLocale.setDefault(QLocale(QLocale.English, QLocale.UnitedStates))
    QApplication.instance() or QApplication([])
    test_custom()
    test_window()
    test_comma()
    print("ALL OK" if OK else "FAILED")
    return 0 if OK else 1


if __name__ == "__main__":
    raise SystemExit(main())
