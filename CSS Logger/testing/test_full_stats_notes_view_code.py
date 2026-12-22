"""
Full statistics window, graph notes and view codes (asked for 18.11.2026).

What this pins:

  Full statistics (full_stats.py)
    * the trend is the slope of a straight-line fit, per hour, and the change
      over the selection; too few values give no trend,
    * the window builds one tile per signal, a double-click target opens one
      signal big and "All signals" goes back,
    * in the CSS Logger the button sits in the statistics heading, is hidden
      while the cards are hidden ("Hide"), and the window gets the very values
      the cards were computed from.

  Notes (graph_notes.py)
    * a note is one file in <share>\\notes, read back by another store; edit
      changes it, delete only marks it deleted (the file stays),
    * a note is drawn on the graph (line + label, a band for a stretch) and is
      found under the mouse on its label.

  View codes (view_code.py)
    * a short code CSSL-XXXXXX is found inside pasted text, stored on the share
      and read back; the long form round-trips without the share,
    * opening a code makes a new setting tab with the same PVs, the same fixed
      period, the same colour, the same zoom and the same selection,
    * a custom PV of the same name but another formula is added renamed, and
      the view uses the renamed one.

Headless (offscreen), archive faked, share and tabs file in temporary folders.

Run:   python testing/test_full_stats_notes_view_code.py
"""
import gc
import os
import pathlib
import sys
import tempfile
import time
from datetime import datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
_TMP = tempfile.mkdtemp(prefix="css_logger_fsnv_")
os.environ["CSS_LOGGER_TABS_FILE"] = os.path.join(_TMP, "logger_tabs.json")
os.environ["CSS_LOGGER_SHARE_DIR"] = os.path.join(_TMP, "share")
os.environ["CPVA_CACHE_DIR"] = ""
os.environ["APPDATA"] = _TMP
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_HERE = pathlib.Path(__file__).resolve().parent
_APP = _HERE.parent
sys.path.insert(0, str(_APP))

import numpy as np

import cpva_core
import full_stats
import graph_notes
import main as app_main
import shared_store
import view_code
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

