"""Headless smoke test of the Pulser Monitor result tabs + exports.

Feeds the synthetic sequence from test_pulser.py straight into the real widgets, so every
drawing path, tooltip and CSV writer is exercised without a share or a display.
"""
import csv
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the program folder
sys.path.insert(0, str(Path(__file__).resolve().parent))         # test_pulser

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

OUT = Path(__file__).parent / "gui_out"
OUT.mkdir(exist_ok=True)

app = QApplication.instance() or QApplication([])
failures = []


def check(label, cond, detail=""):
    # Through whatever the console can encode: the details here quote real UI text, which
    # contains dashes and arrows, and a cp1250 console must not take the run down with it.
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for r in rois:
    t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
    r.ref_brightness, r.ref_contrast = t, c
warm_factor = 0.93
warm_arr = ref * warm_factor
for r in rois:
    t, _g, c = pm._tile_floor_contrast(warm_arr, r.x, r.y, r.w, r.h)
    r.warm_brightness, r.warm_contrast = t, c

rng = np.random.default_rng(11)
victim = "C4"
samples = tp.build(rois, ref, [
    (12, "warm", warm_factor),      # warm-up at the start of the day
    (20, "ok", None),
    (1,  "dark", [victim]),         # dropout (a flicker)
    (15, "ok", None),
    (6,  "dark", [victim]),         # dropout
    (15, "ok", None),
    (6,  "dark", [victim]),         # dark past the flicker limit -> trip
    (20, "blank", None),            # array down
    (10, "warm", warm_factor),      # warming again after the restart
    (20, "ok", None),
], rng)
an = pm.analyze_camera(rois, samples, pm.AnalysisParams())
print(f"analysis: {len(an.trips)} trip(s), {an.array_restarts} restart(s), "
      f"warm-up {pm._fmt_dur(an.warmup_total_ns)} in {len(an.warmup_windows)} window(s)")
start_ns, end_ns = an.times_ns[0], an.times_ns[-1]

print("\nTabs")
tab_map = pm._MapTab()
tab_map.update_data(tp.CAM, rois, an, start_ns, end_ns)
summary = tab_map._map_summary.text()
check("map tiles count the restarts", "restarts" in summary, summary[:160])
check("map tiles count the blinks", f"{an.blinks_total} blinks" in summary, summary[:160])
check("map tiles count the outages", f"{len(an.outages)} array outages" in summary,
      summary[:160])
for metric in ("Status", "Dropouts", "Faults", "Trips", "Caused trips",
               "Total outages", "Uptime %"):
    tab_map._metric_combo.setCurrentText(metric)
check("all heatmap metrics drew", True)

vi = next(i for i, r in enumerate(rois) if r.name == victim)
tab_map._select_pulser(vi)
tip = tab_map._tooltip_text(vi)
check("tooltip has dropouts", "Dropouts" in tip)
check("tooltip has faults and trips", "Faults:" in tip and "Trips:" in tip)
check("tooltip has caused outages", "Caused array outages: 1" in tip)
check("tooltip uptime names its denominator", "of array-up time" in tip)
check("tooltip has warm-up", "Array warm-up" in tip)
check("event table filled", tab_map._tbl.rowCount() == len(an.stats[vi].events),
      f"{tab_map._tbl.rowCount()} rows")

