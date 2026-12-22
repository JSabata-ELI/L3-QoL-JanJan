"""Pulsers lit, day by day (the "Pulsers lit" tab, 11 Dec 2026).

A hand-made result, no frames read. Mon 16.11.2026 – Fri 20.11.2026, 08:00-18:00 Prague
at full power, a frame every 10 s:
  - DA1 runs Mon, Tue, Wed, Fri (not Thu); DA2 runs Mon, Tue, Wed only.
  - PC1A1 dead from Tue 07:00 on            -> dark all day Tue, Wed, Fri;
  - PC1A2 dead Mon 08:00-12:00, then lit    -> 4 of 10 h dark: counted LIT on Mon;
  - PC1A3 never lit                          -> dark all day every day;
  - PC2B1 dead from Wed 11:00 on             -> 7 of 10 h dark: counted DARK on Wed,
                                                carried dark on Fri.
  - Thu: no array ran -> no count.

Dead or alive, nothing between (21 Dec 2026): dark for more than half of the day's
running -> dark that day, else lit.

Checks: the counts per day, the dark-hours text, the carried array, the change list, both
CSV files, and that the tab draws with the Y boxes kept through a zoom and follows the
shared "Arrays:" pick.

Run from the program folder:  python testing/test_pulsers_lit.py
"""
import csv
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

failures = []
NS = pm._NS_PER_S
DAY0 = datetime(2026, 11, 16, tzinfo=pm._PLOT_TZ)        # a Monday


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + f"{label}: {got!r}" +
          ("" if ok else f" (wanted {want!r})"))
    if not ok:
        failures.append(label)


def ns(day: int, h: int, m: int = 0) -> int:
    return int((DAY0 + timedelta(days=day, hours=h, minutes=m)).timestamp()) * NS


def make(run_days, dead: dict):
    times, judge = [], []
    for day in run_days:
        for k in range(0, 10 * 3600, 10):
            times.append(ns(day, 8) + k * NS)
            judge.append(True)
        times.append(ns(day, 18))
        judge.append(False)
    stats = []
    for row in "ABCDE":
        for col in range(1, 9):
            name = f"{row}{col}"
            spans = dead.get(name)
            stats.append(SimpleNamespace(
                name=name, events=[], is_dead=spans is not None, was_replaced=False,
                dead_spans=spans or [], dead_since_ns=spans[0][0] if spans else None,
                dead_until_ns=None))
    return SimpleNamespace(
        times_ns=times, frame_judge=judge, frame_below_full=[False] * len(times),
        trips=[], warmup_windows=[], excluded=None, power=None, fleet=None,
        params=pm.AnalysisParams(), stats=stats,
        # light seen in the frames 08:00-18:00 (no dump-bus voltage read): the rate counts
        stretches=[SimpleNamespace(start_ns=ns(d, 8), end_ns=ns(d, 18)) for d in run_days],
        rate_spans={pm.RR_HIGH: [(ns(-1, 0), ns(6, 0))], pm.RR_LOW: []})


def build():
    da1 = make([0, 1, 2, 4], {"A1": [(ns(1, 7), None)],
                              "A2": [(ns(0, 8), ns(0, 12))],
                              "A3": [(ns(0, 8), None)]})
    da2 = make([0, 1, 2], {"B1": [(ns(2, 11), None)]})
    return {"PD1M1": da1, "PD2M1": da2}


