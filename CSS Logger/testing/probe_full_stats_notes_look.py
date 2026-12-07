"""Probe: how the Full statistics window, the graph notes and the view-code
buttons look, rendered with the real Windows backend (offscreen has no fonts
and lies about text size). No window takes the keyboard focus.

PNGs into testing/_out/:
    fsnv_logger.png        the Graph tab with two notes and a selection
    fsnv_sidebar.png       the sidebar (Graph: Notes; Profiles: view code row)
    fsnv_stats_head.png    the statistics heading with "Full statistics"
    fsnv_full_grid.png     Full statistics, every signal
    fsnv_full_big.png      Full statistics, one signal
    fsnv_notes_window.png  the list of notes
    fsnv_note_dialog.png   writing a note

    python testing/probe_full_stats_notes_look.py
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
_TMP = tempfile.mkdtemp(prefix="css_logger_fsnv_look_")
os.environ["CSS_LOGGER_SHARE_DIR"] = os.path.join(_TMP, "share")
os.environ.setdefault("CSS_LOGGER_TABS_FILE", os.path.join(_TMP, "tabs.json"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt                          # noqa: E402
from PySide6.QtWidgets import QApplication            # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

import main as css                                    # noqa: E402
import full_stats                                     # noqa: E402
import graph_notes                                    # noqa: E402
import test_smoke as smoke                            # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_out")


def _quiet(w):
    """Shown, but never takes the keyboard focus."""
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)


def _pump(s):
    end = time.time() + s
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    css.install_app_look(app)
    w = smoke._loaded_widget(("L3-TEST-A:Energy", "L3-TEST-B:Energy",
                              "L3-TEST-C:Energy"))
    _quiet(w)
    w.resize(1500, 950)
    w.move(40, 40)
    w.show()
    _pump(0.8)

    lo_ns, hi_ns = css.dt_to_ns(w._dt_from), css.dt_to_ns(w._dt_to)
    span = hi_ns - lo_ns
    st = graph_notes.store()
    st.add(lo_ns + span * 30 // 100, None, "Lamp changed on amplifier 2")
    st.add(lo_ns + span * 55 // 100, lo_ns + span * 70 // 100,
           "Alignment of the compressor gratings\nby the night shift")
    st.add(lo_ns + span * 33 // 100, None, "Second note close by")
    e0 = css._mpl_epoch_num()
    w._set_selection_edges(e0 + (lo_ns + span * 20 // 100) / css._NS_PER_DAY,
                           e0 + (lo_ns + span * 80 // 100) / css._NS_PER_DAY)
    w._redraw_notes_in_place()
    _pump(1.0)
    w.grab().save(os.path.join(OUT, "fsnv_logger.png"))
    w._sidebar_widget.grab().save(os.path.join(OUT, "fsnv_sidebar.png"))
    w._stats_head.grab().save(os.path.join(OUT, "fsnv_stats_head.png"))
    print("note artists on the graph:", len(w._note_artists))
    print("Full statistics button visible:", w._btn_full_stats.isVisible())

    win = full_stats.FullStatsWindow(w)
    _quiet(win)
    w._full_stats_win = win
    win.move(80, 80)
    w._push_full_stats(force=True)
    win.show()
    _pump(2.5)
    win.grab().save(os.path.join(OUT, "fsnv_full_grid.png"))
    keys = list(win._tiles)
    if keys:
        win.show_signal(keys[0])
        _pump(1.0)
        win.grab().save(os.path.join(OUT, "fsnv_full_big.png"))

    nw = graph_notes.NotesWindow(w, w)
    _quiet(nw)
    nw.move(120, 120)
    nw.show()
    _pump(1.5)
    nw.refresh()
    _pump(0.3)
    nw.grab().save(os.path.join(OUT, "fsnv_notes_window.png"))

    dlg = graph_notes.NoteDialog(w, lo_ns + span // 2, None, "", "New note")
    _quiet(dlg)
    dlg.move(160, 160)
    dlg.show()
    _pump(0.6)
    dlg.grab().save(os.path.join(OUT, "fsnv_note_dialog.png"))

    for x in (dlg, nw, win, w):
        x.close()
    _pump(0.3)
    print("saved into", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
