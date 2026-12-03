"""The graph changes of 30 Nov 2026.

  - Pulser Map: the time strip only in the cell of a dead pulser; the Rep. rate switch
    recounts the blinks of one rate;
  - Statistics: "Where the time went" as a timeline adds up to the same totals; the
    blink-length log scale switch;
  - Run Graph 2D: hidden categories are drawn white (code 9), never in their colour;
  - Rates & trends: the day-by-day map has one row per pulser that blinked (all of them
    with "Pulsers that never blinked"), the number in a cell follows the switch.

No archiver, no share, nothing on screen. Run from the program folder:
    python testing/test_graphs_30nov.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PULSER_MONITOR_HISTORY_DIR"] = tempfile.mkdtemp(prefix="pm_hist_30nov_")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + str(detail)) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for roi in rois:
    t, _g, c = pm._tile_floor_contrast(ref, roi.x, roi.y, roi.w, roi.h)
    roi.ref_brightness, roi.ref_contrast = t, c
rng = np.random.default_rng(7)
victim = "C4"
samples = tp.build(rois, ref, [
    (20, "ok", None), (1, "dark", [victim]), (15, "ok", None), (1, "dark", [victim]),
    (20, "ok", None), (1, "dark", [victim]), (20, "ok", None)], rng)
an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
lo, hi = int(an.times_ns[0]), int(an.times_ns[-1]) + 1
blinks = sorted(ev.start_ns for s in an.stats for ev in s.events if ev.is_blink)
mid = (blinks[0] + blinks[1]) // 2
an.rate_spans = {pm.RR_HIGH: [(lo, mid)], pm.RR_LOW: [(mid, hi)]}

# One pulser dead for the second half of the window (set by hand: the strip is about
# drawing, not about how a death is found).
dead = next(s for s in an.stats if s.name != victim)
half = (lo + hi) // 2
dead.is_dead = True
dead.dead_since_ns = half
dead.dead_until_ns = None
dead.dead_spans = [(half, None)]
dead.dead_before_window = False

# ── Pulser Map ─────────────────────────────────────────────────────────────────
print("\nPulser Map")
pm._RR_PICK[0] = 0
mt = pm._MapTab()
mt.resize(1400, 900)
mt.update_data(tp.CAM, rois, an, lo, hi, samples)
mt._draw_map()
ax = mt._map_ax
n_strips = len(ax.images) - 1          # the map itself is one image
check("one strip: only the dead pulser's cell", n_strips == 1, n_strips)
cell_txt = " ".join(t.get_text() for t in ax.texts)
check("both rates: the victim's three blinks", "3 blinks" in cell_txt, cell_txt[:200])
mt._rr_btns[1].click()                 # 0.2 Hz
cell_txt = " ".join(t.get_text() for t in mt._map_ax.texts)
check("0.2 Hz: two blinks", "2 blinks" in cell_txt and "3 blinks" not in cell_txt,
      cell_txt[:200])
check("summary names the rate", "0.2 Hz" in mt._map_summary.text(),
      mt._map_summary.text()[:80])
mt._rr_btns[2].click()                 # 3.3 Hz
cell_txt = " ".join(t.get_text() for t in mt._map_ax.texts)
check("3.3 Hz: one blink", "1 blink" in cell_txt and "2 blinks" not in cell_txt,
      cell_txt[:200])
pm._RR_PICK[0] = 0

# ── Statistics ─────────────────────────────────────────────────────────────────
print("\nStatistics")
totals = {lbl: ns for lbl, ns, _f, _i in pm._time_use(an, lo, hi)}
spans = pm._time_use_spans(an, lo, hi)
by_lbl: dict = {}
for lbl, s, e, _f, _i in spans:
    by_lbl[lbl] = by_lbl.get(lbl, 0) + (e - s)
check("timeline adds up to the whole window", sum(by_lbl.values()) == hi - lo,
      f"{sum(by_lbl.values())} vs {hi - lo}")
check("timeline categories = totals", all(abs(by_lbl.get(k, 0) - v) <= 1
                                          for k, v in totals.items()),
      f"{by_lbl} vs {totals}")
st = pm._StatsTab()
st.resize(1500, 950)
st.update_data(tp.CAM, an)
st._use_btns[1].click()
t_ax = st._fig.axes[0]
check("timeline drawn on a time axis", t_ax.get_xlim()[0] > 10000, t_ax.get_xlim())
st._log_chk.setChecked(True)
logs = [a for a in st._fig.axes if a.get_yscale() == "log"]
check("blink length on a log scale", len(logs) == 1, len(logs))
st._log_chk.setChecked(False)
st._use_btns[0].click()
out = HERE / "gui_out"
out.mkdir(exist_ok=True)
st._fig.savefig(str(out / "stats_30nov.png"), dpi=80)

# ── Run Graph 2D filter ────────────────────────────────────────────────────────
print("\nRun Graph filter")
pm._RunGraphTab._view = "2d"
rg = pm._RunGraphTab()
rg.resize(1400, 900)
rg.update_data(samples, rois, an, 0.6, 0.4, tp.CAM)
for chk in rg._filter_chks.values():
    chk.setChecked(False)
mesh = next(c for c in rg._ax.collections if hasattr(c, "get_array")
            and c.get_array() is not None)
codes = set(np.unique(np.asarray(mesh.get_array())).astype(int).tolist())
check("all hidden: only ON / OFF / white", codes <= {0, 1, pm._RG_HIDDEN_CODE}, codes)
for chk in rg._filter_chks.values():
    chk.setChecked(True)
check("filter row shown in 2D", rg._filter_bar.isVisibleTo(rg))

# ── Rates & trends day-by-day map ──────────────────────────────────────────────
print("\nRates & trends map")
rt = pm._RatesTab()
rt.resize(1500, 1000)
rt.update_data(tp.CAM, an)
n_blinked = len({(b.cam, b.name) for b in rt._model.select(rt._flt())})
check("one row per pulser that blinked", len(rt._heat_rows) == n_blinked,
      f"{len(rt._heat_rows)} vs {n_blinked}")
rt._h_all_chk.setChecked(True)
check("all pulsers with the tick box", len(rt._heat_rows) == len(an.stats),
      len(rt._heat_rows))
rt._h_all_chk.setChecked(False)
rt._hs_btns[1].click()
check("sort by name", rt._heat_rows == sorted(rt._heat_rows), rt._heat_rows[:5])
rt._hs_btns[0].click()
rt._hfig.savefig(str(out / "rates_heat_30nov.png"), dpi=80)

print("")
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
