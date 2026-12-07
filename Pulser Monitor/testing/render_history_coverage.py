"""Render the History tab with days read in part (hollow points, title note) and its
readout, with real fonts and nothing on screen (minimal:enable_fonts).

    python testing/render_history_coverage.py [--out DIR]
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_render_")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from PySide6.QtWidgets import QApplication  # noqa: E402

import main as pm  # noqa: E402
from test_history import make_analysis  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "pulser_review_reading"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    pm._HISTORY.save_result("PD1M1", make_analysis())
    tab = pm._HistoryTab()
    tab.resize(1500, 800)
    tab.show()
    tab.refresh(force=True)
    app.processEvents()
    tab.grab().save(str(out / "history_coverage.png"))
    ax, find = tab._fhover.targets[0]
    m = tab._model
    hit = find(SimpleNamespace(inaxes=ax, xdata=pm._HistoryTab._day_num(m.days[0]) + 0.5,
                               ydata=0))
    print(hit[1] if hit else "no readout")
    print(out)


if __name__ == "__main__":
    main()
