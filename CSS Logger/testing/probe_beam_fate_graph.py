"""Real-archive look at a word signal: L3BT-MSS:Beam_fate over the last week.

Loads it in the CSS Logger widget (never shown), saves the graph as a PNG and
prints the Y tick labels, the PV table numbers and the word under a few times.

    python testing/probe_beam_fate_graph.py [out.png]
"""
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("CSS_LOGGER_TABS_FILE", os.path.join(
    tempfile.mkdtemp(prefix="css_probe_"), "logger_tabs.json"))
os.environ.setdefault("CSS_LOGGER_STATES_FILE", os.path.join(
    tempfile.mkdtemp(prefix="css_probe_states_"), "text_states.json"))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox   # noqa: E402
import main as css                                                  # noqa: E402

PV = "L3BT-MSS:Beam_fate"
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    tempfile.gettempdir(), "beam_fate_graph.png")


def main():
    app = QApplication.instance() or QApplication([])
    try:
        css.install_app_look(app)
    except Exception:
        pass
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
    for fn in ("save_config", "save_presets", "save_condition_presets",
               "save_custom_pvs"):
        setattr(css, fn, lambda *a, **k: None)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QDialog.exec = lambda self, *a, **k: QDialog.DialogCode.Rejected

    w = css.CSSLoggerWidget()
    w.resize(1400, 800)
    w._pv_list.clear()
    w._pv_list.addItem(PV)
    w._update_pv_count()
    if w._master_multiple_edit is not None:
        w._master_multiple_edit.setText("")
    w._custom_pvs = []
    w._set_conditions([])
    now = datetime.now(timezone.utc)
    w._dt_from, w._dt_to = now - timedelta(days=7), now
    w._on_load_clicked()
    deadline = time.time() + 120
    while time.time() < deadline:
        app.processEvents()
        if not w._load_in_flight and w._graph_axes:
            break
        time.sleep(0.02)
    app.processEvents()
    if not w._graph_axes:
        print("no graph")
        return 1
    ax = w._graph_axes[0]
    w._mpl_canvas.draw()
    print("states:", css.state_names(PV))
    print("Y ticks:", [t.get_text() for t in ax.get_yticklabels()])
    print("PV table:", w._pv_stats(PV))
    t, v = w._graph_raw_np[0]
    print("drawn values:", sorted(set(float(x) for x in v if x == x)))
    # At the canvas's own dpi: the axis columns are laid out in its pixels.
    w._mpl_figure.savefig(OUT, dpi=w._mpl_figure.dpi)
    print("saved", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
