"""
Renders the Graph tab with real fonts and nothing on screen: the three Y-axes
modes (Shown / Names hidden / Hidden), the statistics strip with its Shots
card, reference lines (horizontal + vertical) on the graph, the Reference
Lines window with its style pictures, and step 2 of placing a line by click.

Run:  python probe_y_axes_and_shots_look.py [output folder]
Writes yaxes_full.png, yaxes_nonames.png, yaxes_hidden.png, stats_strip.png,
ref_lines_graph.png, ref_lines_dialog.png, ref_lines_style_popup.png,
ref_pick_step2.png (default: the system temp folder).
"""
import os
import pathlib
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE))

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox   # noqa: E402

_app = QApplication.instance() or QApplication([])
import cpva_core                                  # noqa: E402
import main as css                                # noqa: E402
import test_shot_count_selection as shots         # noqa: E402

css.install_app_look(_app)
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir())
out.mkdir(parents=True, exist_ok=True)

for mod in (cpva_core, css):
    for fn in ("cpva_fetch_samples", "cpva_fetch_samples_chunked"):
        if hasattr(mod, fn):
            setattr(mod, fn, shots._fake)
css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
for fn in ("save_config", "save_presets", "save_condition_presets", "save_custom_pvs"):
    setattr(css, fn, lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QDialog.exec = lambda self, *a, **k: QDialog.DialogCode.Rejected

w, shot_times, ok = shots._make_widget(30, 0)
w.resize(1500, 950)
w.show()
shots._pump(0.5)
w._on_span_select(shots._num(shot_times[0] - 10**9), shots._num(shot_times[-1] + 10**9))
shots._pump(0.5)

for mode in ("full", "nonames", "hidden"):
    w._apply_graph_opts({"y_axes": mode})
    w._plot_graph_impl()          # now, not on the deferred redraw timer
    w._mpl_canvas.draw()
    shots._pump(1.0)
    w._tab_graph.grab().save(str(out / f"yaxes_{mode}.png"))
w._stats_top_pane.grab().save(str(out / "stats_strip.png"))
w._apply_graph_opts({"y_axes": "full"})
shots._pump(0.5)

# Reference lines (17.12.2026): one horizontal, one fixed-time and one
# before-now vertical line on the graph; the dialog with style pictures.
x_lo, x_hi = w._graph_axes[0].get_xlim()
mid_ns = int((x_lo + 0.4 * (x_hi - x_lo) - css._mpl_epoch_num()) * css._NS_PER_DAY)
w._ref_lines = [
    {"label": "limit", "pv": w._graph_pvs[1], "y": 1.0, "style": "dotted",
     "color": "#C62828", "width": 1.5},
    {"axis": "x", "label": "start", "anchor": "time", "t_ns": mid_ns,
     "style": "dashed", "color": "#1565C0", "width": 1.5},
    {"axis": "x", "label": "", "anchor": "ago", "ago_s": 300,
     "style": "dash-dot", "color": "#2E7D32", "width": 1.5}]
w._plot_graph()
shots._pump(1.0)
w._tab_graph.grab().save(str(out / "ref_lines_graph.png"))

dlg = css._RefLinesDialog(w._ref_lines, w._graph_ref_pv_choices(), w)
dlg.show()
shots._pump(0.5)
dlg.grab().save(str(out / "ref_lines_dialog.png"))
dlg._rows[0]["style"].showPopup()
shots._pump(0.3)
view = dlg._rows[0]["style"].view()
view.window().grab().save(str(out / "ref_lines_style_popup.png"))
dlg._rows[0]["style"].hidePopup()
dlg.close()

# Placing a line by clicking: step 2 with the second signal chosen.
w._ref_pick = {"stage": 1, "pv": w._graph_pvs[1], "holder": {"result": None},
               "cids": []}
w._set_ref_pick_step(2)
shots._pump(0.5)
w._tab_graph.grab().save(str(out / "ref_pick_step2.png"))
w._cancel_ref_pick()
print("written to", out)
