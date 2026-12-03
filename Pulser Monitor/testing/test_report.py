"""Export report / Import report: a finished scan saved to one file and opened again in a
fresh window must show the same thing.

Synthetic day from test_pulser.py under two array keys, put into a hidden window
(offscreen — nothing on screen, the keyboard focus is never taken), exported through the
real button handler (file dialog scripted), imported into a second window, and compared:
arrays, frames, stops, events, blinks, the settings in the sidebar, the time window, the
progress bar's steps. Also: a file that is not a report, a damaged one, and a pickle that
names a function outside the allowed list are refused with a message.

    python testing/test_report.py [--bench <bench day folder>]   (real day, timed)
"""
import argparse
import gzip
import os
import pickle
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "report"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])
pm._REPORT_DIR_FILE = OUT / "report_dir.txt"
failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


# No dialog may open: scripted answers instead.
_msgs = []
QMessageBox.information = staticmethod(lambda *a, **k: _msgs.append(("info", a[2])))
QMessageBox.warning = staticmethod(lambda *a, **k: _msgs.append(("warn", a[2])))
_next_path = [""]
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (_next_path[0], ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (_next_path[0], ""))
_next_paths = [None]          # several files picked at once; None = just `_next_path`
QFileDialog.getOpenFileNames = staticmethod(
    lambda *a, **k: (_next_paths[0] or ([_next_path[0]] if _next_path[0] else []), ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)


def wait_done(w, timeout=300):
    steps = []
    w._report_sig.progress.connect(lambda pm_, t: steps.append((pm_, t)))
    t0 = time.monotonic()
    while w._report_busy and time.monotonic() - t0 < timeout:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return steps


def synthetic():
    rois = tp.load_rois()
    ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
    for r in rois:
        t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
        r.ref_brightness, r.ref_contrast = t, c
    rng = np.random.default_rng(11)
    samples = tp.build(rois, ref, [
        (20, "ok", None), (1, "dark", ["C4"]), (15, "ok", None), (6, "dark", ["C4"]),
        (20, "blank", None), (20, "ok", None)], rng)
    params = pm.AnalysisParams()
    an = pm.analyze_camera(rois, samples, params)
    an2 = pm.analyze_camera(rois, samples, params)
    return {"PD1M1": (samples, rois, an), "PD3M1": (list(samples), list(rois), an2)}, params


def bench(folder):
    data = {}
    for pkl in sorted(Path(folder).glob("*.pkl")):
        with open(pkl, "rb") as f:
            d = pickle.load(f)
        data[d["cam"]] = (d["samples"], d["rois"], d["analysis"])
    return data, pm.AnalysisParams()


def fill(w, data, params):
    w._results_by_camera = {k: list(v[0]) for k, v in data.items()}
    w._analysis_by_camera = {k: v[2] for k, v in data.items()}
    w._scan_rois = {k: list(v[1]) for k, v in data.items()}
    w._scan_params = params
    first = next(iter(data))
    t0, t1 = data[first][0][0].ts_ns, data[first][0][-1].ts_ns
    w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(t0), pm._ns_to_dt(t1)
    w._start_dt, w._end_dt = w._scan_start_dt, w._scan_end_dt
    w._tw_picked = True
    w._present_results()
    app.processEvents()


def fingerprint(w):
    out = {}
    for k, a in w._analysis_by_camera.items():
        out[k] = (len(w._results_by_camera[k]), len(a.trips),
                  [t.kind for t in a.trips], a.blinks_total,
                  sum(len(s.events) for s in a.stats),
                  round(float(np.nansum(a.score_matrix)), 4))
    return out


ap = argparse.ArgumentParser()
ap.add_argument("--bench")
args = ap.parse_args()
data, params = bench(args.bench) if args.bench else synthetic()
params.blink_below = 0.61          # a non-default line, to see it come back

print("\nExport report")
w1 = pm.PulserMonitorWidget()
w1.resize(1500, 900)
check("Export report is off before a scan", not w1._btn_report_out.isEnabled())
fill(w1, data, params)
check("Export report is on after results", w1._btn_report_out.isEnabled())
before = fingerprint(w1)
path = OUT / "day.pmreport"
if path.exists():
    path.unlink()
_next_path[0] = str(OUT / "day")             # extension added by the program
t = time.monotonic()
w1._export_report()
check("busy while saving: buttons locked, bar shown",
      w1._report_busy and not w1._btn_report_in.isEnabled()
      and not w1._btn_scan.isEnabled() and not w1._report_prog.isHidden())
steps = wait_done(w1)
print(f"  saved in {time.monotonic() - t:.2f} s, {path.stat().st_size / 1e6:.2f} MB"
      if path.exists() else "  not saved")
check("report written with its extension", path.exists())
check("no side file left", not Path(str(path) + ".part").exists())
texts = [s[1] for s in steps]
check("progress names the steps", any("Step 1/" in s for s in texts)
      and any(pm._cam_label(k) in s for s in texts for k in data), "; ".join(texts[:6]))
check("progress ends at 100 %", steps and steps[-1][0] == 1000, str(steps[-1:]))
check("bar hidden, buttons back after saving",
      w1._report_prog.isHidden() and w1._btn_report_in.isEnabled()
      and w1._btn_scan.isEnabled())
check("done line names the file", "day.pmreport" in w1._report_lbl.text(),
      w1._report_lbl.text())

print("\nImport report into a fresh window")
w2 = pm.PulserMonitorWidget()
w2.resize(1500, 900)
w2._thr_sb.setValue(0.5)
_next_path[0] = str(path)
t = time.monotonic()
w2._import_report()
steps = wait_done(w2)
print(f"  opened in {time.monotonic() - t:.2f} s")
after = fingerprint(w2)
check("same arrays, frames, stops, events, blinks and scores", before == after,
      f"{before} vs {after}" if before != after else "")
check("arrays in the View list",
      [w2._result_cam_combo.itemText(i) for i in range(w2._result_cam_combo.count())]
      == [w1._result_cam_combo.itemText(i) for i in range(w1._result_cam_combo.count())])
check("blink line restored in the sidebar", abs(w2._thr_sb.value() - 0.61) < 1e-9,
      str(w2._thr_sb.value()))
check("time window restored", w2._tw_text() == w1._tw_text(), w2._tw_text())
check("Scan ticks follow the report",
      sorted(w2._selected_cam_keys()) == sorted(data))
check("progress names the steps on import",
      any("read" in s[1] for s in steps), "; ".join(s[1] for s in steps[:5]))
check("Export report on again after import", w2._btn_report_out.isEnabled())
check("stats page drawn", w2._stats_stack.is_fresh(w2._result_cam_combo.currentText()))
for _ in range(50):
    app.processEvents()
w2._thr_sb.setValue(0.61)
app.processEvents()
check("re-count after import still works (analysis job built)",
      w2._analysis_job(next(iter(data))) is not None)

print("\nProgress figures")
vals = {k: v.text() for k, v in w2._report_vals.items()}
check("figures stay after the end: started, elapsed, data",
      not w2._report_box.isHidden() and vals["started"] != "—"
      and vals["elapsed"] != "—" and "MB" in vals["data"], str(vals))

print("\nExport all (folder) carries the report; Import finds it from any file there")
folder = OUT / "all"
folder.mkdir(exist_ok=True)
for old in folder.iterdir():
    old.unlink()
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(folder))
_msgs.clear()
seen = []
_orig_prog = w1._on_report_progress


