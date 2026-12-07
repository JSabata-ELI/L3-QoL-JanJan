"""Screenshot the Settings → Monitoring group (with "Archive timeout (s)").

    set QT_QPA_PLATFORM=windows
    python testing/shot_settings_monitoring.py [out_dir]

Real fonts (not offscreen), the window shown without taking the keyboard
focus. The widget's poll loop, Webex listener and canteen timer are switched
off first, so this copy never reads the archive or answers in a chat room
while another copy of Diagnostic is running.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import monitor_tab as mt  # noqa: E402
import main as app_main  # noqa: E402

for _name in ("_start_polling", "_start_cmd_listener", "_arm_menu_timer",
              "_prefetch_channels"):
    setattr(mt.MonitorWidget, _name, lambda self, *a, **k: None)


def main(argv: list[str]) -> int:
    out_dir = argv[1] if len(argv) > 1 else HERE
    app = QApplication(sys.argv)
    app.setStyleSheet(app_main.APP_STYLESHEET)
    win = mt.MonitorWidget()
    dlg = mt.SettingsDialog(win)
    dlg.setAttribute(Qt.WA_ShowWithoutActivating, True)
    dlg.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
    dlg.resize(980, 900)
    dlg.show()

    def shoot():
        box = dlg.http_timeout.parentWidget()
        path = os.path.join(out_dir, "settings_monitoring.png")
        box.grab().save(path)
        print(f"saved {path}")
        app.quit()

    QTimer.singleShot(900, shoot)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
