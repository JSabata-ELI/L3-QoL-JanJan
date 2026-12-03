"""The repetition rate (0.2 Hz / 3.3 Hz) and the hover readouts (24 Nov 2026).

  - `rep_rate_spans` from scripted archiver answers: the value before the window, a change
    inside it, a 0 (laser stopped);
  - `_OpTime.restrict`: the full-power time of one rate, a piece cut in two;
  - the Statistics and Rates & trends pages with one rate picked: only that rate's blinks,
    stops and hours; "Both" as before; a result without the rate shows the warning;
  - every hover readout (`_FigHover`) finds what is under the mouse, and a mouse move
    repaints through blitting, not a full redraw;
  - the dead-pulser level and the depth of a blink against it.

No archiver, no share, nothing on screen. Run from the program folder:
    python testing/test_rep_rate.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_rr_")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []
NS = pm._NS_PER_S


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


# ── rep_rate_spans ──────────────────────────────────────────────────────────────
print("\nrep_rate_spans")
T0 = 1_790_000_000 * NS
H = 3600 * NS
answers = [(T0 - 30 * H, 3.333333), (T0 + 2 * H, 0.2), (T0 + 5 * H, 0.0),
           (T0 + 6 * H, 0.2)]
real_samples = pm._cpva_samples
pm._cpva_samples = lambda ch, a, b, **kw: [s for s in answers if a <= s[0] < b]
try:
    table, note = pm.rep_rate_spans(T0, T0 + 8 * H)
finally:
    pm._cpva_samples = real_samples
check("3.3 Hz from the value before the window", table[pm.RR_HIGH] == [(T0, T0 + 2 * H)],
      str(table[pm.RR_HIGH]))
check("0.2 Hz twice, the stopped hour left out",
      table[pm.RR_LOW] == [(T0 + 2 * H, T0 + 5 * H), (T0 + 6 * H, T0 + 8 * H)],
      str(table[pm.RR_LOW]))
check("note names both", "0.2 Hz" in note and "3.3 Hz" in note, note)
check("rate of a value", (pm._rr_of(0.2), pm._rr_of(3.33), pm._rr_of(0)) ==
      (pm.RR_LOW, pm.RR_HIGH, None))

# ── _OpTime.restrict ────────────────────────────────────────────────────────────
print("\n_OpTime.restrict")
op = pm._OpTime(np.asarray([0, 10 * NS], dtype=np.int64), np.asarray([10.0, 5.0]),
                np.asarray([10.0 * NS, 10.0 * NS]))
r = op.restrict([(5 * NS, 15 * NS)])
check("half of each piece", abs(r.total_s - (5.0 + 2.5)) < 1e-9, f"{r.total_s}")
check("nothing outside", op.restrict([]).total_s == 0.0)

# ── a real analysis, split into two rates ─────────────────────────────────────
print("\nStatistics with one rate picked")
rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for roi in rois:
    t, _g, c = pm._tile_floor_contrast(ref, roi.x, roi.y, roi.w, roi.h)
    roi.ref_brightness, roi.ref_contrast = t, c
rng = np.random.default_rng(5)
victim = "C4"
samples = tp.build(rois, ref, [
    (20, "ok", None), (1, "dark", [victim]), (15, "ok", None), (1, "dark", [victim]),
    (20, "ok", None), (1, "dark", [victim]), (20, "ok", None)], rng)
an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
lo, hi = int(an.times_ns[0]), int(an.times_ns[-1]) + 1
blinks = sorted(ev.start_ns for s in an.stats for ev in s.events if ev.is_blink)
check("three blinks to split", len(blinks) == 3, str(len(blinks)))
mid = (blinks[0] + blinks[1]) // 2       # first blink at 3.3 Hz, the other two at 0.2 Hz
an.rate_spans = {pm.RR_HIGH: [(lo, mid)], pm.RR_LOW: [(mid, hi)]}

tab = pm._StatsTab()
tab.resize(1500, 950)
pm._RR_PICK[0] = 0
tab.update_data(tp.CAM, an)
both = tab._tiles.text()
check("both: three blinks", "3 blinks" in both, both[:120])
tab._rr_btns[2].click()                   # 3.3 Hz
check("3.3 Hz picked", pm._rr_pick() == pm.RR_HIGH)
t33 = tab._tiles.text()
check("3.3 Hz: one blink", "1 blinks" in t33 or "1 blink" in t33, t33[:120])
check("tiles name the rate", "3.3 Hz" in t33, t33[:60])
n_ev = tab._tbl_f.rowCount()
check("event log only 3.3 Hz", n_ev == sum(1 for s in an.stats for ev in s.events
                                           if lo <= ev.start_ns < mid), str(n_ev))
tab._rr_btns[1].click()                   # 0.2 Hz
t02 = tab._tiles.text()
check("0.2 Hz: two blinks", "2 blinks" in t02, t02[:120])
judged_low = pm._judged_ns(an, lo, hi, [(mid, hi)])
judged_all = pm._judged_ns(an, lo, hi)
check("0.2 Hz hours are part of the whole", 0 < judged_low < judged_all,
      f"{judged_low} of {judged_all}")

# ── hover readouts ──────────────────────────────────────────────────────────────
print("\nHover readouts")
tab._rr_btns[0].click()
tab._canvas.draw()
targets = tab._fhover.targets
check("every graph has a readout", len(targets) >= 5, f"{len(targets)} targets")


def probe(fh, ax, xd, yd):
    x, y = ax.transData.transform((xd, yd))
    ev = SimpleNamespace(inaxes=ax, xdata=xd, ydata=yd, x=x, y=y)
    return next(f for a, f in fh.targets if a is ax)(ev), ev


ax_time = next(a for a, _f in targets if "Blinks per array" in a.get_title(loc="left"))
xl = ax_time.get_xlim()
hit, ev = probe(tab._fhover, ax_time, float(pm._ns_to_num(blinks[0])),
                0.5 * ax_time.get_ylim()[1])
check("over time: bin with its time and count", hit is not None and "blink" in hit[1],
      (hit[1] if hit else "None").replace("\n", " / "))
calls = {"draw": 0}
orig_draw = tab._canvas.draw


def counted_draw(*a, **k):
    calls["draw"] += 1
    return orig_draw(*a, **k)


tab._canvas.draw = counted_draw
t0 = time.perf_counter()
for i in range(30):
    xd = xl[0] + (xl[1] - xl[0]) * (i + 0.5) / 30
    x, y = ax_time.transData.transform((xd, 0.5))
    tab._fhover._on_motion(SimpleNamespace(inaxes=ax_time, xdata=xd, ydata=0.5, x=x, y=y))
dt = (time.perf_counter() - t0) / 30 * 1000
tab._canvas.draw = orig_draw
check("a mouse move never redraws the whole figure", calls["draw"] == 0,
      f"{calls['draw']} full draws")
check("a mouse move is quick", dt < 60, f"{dt:.1f} ms per move")
print(f"        ({dt:.1f} ms per move)")
tab._fhover.hide()

ax_len = next((a for a, _f in targets if "How long a blink lasted" in a.get_title()), None)
check("blink-length graph has a readout", ax_len is not None)
lens = pm._blink_len_recs(an, an.stretches)
if lens and ax_len is not None:
    hit, _e = probe(tab._fhover, ax_len, float(min(lens[0][0], 8)), 0.5)
    check("blink-length bar names the pulser", hit is not None and victim in hit[1],
          (hit[1] if hit else "None").replace("\n", " / "))

# ── Rates & trends ──────────────────────────────────────────────────────────────
print("\nRates & trends")
rt = pm._RatesTab()
rt.resize(1500, 950)
rt.update_data(tp.CAM, an)
hdrs = [rt._tbl.horizontalHeaderItem(c).text() for c in range(rt._tbl.columnCount())]
check("columns for each rate", any("0.2 Hz" in h for h in hdrs)
      and any("3.3 Hz" in h for h in hdrs), " | ".join(hdrs))
check("one unit: blinks per N shots", "shots" in rt._tbl.horizontalHeaderItem(3).text(),
      rt._tbl.horizontalHeaderItem(3).text())
row = {hdrs[c]: rt._tbl.item(0, c).text() for c in range(len(hdrs))}
check("the pulser row", row["Pulser"] == victim, str(row))
tip = rt._tbl.item(0, hdrs.index("Typical\ndrop")).toolTip()   # two-line heading
check("drop cell explains itself", "of its normal brightness" in tip, tip)
rt._rr_btns[2].click()
check("Rates follow the rate pick", rt._model.rr == pm.RR_HIGH
      and len(rt._model.blinks) == 1, f"{len(rt._model.blinks)} blinks")
pm._RR_PICK[0] = 0
rt.refresh_if_stale()
check("and back to both", rt._model.rr is None and len(rt._model.blinks) == 3)
ax_heat = rt._heat_ax
if rt._model.total_shots() < pm._RATE_MIN_SHOTS:
    # Too few shots for any cell to get a rate, so the map says "no blinks" — the readout
    # is tested in test_history.py's long day.
    check("short day: no heat map, no readout", ax_heat is None)
else:
    # The map has its own canvas and hover since 30 Nov 2026, on a real time axis.
    check("heat map has a readout", ax_heat is not None
          and any(a is ax_heat for a, _f in rt._hhover.targets))
if ax_heat is not None:
    _e0 = rt._model.hour_edges if rt._model.hourly else rt._model.day_edges
    _xm = float(pm._ns_to_num((int(_e0[0]) + int(_e0[1])) // 2))
    hit, _e = probe(rt._hhover, ax_heat, _xm, 0)
    check("heat cell readout names pulser and day", hit is not None and victim in hit[1],
          (hit[1] if hit else "None").replace("\n", " / "))

no_rate = pm.analyze_camera(rois, samples, pm.AnalysisParams())
pm._RR_PICK[0] = 1
rt.update_data(tp.CAM, no_rate)
check("rate unknown: the warning says so", rt._warn.isVisibleTo(rt)
      and "could not be read" in rt._warn.text(), rt._warn.text())
pm._RR_PICK[0] = 0

# ── the dead-pulser level ──────────────────────────────────────────────────────
print("\nDead-pulser level")
check("level 0 % at the dead level", abs(pm._level_pct(0.30, 0.30)) < 1e-9)
check("level 50 % half way", abs(pm._level_pct(0.65, 0.30) - 50) < 1e-9)
check("level 100 % at the normal level", abs(pm._level_pct(1.0, 0.30) - 100) < 1e-9)

print("")
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