def _rec_prog(*a):
    _orig_prog(*a)
    seen.append(w1._report_lbl.text())


w1._on_report_progress = _rec_prog
w1._export_all()
bar_shown = not w1._report_prog.isHidden()
t0 = time.monotonic()
while not any(m[0] == "info" and "Saved" in m[1] for m in _msgs) \
        and time.monotonic() - t0 < 300:
    app.processEvents()
    time.sleep(0.01)
w1._on_report_progress = _orig_prog
check("Export all finished", any("Saved" in m[1] for m in _msgs),
      _msgs[-1][1].splitlines()[0] if _msgs else "no message")
check("Export all shows its progress: bar, pictures, files, report",
      bar_shown and any("picture" in s for s in seen) and any("file " in s for s in seen)
      and any("report" in s for s in seen), " | ".join(seen[:3] + seen[-3:]))
check("Export all done line, bar hidden",
      "Export all: saved" in w1._report_lbl.text() and w1._report_prog.isHidden(),
      w1._report_lbl.text())
check("the report is in the folder", (folder / "pulser_report.pmreport").exists())
check("the message counts it, no problems",
      _msgs and "pulser_report" not in _msgs[-1][1] and "Problems" not in _msgs[-1][1],
      _msgs[-1][1].replace("\n", " | ")[:200] if _msgs else "")
w3 = pm.PulserMonitorWidget()
w3.resize(1500, 900)
_next_path[0] = str(folder / "pulser_analysed_time.csv")
w3._import_report()
wait_done(w3)
check("a CSV of the folder opens the folder's report", fingerprint(w3) == before,
      str(fingerprint(w3)))