tab_stats = pm._StatsTab()
tab_stats.update_data(tp.CAM, an)
NT = len(pm._StatsTab.TRIP_COLS)
check("trip table has the new columns", tab_stats._tbl.columnCount() == NT)
row0 = [tab_stats._tbl.item(0, c).text() for c in range(NT)]
# The kind is a drop-down (the operator can correct it), not a plain cell.
row0[0] = tab_stats._tbl.cellWidget(0, 0).currentText()
check("trip row says what kind it was", row0[0] == "pulser trip", " | ".join(row0))
check("trip row says what became of the culprit", "revived" in row0[4], " | ".join(row0))
check("trip row names the cause", victim in row0[4], " | ".join(row0))
check("trip row marks the restart", row0[3] == "yes", " | ".join(row0))
# The event log is the record the operator asked for: every dark run with its time and
# length — the one-frame blinks included, since those are what is being counted.
NF = len(pm._StatsTab.FAULT_COLS)
check("event log has its columns", tab_stats._tbl_f.columnCount() == NF)
check("event log lists every event, blinks included",
      tab_stats._tbl_f.rowCount() == len(an.stats[vi].events) == 3,
      f"{tab_stats._tbl_f.rowCount()} rows")
frow = [tab_stats._tbl_f.item(0, c).text() for c in range(NF)]
check("event log names the pulser and the kind", frow[0] == victim and frow[1] in
      ("dropout", "fault", "trip"), " | ".join(frow))
check("event log times to the millisecond", "." in frow[2], frow[2])
check("event log shows how deep it went", frow[4] not in ("", "—"), frow[4])
# The stretches table: the day the way the operator checks it, one row per stretch.
check("stretches table has a row per stretch",
      tab_stats._tbl_s.rowCount() == len(an.stretches) >= 1,
      f"{tab_stats._tbl_s.rowCount()} rows, {len(an.stretches)} stretches")
srow = [tab_stats._tbl_s.item(0, c).text() for c in range(len(pm._StatsTab.STRETCH_COLS))]
check("stretch row names the blinking pulser", victim in srow[-1], " | ".join(srow))
check("stats tiles count the blinks",
      f"{an.blinks_total} blinks" in tab_stats._tiles.text(), tab_stats._tiles.text()[:160])
check("tooltip counts the blinks", "Blinks: 3" in tip, tip.splitlines()[1])
use = pm._time_use(an, start_ns, end_ns)
check("time bar shows the warm-up", any(c[0] == "warm-up" and c[1] > 0 for c in use),
      ", ".join(f"{c[0]} {pm._fmt_dur(c[1])}" for c in use))
check("time bar shows the outage", any(c[0] == "pulser outage" and c[1] > 0 for c in use))
check("time bar adds up to the window", abs(sum(c[1] for c in use) - (end_ns - start_ns))
      <= 1_000_000, f"{sum(c[1] for c in use)} vs {end_ns - start_ns}")

# One stretch picked: the charts and the event log narrow to it, "Whole window" undoes it.
s0 = an.stretches[0]
in_s0 = sum(1 for st in an.stats for ev in st.events
            if s0.start_ns <= ev.start_ns < s0.end_ns)
tab_stats._tbl_s.selectRow(0)
check("picking a stretch narrows to it", tab_stats._span == (s0.start_ns, s0.end_ns))
check("picked stretch: the event log lists only its events",
      tab_stats._tbl_f.rowCount() == in_s0, f"{tab_stats._tbl_f.rowCount()} vs {in_s0}")
check("picked stretch: the bar names it", "Stretch 1 only" in tab_stats._span_lbl.text(),
      tab_stats._span_lbl.text())
tab_stats._clear_span()
check("whole window again", tab_stats._span is None
      and tab_stats._tbl_f.rowCount() == len(an.stats[vi].events))
# How long each blink lasted, in camera frames (replaced the gap histogram 27 Nov 2026).
lens = pm._blink_len_recs(an, an.stretches)
n_run = sum(1 for st in an.stats for ev in st.events
            if ev.kind in (pm.KIND_DROPOUT, pm.KIND_FAULT))
check("blink length: one per blink the array ran through", len(lens) <= n_run,
      f"{len(lens)} of {n_run}")
check("blink length: at least one frame each", all(f >= 1 for f, *_r in lens), str(lens))
check("blink-length graph drawn",
      any("How long a blink lasted" in ax.get_title() for ax in tab_stats._fig.axes))

