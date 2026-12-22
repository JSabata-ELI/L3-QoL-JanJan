"""Y axes: Shown / Names hidden / Hidden (10.12.2026, for more graph room;
"Names hidden" replaced "Lines only" 17.12.2026).

* "nonames" keeps every axis line and its numbers but drops the PV names,
  so its left margin is smaller than "full".
* "hidden" gives the smallest margin: no numbers, no titles, no axis lines.
* An old saved "lines" reads as "nonames".
* The choice is a graph option: it travels in the look profile.
* The strip button and the graph's right-click menu offer the three choices
  (the right-click one is the way in the focus / full-screen window).

Headless, network mocked (same fake archive as test_shot_count_selection):

    python testing/test_y_axes_modes.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QDialog, QMenu, QMessageBox   # noqa: E402

import cpva_core                                 # noqa: E402
import main as css                               # noqa: E402
import test_shot_count_selection as shots        # noqa: E402

check = shots.check
FAILURES = shots.FAILURES


def _draw(w, mode):
    w._graph_opts["y_axes"] = mode
    w._plot_graph_impl()
    fig = w._mpl_figure
    labels = sum(1 for ax in w._graph_axes
                 for t in ax.get_yticklabels() if t.get_visible() and t.get_text())
    titles = sum(1 for ax in w._graph_axes if ax.yaxis.label.get_text())
    spines = sum(1 for ax in w._graph_axes if ax.spines["left"].get_visible())
    return fig.subplotpars.left, labels, titles, spines


def main() -> int:
    print("test_y_axes_modes")
    for mod in (cpva_core, css):
        for fn in ("cpva_fetch_samples", "cpva_fetch_samples_chunked"):
            if hasattr(mod, fn):
                setattr(mod, fn, shots._fake)
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
    for fn in ("save_config", "save_presets", "save_condition_presets",
               "save_custom_pvs"):
        setattr(css, fn, lambda *a, **k: None)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QDialog.exec = lambda self, *a, **k: QDialog.DialogCode.Rejected

    w, _shots, ok = shots._make_widget(30, 0)
    if not ok:
        return 1
    n = len(w._graph_axes)
    full = _draw(w, "full")
    nonames = _draw(w, "nonames")
    hidden = _draw(w, "hidden")
    check("full: titles on every axis", full[2] == n, str(full))
    check("nonames: smaller left margin than full", nonames[0] < full[0],
          f"{nonames[0]:.4f} vs {full[0]:.4f}")
    check("nonames: no titles, numbers and every axis line kept",
          nonames[2] == 0 and nonames[1] > 0 and nonames[3] == n, str(nonames))
    check("hidden: smallest left margin", hidden[0] <= nonames[0], f"{hidden[0]:.4f}")
    check("hidden: no titles, no numbers, only the plot frame's line",
          hidden[2] == 0 and hidden[1] == 0 and hidden[3] == 1, str(hidden))
    check("hidden: no Y readout boxes left of the plot",
          w._y_cursor_anns == [])
    check("an old saved 'lines' reads as 'nonames'",
          css._y_axes_mode({"y_axes": "lines"}) == "nonames")

    look = w._current_style_payload()
    check("the look profile carries the mode",
          look.get("graph_opts", {}).get("y_axes") == "hidden")

    menu = QMenu()
    w._fill_y_axes_menu(menu)
    acts = menu.actions()
    check("the menu offers the three choices, the current one ticked",
          [a.text() for a in acts] == [t for _m, t in css._Y_AXES_MODES]
          and [a.isChecked() for a in acts] == [False, False, True])
    acts[0].trigger()
    check("picking 'Show Y axes' sets the option",
          w._graph_opts.get("y_axes") == "full")
    check("the strip has the Y axes button", "yaxes" in w._gstrip_btns)
    shots._close(w)

    if FAILURES:
        print("\nFAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("\nall passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
