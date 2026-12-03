"""The review of 1 Dec 2026 — no archiver, no share, no window shown.

  - the dump bus's disconnected stretches are found and its second name is known;
  - a map caption never carries "(2x dead)", and a long one wraps instead of shrinking
    below the readable size;
  - "maintenance, n lit" is one "not all four", "out of operation" is "diodes off";
  - a legend entry under the mouse fades the other categories and leaving restores them;
  - the History tab follows the shared period.

Run from the program folder:  python testing/test_review_1dec.py
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path.insert(0, str(APP))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main as pm  # noqa: E402

S = pm._NS_PER_S
H = 3600 * S
failures = []


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def test_dumpbus_names():
    _say("Dump bus")
    marks = [(100, True)]                     # disconnected long before the window
    readings = [(500, 0.1), (900, 95.0)]
    check("a marker before the window darkens it up to the first reading",
          pm._dark_stretches(marks, readings, 200, 1000), [(200, 500)])
    check("a marker inside the window to its end",
          pm._dark_stretches([(700, True)], [(300, 1.0)], 200, 1000), [(700, 1000)])
    check("no marker, nothing dark", pm._dark_stretches([], readings, 200, 1000), [])
    check("second name of PC1", pm._dumpbus_alt_of("L3-PC1-PC1:VoltageInternalDumpBus"),
          "HAPLS-VOLT_DUMPBUS_PC1_LT7_PC1:VoltageInternalDumpBus")
    check("another channel has none",
          pm._dumpbus_alt_of("HAPLS-ENER_IN_PD1M1_LT7_DIAG2:Energy"), None)


def test_captions():
    _say("Map captions")
    st = SimpleNamespace(is_dead=True, dead_spans=[(1 * H, 2 * H), (5 * H, None)],
                         dead_since_ns=5 * H, dead_until_ns=None, dead_before_window=False)
    old = pm._dead_whole_window
    pm._dead_whole_window = lambda *_a, **_k: False
    try:
        txt = pm._dead_cell_text(st, None, compact=True)
    finally:
        pm._dead_whole_window = old
    check("no '(2x dead)' on the All page", "×" in txt, False)
    check("'since' caption", txt.startswith("† since "), True)
    check("wrap after 'since'", pm._wrap_cell_line("† since 15.4."), "† since\n15.4.")
    check("wrap after the dash", pm._wrap_cell_line("† 5.8.–9.9."), "† 5.8.–\n9.9.")
    check("one date stays", pm._wrap_cell_line("† 5.8."), "† 5.8.")
    check("floor is readable", pm._MapTab._CELL_MIN_FS >= 6.0, True)


def test_categories():
    _say("Legend categories")
    labels = [c[0] for c in pm._USE_CATS]
    check("'diodes off' per array", "diodes off" in labels, True)
    check("no 'out of operation'", "out of operation" in labels, False)
    check("out-of-operation grey = rep-rate diodes off grey",
          pm.OUT_OF_OP_CLR.lower(), pm._RR_OFF_CLR.lower())
    P = SimpleNamespace
    f = SimpleNamespace(periods=[
        P(mode=pm.MODE_MAINT, start_ns=0, end_ns=H, arrays=("PD1M1",)),
        P(mode=pm.MODE_MAINT, start_ns=H, end_ns=2 * H, arrays=("PD1M1", "PD2M1", "PD3M1")),
        P(mode=pm.MODE_RUN, start_ns=2 * H, end_ns=3 * H, arrays=tuple(pm.CAMERAS))])
    use = pm._fleet_use(f, 0, 3 * H)
    names = [u[0] for u in use]
    check("one 'not all four' row piece", names.count("not all four"), 1)
    check("its length is both maintenance hours",
          dict((u[0], u[1]) for u in use).get("not all four"), 2 * H)
    check("no 'n lit' names", any("lit" in n for n in names), False)


def test_legend_hover():
    _say("Legend hover")
    app = QApplication.instance() or QApplication([])
    fig = Figure(figsize=(5, 3), dpi=100)
    canvas = pm._Canvas(fig)
    ax = fig.add_subplot(111)
    b1 = ax.barh(0, 1, color="#2E7D32")[0]
    b2 = ax.barh(1, 1, color="#A1887F")[0]
    leg = ax.legend(handles=[Patch(color="#2E7D32", label="full power"),
                             Patch(color="#A1887F", label="pause")], loc="upper right")
    canvas.draw()
    r = canvas.get_renderer()
    bb = leg.get_texts()[0].get_window_extent(r)
    ev = SimpleNamespace(x=(bb.x0 + bb.x1) / 2, y=(bb.y0 + bb.y1) / 2)
    hit = canvas.legend_hover._entry_at(ev)
    check("the entry under the mouse is found", hit is not None and hit[2] == 0, True)
    canvas.legend_hover._set(hit)
    check("its bar stays", b1.get_alpha(), None)
    check("the other bar fades", b2.get_alpha() is not None and b2.get_alpha() < 0.5, True)
    canvas.legend_hover._set(None)
    check("leaving restores", b2.get_alpha(), None)
    del app


def test_history_period():
    _say("History follows the period")
    app = QApplication.instance() or QApplication([])
    h = pm._HistoryTab()
    check("before a result: every saved day", h._day_range(), (None, None))
    h.set_period("2026-02-02", "2026-04-30")
    check("the shared period", h._day_range(), ("2026-02-02", "2026-04-30"))
    h.deleteLater()
    del app


def test_calendar_and_choice():
    _say("Calendar rows and named buttons")
    from datetime import datetime
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox, QTableView
    app = QApplication.instance() or QApplication([])
    tz = pm.TZ_PRAGUE
    dlg = pm._TimeWindowDialog(datetime(2026, 3, 2, 7, tzinfo=tz),
                               datetime(2026, 3, 31, 21, tzinfo=tz))
    dlg.resize(dlg.minimumSizeHint())
    dlg.setAttribute(pm.Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    dlg.show()
    for _ in range(6):
        app.processEvents()
    cal = dlg._cal_end
    cal.setCurrentPage(2026, 3)              # March 2026: six week rows
    app.processEvents()
    v = cal.findChild(QTableView, "qt_calendar_calendarview")
    fm = pm.QFontMetrics(v.font())
    check("March 2026: all 7 rows (names + 6 weeks) taller than the text",
          all(v.rowHeight(r) >= fm.height() for r in range(7))
          and sum(v.rowHeight(r) for r in range(7)) <= v.viewport().height(), True)
    dlg.close()

    seen = []

    def _press(idx):
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                seen.append([b.text() for b in w.buttons()])
                names = ["Library", "Scan all"]
                (next(b for b in w.buttons() if b.text() == names[idx])
                 if idx >= 0 else w.escapeButton()).click()
                return
        QTimer.singleShot(20, lambda: _press(idx))

    for idx, want in ((0, 0), (1, 1)):
        QTimer.singleShot(20, lambda i=idx: _press(i))
        got = pm._ask_choice(None, "Scan", "?", ["Library", "Scan all"])
        check(f"button {idx} answers {want}", got, want)
    QTimer.singleShot(20, lambda: _press(-1))
    check("Cancel answers -1",
          pm._ask_choice(None, "Scan", "?", ["Library", "Scan all"]), -1)
    check("no Yes/No on the library question",
          any(t in ("&Yes", "Yes", "&No", "No") for t in sum(seen, [])), False)
    del app


if __name__ == "__main__":
    test_dumpbus_names()
    test_captions()
    test_categories()
    test_legend_hover()
    test_history_period()
    test_calendar_and_choice()
    _say("")
    _say("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
    sys.exit(1 if failures else 0)
