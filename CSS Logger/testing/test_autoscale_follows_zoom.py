"""
Graph tab: an Autoscale'd PV fits its Y axis to the time range on screen.

Reported 13.11.2026: data running 0…100, zoomed onto a stretch where the value
only moves 0…1 — the trace stayed a flat line, the Y axis never changed. The Y
range was computed once from the whole loaded window and a time zoom touched X
only.

What this pins:
  * a right-drag zoom refits an Autoscale'd PV to what is visible;
  * a PV without Autoscale keeps the range it had (the whole window);
  * going back to the full range brings the full Y range back;
  * a zoom onto a stretch with no sample inside still fits the value held
    forward from the last sample before it;
  * while the toolbar's Zoom rectangle is pressed in, Y is left alone.

Runs headless (offscreen) with the network mocked, as test_smoke does.
"""
import os
import sys
import pathlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))

import numpy as np                          # noqa: E402
import test_smoke as ts                     # noqa: E402  (helpers + mocks)

A, B = "L3-TEST-A:Energy", "L3-TEST-B:Energy"


def _span(ax):
    lo, hi = ax.get_ylim()
    return hi - lo


def _setup():
    w = ts._loaded_widget((A, B))
    w._pv_settings.setdefault(A, {})["auto_scale"] = True
    w._pv_settings.setdefault(B, {})["auto_scale"] = False
    w._plot_graph()
    ts._app.processEvents()
    x0, x1 = w._graph_axes[0].get_xlim()
    # Synthetic trace on both PVs: 0…100 in the first half, 0…1 in the second.
    t = np.linspace(x0, x1, 2000)
    v = np.where(t < x0 + 0.5 * (x1 - x0),
                 50 + 50 * np.sin(np.arange(t.size) / 7.0),
                 0.5 + 0.5 * np.sin(np.arange(t.size) / 7.0))
    for i in range(2):
        w._graph_raw[i] = (t, v.copy())
        w._graph_env[i] = (v.copy(), v.copy())
    w._refit_autoscale_to_view(draw=False)
    return w, x0, x1


def test_zoom_refits_autoscale_only():
    w, x0, x1 = _setup()
    ax_a, ax_b = w._graph_axes[0], w._graph_axes[1]
    assert _span(ax_a) > 100, ax_a.get_ylim()
    b_before = ax_b.get_ylim()
    w._on_zoom_select(x0 + 0.6 * (x1 - x0), x0 + 0.9 * (x1 - x0))
    lo, hi = ax_a.get_ylim()
    assert _span(ax_a) < 2.0 and lo < 0.0 < 1.0 < hi, (lo, hi)
    assert ax_b.get_ylim() == b_before, (b_before, ax_b.get_ylim())
    # Back to the full range: the full Y range comes back.
    ax_a.set_xlim(x0, x1)
    assert _span(ax_a) > 100, ax_a.get_ylim()
    w.close()


def test_sparse_view_holds_the_last_value():
    w, x0, x1 = _setup()
    t = np.array([x0, x0 + 0.1 * (x1 - x0)])
    v = np.array([100.0, 7.0])
    w._graph_raw[0] = (t, v)
    w._graph_env[0] = (v.copy(), v.copy())
    w._on_zoom_select(x0 + 0.6 * (x1 - x0), x0 + 0.9 * (x1 - x0))
    lo, hi = w._graph_axes[0].get_ylim()
    assert lo < 7.0 < hi and hi - lo < 10, (lo, hi)
    w.close()


def test_toolbar_zoom_rectangle_keeps_manual_y():
    w, x0, x1 = _setup()
    ax_a = w._graph_axes[0]
    tb = w._graph_toolbar
    tb.zoom()                                   # Zoom rectangle pressed in
    try:
        ax_a.set_ylim(-5, 5)
        ax_a.set_xlim(x0 + 0.6 * (x1 - x0), x0 + 0.9 * (x1 - x0))
        assert ax_a.get_ylim() == (-5, 5), ax_a.get_ylim()
    finally:
        tb.zoom()                               # released again
    w.close()


if __name__ == "__main__":
    ts._install_dialog_mocks()
    fails = 0
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        try:
            t()
            print("PASS ", t.__name__)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print("FAIL ", t.__name__, exc)
            fails += 1
    print(f"{len(tests) - fails}/{len(tests)} passed.")
    sys.exit(1 if fails else 0)
