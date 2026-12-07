"""The History of every scanned day (24 Nov 2026).

A hand-made result over four days (three of 10 h at full power, one of 5 minutes), split
between the two repetition rates, with one dead pulser:
  - saving writes one file per day × array, one segment each;
  - saving the same again replaces, never doubles; a shorter scan of the same time does not
    replace a longer one;
  - the History adds up: blinks, full-power hours, rate per hour, each rate alone;
  - the dead pulser's dark score becomes the "out" level of the array;
  - the History tab draws, fills its table, has hover readouts, exports its CSVs;
  - the Rates & trends pulser × day map on a long day: hover readout and click-to-pick.

Writes only into a temporary folder. Run from the program folder:
    python testing/test_history.py
"""
import csv
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HIST = tempfile.mkdtemp(prefix="pm_hist_test_")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = HIST

import numpy as np  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

# The dead-level checks here pin the rule used WITHOUT the measured off levels;
# the measured rule is tested in test_off_references.py.
pm._off_levels = lambda: {}

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

app = QApplication.instance() or QApplication([])
failures = []
NS = pm._NS_PER_S
DAY0 = datetime(2026, 11, 16, tzinfo=pm._PLOT_TZ)        # a Monday


def check(label, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + str(detail)) if detail else ''}")
    if not cond:
        failures.append(label)


def ns(day, h, m=0, s=0):
    return int((DAY0 + timedelta(days=day, hours=h, minutes=m, seconds=s)).timestamp()) * NS


def make_analysis():
    times, judge = [], []
    for day in range(3):
        for k in range(0, 10 * 3600, 10):
            times.append(ns(day, 8) + k * NS)
            judge.append(True)
        times.append(ns(day, 18))
        judge.append(False)
    for k in range(0, 300, 10):
        times.append(ns(3, 9) + k * NS)
        judge.append(True)
    times.append(ns(3, 9, 5))
    judge.append(False)

    def ev(t, partial=False, score=0.3):
        return pm.DropoutEvent(start_ns=t, recovery_ns=t + NS, dark_frames=1,
                               kind=pm.KIND_DROPOUT, min_score=score, partial=partial)

    a3 = [ev(ns(d, 9, 30)) for d in range(3)] + [ev(ns(2, 14, 0)), ev(ns(2, 15, 0))]
    c5 = [ev(ns(d, 14, 10), True, 0.7) for d in range(3)]

    def st(name, events, dead=False):
        return SimpleNamespace(name=name, events=events, is_dead=dead, was_replaced=False,
                               dead_spans=[(ns(0, 8), None)] if dead else [],
                               dead_since_ns=ns(0, 8) if dead else None, dead_until_ns=None)

    stats = [st("A3", a3), st("C5", c5), st("E1", [], dead=True)]
    n = len(times)
    score = np.ones((n, 3), dtype=np.float32)
    score[:, 2] = 0.28                      # the dead pulser, fully dark
    a = SimpleNamespace(
        times_ns=times, frame_judge=judge, frame_below_full=[False] * n,
        trips=[], warmup_windows=[], excluded=None, power=None, fleet=None,
        params=pm.AnalysisParams(), stats=stats, stretches=[], score_matrix=score)
    # Days 1 and 2 at 3.3 Hz, day 3 from 12:00 at 0.2 Hz.
    a.rate_spans = {pm.RR_HIGH: [(ns(0, 0), ns(2, 12))], pm.RR_LOW: [(ns(2, 12), ns(4, 0))]}
    return a


