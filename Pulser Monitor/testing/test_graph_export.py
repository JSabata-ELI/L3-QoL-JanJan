"""Export graphs: the graphs ticked in the dialog come out as PDF / JPG sheets, and the
window shows the same as before afterwards.

Synthetic day from test_pulser.py under two array keys, in a hidden window (offscreen —
nothing on screen, the keyboard focus is never taken). The dialog is built but never
shown; the file dialog and the message boxes are scripted.

Checked: the sheet layout (pages for 1/2/3/4/6 per sheet, pictures inside the sheet),
the table preview (first rows only), every row of the table can be drawn, PDF page count,
JPG files per sheet and per graph, and afterwards: the Run Graph view, the tower's turn,
the All page's pick, and the map's array are as they were.

    python testing/test_graph_export.py
"""
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "graph_export"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PIL import Image  # noqa: E402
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


_msgs = []
QMessageBox.information = staticmethod(lambda *a, **k: _msgs.append(("info", a[2])))
QMessageBox.warning = staticmethod(lambda *a, **k: _msgs.append(("warn", a[2])))
_next_path = [""]
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (_next_path[0], ""))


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


def clear_out(pattern):
    for p in OUT.glob(pattern):
        p.unlink()


# ── layout, no window ──
print("\nSheet layout")
pic = (np.full((300, 700, 3), 200, np.uint8))
pics = [(f"graph {i}", f"g{i}", pic) for i in range(7)]
for per, want in ((1, 7), (2, 4), (3, 3), (4, 2), (6, 2)):
    sheets = pm._gx_sheets(pics, per, True, "header")
    check(f"{per} per sheet → {want} sheets", len(sheets) == want, str(len(sheets)))
    inside = all(0 <= ax.get_position().x0 and ax.get_position().x1 <= 1
                 and 0 <= ax.get_position().y0 and ax.get_position().y1 <= 1
                 for f in sheets for ax in f.axes)
    check(f"{per} per sheet: every picture inside the sheet", inside)
r, c = pm._gx_grid(2, 700 / 300, 11.0, 7.4, 0.28)
check("two wide graphs on landscape go one above the other", (r, c) == (2, 1), f"{r}x{c}")
r, c = pm._gx_grid(4, 700 / 300, 11.0, 7.4, 0.28)
check("four wide graphs on landscape: 2 × 2", (r, c) == (2, 2), f"{r}x{c}")

print("\nTable preview")
heads = ["Array", "Blinks", "Full power (h)"]
rows = [[f"DA{i}", str(i), "1.0"] for i in range(15)]
f = pm._gx_table_figure("t", heads, rows, 40)
texts = [t.get_text() for t in f.texts]
check("table preview says how many rows are left out", any("25 more" in t for t in texts),
      str(texts))
f.savefig(str(OUT / "table_preview.png"), dpi=100)

# ── the window ──
print("\nExport graphs in the window")
data, params = synthetic()
w = pm.PulserMonitorWidget()
w.resize(1500, 900)
check("Export graphs is off before a scan", not w._btn_graphs.isEnabled())
fill(w, data, params)
check("Export graphs is on after results", w._btn_graphs.isEnabled())

pm._RunGraphTab._view = "3d"
run1 = w._run_stack.page("PD1M1")
w._fill_da_page(w._run_stack, "PD1M1")
if run1._drawn_view != "3d":
    run1._redraw()
run1._ax.view_init(elev=33, azim=-120)
w._fill_da_page(w._run_stack, pm.ALL_KEY)
run_all = w._run_stack.page(pm.ALL_KEY)
all_pick = run_all._multi_view
map_cam_before = w._tab_map._cam_key if hasattr(w._tab_map, "_cam_key") else None
shown_before = w._result_cam_combo.currentText()

w._gx_turn = (33.0, -120.0)
w._gx_touch = {}
dlg = pm._GraphExportDialog(w, None)
check("the dialog offers DA1, DA3 and All", dlg._cols == ["PD1M1", "PD3M1", pm.ALL_KEY],
      str(dlg._cols))
check("History only in the All column",
      "history|ALL" in dlg._ticks and "history|PD1M1" not in dlg._ticks)
check("Overview only in the All column",
      "overview|ALL" in dlg._ticks and "overview|PD1M1" not in dlg._ticks)