def test_counts():
    print("\nCounts per day")
    rows = pm._lit_per_day(build())
    by = {r["day"]: r for r in rows}
    check("days listed (Mon-Fri)", [r["day"] for r in rows],
          ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"])
    mon, tue, wed, thu, fri = (by[d] for d in sorted(by))
    check("Mon total", mon["total"], 80)
    check("Mon dark", mon["dark_names"], ["PC1A3"])
    check("Mon: A2 dark 4 of 10 h counts lit", mon["part_texts"], [])
    check("Mon lit", mon["lit"], 79)
    check("no 'part' class left", "part" in mon, False)
    check("Tue dark", tue["dark_names"], ["PC1A1", "PC1A3"])
    check("Tue lit", tue["lit"], 78)
    check("Wed dark (B1 dark 7 of 10 h)", wed["dark_names"], ["PC1A1", "PC1A3", "PC2B1"])
    check("Wed dark hours text", wed["part_texts"], [("PC2B1", "11:00-18:00")])
    check("Wed lit", wed["lit"], 77)
    check("Thu: no array ran", (thu["total"], thu["ran"]), (0, []))
    check("Fri: DA2 carried from Wed", fri["carried"], {"PD2M1": "2026-11-18"})
    check("Fri dark (B1 carried dark)", fri["dark_names"], ["PC1A1", "PC1A3", "PC2B1"])
    check("Fri total / lit", (fri["total"], fri["lit"]), (80, 77))
    only1 = {r["day"]: r for r in pm._lit_per_day({"PD1M1": build()["PD1M1"]})}
    check("DA1 alone, Mon total", only1["2026-11-16"]["total"], 40)

    print("\nChange list")
    chg = [(r["day"], ch) for r, ch in pm._lit_changes(rows)]
    check("changes", chg, [("2026-11-16", "−PC1A3"),
                           ("2026-11-17", "−PC1A1"),
                           ("2026-11-18", "−PC2B1")])
    check("no ½ anywhere", any("½" in ch for _d, ch in chg), False)
    return rows


def test_csv(rows):
    print("\nCSV")
    with tempfile.TemporaryDirectory() as d:
        pm._write_lit_csv(Path(d), rows)
        with open(Path(d) / "pulsers_lit_days.csv", encoding="utf-8") as f:
            days = list(csv.DictReader(f))
        with open(Path(d) / "pulsers_lit_changes.csv", encoding="utf-8") as f:
            chg = list(csv.DictReader(f))
    check("days rows", len(days), 5)
    check("Mon row", (days[0]["pulsers"], days[0]["lit"], days[0]["dark"],
                      days[0]["dark_pulsers"], days[0]["weaker"]),
          ("80", "79", "1", "PC1A3", "0"))
    check("no part-day columns", "part_day" in days[0], False)
    check("rate hours column", days[0][f"hours_{pm.RR_HIGH}"], "10.00")
    check("Thu row empty", (days[3]["arrays_run"], days[3]["lit"]), ("0", ""))
    check("Fri carried", (days[4]["arrays_run"], days[4]["arrays_carried"]), ("1", "1"))
    check("changes rows", [c["day"] for c in chg],
          ["2026-11-16", "2026-11-17", "2026-11-18"])


def test_tab():
    print("\nTab")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    tab = pm._LitTab()
    tab.resize(1200, 700)
    tab.set_data(build())
    check("stale before drawing", tab.is_fresh(), False)
    tab.refresh()
    check("fresh after drawing", tab.is_fresh(), True)
    check("points drawn (Thu none)", len(tab._pts), 4)
    check("change rows", tab._tbl.rowCount(), 3)
    y0, y1 = tab._ax.get_ylim()
    check("auto Y around 77-78", (y0 < 77, y1 > 78), (True, True))
    tab._y_boxes[0].setValue(70)
    tab._y_boxes[1].setValue(82)
    check("Y boxes", tuple(tab._ax.get_ylim()), (70.0, 82.0))
    x = tab._pts[1][0]
    tab._xzoom.zoom_to(x - 1, x + 1)
    check("Y kept through a zoom", tuple(tab._ax.get_ylim()), (70.0, 82.0))
    tab._xzoom.zoom_out()
    check("Y kept zoomed out", tuple(tab._ax.get_ylim()), (70.0, 82.0))
    ev = SimpleNamespace(xdata=tab._pts[2][0], inaxes=tab._ax)
    hit = tab._find(ev)
    check("hover names the counted-dark pulser", "PC2B1 counted dark: dark 11:00-18:00"
          in hit[1], True)
    check("hover: lit at full light", "77 of 80 lit: 77 at full light" in hit[1], True)
    ev = SimpleNamespace(xdata=tab._pts[3][0], inaxes=tab._ax)
    check("hover names the carried array", "DA2 not running" in tab._find(ev)[1], True)
    tab._on_show(1)
    check("Dark shows only dark (Mon 1)", tab._pts[0][1], 1.0)
    tab._arr_row._btns["PD2M1"].setChecked(True)
    check("shared pick set", pm._ARRAYS_PICK[0], {"PD2M1"})
    check("DA2 alone: 3 points", len(tab._pts), 3)
    tab._arr_row._btns["PD2M1"].setChecked(False)
    check("pick cleared = all arrays", pm._arrays_pick_key(), ())
    tab._tbl.selectRow(0)
    tab.set_data({})
    tab.refresh()
    check("no result: nothing drawn", tab._ax, None)


if __name__ == "__main__":
    r = test_counts()
    test_csv(r)
    test_tab()
    print("\n" + ("ALL OK" if not failures else f"{len(failures)} FAILED: {failures}"))
    sys.exit(1 if failures else 0)
