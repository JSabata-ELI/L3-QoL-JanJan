"""Blink rates per N shots at full power ("Rates & trends" tab, 23 Nov 2026; per shots
since 27 Nov 2026).

A hand-made result, no frames read: three working days of 10 h at full power (08:00-18:00
Prague, a frame every 10 s), plus a fourth day with only 5 minutes of full power.
  - pulser A3: full blinks, 1 on day 1, 1 on day 2, 6 on day 3, 1 on day 4 -> trend up;
  - pulser C5: partial blinks with a 30 % drop, 2 a day                   -> flat;
  - day 4's 5 minutes count in the totals but are too little to give a day its own rate.

Checks: full-power hours, per-hour / per-operating-day rates, MTBF, the trend,
the clock-hour profile, the depth of blinks, the tile on the Statistics page, the CSV, and
that the tab draws (one array and All) without error.

Run from the program folder:  python testing/test_rates.py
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
# Never the operator's own History: the dead-pulser level would come from it.
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_")

import numpy as np  # noqa: E402

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # ▲ ▼ on a cp1250 console
except Exception:
    pass

failures = []
NS = pm._NS_PER_S
DAY0 = datetime(2026, 11, 16, tzinfo=pm._PLOT_TZ)        # a Monday


def check(label, got, want, tol=None):
    ok = (abs(got - want) <= tol) if tol is not None else got == want
    print(("  ok    " if ok else "  FAIL  ") + f"{label}: {got!r}" +
          ("" if ok else f" (wanted {want!r})"))
    if not ok:
        failures.append(label)


def ns(day: int, h: int, m: int = 0, s: int = 0) -> int:
    d = DAY0 + timedelta(days=day, hours=h, minutes=m, seconds=s)
    return int(d.timestamp()) * NS


def make_analysis(cam="PD1M1", shift_days=0):
    times, judge = [], []
    for day in range(3):
        for k in range(0, 10 * 3600, 10):
            times.append(ns(day + shift_days, 8) + k * NS)
            judge.append(True)
        times.append(ns(day + shift_days, 18))      # the end of the day: not judged
        judge.append(False)
    # Day 4: only 5 minutes of full power.
    for k in range(0, 300, 10):
        times.append(ns(3 + shift_days, 9) + k * NS)
        judge.append(True)
    times.append(ns(3 + shift_days, 9, 5))
    judge.append(False)

    def ev(t, partial=False, score=0.1):
        return pm.DropoutEvent(start_ns=t, recovery_ns=t + NS, dark_frames=1,
                               kind=pm.KIND_DROPOUT, min_score=score, partial=partial)

    d = shift_days
    a3 = [ev(ns(d, 9, 30)), ev(ns(d + 1, 9, 30))] + \
         [ev(ns(d + 2, 8 + k, 15)) for k in range(6)] + [ev(ns(d + 3, 9, 2))]
    c5 = [ev(ns(d + day, 14, m), True, 0.70) for day in range(3) for m in (10, 40)]

    def st(name, events):
        return SimpleNamespace(name=name, events=events, is_dead=False, was_replaced=False)

    stats = [st("A3", a3), st("C5", c5), st("B1", [])]
    return SimpleNamespace(
        times_ns=times, frame_judge=judge, frame_below_full=[False] * len(times),
        trips=[], warmup_windows=[], excluded=None, power=None, fleet=None,
        params=pm.AnalysisParams(), stats=stats, stretches=[],
        # The whole time at 3.3 Hz: 12 000 shots an hour.
        rate_spans={pm.RR_HIGH: [(ns(shift_days - 1, 0), ns(shift_days + 5, 0))],
                    pm.RR_LOW: []})


SH_H = 3600 * 10 / 3            # shots in an hour at 3.3 Hz


def test_model():
    print("\nRates per 1000 shots at full power")
    pm._SHOTS_N[0] = 1000
    a = make_analysis()
    m = pm._RateModel([("PD1M1", a)])
    op_h = m.total_op_s("PD1M1") / 3600
    shots = op_h * SH_H
    check("full-power hours (3 × 10 h + 5 min)", op_h, 30 + 5 / 60, tol=0.01)
    check("shots = hours × 3.3 Hz", m.total_shots("PD1M1"), shots, tol=1.0)
    check("operating days (the 5-minute day does not count)", m.n_op_days("PD1M1"), 3)
    rows = {r["name"]: r for r in m.ranking("all")}
    check("pulsers with blinks", sorted(rows), ["A3", "C5"])
    check("A3 per 1000 shots", rows["A3"]["rate"], 9 / shots * 1000, tol=1e-6)
    check("A3 trend up", rows["A3"]["trend"], pm._TREND_UP)
    check("C5 trend flat", rows["C5"]["trend"], pm._TREND_FLAT)
    check("C5 partial count", (rows["C5"]["full"], rows["C5"]["partial"]), (0, 6))
    check("C5 median drop 30 %", rows["C5"]["med_drop"], 30.0, tol=0.01)
    check("A3 shots between blinks", rows["A3"]["mtbs"], shots / 9, tol=1.0)
    check("A3 at 3.3 Hz = A3 overall", rows["A3"]["rr_rate"][pm.RR_HIGH], rows["A3"]["rate"],
          tol=1e-9)
    check("A3 at 0.2 Hz: no shots, no rate", bool(np.isnan(rows["A3"]["rr_rate"][pm.RR_LOW])),
          True)
    check("worst first", m.ranking("all")[0]["name"], "A3")
    check("filter partial: only C5", [r["name"] for r in m.ranking("partial")], ["C5"])
    pm._SHOTS_N[0] = 500
    check("per 500 shots = half", {r["name"]: r for r in m.ranking("all")}["A3"]["rate"],
          9 / shots * 500, tol=1e-6)
    pm._SHOTS_N[0] = 1000

    print("\nRate per day")
    rec = m.select("all")
    day = m.binned_rate(rec, m.day_edges, m.sh_day)
    check("day 1: 3 blinks in 10 h of shots", day[0], 3 / (10 * SH_H) * 1000, tol=1e-6)
    check("day 3: 8 blinks in 10 h of shots", day[2], 8 / (10 * SH_H) * 1000, tol=1e-6)
    check("day 4: 1000 shots — a rate", bool(np.isfinite(day[3])), True)
    one = m.binned_rate(m.select("all", ("PD1M1", "C5")), m.day_edges, m.sh_day)
    check("C5 alone on day 2", one[1], 2 / (10 * SH_H) * 1000, tol=1e-6)

    print("\nBy hour of day")
    clock = m.by_clock_hour(rec)
    # 09:00-10:00: A3 on days 1, 2, 3 (+ day 4 at 09:02) over 3 h + 5 min of full power
    check("09 h", clock[9], 4 / ((3 + 5 / 60) * SH_H) * 1000, tol=1e-6)
    check("14 h: C5 2 a day over 3 h", clock[14], 6 / (3 * SH_H) * 1000, tol=1e-6)
    check("night: no rate", bool(np.isnan(clock[2])), True)

    print("\nStatistics tile")
    val, lbl, _tip, _alarm = pm._rate_tile([(a, m.total_shots("PD1M1"))], lambda t: True)
    check("tile value", val, pm._fmt_rate(15 / shots * 1000))
    check("tile label", lbl, "blinks per 1 000 shots")

    print("\nNo SysRate read: the camera's own rhythm says the rate")
    b = make_analysis()
    b.rate_spans = {}
    mb = pm._RateModel([("PD1M1", b)])
    # Frames 10 s apart: slower than 1 Hz → 0.2 Hz.
    check("shots at 0.2 Hz", mb.total_shots("PD1M1"), op_h * 3600 * 0.2, tol=1.0)
    return a


def test_all_page(a):
    print("\nAll page: two arrays, rates add up")
    b = make_analysis("PD3M1")
    m = pm._RateModel([("PD1M1", a), ("PD3M1", b)], multi=True)
    rows = m.ranking("all")
    check("names carry the array", sorted(r["pname"] for r in rows)[:2],
          ["DA1 A3", "DA1 C5"])
    day = m.binned_rate(m.select("all"), m.day_edges, m.sh_day)
    check("day 1 summed over both arrays", day[0], 2 * 3 / (10 * SH_H) * 1000, tol=1e-6)


def test_csv(a):
    print("\nCSV")
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "rates.csv")
        pm._write_rates_csv(p, [("PD1M1", a)])
        with open(p, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    check("two pulsers", [r["pulser"] for r in rows], ["A3", "C5"])
    check("A3 trend word", rows[0]["trend"], "up")
    check("C5 partial", rows[1]["partial"], "6")


def test_tab(a):
    print("\nThe tab draws")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    tab = pm._RatesTab()                       # never shown: focus is never taken
    tab.resize(1400, 900)
    tab.update_data("PD1M1", a)
    check("ranking rows", tab._tbl.rowCount(), 2)
    # Three lines since 30 Nov 2026: the table is half the page wide beside the map.
    check("rate header names the shots", tab._tbl.horizontalHeaderItem(3).text(),
          "Rate\nper 1 000\nshots")
    pm._SHOTS_N[0] = 500
    tab._redraw()
    tab._fill_table()
    check("rate header follows the number of shots", tab._tbl.horizontalHeaderItem(3).text(),
          "Rate\nper 500\nshots")
    pm._SHOTS_N[0] = 1000
    tab._pick = ("PD1M1", "C5")
    tab._redraw()
    tab._select_pick_row()
    sel = tab._tbl.selectionModel().selectedRows()
    check("picked pulser selected in the table",
          tab._tbl.item(sel[0].row(), 0).text() if sel else None, "C5")
    tab._on_flt(2)
    check("partial filter: one row", tab._tbl.rowCount(), 1)
    tab.update_all({"PD1M1": a, "PD3M1": make_analysis("PD3M1")})
    check("All page rows", tab._tbl.rowCount(), 2)   # still the partial filter
    pm._RatesTab._flt_i = 0
    out = HERE / "gui_out"
    out.mkdir(exist_ok=True)
    tab.update_data("PD1M1", a)
    tab._fig.savefig(str(out / "rates_tab_synthetic.png"), dpi=90)
    empty = pm._RatesTab()
    empty.update_data("PD1M1", None)
    check("empty page has no rows", empty._tbl.rowCount(), 0)


def main():
    a = test_model()
    test_all_page(a)
    test_csv(a)
    test_tab(a)
    print("")
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