_app = QApplication.instance() or QApplication([])
FAILURES = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def _fake(channel, start_ns, end_ns, timeout=10.0, count=None):
    n = 60
    step = max(1, (end_ns - start_ns) // n)
    base = 10.0 if channel.endswith("A") else 100.0
    return [{"time": int(start_ns) + i * step, "value": base + float(i % 7),
             "quality": "Original", "metaData": {"units": ""}} for i in range(n)]


cpva_core.cpva_fetch_samples = _fake
for fn in ("save_config", "save_presets", "save_condition_presets"):
    if hasattr(app_main, fn):
        setattr(app_main, fn, lambda *a, **k: None)
_CUSTOM = []
app_main.load_custom_pvs = lambda: [dict(d) for d in _CUSTOM]


def _save_custom(lst):
    _CUSTOM[:] = [{k: v for k, v in d.items() if not str(k).startswith("_")}
                  for d in lst]


app_main.save_custom_pvs = _save_custom
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QDialog.exec = lambda self, *a, **k: QDialog.DialogCode.Rejected


def _pump(seconds=0.0, cond=None):
    deadline = time.time() + seconds
    while True:
        _app.processEvents()
        if cond is not None and cond():
            return True
        if time.time() >= deadline:
            return cond() if cond is not None else True
        time.sleep(0.01)


# ── Full statistics, on its own ──────────────────────────────────────────────

def test_full_stats_numbers_and_window():
    t0 = 1_763_000_000 * 10**9
    t = t0 + np.arange(121) * int(60e9)                 # two hours, one a minute
    v = 100.0 + 0.5 * (t - t0) / 3.6e12                 # +0.5 per hour
    tr = full_stats.trend_of(t, v)
    check("trend = slope per hour", tr is not None and abs(tr[0] - 0.5) < 1e-6,
          str(tr))
    check("change over the selection = slope × span",
          tr is not None and abs(tr[1] - 1.0) < 1e-6)
    check("two values give no trend", full_stats.trend_of(t[:2], v[:2]) is None)
    rows = dict((k, val) for k, val, _tip in full_stats.numbers_of(t, v))
    check("numbers include median, trend and change",
          {"Median", "Trend", "Change", "Std", "P-P"} <= set(rows), str(rows))
    check("trend text in units and percent per hour",
          rows["Trend"].startswith("+0.5") and "%" in rows["Trend"], rows["Trend"])

    win = full_stats.FullStatsWindow()                 # never shown
    entries = [{"key": "A", "name": "Signal A", "color": "#1f77b4",
                "t_ns": t, "v": v, "states": None},
               {"key": "B", "name": "Signal B", "color": "#d62728",
                "t_ns": t, "v": v[::-1].copy(), "states": None}]
    win.set_data(entries, "Selection statistics · test")
    _pump(0.2)
    check("one tile per signal", list(win._tiles) == ["A", "B"])
    win.show_signal("B")
    check("one signal on the whole window", win._stack.currentIndex() == 1
          and win._big_title.text() == "Signal B")
    win.show_signal(None)
    check("All signals goes back to the grid",
          win._stack.currentWidget() is win._scroll)
    win.set_data([], "")
    _pump(2.5, cond=lambda: win._stack.currentWidget() is win._lbl_empty)
    check("no selection says so", win._stack.currentWidget() is win._lbl_empty)
    win.deleteLater()


# ── Notes, on their own ──────────────────────────────────────────────────────

def test_notes_store_and_drawing():
    share = pathlib.Path(os.environ["CSS_LOGGER_SHARE_DIR"])
    st = graph_notes.NotesStore()
    now = time.time_ns()
    n1 = st.add(now - int(600e9), None, "lamp changed")
    n2 = st.add(now - int(1800e9), now - int(1200e9), "alignment\nsecond line")
    _pump(3.0, cond=lambda: len(list((share / "notes").glob("*.json"))) == 2)
    files = list((share / "notes").glob("*.json"))
    check("each note is one file on the share", len(files) == 2, str(files))
    other = graph_notes.NotesStore()
    other.refresh_now()
    texts = sorted(n["text"] for n in other.notes())
    check("another station reads them", texts == ["alignment\nsecond line",
                                                  "lamp changed"], str(texts))
    st.update(n1["id"], text="lamp changed (#3)")
    st.delete(n2["id"])
    _pump(3.0, cond=lambda: (
        (graph_notes.shared_store.read_json(share / "notes" / f"{n2['id']}.json")
         or {}).get("deleted") is True))
    other.refresh_now()
    check("an edit reaches the other station",
          [n["text"] for n in other.notes()] == ["lamp changed (#3)"])
    check("delete only marks the file",
          (share / "notes" / f"{n2['id']}.json").exists()
          and len(other.notes(include_deleted=True)) == 2)

    # Drawing on a date axis.
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=(8, 3), dpi=96)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(1, 1, 1)
    e0 = app_main._mpl_epoch_num()
    lo = e0 + (now - int(3600e9)) / app_main._NS_PER_DAY
    hi = e0 + now / app_main._NS_PER_DAY
    ax.set_xlim(lo, hi)
    fig.canvas.draw()
    notes = [dict(n1, text="lamp changed (#3)"),
             dict(n2, deleted=False)]
    arts = graph_notes.draw_notes(ax, notes, e0, fsize=9)
    kinds = sorted(type(a).__name__ for a, _ in arts)
    check("a moment = line + label, a stretch = band + line + label",
          kinds == sorted(["Line2D", "Text", "Rectangle", "Line2D", "Text"]),
          str(kinds))
    check("the x range is untouched by the notes",
          tuple(ax.get_xlim()) == (lo, hi))
    fig.canvas.draw()
    lab = next(a for a, n in arts if hasattr(a, "get_text")
               and n["id"] == n1["id"])
    bb = lab.get_window_extent()

    class _Ev:
        x = (bb.x0 + bb.x1) / 2
        y = (bb.y0 + bb.y1) / 2
        canvas = fig.canvas
        inaxes = ax
    found = graph_notes.note_at(arts, _Ev())
    check("the note is found under the mouse on its label",
          found is not None and found["id"] == n1["id"])
    check("a long text is cut on the graph, whole in the tooltip",
          graph_notes._cut("x" * 80).endswith("…")
          and "second line" in graph_notes.tooltip_html(n2))


