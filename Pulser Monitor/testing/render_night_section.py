"""Render the sidebar's "Night scan" section (opened) to a PNG, with a sample last result.

Same platform as render_time_table.py: real fonts, nothing on screen, focus never taken.
%APPDATA% points at a scratch folder, so the real switches are never touched.
    python testing/render_night_section.py      → %TEMP%/pulser_render/night_section.png
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
_TMP = tempfile.mkdtemp(prefix="pm_night_render_")
os.environ["APPDATA"] = _TMP
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

night = Path(_TMP) / "PulserMonitor" / "night"
night.mkdir(parents=True)
(night / "last_run.json").write_text(json.dumps(
    {"started": "2026-12-11T02:00:04", "status": "ok",
     "days": [{"day": "2026-12-09"}, {"day": "2026-12-10"}]}), encoding="utf-8")
(night / "state.json").write_text(json.dumps({"enabled": True, "notify": False}),
                                  encoding="utf-8")

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    out = Path(os.environ.get("TEMP", "C:/Temp")) / "pulser_render"
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    w = pm.PulserMonitorWidget()
    w.resize(1600, 1400)
    sec = w._sections["night"]
    sec.set_expanded(True)
    w.show()
    app.processEvents()
    pix = sec.grab()
    path = out / "night_section.png"
    pix.save(str(path))
    print(path, w._night_chk.isChecked(), w._night_notify_chk.isChecked(),
          repr(w._night_lbl.text()))


if __name__ == "__main__":
    main()
