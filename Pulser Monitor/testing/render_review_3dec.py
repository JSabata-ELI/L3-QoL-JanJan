"""Render the views changed on 3 Dec 2026 to be looked at: Statistics and Rates & trends
(All page of two synthetic arrays: DA names and colours, Blinks per array, Day/Week/Month,
no text on the rate band, no labels on "Where the time went" + one legend entry hovered,
log scale on), and the sidebar's one time table mid-way through a library job.

QT_QPA_PLATFORM=minimal:enable_fonts — real fonts, nothing on screen, focus never taken.
Nothing is written but the PNGs.

    python testing/render_review_3dec.py [--out DIR]
"""
import argparse
import copy
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from test_year_view import _analysis  # noqa: E402

NS = pm._NS_PER_S


def _two_arrays() -> dict:
    a1 = _analysis()
    lo, hi = int(a1.times_ns[0]), int(a1.times_ns[-1]) + 1
    mid = lo + 86400 * NS
    a1.rate_spans = {pm.RR_LOW: [(lo, mid)], pm.RR_HIGH: [(mid, hi)]}
    a2 = copy.deepcopy(a1)
    # DA2 blinks more: the same pulsers, an extra blink each day.
    for s in a2.stats:
        extra = []
        for e in s.events:
            e2 = copy.deepcopy(e)
            e2.start_ns += 1800 * NS
            e2.recovery_ns += 1800 * NS
            e2.last_dark_ns += 1800 * NS
            e2.prev_ns += 1800 * NS
            extra.append(e2)
        s.events = sorted(s.events + extra, key=lambda e: e.start_ns)
        s.blinks = len(s.events)
    return {"PD1M1": a1, "PD2M1": a2}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "pulser_review_3dec"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    data = _two_arrays()

    st = pm._StatsTab()
    st.resize(1700, 1000)
    st.update_all(data)
    st.show()
    app.processEvents()
    st._canvas.draw()
    app.processEvents()
    st.grab().save(str(out / "stats_all.png"))
    # A legend entry of "Where the time went" hovered: its notes over the bars.
    ax = st._use_ax
    notes = ax._legend_notes("full power") if ax is not None else []
    st._canvas.draw()
    app.processEvents()
    st.grab().save(str(out / "stats_all_legend_hover.png"))
    for n in notes:
        n.remove()

    rt = pm._RatesTab()
    rt.resize(1700, 1000)
    rt.update_all(data)
    rt.show()
    app.processEvents()
    rt._canvas.draw()
    rt._hcanvas.draw()
    app.processEvents()
    rt.grab().save(str(out / "rates_all.png"))

    w = pm.PulserMonitorWidget()
    w.resize(1900, 1050)
    w.show()
    app.processEvents()
    w._set_report_busy(True, "Library: reading")
    w._report_mb = (512.0, 1336.0)
    w._report_t0 -= 29.0
    w._update_report_stats()
    w._set_report_busy(False, "")
    w._time_table_continue(w._report_t0 - 95.0, "analysing")
    w._prog.setRange(0, 0)
    w._prog.setVisible(True)
    w._status_lbl.setText("Analysing DA4 (4/4)…")
    app.processEvents()
    w.grab().save(str(out / "sidebar_time_table.png"))
    w._time_table_stop()
    print(out)


if __name__ == "__main__":
    main()
