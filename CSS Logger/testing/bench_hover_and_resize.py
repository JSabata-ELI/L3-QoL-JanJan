"""How smooth the graph is under the mouse with many PVs loaded.

Measures, on a loaded (not Live) window with N PVs:

  draw     - one full canvas render of the figure
  cursor   - one cursor frame (cross, value boxes, Y-axis boxes, blit)
  same     - one cursor frame when the mouse moved but nothing under it changed
  splitter - one step of dragging the graph / PV-table handle (5 px)
  settle   - the one real render after the drag stops

No network. Headless (offscreen), no window takes the focus:

    python testing/bench_hover_and_resize.py [n_pvs] [span_hours]
"""
import os
import sys
import time
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import test_smoke as smoke                      # noqa: E402
import cpva_core                                # noqa: E402
import main as app_main                         # noqa: E402
from matplotlib.backend_bases import MouseEvent  # noqa: E402

N_PV = int(sys.argv[1]) if len(sys.argv) > 1 else 15
SPAN_H = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
PVS = [f"L3-BENCH-{i:02d}:Energy" for i in range(N_PV)]


def _fake_adaptive(pvs, start_ns, end_ns, count=None, **_k):
    """A thinned read: `count` points per PV, each with a min/max spread."""
    n = int(count or 2000)
    span = end_ns - start_ns
    out = {}
    for j, pv in enumerate(pvs):
        rows = []
        for i in range(n):
            v = 100.0 + 10.0 * ((i * 7 + j) % 13)
            rows.append({"time": start_ns + span * i // n, "value": v,
                         "minimum": v - 3.0, "maximum": v + 3.0,
                         "metaData": {"units": "J"}})
        out[pv] = rows
    return out, {}, None


cpva_core.cpva_fetch_many_adaptive = _fake_adaptive
cpva_core.cpva_fetch_last_before_many = lambda *a, **k: {}


def _median_ms(samples):
    samples = sorted(samples)
    return samples[len(samples) // 2] * 1000.0


def main() -> int:
    smoke._install_network_mock()
    smoke._install_dialog_mocks()
    w = smoke._new_widget()
    smoke._set_pvs(w, PVS)
    now = app_main.datetime.now()
    w._dt_from, w._dt_to = now - timedelta(hours=SPAN_H), now
    w.resize(1600, 950)
    w.show()
    smoke._app.processEvents()
    smoke._load_and_wait(w)
    w._plot_graph()
    smoke._app.processEvents()
    canvas = w._mpl_canvas
    print(f"{N_PV} PVs, {SPAN_H:g} h window, canvas "
          f"{canvas.width()}x{canvas.height()}")

    # ── full render ──────────────────────────────────────────────────────
    t = []
    for _ in range(5):
        t0 = time.perf_counter(); canvas.draw(); t.append(time.perf_counter() - t0)
    print(f"  draw     {_median_ms(t):8.1f} ms")

    # ── cursor frames ────────────────────────────────────────────────────
    ax = w._graph_axes[0]
    bb = ax.get_window_extent()
    x0, x1 = bb.x0 + 20, bb.x1 - 20
    ym = (bb.y0 + bb.y1) / 2.0
    n = 200
    t = []
    for i in range(n):
        x = x0 + (x1 - x0) * i / n
        ev = MouseEvent("motion_notify_event", canvas, x, ym + (i % 7) * 3)
        w._mouse_last_event = ev
        t0 = time.perf_counter()
        w._process_mouse_move()
        smoke._app.processEvents()  # the screen update is part of the frame
        t.append(time.perf_counter() - t0)
    print(f"  cursor   {_median_ms(t):8.1f} ms")

    # The same spot again: nothing under the cursor changed.
    ev = MouseEvent("motion_notify_event", canvas, x0 + 100, ym)
    w._mouse_last_event = ev
    w._process_mouse_move()
    t = []
    for _ in range(50):
        w._mouse_last_event = MouseEvent("motion_notify_event", canvas, x0 + 100, ym)
        t0 = time.perf_counter(); w._process_mouse_move(); t.append(time.perf_counter() - t0)
    print(f"  same     {_median_ms(t):8.1f} ms")

    # ── dragging the graph / PV-table handle ─────────────────────────────
    spl = w._graph_v_splitter
    sizes = spl.sizes()
    held = getattr(w, "_on_graph_splitter_held", None)
    if held is not None:
        held(True)                  # what a press on the handle does
    w._last_render_s = 0.0
    t = []
    for i in range(20):
        a = sizes[0] - 5 * (i + 1)
        t0 = time.perf_counter()
        spl.setSizes([a, sum(sizes) - a])
        smoke._app.processEvents()
        t.append(time.perf_counter() - t0)
    print(f"  splitter {_median_ms(t):8.1f} ms per 5 px step")
    if held is not None:
        held(False)                 # the release
    deadline = time.perf_counter() + 1.0
    while time.perf_counter() < deadline:
        smoke._app.processEvents()
    print(f"  settle   {getattr(w, '_last_render_s', 0.0) * 1000.0:8.1f} ms "
          f"(one render after the drag)")
    w.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