check("the tower only per array", "tower_above|PD1M1" in dlg._ticks
      and "tower_above|ALL" not in dlg._ticks)

dlg._set_all(True)
dlg._tmr.stop()
dlg._take_missing()
bad = {k: v for k, v in dlg._failed.items()}
check("every graph in the table can be drawn", not bad, str(bad))
n_all = len(dlg._ticks)
check("a picture for every tick", sum(v is not None for v in dlg._pics.values()) == n_all,
      f"{len(dlg._pics)} / {n_all}")
for k in ("tower_angled|PD1M1", "tower_above|PD1M1", "map|ALL", "tbl_cmp|PD1M1"):
    p = dlg._pics.get(k)
    if p is not None:
        Image.fromarray(p[2]).save(str(OUT / f"pic_{k.replace('|', '_')}.png"))
a, b = dlg._pics["tower_angled|PD1M1"][2], dlg._pics["tower_above|PD1M1"][2]
check("the tower from above differs from the angled one",
      a.shape != b.shape or not np.array_equal(a, b))

print("\nPut back afterwards")
check("Run Graph view is as before", pm._RunGraphTab._view == "3d", pm._RunGraphTab._view)
check("DA1 tower drawn as a tower again", run1._drawn_view == "3d", run1._drawn_view)
check("DA1 tower turned as before",
      abs(run1._ax.elev - 33) < 0.01 and abs(run1._ax.azim - (-120)) < 0.01,
      f"{run1._ax.elev}, {run1._ax.azim}")
check("All page pick as before", run_all._multi_view == all_pick, run_all._multi_view)
check("the array shown as before", w._result_cam_combo.currentText() == shown_before)
if map_cam_before is not None:
    check("the map shows the same array", w._tab_map._cam_key == map_cam_before,
          f"{w._tab_map._cam_key} vs {map_cam_before}")

print("\nWriting")
pics = dlg._pictures()
header = w._gx_header()
clear_out("out*")
def pdf_pages(path):
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", Path(path).read_bytes()))


files = pm._gx_write(str(OUT / "out.pdf"), pics, "pdf", False, 4, True, header)
want = -(-len(pics) // 4)
check("PDF: one file", len(files) == 1)
check(f"PDF: {want} pages at 4 per sheet", pdf_pages(files[0]) == want,
      str(pdf_pages(files[0])))
files = pm._gx_write(str(OUT / "out_sep.pdf"), pics, "pdf", True, 4, False, header)
check("PDF each on its own: a page per graph", pdf_pages(files[0]) == len(pics),
      f"{pdf_pages(files[0])} vs {len(pics)}")
files = pm._gx_write(str(OUT / "out.jpg"), pics, "jpg", False, 6, True, header)
check("JPG: a file per sheet", len(files) == -(-len(pics) // 6), str(len(files)))
ok = True
for fp in files:
    with Image.open(fp) as im:
        ok = ok and im.format == "JPEG" and im.size[0] > 6500
check("JPG sheets readable, A4 at 600 dpi", ok)
files = pm._gx_write(str(OUT / "out_g.jpg"), pics[:3], "jpg", True, 6, True, header)
check("JPG each on its own: a file per graph, named after it",
      len(files) == 3 and all(Path(f).stem.startswith("out_g_") for f in files),
      str([Path(f).name for f in files]))

print("\nSave button")
_next_path[0] = str(OUT / "out_btn")
dlg._fmt, dlg._separate, dlg._per_sheet = "pdf", False, 6
dlg._save()
check("Save writes the PDF (extension added)", (OUT / "out_btn.pdf").exists())
check("Save says what it wrote", any(k == "info" and "Saved" in t for k, t in _msgs),
      str(_msgs[-1:]))
dlg._show_sheet()
check("preview shows a page", dlg._pv.pixmap() is not None and not dlg._pv.pixmap().isNull())
sheets = pm._gx_sheets(pics[:6], 6, True, header)
sheets[0].savefig(str(OUT / "sheet_6_landscape.png"), dpi=100)
sheets = pm._gx_sheets(pics[:4], 4, False, header)
sheets[0].savefig(str(OUT / "sheet_4_portrait.png"), dpi=100)
dlg.close()

print()
if failures:
    print(f"FAILED ({len(failures)}): " + "; ".join(failures))
    sys.exit(1)
print("All passed.")