def main():
    a = make_analysis()
    store = pm._HISTORY
    check("History folder is the test's", str(store.folder) == HIST, store.folder)

    print("\nSaving")
    n = store.save_result("PD1M1", a)
    files = sorted(Path(HIST).glob("*.json"))
    check("one file per day", n == 4 and len(files) == 4, [f.name for f in files])
    d0 = json.loads(files[0].read_text(encoding="utf-8"))
    seg = d0["segments"][0]
    check("day 1 full-power hours", abs(seg["op_s"] / 3600 - 10.0) < 0.01, seg["op_s"])
    check("day 1 all at 3.3 Hz", abs(seg["op_rr"][pm.RR_HIGH] - seg["op_s"]) < 1
          and seg["op_rr"][pm.RR_LOW] == 0, seg["op_rr"])
    check("day 1 shots saved (10 h at 3.3 Hz)", abs(seg["shots"] - 120000) < 50,
          seg.get("shots"))
    check("day 1 blinks with their rate", len(seg["blinks"]) == 2
          and all(b[4] == pm.RR_HIGH for b in seg["blinks"]), seg["blinks"])
    check("the dead pulser and its dark score", seg["dead"][0][0] == "E1"
          and abs(seg["dead"][0][2] - 0.28) < 1e-6, seg["dead"])
    # v4 (3 Dec 2026): judged frames and dark shots, per rate; blinks carry dark frames.
    fr_r, dk = seg.get("frames_read") or {}, seg.get("dark_shots") or {}
    check("v4: judged frames saved, all = the rate's", fr_r.get("all", 0) > 0
          and fr_r.get("all") == fr_r.get(pm.RR_HIGH), fr_r)
    check("v4: dark shots saved, never more than the frames", 0 <= dk.get("all", -1)
          <= fr_r.get("all", 0), dk)
    check("v4: each blink's dark frames (6th) and below-zero flag (7th)",
          all(len(b) >= 7 and isinstance(b[5], int) for b in seg["blinks"]), seg["blinks"])
    check("v4: version written", d0.get("version") == 4, d0.get("version"))
    store.save_result("PD1M1", a)
    d0b = json.loads(files[0].read_text(encoding="utf-8"))
    check("saving again replaces, never doubles", len(d0b["segments"]) == 1)
    short = make_analysis()
    short.times_ns = [t for t in short.times_ns if ns(0, 9) <= t < ns(0, 10)]
    short.frame_judge = [True] * len(short.times_ns)
    short.frame_below_full = [False] * len(short.times_ns)
    short.score_matrix = None
    store.save_result("PD1M1", short)
    d0c = json.loads(files[0].read_text(encoding="utf-8"))
    check("a shorter scan does not replace the whole day",
          len(d0c["segments"]) == 1 and d0c["segments"][0]["span"] == seg["span"])

    print("\nAdding up")
    m = pm._HistModel(store.load(), None)
    rows = {r["name"]: r for r in m.ranking()}
    op_h = m.op_total("PD1M1") / 3600
    check("hours over every day", abs(op_h - (30 + 5 / 60)) < 0.02, op_h)
    # 24 h at 3.3 Hz (12 000 shots an hour) + 6 h 5 min at 0.2 Hz (720 an hour).
    shots = 24 * 12000 + (6 + 5 / 60) * 720
    check("shots over every day", abs(rows["A3"]["shots"] - shots) < 5, rows["A3"]["shots"])
    pm._SHOTS_N[0] = 1000
    check("A3 rate per 1000 shots", abs(rows["A3"]["rate"] - 5 / shots * 1000) < 1e-4,
          rows["A3"]["rate"])
    check("the dead pulser's own days hold no shots for it", rows["E1"]["shots"] == 0,
          rows["E1"]["shots"])
    check("dead pulser listed with its dead days", rows["E1"]["dead_days"] == 4,
          rows["E1"]["dead_days"])
    check("dead pulser's level = its own dark reading",
          abs(m.pout[("PD1M1", "E1")] - 0.28) < 1e-6, m.pout.get(("PD1M1", "E1")))
    a3_low = min(sc for c, n, _t, sc, _p, _d in m.blinks if n == "A3" and np.isfinite(sc))
    check("A3's dead level = its own lowest blink", abs(m.pout[("PD1M1", "A3")] - a3_low)
          < 1e-9, m.pout.get(("PD1M1", "A3")))
    check("A3 typical level within 0–100 %", 0.0 <= rows["A3"]["med_level"] <= 100.0,
          rows["A3"]["med_level"])
    m02 = pm._HistModel(store.load(), pm.RR_LOW)
    r02 = {r["name"]: r for r in m02.ranking()}
    check("0.2 Hz alone: A3's two afternoon blinks",
          r02["A3"]["full"] == 2, r02["A3"]["full"])
    check("0.2 Hz hours: day 3 afternoon + day 4",
          abs(m02.op_total("PD1M1") / 3600 - (6 + 5 / 60)) < 0.02,
          m02.op_total("PD1M1") / 3600)

    print("\nOut level in Rates & trends")
    model = pm._RateModel([("PD1M1", a)])
    pm._apply_out_levels("PD1M1", a)
    model = pm._RateModel([("PD1M1", a)])
    check("Rates: the dead pulser's own dark reading", abs(model.pout.get(("PD1M1", "E1"),
          -1) - 0.28) < 1e-6, model.pout.get(("PD1M1", "E1")))

    print("\nHistory tab")
    tab = pm._HistoryTab()
    tab.resize(1500, 900)
    tab.refresh(force=True)
    check("table rows", tab._tbl.rowCount() == 3, tab._tbl.rowCount())
    check("info names the days", "4 days saved" in tab._info.text(), tab._info.text())
    # The week-by-week map was removed (30 Nov 2026), then "Dead pulsers per day" too; the
    # rate and the stops per day each have a readout, the rate first.
    check("two graphs with a readout", len(tab._fhover.targets) == 2)
    ax_d = tab._fhover.targets[0][0]
    find_d = tab._fhover.targets[0][1]
    x_day1 = pm._HistoryTab._day_num(m.days[0]) + 0.5
    hit = find_d(SimpleNamespace(inaxes=ax_d, xdata=x_day1, ydata=0))
    check("day readout in shots", hit is not None and "shots" in hit[1],
          hit[1].replace("\n", " / ") if hit else None)
    # v4 days: dark shots and frames read per shot in the readout; read every 10 s at
    # 3.3 Hz = far under 95 % of the shots → hollow points on the graph.
    check("day readout: dark shots and frames read per shot", hit is not None
          and "dark shots" in hit[1] and "frames read per shot 0.03" in hit[1],
          hit[1].replace("\n", " / ") if hit else None)
    hollow = [ln for ln in ax_d.get_lines() if ln.get_markerfacecolor() == "white"]
    check("days read in part drawn hollow", len(hollow) == 1 and len(hollow[0].get_xdata()) >= 3,
          [len(ln.get_xdata()) for ln in hollow])
    lo_y = ax_d.get_ylim()[0]
    check("zero is above the bottom line (a 0-blink day is seen)", lo_y < 0, lo_y)
    tab._rr_btns[1].click()
    check("History follows the rate pick", tab._model.rr == pm.RR_LOW)
    pm._RR_PICK[0] = 0
    with tempfile.TemporaryDirectory() as tmp:
        pm._write_history_csv(Path(tmp), pm._HistModel(store.load(), None))
        with open(Path(tmp) / "pulser_history_pulsers.csv", encoding="utf-8") as f:
            rows_csv = list(csv.DictReader(f))
        check("history CSV", sorted(r["pulser"] for r in rows_csv) == ["A3", "C5", "E1"])
    out = HERE / "gui_out"
    out.mkdir(exist_ok=True)
    tab._fig.savefig(str(out / "history_tab_synthetic.png"), dpi=90)

    print("\nRates & trends heat map on a long day")
    rt = pm._RatesTab()
    rt.resize(1500, 950)
    rt.update_data("PD1M1", a)
    ax = rt._heat_ax
    check("heat map drawn", ax is not None)
    if ax is not None:
        # The map has its own scrolling canvas and a real time axis (30 Nov 2026).
        f = next(fn for aa, fn in rt._hhover.targets if aa is ax)
        m_ = rt._model
        e_ = m_.hour_edges if m_.hourly else m_.day_edges
        x_mid = float(pm._ns_to_num((int(e_[0]) + int(e_[1])) // 2))
        hit = f(SimpleNamespace(inaxes=ax, xdata=x_mid, ydata=0))
        check("heat cell readout names pulser, day and hours", hit is not None
              and "A3" in hit[1] and "at full power" in hit[1],
              hit[1].replace("\n", " / ") if hit else None)
        check("heat map on the same time axis as the graph above",
              tuple(ax.get_xlim()) == tuple(rt._ov_ax.get_xlim()),
              (ax.get_xlim(), rt._ov_ax.get_xlim()))
        rt._on_press(SimpleNamespace(inaxes=ax, xdata=x_mid, ydata=0, button=1))
        check("click on a row picks that pulser", rt._pick == ("PD1M1", "A3"), rt._pick)
    rt._fig.savefig(str(out / "rates_tab_long_day.png"), dpi=90)
    rt._hfig.savefig(str(out / "rates_tab_long_day_by_day.png"), dpi=90)

    print("")
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
