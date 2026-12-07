"""The value boxes of the signal under the mouse (Graph settings →
"Signal under the mouse").

  * Highlighted: the nearest curve's boxes (at the cursor line and at its
    Y axis) are bigger and bold, every other box is 2 px smaller;
  * Only this one: only the nearest curve's boxes are shown;
  * Off: every box looks the same;
  * the overlay paints the focused box with a bold font;
  * a click still picks the same signal as before.

No network. Headless (offscreen), no window takes the focus:

    python testing/test_cursor_focus.py
"""
import os
import sys
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import test_smoke as smoke                      # noqa: E402
import cpva_core                                # noqa: E402
import main as app_main                         # noqa: E402
from matplotlib.backend_bases import MouseEvent  # noqa: E402

PVS = [f"L3-FOCUS-{i:02d}:Energy" for i in range(3)]
_fails = []


def check(name, ok):
    print(("  ok   " if ok else "  FAIL ") + name)
    if not ok:
        _fails.append(name)


def _fake_adaptive(pvs, start_ns, end_ns, count=None, **_k):
    """Flat-ish traces, a different level per PV."""
    n = 200
    span = end_ns - start_ns
    out = {}
    for j, pv in enumerate(pvs):
        rows = []
        for i in range(n):
            v = 10.0 * (j + 1) + (i % 5) * 0.1
            rows.append({"time": start_ns + span * i // n, "value": v,
                         "minimum": v, "maximum": v,
                         "metaData": {"units": "J"}})
        out[pv] = rows
    return out, {}, None


cpva_core.cpva_fetch_many_adaptive = _fake_adaptive
cpva_core.cpva_fetch_last_before_many = lambda *a, **k: {}


def _hover(w, i):
    """Put the mouse on curve i, a third of the way across the plot.
    Returns the display (x, y)."""
    ax = w._graph_axes[i]
    bb = ax.get_window_extent()
    x = bb.x0 + (bb.x1 - bb.x0) / 3.0
    arr, vals = w._graph_raw_np[i]
    xd = float(ax.transData.inverted().transform((x, 0.0))[0])
    import numpy as np
    k = max(0, int(np.searchsorted(arr, xd, side="right")) - 1)
    y = float(ax.transData.transform((arr[k], vals[k]))[1])
    w._mouse_last_event = MouseEvent("motion_notify_event", w._mpl_canvas, x, y)
    w._process_mouse_move()
    smoke._app.processEvents()
    return x, y


def _is_bold(ann):
    return ann.get_fontweight() in ("bold", 700)


def main() -> int:
    smoke._install_network_mock()
    smoke._install_dialog_mocks()
    w = smoke._new_widget()
    smoke._set_pvs(w, PVS)
    now = app_main.datetime.now()
    w._dt_from, w._dt_to = now - timedelta(hours=1), now
    w.resize(1400, 900)
    w.show()
    smoke._app.processEvents()
    smoke._load_and_wait(w)
    w._plot_graph()
    smoke._app.processEvents()
    w._mpl_canvas.draw()
    w._cursor_active = True

    texts = w._crosshair_texts
    yanns = {id(ax): ann for ax, ann, _s in w._y_cursor_anns}
    check("default setting is Highlighted",
          w._graph_opts.get("cursor_focus") == "highlight")
    base = texts[0].get_fontsize()

    print("\nHighlighted")
    w._graph_opts["cursor_focus"] = "highlight"
    for i in range(len(PVS)):
        _hover(w, i)
        others = [j for j in range(len(PVS)) if j != i]
        check(f"curve {i}: its value box bold and bigger",
              _is_bold(texts[i]) and texts[i].get_fontsize() > base)
        small = base - 2.0 * 72.0 / w._mpl_figure.dpi      # 2 px smaller
        check(f"curve {i}: other value boxes not bold, 2 px smaller, shown",
              all(not _is_bold(texts[j])
                  and abs(texts[j].get_fontsize() - small) < 1e-6
                  and texts[j].get_visible() for j in others))
        yi = yanns.get(id(w._graph_axes[i]))
        check(f"curve {i}: its Y-axis box bold",
              yi is not None and _is_bold(yi))
        check(f"curve {i}: other Y-axis boxes normal",
              all(not _is_bold(yanns[id(w._graph_axes[j])]) for j in others
                  if id(w._graph_axes[j]) in yanns))

    # The overlay paints the focused box with a bold font, the rest normal.
    ov = w._mpl_canvas.cursor_overlay
    bolds = [b for b in ov._boxes if b[3].bold()]
    check("overlay: bold boxes = the focused value box + its Y-axis box",
          len(bolds) == 2)

    print("\nOnly this one")
    w._graph_opts["cursor_focus"] = "only"
    _hover(w, 1)
    check("only the focused value box shown",
          texts[1].get_visible() and not texts[0].get_visible()
          and not texts[2].get_visible())
    shown_y = [a for a in yanns.values() if a.get_visible()]
    check("only the focused Y-axis box shown",
          len(shown_y) == 1 and shown_y[0] is yanns[id(w._graph_axes[1])])

    print("\nOff")
    w._graph_opts["cursor_focus"] = "off"
    _hover(w, 1)
    check("every value box normal and shown",
          all(not _is_bold(t) and t.get_fontsize() == base and t.get_visible()
              for t in texts))
    check("every Y-axis box normal",
          all(not _is_bold(a) for a in yanns.values()))

    print("\nClick")
    for i in range(len(PVS)):
        x, y = _hover(w, i)
        check(f"click on curve {i} picks it", w._pv_at_click(x, y) == PVS[i])

    print("\nSettings dialog")
    dlg = app_main._GraphSettingsDialog(dict(w._graph_opts, cursor_focus="only"))
    check("dialog shows the stored mode",
          dlg.w_focus.currentData() == "only")
    dlg.w_focus.setCurrentIndex(dlg.w_focus.findData("highlight"))
    check("dialog returns the picked mode",
          dlg._collect().get("cursor_focus") == "highlight")
    dlg.deleteLater()

    w.close()
    print(f"\n{'ALL OK' if not _fails else str(len(_fails)) + ' FAILED'}")
    return 1 if _fails else 0


if __name__ == "__main__":
    sys.exit(main())
