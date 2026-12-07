"""PV table under the graph: hover highlight, group Show ticks, Y-axis boxes.

  * Resting the pointer on a PV row for 1 s draws that curve twice as wide and
    fades every other one; leaving the table gives every curve its own look
    back. Nothing changes before the second is up. A rebuild keeps it. A PV
    with Show off, or a pointer no longer over the table, fades nothing.
  * The "Original PV" / "Custom PV" bands carry a tick box: all / some / none
    of the group shown, and a click switches Show for that group only, with
    one rebuild.
  * Every Y axis has its own mouse-height box, in its own units, and no two
    boxes cover each other.

Headless, network mocked, no window shown.
Run:  python testing/test_pv_table_hover_and_groups.py
"""
import os
import sys
import time
import pathlib
import types

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))

import test_smoke as ts                       # noqa: E402  (mocks + helpers)
import main as app_main                       # noqa: E402
from PySide6.QtCore import Qt                 # noqa: E402

_fails = []

PV_A, PV_B, PV_C = "L3-TEST-A:Energy", "L3-TEST-B:Energy", "L3-TEST-C:Energy"
CUSTOM = "Sum AB"


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name
          + (f"   [{detail}]" if detail and not ok else ""))
    if not ok:
        _fails.append(name)


def _pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        ts._app.processEvents()
        time.sleep(0.01)


def _loaded(pvs, customs=()):
    ts._install_network_mock()
    ts._install_dialog_mocks()
    w = ts._new_widget()
    w._custom_pvs = [dict(c) for c in customs]
    ts._set_pvs(w, pvs)
    if customs:
        w._sync_pv_list_customs()
    ts._load_and_wait(w)
    # Offscreen the table is never "visible"; the live pointer check is what
    # the hover relies on, so it is answered here.
    w._pointer_on_axis_table = lambda: True
    return w


def _row(w, pv):
    return w._axis_row_pv.index(pv)


def _set_cell(w, pv, col_name, text):
    """Type into a PV-table cell, the way the user does."""
    w._axis_tv.item(_row(w, pv), list(w._axis_tv_cols).index(col_name)).setText(text)
    ts._pump_until(lambda: not w._replot_timer.isActive(), 5)
    _pump(0.2)


def _looks(w):
    return {pv: [(ln.get_linewidth(), ln.get_alpha()) for ln in w._graph_lines[gi]]
            for gi, pv in enumerate(w._graph_pvs)}


# ── 1. hover highlight ───────────────────────────────────────────────────────

def test_hover_highlight():
    print("── hover highlight ──")
    w = _loaded([PV_A, PV_B, PV_C])
    # A user transparency and a smoothed trace must come back exactly.
    _set_cell(w, PV_B, "alpha", "60")
    _set_cell(w, PV_C, "smooth", "3")
    canvas = w._mpl_canvas
    plain = _looks(w)
    check("smoothed PV has two lines", len(plain[PV_C]) == 2, str(plain[PV_C]))

    w._on_axis_row_hover(_row(w, PV_A))
    _pump(0.5)
    check("nothing changes before 1 s", _looks(w) == plain)
    _pump(0.8)
    hl = _looks(w)
    a_w = hl[PV_A][0][0]
    check("hovered curve twice as wide",
          abs(a_w - plain[PV_A][0][0] * 2.0) < 1e-9, f"{plain[PV_A]} -> {hl[PV_A]}")
    check("hovered curve keeps its alpha",
          hl[PV_A][0][1] == plain[PV_A][0][1], str(hl[PV_A]))
    for pv in (PV_B, PV_C):
        ok = all(abs((a1 or 1.0) * 0.35 - (a2 or 1.0)) < 1e-9 and w1 == w2
                 for (w1, a1), (w2, a2) in zip(plain[pv], hl[pv]))
        check(f"other curve faded to 35 % ({pv})", ok, f"{plain[pv]} -> {hl[pv]}")
    check("same canvas — nothing rebuilt", w._mpl_canvas is canvas)

    # Moving on to another row switches almost at once.
    w._on_axis_row_hover(_row(w, PV_B))
    _pump(0.2)
    hl2 = _looks(w)
    check("next row takes over quickly",
          abs(hl2[PV_B][0][0] - plain[PV_B][0][0] * 2.0) < 1e-9
          and abs(hl2[PV_A][0][0] - plain[PV_A][0][0]) < 1e-9, str(hl2))

    # A rebuild while hovering keeps the highlight on the new artists.
    w._plot_graph_impl()
    hl3 = _looks(w)
    check("rebuild keeps the highlight",
          abs(hl3[PV_B][0][0] - plain[PV_B][0][0] * 2.0) < 1e-9, str(hl3[PV_B]))

    # Leaving the table: every curve back to its own look, at once.
    w._on_axis_row_hover(-1)
    check("leaving gives every curve its own look back", _looks(w) == plain,
          f"{plain} vs {_looks(w)}")

    # A lost leave event: the live pointer check clears it.
    w._on_axis_row_hover(_row(w, PV_A))
    _pump(1.2)
    w._pointer_on_axis_table = lambda: False
    w._apply_pv_hover_highlight()
    check("pointer gone from the table → nothing faded", _looks(w) == plain)
    w._pointer_on_axis_table = lambda: True
    w._on_axis_row_hover(-1)

    # A PV with Show off is not on the graph: hovering it fades nothing.
    w._axis_tv.item(_row(w, PV_C), list(w._axis_tv_cols).index("show")) \
        .setCheckState(Qt.CheckState.Unchecked)
    ts._pump_until(lambda: PV_C not in w._graph_pvs, 5)
    _pump(0.3)
    plain2 = _looks(w)
    w._on_axis_row_hover(_row(w, PV_C))
    _pump(1.2)
    check("hidden PV hovered → nothing faded", _looks(w) == plain2)
    w._on_axis_row_hover(-1)
    w.close()