def test_share_late_note_saved_later():
    """The share does not answer at start (15.12.2026): it is looked for again,
    and a note written meanwhile lands on it once it answers."""
    env = os.environ.pop("CSS_LOGGER_SHARE_DIR")
    base = pathlib.Path(_TMP) / "late_share"
    base.mkdir()
    answers = {"up": False}
    real_probe, real_every = shared_store._first_reachable, shared_store.RETRY_EVERY_S
    shared_store._first_reachable = (
        lambda roots, t: str(base) if answers["up"] else "")
    shared_store.RETRY_EVERY_S = 0.0
    try:
        shared_store.reset_for_tests()
        st = graph_notes.NotesStore()
        n = st.add(time.time_ns(), None, "written while the share was away")
        _pump(6.0, cond=lambda: (st.get(n["id"]) or {}).get("_unsaved"))
        check("share away: the note is kept and marked unsaved",
              bool((st.get(n["id"]) or {}).get("_unsaved")), str(st.get(n["id"])))
        answers["up"] = True
        st.refresh_now()
        notes_dir = base.joinpath(*shared_store.SUBDIR, "notes")
        _pump(6.0, cond=lambda: (notes_dir / f"{n['id']}.json").exists())
        check("share back: it is found again without a restart",
              shared_store.folder(0) is not None)
        check("share back: the unsaved note is written to it",
              (notes_dir / f"{n['id']}.json").exists())
        other = graph_notes.NotesStore()
        other.refresh_now()
        check("share back: another station sees the note",
              [x["text"] for x in other.notes()]
              == ["written while the share was away"])
    finally:
        shared_store._first_reachable = real_probe
        shared_store.RETRY_EVERY_S = real_every
        os.environ["CSS_LOGGER_SHARE_DIR"] = env
        shared_store.reset_for_tests()


# ── View code, on its own ────────────────────────────────────────────────────

def test_view_code_pack_and_find():
    payload = {"tab": {"pvs": ["L3-A"]}, "look": {"pv_settings": {}}, "x": "ž"}
    long = view_code.pack(payload)
    check("long code starts with CSSL:", long.startswith("CSSL:"))
    check("long code round-trips", view_code.unpack(long)["x"] == "ž")
    check("a short code is found inside chat text",
          view_code.find_code("look at this: cssl-7k4qx2 thanks") == "CSSL-7K4QX2")
    check("text with no code gives nothing", view_code.find_code("hello") == "")
    code, short = view_code.save(payload)
    check("with the share a short code is made",
          short and code.startswith("CSSL-") and len(code) == 11, code)
    check("and it reads back", view_code.load(code)["tab"]["pvs"] == ["L3-A"])
    try:
        view_code.load("CSSL-ZZZZZZ")
        ok = False
    except view_code.ViewCodeError as exc:
        ok = "CSSL-ZZZZZZ" in str(exc)
    check("an unknown code says so", ok)


# ── All three inside the CSS Logger ──────────────────────────────────────────

def _loaded(lg):
    return bool(lg._samples_by_pv) and not lg._load_in_flight and lg._graph_axes


