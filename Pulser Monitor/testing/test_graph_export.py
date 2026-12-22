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
    sheets = pm._gx_sheets(pics, per, True)
    check(f"{per} per sheet → {want} sheets", len(sheets) == want, str(len(sheets)))
    inside = all(0 <= ax.get_position().x0 and ax.get_position().x1 <= 1
                 and 0 <= ax.get_position().y0 and ax.get_position().y1 <= 1
                 for f in sheets for ax in f.axes)
    check(f"{per} per sheet: every picture inside the sheet", inside)
    check(f"{per} per sheet: no text on the sheet",
          all(not f.texts for f in sheets), str([t.get_text() for f in sheets for t in f.texts]))


def overlap(a, b):
    return (min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > 1e-6
            and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > 1e-6)


def pack_ok(asps, W, H):
    cells = pm._gx_pack(asps, W, H)
    ok = all(c is not None for c in cells)
    ok = ok and all(-1e-6 <= x and x + w <= W + 1e-6 and -1e-6 <= y and y + h <= H + 1e-6
                    for x, y, w, h in cells)
    ok = ok and all(abs(w / h - a) < 1e-6 for (x, y, w, h), a in zip(cells, asps))
    ok = ok and not any(overlap(cells[i], cells[j]) for i in range(len(cells))
                        for j in range(i + 1, len(cells)))
    # centred: the empty room left and right (above and below) is the same
    x0 = min(c[0] for c in cells)
    x1 = max(c[0] + c[2] for c in cells)
    y0 = min(c[1] for c in cells)
    y1 = max(c[1] + c[3] for c in cells)
    ok = ok and abs(x0 - (W - x1)) < 1e-6 and abs(y0 - (H - y1)) < 1e-6
    return ok, cells


rng = np.random.default_rng(3)
for n in range(1, 7):
    for _rep in range(5):
        asps = list(rng.uniform(0.4, 4.0, n))
        for W, H in ((11.4, 7.9), (7.9, 11.4)):
            ok, cells = pack_ok(asps, W, H)
            if not ok:
                break
        if not ok:
            break
    check(f"{n} pictures of mixed shapes: inside, own shape, no overlap, centred", ok,
          str(asps))
# The operator's case: a wide strip of statistics and a tall-ish pulser × day map — the
# small one under the big one, and the sheet far fuller than side by side.
ok, cells = pack_ok([3.4, 1.25], 11.4, 7.9)
check("wide strip + map on landscape: one above the other, the map first",
      cells[1][1] < cells[0][1] and abs(cells[0][2] - cells[1][2]) < 1e-6, str(cells))
used = sum(w * h for _x, _y, w, h in cells) / (11.4 * 7.9)
check("…filling over 60 % of the sheet", used > 0.6, f"{used:.0%}")
ok, cells = pack_ok([2.3] * 4, 11.4, 7.9)
check("four wide graphs on landscape: 2 × 2",
      len({round(c[0], 3) for c in cells}) == 2 and len({round(c[1], 3) for c in cells}) == 2,
      str(cells))

print("\nKeys")
k = pm._gx_key("rates", "PD1M1", frozenset({("PD1M1", "B5"), ("PD1M1", "A3")}))
check("a key with pulsers round-trips",
      pm._gx_parse(k) == ("rates", "PD1M1", frozenset({("PD1M1", "A3"), ("PD1M1", "B5")})), k)
check("a key without pulsers", pm._gx_parse("map|ALL") == ("map", "ALL", None))
check("the title names the pulsers",
      pm._gx_key_caption(k).startswith("PC1A3, PC1B5 · Rates"), pm._gx_key_caption(k))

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
check("History in every column (per array too)",
      "history|ALL" in dlg._ticks and "history|PD1M1" in dlg._ticks)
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

print("\nPulsers")
dlg._set_all(False)
dlg._ticks["rates|PD1M1"].setChecked(True)
dlg._ticks["stats|PD1M1"].setChecked(True)
dlg._ticks["rates_day|PD1M1"].setChecked(True)
dlg._ticks["tbl_dt|PD1M1"].setChecked(True)
dlg._ticks["map|PD1M1"].setChecked(True)
dlg._pbtns[("PD1M1", "C4")].setChecked(True)
dlg._pbtns[("PD1M1", "A1")].setChecked(True)
dlg._tmr.stop()
dlg._together, dlg._whole = False, True
keys = dlg._ticked()
check("each on its own + whole: whole array, then one graph per pulser",
      "rates|PD1M1" in keys and "rates|PD1M1|PD1M1:A1" in keys
      and "rates|PD1M1|PD1M1:C4" in keys and "map|PD1M1" in keys
      and not any(k.startswith("map|PD1M1|") for k in keys), str(keys))
