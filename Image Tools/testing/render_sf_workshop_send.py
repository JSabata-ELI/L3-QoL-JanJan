"""Render the Shot Finder's "Send to Workshop" window (Whole day(s)) and a
histogram bar's list with its ➤ Workshop button, to PNGs beside this script.

Real Windows platform (fonts, sizes), windows shown without taking the focus.

    python testing/render_sf_workshop_send.py
"""

import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_TMP = Path(tempfile.mkdtemp(prefix="eli_sf_wk_render_"))
os.environ["APPDATA"] = str(_TMP)

from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

import sf_t                                                     # noqa: E402

HERE = Path(__file__).resolve().parent


def quiet_show(w):
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    w.move(-3000, -3000)
    w.show()
    for _ in range(5):
        QApplication.processEvents()


def day(d, n, img=True):
    rows = []
    for i in range(n):
        dt = datetime(d.year, d.month, d.day, 9, i % 60)
        rows.append({"_dt": dt, "_ns": int(dt.replace(tzinfo=timezone.utc)
                                           .timestamp() * 1e9),
                     "sbw4": f"{10 + 0.01 * i:.2f}"})
    return sf_t._DayResult(d, rows[0] if rows else None, "sbw4", 10.0, 0.0, 10.0, None,
                          rows_in_tol=rows, cam="C02-101-SHG-NF",
                          img_path=Path("x.png") if img else None)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    days = [day(date(2026, 10, 20 + k), 12 + 7 * k) for k in range(4)]
    dlg = sf_t._WorkshopDaysWindow(days[:2], days)
    quiet_show(dlg)
    out1 = HERE / "sf_workshop_send_window.png"
    dlg.grab().save(str(out1))
    dlg._what_btns["every"].setChecked(True)
    QApplication.processEvents()
    out2 = HERE / "sf_workshop_send_window_every.png"
    dlg.grab().save(str(out2))
    dlg.hide()

    sf_t.ShotFinderWidget._UI_STATE_PATH = _TMP / "sf_state.json"
    w = sf_t.ShotFinderWidget()
    w._workshop_ref = object()
    w._show_bin_shot = lambda *a, **k: None
    w._bin_window = w._build_bin_window()
    w._bin_window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w._bin_window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    w._bin_window.raise_ = lambda: None
    shots = [(float(r["sbw4"]), days[0], r) for r in days[0].rows_in_tol]
    w._open_bin_shots(10.0, 10.2, shots)
    w._bin_window.move(-3000, -3000)
    for _ in range(5):
        QApplication.processEvents()
    out3 = HERE / "sf_workshop_bin_list.png"
    w._bin_window.grab().save(str(out3))
    w._bin_window.hide()
    print(out1, out2, out3, sep="\n")


if __name__ == "__main__":
    main()
