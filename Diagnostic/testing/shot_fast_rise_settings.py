"""Screenshot the "rising fast above set point" controls: the four rows in the
Settings window and the "Set point PV" box in Edit PV.

    set QT_QPA_PLATFORM=windows
    python testing/shot_fast_rise_settings.py [out_dir]

Offscreen rendering is not used on purpose - it has no fonts and lies about
text size. The windows are shown without taking the keyboard focus.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PySide6.QtCore import QRect, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import monitor_tab as mt  # noqa: E402
import main as app_main  # noqa: E402


def _no_focus(w) -> None:
    w.setAttribute(Qt.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)


def _rows(widgets, pad=8) -> QRect:
    """The strip of the form holding `widgets` and their labels."""
    host = widgets[0].parentWidget()
    top = min(w.mapTo(host, w.rect().topLeft()).y() for w in widgets) - pad
    bottom = max(w.mapTo(host, w.rect().bottomLeft()).y() for w in widgets) + pad
    return QRect(0, max(0, top), host.width(), bottom - max(0, top))


def main(argv: list[str]) -> int:
    out_dir = argv[1] if len(argv) > 1 else HERE
    app = QApplication(sys.argv)
    app.setStyleSheet(app_main.APP_STYLESHEET)
    win = mt.MonitorWidget()
    sdlg = mt.SettingsDialog(win)
    _no_focus(sdlg)
    sdlg.resize(980, 900)
    sdlg.show()
    pv = next((p for p in win.pvs if p.setpoint_pv),
              mt.PVConfig(name="L3-UTIL-CHL03-003:Temp",
                          setpoint_pv="L3-UTIL-CHL03-003:TempSP"))
    pdlg = mt.PVEditDialog(win, pv)
    _no_focus(pdlg)
    pdlg.show()

    def shoot():
        ws = [sdlg.rise_en, sdlg.rise_above, sdlg.rise_rate, sdlg.rise_shutdown]
        host = ws[0].parentWidget()
        p1 = os.path.join(out_dir, "fast_rise_settings.png")
        host.grab(_rows(ws)).save(p1)
        pws = [pdlg.frozen_chk, pdlg.setpoint_edit]
        p2 = os.path.join(out_dir, "fast_rise_pv_edit.png")
        pws[0].parentWidget().grab(_rows(pws)).save(p2)
        print(f"saved {p1}\nsaved {p2}")
        app.quit()

    QTimer.singleShot(900, shoot)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
