"""Screenshot the Trips tab and the 'Repeat message' row of Edit PV.

Made-up trips, a stand-in for the monitor (no polling, no chat listener, no
files written), the program's own stylesheet. Windows are shown without
taking the keyboard focus.

    set QT_QPA_PLATFORM=windows
    python testing/shot_trips_tab.py [out_folder]

Offscreen rendering is not used on purpose - it has no fonts and lies about
text size.
"""
from __future__ import annotations

import os
import random
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import cpva_api as api  # noqa: E402
import monitor_tab as mt  # noqa: E402
import main as app_main  # noqa: E402
import trips as tl  # noqa: E402
import trips_tab  # noqa: E402

MIN = 60 * 10**9
HOUR = 60 * MIN


def _fake_trips(now: int) -> list:
    rnd = random.Random(7)
    pvs = [("L3-UTIL-PPS03-909:Pressure", "Helium bottle - pressure",
            "Utilities", "PSI", "low", 350.0, 300.0),
           ("L3-UTIL-CHL03-001:Temp", "DA1 Chiller", "Chillers", "DegC",
            "high", 24.0, 25.0),
           ("L3-UTIL-CHL03-003:Temp", "DA3 Chiller", "Chillers", "DegC",
            "high", 24.0, 25.0),
           ("L3-HALL:Humidity", "Hall humidity", "Hall", "%", "high",
            55.0, 60.0)]
    out = []
    for _ in range(46):
        pv, name, grp, units, side, warn, alarm = rnd.choice(pvs)
        start = now - rnd.randint(1, 29 * 24) * HOUR - rnd.randint(0, 59) * MIN
        dur = rnd.choice([3, 8, 15, 40, 90, 300]) * MIN
        level = tl.ALARM if rnd.random() < 0.25 else tl.WARNING
        lim = alarm if level == tl.ALARM else warn
        worst = lim - rnd.uniform(1, 12) if side == "low" else \
            lim + rnd.uniform(0.1, 1.5)
        out.append(tl.Trip(pv=pv, name=name, group=grp, units=units,
                           start_ns=start, end_ns=start + dur, level=level,
                           side=side, limit=lim, worst=worst,
                           alarm_ns=dur // 2 if level == tl.ALARM else 0,
                           messages=1 + dur // HOUR + 1,
                           rule="running" if "Chiller" in name and
                           rnd.random() < 0.5 else "",
                           vmin=worst, vmax=worst))
    out.sort(key=lambda t: t.start_ns)
    ongoing = tl.Trip(pv=pvs[0][0], name=pvs[0][1], group="Utilities",
                      units="PSI", start_ns=now - 26 * HOUR,
                      level=tl.WARNING, side="low", limit=350.0,
                      worst=338.4, messages=27, vmin=338.4, vmax=349.0)
    return out + [ongoing]


def _no_focus(w):
    w.setAttribute(Qt.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)


def main(argv):
    out_dir = argv[1] if len(argv) > 1 else HERE
    app = QApplication(sys.argv)
    app.setStyleSheet(app_main.app_stylesheet())
    app.setPalette(app_main._light_palette())
    now = api.now_ns()
    data = _fake_trips(now)
    mon = types.SimpleNamespace(
        all_trips=lambda: data, pvs=[], _trips_version=1,
        _log=lambda m: print("log:", m))

    tab = trips_tab.TripsTab(mon)
    _no_focus(tab)
    tab.resize(1600, 900)
    tab.move(40, 40)
    tab.show()

    # Edit PV: a stand-in parent with what the dialog reads.
    pv = mt.PVConfig(name="L3-UTIL-PPS03-909:Pressure",
                     display_name="Helium bottle - pressure", units="PSI",
                     group="Utilities", enabled=True, warn_low=350.0,
                     alarm_low=300.0, repeat_minutes=1440.0)
    parent = QWidget()
    parent.settings = dict(mt.DEFAULT_SETTINGS)
    parent.pvs = [pv]
    parent._global_valid_range = lambda p, units=None: (None, None, "default")
    parent._pv_units_of = lambda p: p.units
    parent._gate_value = lambda name: None
    parent.runtime = {}
    dlg = mt.PVEditDialog(parent, pv)
    _no_focus(dlg)
    dlg.move(200, 80)
    dlg.show()

    def shoot():
        p1 = os.path.join(out_dir, "trips_tab.png")
        tab.grab().save(p1)
        p2 = os.path.join(out_dir, "edit_pv_repeat.png")
        dlg.grab().save(p2)
        # The drop-down's list is not opened: a popup grabs the keyboard.
        print("saved", p1, p2)
        print("choices:", [dlg.repeat_combo.itemText(i)
                           for i in range(dlg.repeat_combo.count())])
        app.quit()

    QTimer.singleShot(1200, shoot)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