tab_all = pm._AllDataTab()
tab_all.update_data({tp.CAM: an})
check("all-data has its columns",
      tab_all._tbl_master.columnCount() == len(pm._ALLDATA_COLS))
check("all-data dropped the meaningless Avail %", "Avail %" not in pm._ALLDATA_COLS)
# 9 Dec 2026: the time it was recorded at full power, lit and dead, shots, rates, depths.
tab_all._ensure_extra()
heads = [tab_all._tbl_master.horizontalHeaderItem(c).text()
         for c in range(tab_all._tbl_master.columnCount())]
for col in ("Full-power\ntime", "Lit\ntime", "Dead\ntime", "Shots", "Typical\ndrop",
            "Blinks\n0.2 Hz", "Blinks\n3.3 Hz"):
    check(f"all-data column {col!r}", col in heads)
check("the rate heading carries the N shots",
      any(h.startswith("Blinks per") and pm._fmt_int(pm._shots_n()) in h for h in heads),
      str([h for h in heads if h.startswith("Blinks per")]))
r0 = {heads[c]: tab_all._tbl_master.item(0, c).text() for c in range(len(heads))}
check("full-power time filled", r0["Full-power\ntime"] not in ("", "—"), r0["Full-power\ntime"])
check("lit time filled", r0["Lit\ntime"] not in ("", "—"), r0["Lit\ntime"])
check("shots filled", r0["Shots"] not in ("", "—"), r0["Shots"])

tab_run = pm._RunGraphTab()
tab_run.update_data(samples, rois, an, 0.60, 0.40)
check("run graph drew", True)
check("run graph opens on the 3D tower", tab_run._drawn_view == "3d"
      and hasattr(tab_run._ax, "get_zlim"))
n_marks = sum(len(v) for v in tab_run._pick_info.values())
check("tower: one marker per blink", n_marks == sum(st.blinks for st in an.stats),
      f"{n_marks} markers")
art, info = next(iter(tab_run._pick_info.items()))


class _Pick:
    artist, ind = art, [0]


tab_run._on_pick(_Pick())
check("tower: a picked marker is named", info[0][0] in tab_run._hint.text(),
      tab_run._hint.text())
tab_run._view_btns[1].click()
check("run graph switches to the 2D rows", tab_run._drawn_view == "2d"
      and not hasattr(tab_run._ax, "get_zlim"))