# ── 2. group Show ticks ──────────────────────────────────────────────────────

def test_group_show_ticks():
    print("── group Show ticks ──")
    w = _loaded([PV_A, PV_B], customs=[
        {"name": CUSTOM, "expr": "A+B", "bindings": {"A": PV_A, "B": PV_B}}])
    bands = dict(getattr(w, "_axis_band_group", {}))
    check("two band rows", len(bands) == 2, str(bands))
    if len(bands) != 2:
        w.close()
        return
    (r_orig, g_orig), (r_cust, g_cust) = sorted(bands.items())
    check("bands hold their groups",
          set(g_orig) == {PV_A, PV_B} and g_cust == [CUSTOM], str(bands))
    tv = w._axis_tv

    def state(r):
        return tv.item(r, 0).checkState()

    check("all shown → band ticked", state(r_orig) == Qt.CheckState.Checked)

    # One original hidden → the Original band shows "some".
    show_c = list(w._axis_tv_cols).index("show")
    tv.item(_row(w, PV_A), show_c).setCheckState(Qt.CheckState.Unchecked)
    ts._pump_until(lambda: not w._replot_timer.isActive(), 5)
    _pump(0.3)
    r_orig = next(r for r, g in w._axis_band_group.items() if PV_A in g)
    check("some shown → band partly ticked",
          state(r_orig) == Qt.CheckState.PartiallyChecked, str(state(r_orig)))

    # A click on a partly ticked band shows the whole group.
    rebuilds = []
    orig_apply = w._apply_axis_settings
    w._apply_axis_settings = lambda: (rebuilds.append(1), orig_apply())
    tv.item(r_orig, 0).setCheckState(Qt.CheckState.Checked)
    _pump(0.3)
    check("click shows the whole group",
          w._pv_settings[PV_A]["show"] and w._pv_settings[PV_B]["show"])
    check("…with one rebuild", len(rebuilds) == 1, str(len(rebuilds)))

    # The Custom band hides only the custom PV.
    r_cust = next(r for r, g in w._axis_band_group.items() if CUSTOM in g)
    rebuilds.clear()
    tv.item(r_cust, 0).setCheckState(Qt.CheckState.Unchecked)
    _pump(0.3)
    check("Custom band hides the custom PV",
          w._pv_settings[CUSTOM]["show"] is False)
    check("…and leaves the originals",
          w._pv_settings[PV_A]["show"] and w._pv_settings[PV_B]["show"])
    check("…with one rebuild", len(rebuilds) == 1, str(len(rebuilds)))
    r_cust = next(r for r, g in w._axis_band_group.items() if CUSTOM in g)
    check("band shows none ticked", state(r_cust) == Qt.CheckState.Unchecked)
    w.close()


# ── 3. Y-axis mouse-height boxes ─────────────────────────────────────────────

def test_y_axis_boxes():
    print("── Y-axis boxes ──")
    pvs = [f"L3-TEST-{c}:Energy" for c in "ABCDE"]
    w = _loaded(pvs)
    # Different scales so every axis answers with its own number.
    for k, pv in enumerate(pvs):
        _set_cell(w, pv, "ymin", "0")
        _set_cell(w, pv, "ymax", str(10 ** (k + 1)))
    anns = w._y_cursor_anns
    check("one box per Y axis", len(anns) == len(w._graph_axes),
          f"{len(anns)} boxes, {len(w._graph_axes)} axes")
    ax0 = w._graph_axes[0]
    x_mid = sum(ax0.get_xlim()) / 2.0
    w._mpl_canvas.draw()
    bb = ax0.get_window_extent()
    disp_x = (bb.x0 + bb.x1) / 2.0
    disp_y = bb.y0 + (bb.y1 - bb.y0) * 0.6
    ev = types.SimpleNamespace(inaxes=ax0, xdata=x_mid, x=disp_x, y=disp_y,
                               canvas=w._mpl_canvas)
    w._mouse_last_event = ev
    w._process_mouse_move_impl()

    rects = []
    fs_px = anns[0][1].get_fontsize() * w._mpl_figure.dpi / 72.0
    h = fs_px * 1.5 + 2.0
    for ax, ann, _st in anns:
        want = float(ax.transData.inverted().transform((disp_x, disp_y))[1])
        got = ann.get_text().strip()
        check(f"box value in its own units ({got})",
              ann.get_visible() and got == app_main._fmt_cursor_value(want),
              f"{got!r} vs {app_main._fmt_cursor_value(want)!r}")
        x0 = float(ax.transAxes.transform((ann.get_position()[0], 0))[0])
        y = float(ax.transData.transform((0, ann.get_position()[1]))[1])
        rects.append((x0, x0 + w._cursor_box_width(ann), y))
        check("box inside the plot height", bb.y0 - 1 <= y <= bb.y1 + 1,
              f"{y} not in {bb.y0}..{bb.y1}")
    overlap = [(i, j) for i in range(len(rects)) for j in range(i + 1, len(rects))
               if rects[i][0] < rects[j][1] and rects[j][0] < rects[i][1]
               and abs(rects[i][2] - rects[j][2]) < h - 0.5]
    check("no two boxes cover each other", not overlap, str(overlap))
    w.close()


if __name__ == "__main__":
    test_hover_highlight()
    test_group_show_ticks()
    test_y_axis_boxes()
    print()
    print("ALL PASS" if not _fails else f"{len(_fails)} FAILED: {_fails}")
    sys.exit(1 if _fails else 0)