print("\nAn Export all folder from before reports")
oldf = OUT / "old_all"
oldf.mkdir(exist_ok=True)
for old in oldf.iterdir():
    old.unlink()
for p in folder.iterdir():
    if p.suffix == ".csv":
        (oldf / p.name).write_bytes(p.read_bytes())
w4 = pm.PulserMonitorWidget()
_msgs.clear()
_next_path[0] = str(oldf / "pulser_analysed_time.csv")
w4._import_report()
app.processEvents()
check("says it cannot be rebuilt and what was set",
      _msgs and _msgs[-1][0] == "info" and "Scan" in _msgs[-1][1],
      _msgs[-1][1][:120].replace("\n", " ") if _msgs else "")
check("time window set from the folder", w4._tw_text() == w1._tw_text(), w4._tw_text())
check("arrays ticked from the folder", sorted(w4._selected_cam_keys()) == sorted(data),
      str(w4._selected_cam_keys()))
check("nothing shown as results", not w4._results_by_camera)

print("\nBad files")
bad = OUT / "not_a_report.pmreport"
bad.write_bytes(b"hello")
_msgs.clear()
_next_path[0] = str(bad)
w2._import_report()
wait_done(w2)
check("a non-report is refused with a message", _msgs and _msgs[-1][0] == "warn",
      _msgs[-1][1].splitlines()[-1] if _msgs else "")
check("results kept after a refused file", fingerprint(w2) == after)