# The time cursor is the readout the operator asked for; exercise the text it produces
# rather than trusting that a mouse event would have worked.
mid = tab_run._frame_x()[len(an.times_ns) // 2]
readout = tab_run._readout(float(mid), float(vi))
check("cursor reads a Prague timestamp", ":" in readout.splitlines()[0],
      readout.splitlines()[0])
check("cursor names the pulser under it", victim in readout, " / ".join(readout.splitlines()))
# The score strip lives under the map timeline now, one pulser at a time.
check("map draws the selected pulser's score", tab_map._draw_score_strip() is True)
# No "dead" marker or legend entry on the 2D rows: the red row already says it.
leg = tab_run._ax.get_legend()
leg_txt = [t.get_text() for t in leg.get_texts()] if leg else []
check("2D rows: no 'dead' legend entry", "dead" not in leg_txt, str(leg_txt))
check("2D rows: blinks are circles", "blink (dropout)" in leg_txt or
      "blink (trip)" in leg_txt, str(leg_txt))

print("\nEvent rows and their images")
# A row click must only move the selected line, never re-plot the score strip.
redraws = []
_orig_strip = pm._MapTab._draw_score_strip
tab_map._draw_score_strip = lambda: (redraws.append(1), _orig_strip(tab_map))[1]
import time as _time  # noqa: E402
t0 = _time.perf_counter()
n_ev = tab_map._tbl.rowCount()
for k in range(20):
    tab_map._set_event(k % n_ev, evidence=False)
dt_ms = (_time.perf_counter() - t0) * 1000 / 20
check("a row click does not re-plot the score strip", not redraws, f"{len(redraws)} re-plots")
check("a row click is quick", dt_ms < 50, f"{dt_ms:.1f} ms per row")
del tab_map._draw_score_strip

# Images behind the samples: the victim lit, and the victim dark.
from dataclasses import replace as _dc_replace  # noqa: E402
from PIL import Image as _PilImage  # noqa: E402
lit_arr = np.clip(ref * 65535.0, 0, 65535).astype(np.uint16)
dark_arr = lit_arr.copy()
rv = rois[vi]
dark_arr[rv.y:rv.y + rv.h, rv.x:rv.x + rv.w] //= 10
lit_png, dark_png = OUT / "evid_lit.png", OUT / "evid_dark.png"
_PilImage.fromarray(lit_arr).save(lit_png)
_PilImage.fromarray(dark_arr).save(dark_png)
t_idx = {t: i for i, t in enumerate(an.times_ns)}
ev_samples = []
for sp in samples:
    i = t_idx.get(sp.ts_ns)
    off = i is not None and an.state_matrix[vi, i] == pm.STATE_OFF
    ev_samples.append(_dc_replace(sp, path=dark_png if off else lit_png))
tab_map.update_data(tp.CAM, rois, an, start_ns, end_ns, samples=ev_samples)
check("a new scan shows the map, not old images", tab_map._left_stack.currentIndex() == 0)
tab_map._select_pulser(vi)
check("picking a pulser keeps the map", tab_map._left_stack.currentIndex() == 0)
tab_map._tbl.cellClicked.emit(1, 0)
check("clicking a row shows its images", tab_map._left_stack.currentIndex() == 1)
evp = tab_map._evidence
shown = evp._shown
check("four images: reference, before, dark, after", len(shown) == 4,
      str([s[2] for s in shown]))
check("before is an image with the pulser lit", shown[1][0] == str(lit_png), str(shown[1]))
check("dark is an image with the pulser dark", shown[2][0] == str(dark_png), str(shown[2]))
check("after is an image with the pulser lit", shown[3][0] == str(lit_png), str(shown[3]))
# Each image says how far it is from the moment the pulser went out (23 Nov 2026).
check("before says how long before it went out", "before it went out" in shown[1][2],
      shown[1][2])
check("dark says how long after it went out",
      "after it went out" in shown[2][2] or "the moment it went out" in shown[2][2],
      shown[2][2])
check("after says when it came back", "back " in shown[3][2]
      and "after it went out" in shown[3][2] and "last dark image" in shown[3][2],
      shown[3][2])
check("header counts the dark images", "image" in evp._head.text() and "dark in" in
      evp._head.text(), evp._head.text())
t_end = _time.perf_counter() + 10
while _time.perf_counter() < t_end and evp._pending:
    app.processEvents()
    _time.sleep(0.01)
check("the images were read", all(evp._cache.get(s[0]) is not None for s in shown if s[0]))


def _box_level(view):
    img = view._pm.toImage()
    bx, by, bw, bh = (int(v) for v in view._box)
    vals = [img.pixelColor(x, y).red() for x in range(bx + 2, bx + bw - 2, 2)
            for y in range(by + 2, by + bh - 2, 2)]
    return sum(vals) / max(1, len(vals))


lv_before, lv_dark = _box_level(evp._views[1]), _box_level(evp._views[2])
check("the dark image is dark where the box is", lv_dark < 0.5 * lv_before,
      f"before {lv_before:.0f}, dark {lv_dark:.0f}")
crop_w = evp._views[1]._pm.width()
evp._toggle_whole()
check("whole array shows the full image", evp._views[1]._pm.width() == lit_arr.shape[1]
      and crop_w < lit_arr.shape[1], f"{crop_w} -> {evp._views[1]._pm.width()}")
evp._toggle_whole()
evp.resize(1000, 700)
evp.grab().save(str(OUT / "evidence.png"))
evp.closed.emit()
check("Close goes back to the map", tab_map._left_stack.currentIndex() == 0)

print("\nExports")
p = OUT / "full.csv"
pm.PulserMonitorWidget._write_full_csv(str(p), tp.CAM, rois, samples, an)
with open(p, newline="", encoding="utf-8") as f:
    rows = list(csv.reader(f))
hdr = rows[0]
check("full CSV has state column", f"{victim}_state" in hdr)
check("full CSV has frame_state", "frame_state" in hdr)
ci = hdr.index(f"{victim}_state")
states = [r[ci] for r in rows[1:]]
n_off = states.count("OFF")
check("full CSV OFF count matches the script", n_off == 1 + 6 + 6, f"{n_off} OFF rows")
fs = hdr.index("frame_state")
check("full CSV marks warm-up frames", sum(1 for r in rows[1:] if r[fs] == "warmup") == 22,
      str(sum(1 for r in rows[1:] if r[fs] == "warmup")))
# Blank frames are measured but excluded from the series, and the CSV says so rather than
# leaving the column empty. Found by their own label rather than by row number, so that
# lengthening a dark run in the script above cannot silently point this at the wrong rows.
blank_rows = [r[fs] for r in rows[1:]
              if r[fs] in ("no-array", "outage", "switched-off", "data-gap")]
check("every blank frame is accounted for and none reads as real data",
      len(blank_rows) == 20, f"{len(blank_rows)} of 20 — {sorted(set(blank_rows))}")

pm._write_events_csv(str(OUT / "events.csv"), tp.CAM, an)
pm._write_trips_csv(str(OUT / "trips.csv"), tp.CAM, an)
pm._write_warmup_csv(str(OUT / "warmup.csv"), tp.CAM, an)
with open(OUT / "trips.csv", newline="", encoding="utf-8") as f:
    trips = list(csv.reader(f))
check("trips CSV carries the cause", victim in trips[1][7], " | ".join(trips[1]))
check("trips CSV says whether it was an outage", trips[1][2] == "1", " | ".join(trips[1]))
with open(OUT / "warmup.csv", newline="", encoding="utf-8") as f:
    warms = list(csv.reader(f))
check("warm-up CSV has one row per window", len(warms) - 1 == len(an.warmup_windows))
with open(OUT / "events.csv", newline="", encoding="utf-8") as f:
    evs = list(csv.reader(f))
kinds = {r[2] for r in evs[1:]}
check("events CSV has the new kinds", {"dropout", "fault", "trip"} & kinds == kinds,
      str(kinds))
hdr_e = evs[0]
check("events CSV records the look-forward",
      {"array_fell", "restarts", "ended_by"} <= set(hdr_e), str(hdr_e))
check("events CSV records blink, partial and depth",
      {"blink", "partial", "lowest_score"} <= set(hdr_e), str(hdr_e))
pm._write_stretches_csv(str(OUT / "stretches.csv"), tp.CAM, an)
with open(OUT / "stretches.csv", newline="", encoding="utf-8") as f:
    srows = list(csv.reader(f))
check("stretches CSV has one row per stretch", len(srows) - 1 == len(an.stretches),
      str(len(srows) - 1))
check("stretches CSV lists the blinking pulser", victim in srows[1][12], " | ".join(srows[1]))

# The export slots open a file dialog; call the figure save they wrap instead.
tab_map._map_fig.savefig(OUT / "map.png", dpi=110)
tab_run._fig.savefig(OUT / "run.png", dpi=110)
tab_stats._fig.savefig(OUT / "stats.png", dpi=110)
check("map PNG written", (OUT / "map.png").stat().st_size > 5000)
check("run PNG written", (OUT / "run.png").stat().st_size > 5000)

print("\n" + ("ALL PASS" if not failures else f"FAILURES: {failures}"))
sys.exit(1 if failures else 0)
