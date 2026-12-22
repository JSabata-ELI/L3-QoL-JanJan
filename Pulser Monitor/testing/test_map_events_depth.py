"""Map tab event table (sort, filter, navigation in the shown order, scrolling boundary)
and the normalised blink depth (each pulser against its own dead reading).

Headless: QT_QPA_PLATFORM=offscreen, no window is shown.
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the program folder

import numpy as np  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' - ' + str(detail)) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


S = pm._NS_PER_S
T0 = 1_764_000_000 * S


def ev(kind, t_s, dur_s, score, partial=False):
    e = SimpleNamespace(kind=kind, start_ns=T0 + int(t_s * S),
                        recovery_ns=T0 + int((t_s + dur_s) * S), min_score=score,
                        partial=partial, dark_frames=1)
    e.is_blink = kind in (pm.KIND_DROPOUT, pm.KIND_FAULT, pm.KIND_TRIP)
    e.duration_ns = lambda end, e=e: max(0, (e.recovery_ns or end) - e.start_ns)
    return e


# ── 1. normalised depth ──
print("Depth against the pulser's own dead reading")
check("dead reading = 0 %", abs(pm._level_open(0.40, 0.40)) < 1e-9)
check("normal level = 100 %", abs(pm._level_open(1.0, 0.40) - 100.0) < 1e-9)
check("halfway = 50 %", abs(pm._level_open(0.70, 0.40) - 50.0) < 1e-9)
check("nothing below 0 (own lowest = dead)", pm._level_open(0.30, 0.40) == 0.0)
check("unknown dead level = NaN", not np.isfinite(pm._level_open(0.5, None)))
x1 = SimpleNamespace(stats=[SimpleNamespace(name="A1"), SimpleNamespace(name="A2"),
                            SimpleNamespace(name="A3")],
                     full_lines={"A1": (0.58, 0.40, "own"), "A2": (0.79, 0.70, "own"),
                                 "A3": (0.55, None, "none")})
pout = pm._pulser_out_map([("DA1", x1)], {"DA1": (0.5, "array")})
check("own level used", pout[("DA1", "A1")] == 0.40 and pout[("DA1", "A2")] == 0.70, pout)
check("no own level: nothing borrowed from the array", ("DA1", "A3") not in pout, pout)
# Two pulsers, very different dead readings: each one's dead-level blink lands at 100 %,
# each one's full line at the same place (full_share 0.70 -> 70 %).
for name, lvl in (("A1", 0.40), ("A2", 0.70)):
    line = pm._full_line(lvl, SimpleNamespace(full_share=0.70, full_below=0.55))
    check(f"{name}: full line at 30 %", abs(pm._level_open(line, lvl) - 30.0) < 1e-6)

# ── 2. Map tab event table ──
print("Map tab event table")
tab = pm._MapTab()
tab.resize(1200, 700)
events = [ev(pm.KIND_DROPOUT, 10, 0.3, 0.50),
          ev(pm.KIND_DROPOUT, 20, 0.6, 0.85, partial=True),
          ev(pm.KIND_FAULT, 30, 12.0, 0.30),
          ev(pm.KIND_TRIP, 40, 5.0, 0.20),
          ev(pm.KIND_DROPOUT, 50, 0.3, 0.75, partial=True)]
st = SimpleNamespace(name="C4", events=events, status_str="ok", blinks=5, partial_blinks=2,
                     dropouts=3, faults=1, trips=1, caused_trips=0, uptime_pct=99.0,
                     dark_time_ns=1, is_dead=False)
an = SimpleNamespace(stats=[st], times_ns=[T0, T0 + 100 * S],
                     full_lines={"C4": (0.58, 0.40, "its own dark reading (1)")},
                     score_matrix=None, frame_judge=[], params=None, trips=[],
                     warmup_windows=[])
tab._analysis, tab._stats = an, an.stats
tab._start_ns, tab._end_ns = T0, T0 + 100 * S
tab._draw_timeline = lambda: None          # the strip is not what is tested here
tab._select_pulser(0)
t = tab._tbl
check("all rows", t.rowCount() == 5, t.rowCount())
check("level column", pm._EV_COLS.index("Level") == 6 and
      t.item(0, 6).text() == f"{pm._level_pct(0.50, 0.40):.0f} %", t.item(0, 6).text())
# No own dead reading: no level at all (nothing borrowed from the array).
an.full_lines = {}
tab._select_pulser(0)
check("no level without its own reading", "%" not in t.item(0, 6).text(),
      t.item(0, 6).text())
an.full_lines = {"C4": (0.58, 0.40, "its own dark reading (1)")}
tab._select_pulser(0)
check("count label", tab._ev_count.text() == "5 events", tab._ev_count.text())

t.sortItems(pm._EV_COLS.index("Drop"), Qt.SortOrder.DescendingOrder)
app.processEvents()
check("sorted by drop, deepest first", tab._view() == [3, 2, 0, 4, 1], tab._view())
tab._sel_event = 3
tab._sync_nav(redraw=False)
tab._step_event(1)
check("▶ follows the sorted order", tab._sel_event == 2, tab._sel_event)
check("slider follows it", tab._slider.value() == 1, tab._slider.value())

tab._ev_kind.setCurrentText("Partial blinks")
check("kind filter", tab._view() == [4, 1], tab._view())
check("selection moved onto a shown event", tab._sel_event == 4, tab._sel_event)
check("count shows the filter", tab._ev_count.text() == "2 of 5 shown", tab._ev_count.text())
tab._ev_kind.setCurrentText("All kinds")
tab._ev_drop.setValue(45)
check("drop filter", sorted(tab._view()) == [0, 2, 3], tab._view())
tab._ev_drop.setValue(0)
tab._ev_dur.setValue(4.0)
check("duration filter", sorted(tab._view()) == [2, 3], tab._view())
tab._ev_dur.setValue(0.0)

shown = {}
tab._evidence.show_event = lambda r, evs, i: shown.update(evs=evs, i=i)
row = next(r for r in range(t.rowCount()) if tab._row_event(r) == 0)
tab._set_event(tab._row_event(row), evidence=True)
check("row click opens its event", shown.get("evs", [None])[shown.get("i", 0)] is events[0])

# The picked event marked on the strip (9 Dec 2026): band + line + ▼ + its time, moved
# with the pick; Zoom to event shows ±30 min round it.
fig = tab._tl_canvas.figure
fig.clf()
tab._tl_ax = fig.add_subplot(111)
day = 86400 * S
tab._tl_full = (float(pm._ns_to_num(T0 - day)), float(pm._ns_to_num(T0 + day)))
tab._tl_ax.set_xlim(*tab._tl_full)
tab._sel_art = []
tab._sel_event = 2
tab._mark_event()
check("event marked: band, line, arrow, time", len(tab._sel_art) == 4, len(tab._sel_art))
lbl = tab._sel_art[3].get_text()
check("the label is the event's time",
      lbl == pm._ns_to_dt(events[2].start_ns).strftime("%d.%m. %H:%M:%S"), lbl)
check("whole period shown", tuple(tab._tl_ax.get_xlim()) == tab._tl_full)
line_x = tab._sel_art[1].get_xdata()[0]
tab._sel_event = 3
tab._mark_event()
check("a new pick moves the mark", tab._sel_art[1].get_xdata()[0] > line_x
      and len(tab._sel_art) == 4)
tab._ev_zoom.setChecked(True)
lo, hi = tab._tl_ax.get_xlim()
dur_s = (events[3].recovery_ns - events[3].start_ns) / S
check("Zoom to event: 30 min before it to 30 min after its end",
      abs((hi - lo) * 86400 - (2 * pm._EV_ZOOM_S + dur_s)) < 1, f"{(hi - lo) * 86400:.0f} s")
x3 = float(pm._ns_to_num(events[3].start_ns))
check("…with the event inside", lo < x3 < hi)
check("…and the button says how back", tab._ev_zoom.text() == "Whole period",
      tab._ev_zoom.text())
tab._ev_zoom.setChecked(False)
check("Whole period again", tuple(tab._tl_ax.get_xlim()) == tab._tl_full)

# Header resize mode: columns keep their widths, the table scrolls sideways.
check("columns interactive",
      t.horizontalHeader().sectionResizeMode(0) == pm.QHeaderView.ResizeMode.Interactive)
check("splitter does not collapse", not tab._split.childrenCollapsible())
tab._fit_left_natural(1000)
check("maps keep a natural width", tab._left_stack.minimumWidth() == 600,
      tab._left_stack.minimumWidth())

# ── 3. dead the whole window = never lit at FULL power ──
print("Dead the whole window")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_rates as tr  # noqa: E402


def dead_st(name, spans, before=False):
    last = spans[-1]
    return SimpleNamespace(name=name, is_dead=True, dead_before_window=before,
                           dead_since_ns=last[0], dead_until_ns=last[1], dead_spans=spans)


ana = tr.make_analysis()                       # 08–18 at full power on days 0–2
lit_warm = dead_st("A1", [(tr.ns(0, 7), None)])        # lit only before full power
check("lit only below full power, then dead: whole window",
      pm._dead_whole_window(lit_warm, ana) is True)
check("...without the analysis: the old rule", pm._dead_whole_window(lit_warm) is False)
blip = dead_st("D3", [(tr.ns(0, 7), tr.ns(1, 10)), (tr.ns(1, 10, 5), None)])
check("two dead runs, 5 min lit between: whole window",
      pm._dead_whole_window(blip, ana) is True)
txt = pm._dead_cell_text(blip, ana, compact=True)
check("...All page: no words", txt == "", txt)
lived = dead_st("C5", [(tr.ns(1, 8), None)])
check("lit a whole day, then dead: not whole", pm._dead_whole_window(lived, ana) is False)
txt = pm._dead_cell_text(lived, ana, compact=True)
check("...All page: from the day on", txt == "† since 17.11.", txt)
twice = dead_st("B3", [(tr.ns(0, 9), tr.ns(0, 12)), (tr.ns(1, 9), tr.ns(2, 12))])
txt = pm._dead_cell_text(twice, ana, compact=True)
# 1 Dec 2026: the last run only, no "(2× dead)" — the hover box lists every run.
check("two runs, All page: the last only", txt == "† 17.11.–18.11.", txt)

print(f"\n{'ALL PASSED' if not failures else 'FAILED: ' + ', '.join(failures)}")
sys.exit(1 if failures else 0)