dlg._together, dlg._whole = True, False
keys = dlg._ticked()
check("together, no whole: one graph with both pulsers",
      "rates|PD1M1|PD1M1:A1+PD1M1:C4" in keys and "rates|PD1M1" not in keys
      and "map|PD1M1" in keys, str(keys))
rates_page = w._rates_stack.page("PD1M1")
pick_before = rates_page._pick
dlg._take_missing()
bad = {k: v for k, v in dlg._failed.items()}
check("pulser graphs can be drawn", not bad, str(bad))
for k in ("rates|PD1M1|PD1M1:A1+PD1M1:C4", "rates_day|PD1M1|PD1M1:A1+PD1M1:C4",
          "stats|PD1M1|PD1M1:A1+PD1M1:C4", "tbl_dt|PD1M1|PD1M1:A1+PD1M1:C4"):
    p = dlg._pics.get(k)
    check(f"picture of {k}", p is not None and p[2].size > 0)
    if p is not None:
        Image.fromarray(p[2]).save(str(OUT / f"pic_{k.replace('|', '_').replace(':', '-')
                                                  .replace('+', '_')}.png"))
check("Rates page pick put back", rates_page._pick == pick_before
      and getattr(rates_page, "_heat_only", None) is None, str(rates_page._pick))
m = rates_page._model
if m is not None:
    both = m.select("all", frozenset({("PD1M1", "C4"), ("PD1M1", "A1")}))
    one = m.select("all", ("PD1M1", "C4"))
    check("a set of pulsers selects their blinks", len(both) >= len(one) > 0,
          f"{len(both)} vs {len(one)}")
sheets = pm._gx_sheets(dlg._pictures(), 4, True)
for i, f in enumerate(sheets):
    f.savefig(str(OUT / f"sheet_pulsers_{i + 1}.png"), dpi=80)

print("\nPulsers decide the array (9 Dec 2026)")
dlg._set_all(False)
dlg._clear_pulsers()
dlg._ticks["stats|PD3M1"].setChecked(True)      # the operator's case: another column
dlg._pbtns[("PD1M1", "C4")].setChecked(True)
dlg._pbtns[("PD3M1", "A1")].setChecked(True)
dlg._tmr.stop()
dlg._together, dlg._whole = True, False
keys = dlg._ticked()
check("together from two arrays: one graph on the All page",
      keys == ["stats|ALL|PD1M1:C4+PD3M1:A1"], str(keys))
dlg._together, dlg._whole = False, True
keys = dlg._ticked()
check("each on its own: each on its own array, plus the ticked column's array",
      keys == ["stats|PD3M1", "stats|PD1M1|PD1M1:C4", "stats|PD3M1|PD3M1:A1"], str(keys))
dlg._together, dlg._whole = True, False
dlg._take_missing()
check("the summed graph of two arrays can be drawn",
      dlg._pics.get("stats|ALL|PD1M1:C4+PD3M1:A1") is not None,
      str(dlg._failed.get("stats|ALL|PD1M1:C4+PD3M1:A1")))
dlg._clear_pulsers()

print("\nRep. rate, History per array")
k = pm._gx_key("rates", "PD1M1", rr=2)
check("a rate key round-trips", pm._gx_parse(k) == ("rates", "PD1M1", None)
      and pm._gx_opts(k)["rr"] == 2, k)
check("the title names the rate", pm._gx_key_caption(k).endswith(pm._RR_CHOICES[2]),
      pm._gx_key_caption(k))
check("no rate on a Run Graph key", pm._gx_key("rows", "PD1M1", rr=2) == "rows|PD1M1")
dlg._set_all(False)
dlg._rr = 1
dlg._ticks["stats|PD1M1"].setChecked(True)
dlg._ticks["history|PD1M1"].setChecked(True)
dlg._ticks["history|PD3M1"].setChecked(True)
dlg._tmr.stop()
dlg._together = True
keys = dlg._ticked()
check("rate in the keys; History of two arrays together",
      keys == ["stats|PD1M1|rr=1", "history|ALL|rr=1|arr=PD1M1+PD3M1"], str(keys))
dlg._together = False
keys = dlg._ticked()
check("History each on its own", keys[1:] == ["history|PD1M1|rr=1|arr=PD1M1",
                                               "history|PD3M1|rr=1|arr=PD3M1"], str(keys))
rr_before = pm._RR_PICK[0]
arr_before = w._tab_hist._arrays
dlg._take_missing()
check("rate / History pictures drawn", all(dlg._pics.get(k) is not None for k in keys),
      str({k: dlg._failed.get(k) for k in keys}))
check("the rate the tabs show put back", pm._RR_PICK[0] == rr_before, str(pm._RR_PICK[0]))
check("the History arrays put back", w._tab_hist._arrays == arr_before)
dlg._rr = 0

print("\nThe export list")
dlg._set_all(False)
dlg._ticks["map|PD1M1"].setChecked(True)
dlg._tmr.stop()
dlg._add_entry()
dlg._set_all(False)
dlg._ticks["rows|PD1M1"].setChecked(True)
dlg._ticks["rows|PD3M1"].setChecked(True)
dlg._tmr.stop()
dlg._add_entry()
dlg._set_all(False)                              # the ticks no longer matter
dlg._tmr.stop()
check("two entries in the list", len(dlg._basket) == 2 and dlg._blist.rowCount() == 2)
check("the export is the list", dlg._export_keys() == ["map|PD1M1", "rows|PD1M1",
                                                       "rows|PD3M1"], str(dlg._export_keys()))
dlg._take_missing()
dlg._per_sheet = 4
check("no New page: one sheet", len(dlg._sheets()) == 1)
dlg._blist.cellWidget(1, 0).findChild(pm.QCheckBox).setChecked(True)
dlg._tmr.stop()
check("New page on the 2nd entry: a break before it", dlg._breaks() == [1], str(dlg._breaks()))
check("…two sheets", len(dlg._sheets()) == 2)
dlg._blist.selectRow(1)
dlg._move_entry(-1)
dlg._tmr.stop()
check("moved up", dlg._export_keys()[0] == "rows|PD1M1", str(dlg._export_keys()))
dlg._remove_entry()
dlg._tmr.stop()
check("removed", dlg._export_keys() == ["map|PD1M1"], str(dlg._export_keys()))
dlg._save_pref()
check("the list is remembered", pm._view_pref(pm._GX_PREF, {}).get("basket")
      == [{"keys": ["map|PD1M1"], "page": False}])
dlg._clear_list()
dlg._tmr.stop()
check("cleared: the export is the ticks again", not dlg._basket and dlg._export_keys() == [])

print("\nGraphs per sheet: a number of one's own")
import time  # noqa: E402
for n in (8, 12, 16):
    asps = list(rng.uniform(0.4, 4.0, n))
    t0 = time.perf_counter()
    ok, _cells = pack_ok(asps, 11.4, 7.9)
    dt = time.perf_counter() - t0
    check(f"{n} pictures: inside, own shape, no overlap, centred, quick", ok and dt < 3.0,
          f"{dt:.2f} s")
check("12 per sheet → 2 sheets of 20", len(pm._gx_sheets([pics[0]] * 20, 12, True)) == 2)
dlg._per_btns[-1].click()
dlg._per_sb.setValue(9)
dlg._tmr.stop()
check("Other: the number box sets it", dlg._per_sheet == 9 and dlg._per_sb.isEnabled(),
      str(dlg._per_sheet))
dlg._per_btns[3].click()
dlg._tmr.stop()
check("back to 4", dlg._per_sheet == 4 and not dlg._per_sb.isEnabled())

dlg._set_all(True)
dlg._clear_pulsers()
dlg._tmr.stop()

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
sheets = pm._gx_sheets(pics[:6], 6, True)
sheets[0].savefig(str(OUT / "sheet_6_landscape.png"), dpi=100)
sheets = pm._gx_sheets(pics[:4], 4, False)
sheets[0].savefig(str(OUT / "sheet_4_portrait.png"), dpi=100)
dlg.close()

print()
if failures:
    print(f"FAILED ({len(failures)}): " + "; ".join(failures))
    sys.exit(1)
print("All passed.")