def test_in_the_logger():
    graph_notes.reset_store_for_tests()
    win = app_main.CPVASuiteWindow()                   # never shown
    lt = win._logger_tabs
    lg = lt.active()
    _pump(0.8)
    lg._stop_live()
    for pv in ("L3-TEST:SigA", "L3-TEST:SigB"):
        lg._pv_list.addItem(lg._make_pv_item(pv))
    lg._sync_pv_list_customs()
    now = datetime.now().replace(microsecond=0)
    lg._dt_from, lg._dt_to = now - timedelta(hours=1), now
    lg._request_reload(delay_ms=0, reason="test")
    _pump(10.0, cond=lambda: _loaded(lg))
    check("the test tab loaded", _loaded(lg), str(list(lg._samples_by_pv)))
    if not _loaded(lg):
        win.close()
        return

    # Full statistics.
    e0 = app_main._mpl_epoch_num()
    a = e0 + app_main.dt_to_ns(now - timedelta(minutes=40)) / app_main._NS_PER_DAY
    b = e0 + app_main.dt_to_ns(now - timedelta(minutes=10)) / app_main._NS_PER_DAY
    lg._set_selection_edges(a, b)
    _pump(3.0, cond=lambda: bool(getattr(lg, "_full_stats_entries", None)))
    ents = getattr(lg, "_full_stats_entries", None) or []
    check("the window gets one entry per signal of the graph",
          [e["key"] for e in ents] == list(lg._graph_pvs),
          f"{[e['key'] for e in ents]} vs {list(lg._graph_pvs)}")
    n_card = [r[2]["n"] for r in lg._stats_rows]
    n_full = [f"{len(e['v']):,}" for e in ents]
    check("…with exactly the values the cards counted", n_card == n_full,
          f"{n_card} vs {n_full}")
    lg._set_stats_mode("all")
    check("the button is there while the cards are shown",
          lg._btn_full_stats.isVisibleTo(lg._stats_head))
    lg._set_stats_mode("hide")
    check("…and hidden with them", not lg._btn_full_stats.isVisibleTo(lg._stats_head))
    lg._set_stats_mode("all")

    # A note in the window shows on the graph.
    mid = app_main.dt_to_ns(now - timedelta(minutes=30))
    graph_notes.store().add(mid, None, "test note")
    lg._redraw_notes_in_place()
    check("a note in the period is drawn on the graph",
          any(n.get("text") == "test note" for _a, n in lg._note_artists))
    lg._set_notes_shown(False)
    check("Show notes off removes it", not lg._note_artists)
    lg._set_notes_shown(True)

    # Look + zoom + custom PV, then the view code.
    pv_a = "L3-TEST:SigA"
    lg._pv_settings[pv_a]["color"] = "#123456"      # as the colour picker does
    lg._pv_settings[pv_a]["color_auto"] = False
    lg._pv_settings[pv_a]["display_name"] = "Energy A"
    _CUSTOM[:] = [{"name": "Ratio", "expr": "A/B",
                   "bindings": {"A": "L3-TEST:SigA", "B": "L3-TEST:SigB"}}]
    lg._custom_pvs = app_main.load_custom_pvs()
    lg._pv_settings.setdefault("Ratio", {})["show"] = True
    za = e0 + app_main.dt_to_ns(now - timedelta(minutes=45)) / app_main._NS_PER_DAY
    zb = e0 + app_main.dt_to_ns(now - timedelta(minutes=5)) / app_main._NS_PER_DAY
    lg._on_zoom_select(za, zb)
    payload = lg._view_code_payload()
    check("the payload carries the custom PV with its formula",
          [d["name"] for d in payload["custom_pvs"]] == ["Ratio"]
          and payload["custom_pvs"][0]["expr"] == "A/B")
    check("the payload is a fixed period", payload["tab"]["live"] is False)
    code, short = view_code.save(payload)
    check("copy gives a short code", short, code)

    # The receiver has another "Ratio": the view's comes in renamed.
    _CUSTOM[:] = [{"name": "Ratio", "expr": "B/A",
                   "bindings": {"A": "L3-TEST:SigA", "B": "L3-TEST:SigB"}}]
    lg2 = lg._open_view_payload(view_code.load(code), code)
    check("opening makes a new setting tab and shows it",
          lt._tabs.count() >= 2 and lt.active() is lg2)
    check("the receiver's own Ratio is untouched, the view's is added renamed",
          [(d["name"], d["expr"]) for d in _CUSTOM]
          == [("Ratio", "B/A"), (f"Ratio ({code})", "A/B")], str(_CUSTOM))
    _pump(12.0, cond=lambda: _loaded(lg2) and lg2._sel_range is not None)
    check("same PVs", lg2._real_pv_names() == lg._real_pv_names())
    check("same fixed period",
          abs((lg2._dt_from - lg._dt_from).total_seconds()) < 2
          and abs((lg2._dt_to - lg._dt_to).total_seconds()) < 2
          and not lg2._live_mode)
    check("same colour and name",
          lg2._pv_settings.get(pv_a, {}).get("color") == "#123456"
          and lg2._pv_settings.get(pv_a, {}).get("display_name") == "Energy A",
          str(lg2._pv_settings.get(pv_a)))
    check("the renamed custom PV is the one shown",
          lg2._pv_settings.get(f"Ratio ({code})", {}).get("show") is True)
    if lg2._graph_axes:
        x0, x1 = lg2._graph_axes[0].get_xlim()
        check("same zoom", lg2._user_zoomed and abs(x0 - za) < 1e-5
              and abs(x1 - zb) < 1e-5, f"{x0},{x1} vs {za},{zb}")
    sel = lg2._sel_range
    check("same selection", sel is not None and abs(sel[0] - lg._sel_range[0]) < 1e-6
          and abs(sel[1] - lg._sel_range[1]) < 1e-6, str(sel))
    check("a tab opened from a code is not saved with the view in it",
          "view" not in lg2.export_tab_state())

    win.close()
    win.deleteLater()
    _pump(0.3)
    gc.collect()


if __name__ == "__main__":
    shared_store.reset_for_tests()
    test_full_stats_numbers_and_window()
    test_notes_store_and_drawing()
    test_share_late_note_saved_later()
    test_view_code_pack_and_find()
    test_in_the_logger()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED:")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("All passed.")
