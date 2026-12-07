"""Graphs side by side and grid lines per unit (graph right-click menu).

1. "All in one graph" keeps today's picture: one graph, extra units on
   right-hand axes.
2. "Separate graphs side by side": each unit gets its own graph by default;
   a unit can be put into another graph (e.g. psi + Torr together).
3. A fixed Y range stays with its unit when the graphs are rearranged.
4. Grid lines are switched per unit; the default is on for a graph's left
   axis, off for a right-hand one.
5. The choices are written to the settings and read back by a new panel.
6. One PV selected = one graph, whatever the split setting.
7. The graphs share the time axis.

Offscreen Qt, nothing is shown:
    python testing/test_graph_split_and_grid.py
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

    def __init__(self, settings=None):
        self.pvs = []
        self.runtime = {}
        self.settings = settings if settings is not None \
            else dict(mt.DEFAULT_SETTINGS)
        self.settings["graph_window_minutes"] = 60
        self.persisted = 0

    def extend_backfill(self):
        pass

    def persist(self):
        self.persisted += 1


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


def _panel(settings=None):
    win = _Win(settings)
    t0 = 1_790_000_000 * 10**9
    _add_pv(win, "T1", "DegC", list(np.linspace(10, 20, 50)), t0)
    _add_pv(win, "T2", "DegC", list(np.linspace(12, 18, 50)), t0)
    _add_pv(win, "He", "PSI", list(np.linspace(2000, 2100, 50)), t0)
    _add_pv(win, "Vac", "Torr", list(np.linspace(1e-3, 5e-3, 50)), t0)
    panel = mt.GraphPanel(win)
    panel.refresh_combo()
    panel.combo.setCurrentIndex(0)          # All PVs
    panel.resize(1400, 500)
    panel.redraw()
    panel.canvas.draw()
    return win, panel


def _units(panel):
    return [g["units"] for g in panel._graphs]


def _one_graph_settings():
    s = dict(mt.DEFAULT_SETTINGS)
    s["graph_split"] = "one"
    return s


def test_default_is_one_graph_per_unit():
    print("default")
    _win, panel = _panel()
    check("one graph per unit on a fresh start", len(panel._graphs) == 3)


def test_one_graph():
    print("all in one graph")
    _win, panel = _panel(_one_graph_settings())
    check("one graph", len(panel._graphs) == 1)
    check("two right-hand axes", len(panel._extra_axes) == 2)
    check("temperature on the left", panel._axis_unit[panel.ax] == "degc")
    check("all curves drawn", len(panel._curve_rows) == 4)


def test_split():
    print("separate graphs")
    win, panel = _panel()
    panel._set_split(True)
    panel.canvas.draw()
    check("three graphs", len(panel._graphs) == 3)
    check("no right-hand axes", not panel._extra_axes)
    check("order: °C, psi, Torr",
          _units(panel) == [["degc"], ["psi"], ["torr"]])
    check("graphs sit left to right without overlapping",
          all(panel._graphs[i]["ax"].get_position().x1
              < panel._graphs[i + 1]["ax"].get_position().x0
              for i in range(2)))
    check("a value box per curve", len(panel._val_anns) == 4)
    check("a time box per graph", len(panel._x_anns) == 3)
    check("one crosshair line pair per graph",
          len(panel._vlines) == 3 and len(panel._hlines) == 3)
    check("saved to settings", win.settings["graph_split"] == "units")

    # The time axis is shared.
    lo, hi = panel.ax.get_xlim()
    panel.ax.set_xlim(lo, lo + (hi - lo) / 2)
    check("zoom in one graph moves the others",
          panel._graphs[2]["ax"].get_xlim() == panel.ax.get_xlim())

    # psi and Torr together in graph 2.
    panel._set_unit_slot("torr", 2)
    panel.canvas.draw()
    check("two graphs", len(panel._graphs) == 2)
    check("psi + Torr in graph 2", _units(panel) == [["degc"], ["psi", "torr"]])
    check("Torr on a right-hand axis of graph 2",
          panel._graphs[1]["extra"]
          and panel._axis_unit[panel._graphs[1]["extra"][0]] == "torr")
    p0 = panel._graphs[0]["ax"].get_position()
    p1 = panel._graphs[1]["ax"].get_position()
    check("graph 2 keeps room for its right-hand axis", p1.x1 < 0.95)
    check("graphs do not overlap", p0.x1 < p1.x0)

    # Torr's fixed range follows it from graph 3 into graph 2's twin.
    panel._extra_yaxis["torr"] = (0.0, 1.0)
    panel.redraw()
    torr_ax = panel._axis_of_key("torr")
    check("fixed range stays with its unit",
          torr_ax is not None and torr_ax.get_ylim() == (0.0, 1.0))

    # Back to one graph.
    panel._set_split(False)
    check("back to one graph", len(panel._graphs) == 1
          and len(panel._extra_axes) == 2)
    check("fixed range still on Torr",
          panel._axis_of_key("torr").get_ylim() == (0.0, 1.0))


def test_grid():
    print("grid lines per unit")
    win, panel = _panel(_one_graph_settings())

    def on(ax):
        return any(ln.get_visible() for ln in ax.yaxis.get_gridlines())

    psi_ax = panel._axis_of_key("psi")
    check("left axis has grid lines by default", on(panel.ax))
    check("right-hand axis has none by default", not on(psi_ax))
    panel._set_grid_unit("psi", True)
    check("psi grid switched on", on(panel._axis_of_key("psi")))
    check("Torr untouched", not on(panel._axis_of_key("torr")))
    panel._set_grid_unit("degc", False)
    check("temperature grid switched off", not on(panel.ax))
    check("saved to settings",
          win.settings["graph_grid_units"] == {"psi": True, "degc": False})
    panel._set_split(True)
    panel.canvas.draw()
    check("psi keeps its grid in its own graph",
          on(panel._axis_of_key("psi")))
    check("temperature still off", not on(panel.ax))
    check("Torr's own graph: grid on by default",
          on(panel._axis_of_key("torr")))
    panel._set_unit_slot("torr", 2)
    check("Torr on a right-hand axis: no grid by default",
          not on(panel._axis_of_key("torr")))


def test_settings_round_trip():
    print("settings read back")
    win, panel = _panel()
    panel._set_split(True)
    panel._set_unit_slot("torr", 2)
    panel._set_grid_unit("torr", True)
    _win2, panel2 = _panel(dict(win.settings))
    check("split read back", panel2._split)
    check("graph numbers read back",
          _units(panel2) == [["degc"], ["psi", "torr"]])
    check("grid read back", panel2._grid_units.get("torr") is True)


def test_single_pv():
    print("one PV selected")
    _win, panel = _panel()
    panel._set_split(True)
    panel.select_pv("He")
    check("one graph", len(panel._graphs) == 1)
    check("its unit", panel._axis_unit.get(panel.ax) == "psi")
    panel.select_pv(None)
    check("All PVs splits again", len(panel._graphs) == 3)


def test_cursor_and_menus():
    print("cursor and menus")
    from PySide6.QtWidgets import QMenu
    _win, panel = _panel()
    panel._set_split(True)
    panel.canvas.draw()

    class _Ev:
        pass

    ev = _Ev()
    bb = panel._graphs[1]["ax"].bbox
    ev.x, ev.y = (bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2
    raised = None
    try:
        panel._draw_cursor(ev)
    except Exception as e:                   # noqa: BLE001
        raised = e
    check(f"cursor draws over graph 2 ({raised!r})", raised is None)
    names = [s[3] for s in panel._snap_series]
    he = panel._val_anns[names.index("He")]
    t1 = panel._val_anns[names.index("T1")]
    check("He's value box shown at its curve, ~2050",
          he.get_visible() and 2000 <= float(he.get_text().split()[0]) <= 2100)
    check("He's box is the highlighted one",
          he.get_fontweight() == "bold")
    check("graph 1 boxes hidden", not t1.get_visible()
          and not panel._x_anns[0].get_visible())
    check("time box on graph 2's X axis",
          panel._x_anns[1].get_visible()
          and panel._x_anns[1].get_text().count(":") == 2)
    ya = panel._y_anns[1][0][1]
    lo, hi = panel._graphs[1]["ax"].get_ylim()
    check("Y-axis box gives the mouse height in psi",
          ya.get_visible()
          and abs(float(ya.get_text().replace(",", "")) - (lo + hi) / 2)
          < (hi - lo) * 0.02)
    check("all vertical lines shown, horizontal only in graph 2",
          all(v.get_visible() for v in panel._vlines)
          and panel._hlines[1].get_visible()
          and not panel._hlines[0].get_visible())
    menu = QMenu()
    panel._add_view_actions(menu)
    titles = [a.text() for a in menu.actions()]
    check("Graphs and Grid lines menus present",
          "Graphs" in titles and "Grid lines" in titles)
    graphs = next(a.menu() for a in menu.actions() if a.text() == "Graphs")
    rows = [a.text() for a in graphs.actions()]
    check("a row per unit in Graphs",
          sum(1 for r in rows if r.endswith(" in")) == 3)
    grid = next(a.menu() for a in menu.actions() if a.text() == "Grid lines")
    check("a row per unit in Grid lines", len(grid.actions()) == 3)
    # Legends inside the plots, one per graph.
    panel._set_pv_panel(False)
    check("one in-plot legend per graph", len(panel._legends) == 3)


def main() -> int:
    QApplication.instance() or QApplication([])
    test_default_is_one_graph_per_unit()
    test_one_graph()
    test_split()
    test_grid()
    test_settings_round_trip()
    test_single_pv()
    test_cursor_and_menus()
    print("ALL OK" if OK else "FAILED")
    return 0 if OK else 1


if __name__ == "__main__":
    raise SystemExit(main())