cut = OUT / "cut.pmreport"
cut.write_bytes(path.read_bytes()[: max(200, path.stat().st_size // 2)])
_msgs.clear()
_next_path[0] = str(cut)
w2._import_report()
wait_done(w2)
check("a cut-off report is refused", _msgs and _msgs[-1][0] == "warn",
      _msgs[-1][1].splitlines()[-1] if _msgs else "")


class _Evil:
    def __reduce__(self):
        return (os.getcwd, ())


evil = OUT / "evil.pmreport"
with gzip.open(evil, "wb") as gz:
    pickle.dump({"format": pm.REPORT_FORMAT, "version": 1, "cams": ["PD1M1"],
                 "x": _Evil()}, gz)
_msgs.clear()
_next_path[0] = str(evil)
w2._import_report()
wait_done(w2)
check("a pickle naming a foreign function is refused",
      _msgs and "never contains" in _msgs[-1][1], _msgs[-1][1] if _msgs else "")

print("\nMonths: which calendar months a window touches")
tz = pm.TZ_PRAGUE
NS = 1_000_000_000


def _ns(y, mo, d, h=0, mi=0, s=0):
    return int(pm.datetime(y, mo, d, h, mi, s, tzinfo=tz).timestamp()) * NS


m = pm._report_months(_ns(2026, 10, 3), _ns(2026, 10, 20))
check("inside one month: one part, clipped", m == [("2026-10", _ns(2026, 10, 3),
                                                     _ns(2026, 10, 20))], str(m))
m = pm._report_months(_ns(2026, 8, 1), _ns(2026, 10, 31, 23, 59, 59))
check("Aug to Oct: three parts", [x[0] for x in m] == ["2026-08", "2026-09", "2026-10"],
      str([x[0] for x in m]))
check("parts meet without gap or overlap",
      all(m[i][2] == m[i + 1][1] for i in range(len(m) - 1)))
check("October (DST end) is 31 days + 1 h",
      pm._report_months(_ns(2026, 10, 1), _ns(2026, 11, 1))[0][2]
      - pm._report_months(_ns(2026, 10, 1), _ns(2026, 11, 1))[0][1] == (31 * 24 + 1) * 3600 * NS)
m = pm._report_months(_ns(2026, 12, 20), _ns(2027, 1, 5))
check("across New Year", [x[0] for x in m] == ["2026-12", "2027-01"], str(m))

print("\nReports by month (two months: the synthetic day moved across 1 Nov)")
import dataclasses  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="pm_months_"))
edge = _ns(2026, 11, 1)
two = {}
for k, (samples, rois, _an) in data.items():
    shift = edge - samples[len(samples) // 2].ts_ns
    moved = [dataclasses.replace(s, ts_ns=s.ts_ns + shift) for s in samples]
    two[k] = (moved, rois, pm.analyze_camera(rois, moved, params))
n_frames = {k: len(v[0]) for k, v in two.items()}
w5 = pm.PulserMonitorWidget()
w5.resize(1500, 900)
fill(w5, two, params)
w5._scan_start_dt = pm._ns_to_dt(_ns(2026, 10, 31, 23))
w5._scan_end_dt = pm._ns_to_dt(_ns(2026, 11, 1, 0, 59, 59))
asked = []
w5._ask_month_files = lambda parts: (asked.append([p["label"] for p in parts]), "split")[1]
split_dir = tmp / "export"
split_dir.mkdir()
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(split_dir))
_msgs.clear()
w5._export_report()
wait_done(w5)
check("Export report asks, naming both months", asked == [["2026-10", "2026-11"]], str(asked))
files = sorted(p.name for p in split_dir.glob("*" + pm.REPORT_EXT))
labels = " ".join(pm._cam_label(k) for k in two)
check("two month files, named by their days",
      files == [f"Pulser report 2026-10-31 to 2026-10-31 {labels}.pmreport",
                f"Pulser report 2026-11-01 to 2026-11-01 {labels}.pmreport"], str(files))
check("message lists the files", _msgs and "2 month file" in _msgs[-1][1],
      _msgs[-1][1][:80] if _msgs else "")
reps = [pm._read_report(str(split_dir / f), lambda *a: None) for f in files]
for k in two:
    got = [len(c[1]) for r in reps for c in r["cams"] if c[0] == k]
    check(f"{pm._cam_label(k)}: frames of the months add up", sum(got) == n_frames[k],
          f"{got} vs {n_frames[k]}")
check("no frame in the wrong month",
      all(r["header"]["window_ns"][0] <= s.ts_ns < r["header"]["window_ns"][1]
          for r in reps for c in r["cams"] for s in c[1]))
check("each month has its own analysis",
      all(c[3] is not None and len(c[3].times_ns) <= len(c[1]) for r in reps for c in r["cams"]))
check("the months meet at midnight of the 1st",
      reps[0]["header"]["window_ns"][1] == edge == reps[1]["header"]["window_ns"][0])

print("\nSplit report by month: an old one-file report")
w5._ask_month_files = lambda parts: "one"
big = tmp / "big" / "two months.pmreport"
big.parent.mkdir()
_next_path[0] = str(big)
w5._export_report()
wait_done(w5)
check("one file when asked for one", big.exists())
shown_before = fingerprint(w5)
_msgs.clear()
_next_path[0] = str(big)
w5._split_report()
for _ in range(3):
    wait_done(w5)
got = sorted(p.name for p in big.parent.glob("*" + pm.REPORT_EXT))
check("split writes the two months next to it, original kept",
      len(got) == 3 and "two months.pmreport" in got, str(got))
check("split says what it wrote", _msgs and "2 month file" in _msgs[-1][1],
      _msgs[-1][1][:80] if _msgs else "")
check("what is shown did not change", fingerprint(w5) == shown_before)
_msgs.clear()
_next_path[0] = str(split_dir / files[0])
w5._split_report()
wait_done(w5)
check("a one-month report: nothing to split", _msgs and "nothing to split" in _msgs[-1][1],
      _msgs[-1][1] if _msgs else "")

print("\nImport report: both months picked at once, shown joined from the library")
os.environ["PULSER_MONITOR_LIBRARY_DIR"] = str(tmp / "library")
w6 = pm.PulserMonitorWidget()
w6.resize(1500, 900)
w6._gate_hours_chk.setChecked(False)
_next_paths[0] = [str(split_dir / f) for f in files]
_msgs.clear()
w6._import_report()
t0 = time.monotonic()
while (w6._report_busy or w6._scanning or not w6._analysis_by_camera) \
        and time.monotonic() - t0 < 300:
    app.processEvents()
    time.sleep(0.01)
for _ in range(20):
    app.processEvents()
_next_paths[0] = None
check("no warning", not any(m_[0] == "warn" for m_ in _msgs), str(_msgs[-1:]))
check("shown from the library", getattr(w6, "_from_library", False))
check("joined window = both months",
      w6._window_ns() == (reps[0]["header"]["window_ns"][0], reps[1]["header"]["window_ns"][1]),
      w6._tw_text())
check("every frame of both months", {k: len(v) for k, v in w6._results_by_camera.items()}
      == n_frames, str({k: len(v) for k, v in w6._results_by_camera.items()}))
check("blink line from the reports", abs(w6._thr_sb.value() - 0.61) < 1e-9,
      str(w6._thr_sb.value()))
shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{'ALL PASS' if not failures else f'{len(failures)} FAILED: {failures}'}")
sys.exit(1 if failures else 0)
