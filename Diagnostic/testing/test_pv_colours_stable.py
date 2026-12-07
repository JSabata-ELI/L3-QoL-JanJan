"""PV curve colours belong to the PV, not to its place in the drawing loop.

Switching one PV's eye off/on, a PV without data or a PV in another graph
must never repaint the other curves (it used to: every change shifted the
tab10 index of every later PV, across all graphs at once).

Offscreen Qt, nothing is shown:
    python testing/test_pv_colours_stable.py
"""
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication                        # noqa: E402

import monitor_tab as mt                                          # noqa: E402

NS_MIN = 60 * 10**9
OK = True


def check(name, cond):
    global OK
    OK = OK and bool(cond)
    print(("  ok   " if cond else "  FAIL ") + name)


class _Win:
    _valid_range = mt.MonitorWidget._valid_range
    _pv_units_of = mt.MonitorWidget._pv_units_of
    _global_valid_range = mt.MonitorWidget._global_valid_range

    def __init__(self):
        self.pvs = []
        self.runtime = {}
        self.settings = dict(mt.DEFAULT_SETTINGS)
        self.settings["graph_window_minutes"] = 60

    def extend_backfill(self):
        pass


def _add_pv(win, name, units, values, t0_ns):
    pv = mt.PVConfig(name=name, display_name=name, units=units)
    t = t0_ns + np.arange(len(values), dtype=np.int64) * NS_MIN
    hist = mt._SampleHistory(span_ns=24 * 3600 * 10**9, cap=mt.HISTORY_HARD_CAP)
    hist.append_samples(t, np.asarray(values, dtype=np.float64))
    win.pvs.append(pv)
    win.runtime[name] = mt.PVRuntime(
        current_value=float(values[-1]), current_units=units,
        last_update_ns=int(t[-1]), history=hist)
    return pv


def _colours(panel):
    panel.redraw()
    return {name: colour for name, _d, colour, _l in panel._curve_rows}


def test_graph():
    print("live graph")
    mt._PV_COLOUR.clear()
    win = _Win()
    t0 = 1_790_000_000 * 10**9
    for i in range(10):
        _add_pv(win, f"T{i}", "DegC", list(np.linspace(10, 20, 30) + i), t0)
    _add_pv(win, "P", "Torr", list(np.linspace(0, 800, 30)), t0)
    _add_pv(win, "He", "PSI", list(np.linspace(1700, 1800, 30)), t0)
    _add_pv(win, "W", "l/min", list(np.linspace(1, 2, 30)), t0)
    panel = mt.GraphPanel(win)
    panel.refresh_combo()
    panel.combo.setCurrentIndex(0)          # All PVs
    panel.resize(1200, 500)
    before = _colours(panel)
    check("13 curves drawn", len(before) == 13)
    check("all 13 colours differ", len(set(before.values())) == 13)

    win.pvs[0].show_in_graph = False         # eye off on the first PV
    after = _colours(panel)
    check("eye off: nobody else repainted",
          all(after[n] == before[n] for n in after))
    win.pvs[0].show_in_graph = True
    check("eye back on: same colour as before", _colours(panel) == before)

    saved = win.runtime["T3"]
    del win.runtime["T3"]                    # a PV with no data yet
    after = _colours(panel)
    check("PV without data: nobody else repainted",
          "T3" not in after and all(after[n] == before[n] for n in after))
    win.runtime["T3"] = saved

    win.pvs[5].show_in_graph = False         # the psi graph does not care
    after = _colours(panel)
    check("psi curve keeps its colour", after["He"] == before["He"])

    new = _add_pv(win, "N", "DegC", [1.0, 2.0], t0)
    win.pvs.remove(new)
    win.pvs.insert(0, new)                   # a new PV at the top of the list
    after = _colours(panel)
    check("new PV at the top: nobody else repainted",
          all(after[n] == before[n] for n in before if n in after))
    check("new PV gets a colour of its own",
          after["N"] not in {after[n] for n in after if n != "N"})
    panel.deleteLater()


def test_helper():
    print("pv_colour")
    mt._PV_COLOUR.clear()
    names = ["A", "B", "C"]
    a, b, c = (mt.pv_colour(n, names) for n in names)
    check("list order gives tab10 order",
          (a, b, c) == mt.CURVE_PALETTE[:3])
    check("asked again: same colour", mt.pv_colour("B", ["C"]) == b)
    # "A" removed from the list: its colour is free for a newcomer.
    d = mt.pv_colour("D", ["B", "C", "D"])
    check("removed PV's slot is reused, others not taken",
          d not in (b, c))
    check("chat chart without a list gets the graph's colour",
          mt.pv_colour("C") == c)


if __name__ == "__main__":
    app = QApplication.instance() or QApplication(sys.argv)
    test_helper()
    test_graph()
    print("ALL OK" if OK else "SOME FAILED")
    sys.exit(0 if OK else 1)
