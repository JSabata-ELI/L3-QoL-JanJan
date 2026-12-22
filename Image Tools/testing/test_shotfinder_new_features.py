"""Shot Finder: Stop, background sends, export, remembered choices, Compare, disk cache.

Covers the review fixes of 08.12.2026 (plan koukni-se-na-image-splendid-dragonfly):

  * the archiver read setting (`piece_ns`) reaches the per-day read, formula sources
    and the warm-up; since 21.12.2026 it is None = one request per PV per day;
    `cpva_client.warm_days` takes it and keeps its default;
  * Stop beside the search bar ends Load data and keeps the rows already found;
  * the eta seeds come back with the done signal (the worker writes nothing);
  * a Frame time answer of a day list closed since is dropped;
  * every per-send temp folder is listed and removed, nothing else is;
  * the results table copies (Ctrl+C / Copy) tab-separated rows with the header and
    saves CSV;
  * save folder, time window and each camera's rotation survive a restart (the
    picked cameras do not); a failed
    settings write shows on the status line;
  * Compare: one column per pinned shot, Δ to the first;
  * the archiver results of a past window are kept on disk (hit, miss, eviction,
    Clear), and a window that reaches now is never kept.

No share, no archiver: every read is a stub. Offscreen, nothing takes the focus.

    python testing/test_shotfinder_new_features.py
"""
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, str(B.HERE))

from PySide6.QtWidgets import QApplication            # noqa: E402

import sf_t                                            # noqa: E402
import cpva_client                                     # noqa: E402

FAILURES: "list[str]" = []
COL = "sbw4"
CAMS = ["C02-101-CAM", "C02-102-CAM"]
PAST_DAYS = [date(2026, 8, 17), date(2026, 8, 18), date(2026, 8, 19),
             date(2026, 8, 20), date(2026, 8, 21)]
TMP = Path(tempfile.mkdtemp(prefix="sf_newfeat_"))

API_CALLS: "list[date]" = []
WARM_KW: "list[dict]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


# ── stubs: nothing leaves this process ──────────────────────────────────────
def fake_load_api_for_day(day, cols, log=None, csv_root=None, on_col_done=None,
                          span_ns=None):
    API_CALLS.append(day)
    tz = sf_t.PRAGUE if sf_t.PRAGUE else timezone.utc
    rows = []
    for i in range(6):
        dt = datetime(day.year, day.month, day.day, 8 + i, 0, tzinfo=tz)
        rows.append({"_dt": dt.replace(tzinfo=None), "_ns": int(dt.timestamp() * 1e9),
                     COL: f"{10.0 + i * 0.01:.3f}"})
    if on_col_done is not None:
        on_col_done(1, 1)
    hook = STOP_HOOK.get("fn")
    if hook is not None:
        hook(day)
    return rows, {COL: rows}, {COL: {"source": "api", "status": "ok"}}


STOP_HOOK: dict = {}


def fake_warm_days(channels, date_keys, **kw):
    WARM_KW.append(dict(kw))


# The real ones, for the checks that look inside them (with get_day stubbed).
REAL_LOAD = sf_t._load_api_for_day
REAL_WARM = cpva_client.warm_days
sf_t._load_api_for_day = fake_load_api_for_day
sf_t.cpva.warm_days = fake_warm_days
# The tab's background readers of the share and the channel list stay quiet.
sf_t.ShotFinderWidget._load_cameras = lambda self: None
sf_t.ShotFinderWidget._warm_channel_list = lambda self: None


class _FakeMsg:
    said: "list[str]" = []

    @staticmethod
    def _rec(parent, title, text, *a, **k):
        _FakeMsg.said.append(f"{title}: {text}")
        return 1

    information = _rec
    warning = _rec
    critical = _rec
    question = _rec

    class StandardButton:
        Yes = 1
        No = 0
        Ok = 1


sf_t.QMessageBox = _FakeMsg


class StubSlider:
    def __init__(self):
        self.got = []

    def receive_external_folder(self, folder, energy_map=None, discrete=True,
                                cam_name=None):
        self.got.append({"folder": Path(folder),
                         "files": sorted(p.name for p in Path(folder).iterdir()),
                         "captions": dict(energy_map or {}), "cam": cam_name})
        return True


class StubTabs:
    def __init__(self):
        self.shown = None

    def setCurrentIndex(self, i):
        self.shown = i


# ── helpers ───────────────────────────────────────────────────────────────────
def new_widget(state_name: str = "state.json"):
    sf_t.ShotFinderWidget._UI_STATE_PATH = TMP / state_name
    w = sf_t.ShotFinderWidget()
    w._pv_disk = sf_t.PvDiskCache(folder=TMP / "cache_off", enabled=False)
    return w


def windows_for(days, h_from=7, h_to=21):
    tz = sf_t.PRAGUE if sf_t.PRAGUE else timezone.utc
    out = []
    for d in days:
        s = datetime(d.year, d.month, d.day, h_from, 0, tzinfo=tz)
        e = datetime(d.year, d.month, d.day, h_to, 0, tzinfo=tz)
        out.append((int(s.timestamp() * 1e9), int(e.timestamp() * 1e9)))
    return out


def setup_search(w, days, cams=CAMS):
    w._tw_windows = windows_for(days)
    w._pv_cfg = [{"col": COL, "target": 10.0, "tol": 1.0, "filter": True}]
    w._pv_rows = []
    w._sync_pv_cfg_from_rows = lambda: None
    w._set_selected_cameras(list(cams))


def run_search(app, w, want_images=False, timeout_s=20.0) -> bool:
    w._start_search(want_images)
    t0 = time.monotonic()
    while w._search_running and time.monotonic() - t0 < timeout_s:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return not w._search_running


def wait_job(app, w, timeout=15.0):
    t0 = time.monotonic()
    while (w._wk_find.busy() or w._wk_find_busy) and time.monotonic() - t0 < timeout:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


def ok_result(day, cam, n=4, status="ok", value0=10.0, step=0.1):
    tz = sf_t.PRAGUE if sf_t.PRAGUE else timezone.utc
    rows = []
    for k in range(n):
        dt = datetime(day.year, day.month, day.day, 10, k, tzinfo=tz)
        rows.append({"_dt": dt.replace(tzinfo=None), "_ns": int(dt.timestamp() * 1e9),
                     COL: f"{value0 + k * step:.3f}"})
    return {
        "day": day, "cam": cam, "status": status, "reason": "",
        "best_row": rows[0], "rows_in_tol": rows, "col": COL,
        "actual": value0, "diff": 0.0, "target_csv": 10.0,
        "hour_folder": None, "folder_path": None, "img_path": None,
        "per_col": {COL: rows},
        "col_meta": {COL: {"source": "api", "status": "ok"}},
        "search_cols": [COL], "extra_cols": [],
        "criteria_csv": [{"col": COL, "target_csv": 10.0, "target_ui": 10.0,
                          "lo_csv": 9.0, "hi_csv": 11.0, "band_text": "10 ± 1"}],
        "display_vals": {COL: (rows[0][COL], "ok")},
    }


# ── the checks ────────────────────────────────────────────────────────────────
def test_piece_ns():
    print("\nThe archiver is read in ONE request per PV per day (21.12.2026)")
    check("the search reads no pieces", sf_t._FETCH_PIECE_NS is None,
          str(sf_t._FETCH_PIECE_NS))
    seen = []
    real_get_day = sf_t.cpva.get_day

    def rec_get_day(channel, date_key, **kw):
        seen.append(kw.get("piece_ns"))
        return cpva_client.DayResult([], "empty", 0.0)

    sf_t.cpva.get_day = rec_get_day
    try:
        # The real per-day reader, not the stub, with the CSV fallback quiet.
        real_csv = sf_t._load_csv_for_day
        sf_t._load_csv_for_day = lambda day, cols, csv_root=None: ([], {})
        try:
            REAL_LOAD(date(2026, 8, 17), ["SOME:PV"], span_ns=(1, 2))
        finally:
            sf_t._load_csv_for_day = real_csv
        check("the per-day read passes piece_ns", seen and all(
            p == sf_t._FETCH_PIECE_NS for p in seen), str(seen))

        # A formula's sources are read the same way.
        seen.clear()
        real_leaves, real_slm = sf_t._formula_leaves, sf_t._get_slider_module
        sf_t._formula_leaves = lambda col: [("a", "SRC:A"), ("b", "SRC:B")]

        class _Sl:
            @staticmethod
            def pv_eval_derived(cols, raw, _x):
                return {}
        sf_t._get_slider_module = lambda: _Sl
        try:
            sf_t._formula_rows_for_day("f", "2026-08-17", (1, 2), lambda m: None)
        finally:
            sf_t._formula_leaves, sf_t._get_slider_module = real_leaves, real_slm
        check("a formula's sources pass piece_ns", len(seen) == 2 and all(
            p == sf_t._FETCH_PIECE_NS for p in seen), str(seen))
    finally:
        sf_t.cpva.get_day = real_get_day

    # cpva_client.warm_days: the new parameter reaches get_day, the default is None.
    got = []
    real_cg = cpva_client.get_day
    cpva_client.get_day = lambda ch, dk, **kw: got.append(kw.get("piece_ns"))
    try:
        REAL_WARM(["X:A"], ["2026-08-17"], piece_ns=1234)
        REAL_WARM(["X:A"], ["2026-08-18"])
    finally:
        cpva_client.get_day = real_cg
    check("warm_days hands piece_ns to get_day", got[:1] == [1234], str(got))
    check("and its default stays one request per day", got[1:] == [None], str(got))


def test_search_warm_piece_and_stop(app):
    print("\nLoad data: the warm-up is pieced; Stop keeps what has arrived")
    w = new_widget()
    setup_search(w, PAST_DAYS)
    WARM_KW.clear()
    check("Stop is hidden while nothing runs", w._btn_search_stop.isHidden())
    stop_seen = {}

    def hook(day):
        # The second day read: press Stop (the event, as the button sets it).
        if len(API_CALLS) == 2:
            stop_seen["visible"] = not w._btn_search_stop.isHidden()
            w._search_stop.set()

    API_CALLS.clear()
    STOP_HOOK["fn"] = hook
    try:
        ok = run_search(app, w, want_images=False)
    finally:
        STOP_HOOK.clear()
    check("the run ended", ok)
    check("the warm-up was asked to read in pieces",
          WARM_KW and WARM_KW[0].get("piece_ns") == sf_t._FETCH_PIECE_NS,
          str([k.get("piece_ns") for k in WARM_KW]))
    check("Stop was on the bar while the search ran", stop_seen.get("visible") is True,
          str(stop_seen))
    rows = w._cam_results[CAMS[0]]
    check("days read before Stop stay in the table", len(rows) == 2,
          f"{len(rows)} row(s): {[r.day for r in rows]}")
    check("the days after Stop were not read", len(API_CALLS) == 2, str(API_CALLS))
    check("the heading says it stopped", w._result_lbl.text().startswith("Stopped"),
          w._result_lbl.text())
    check("Stop is hidden again", w._btn_search_stop.isHidden())
    check("the bar is released", w._prog.isHidden())
    # The eta seeds arrive through the done signal, written on the main thread.
    check("the eta seed came back with the done signal",
          w._eta_seed_daywork > 0 or w._eta_seed_pv >= 0, str(w._eta_seed_daywork))
    w.deleteLater()


def test_eta_seed_not_written_by_worker():
    print("\nThe worker never writes the tab's eta seeds")
    import inspect
    src = inspect.getsource(sf_t.ShotFinderWidget._start_search)
    check("no `self._eta_seed_` assignment in the search worker",
          "self._eta_seed_pv =" not in src and "setattr(self, _seed_name" not in src)


def test_stale_day_gen(app):
    print("\nA Frame time answer for a closed day list is dropped")
    w = new_widget()
    w._rebuild_result_tabs([CAMS[0]])
    res = ok_result(PAST_DAYS[0], CAMS[0], n=4, status="data")
    w._on_day_result(res)
    dr = w._day_results[0]
    w._show_day_panel(dr)
    app.processEvents()
    col = w._day_img_col
    check("the day list is open with its Frame time column", col >= 0 and
          w._day_table.rowCount() == 4, f"col={col} rows={w._day_table.rowCount()}")
    before = w._day_table.item(1, col).text()
    gen = w._day_fill_gen
    w._on_day_img_resolved(1, str(TMP / "frame_1.png"), "", gen - 1)
    check("an answer of an older generation is not written",
          w._day_table.item(1, col).text() == before, w._day_table.item(1, col).text())
    w._day_set_image_cell(1, TMP / "frame_1.png", "", gen=gen + 7)
    check("nor through the cell setter with a stale gen",
          w._day_table.item(1, col).text() == before)
    w._on_day_img_resolved(1, "", "no frame", gen)
    check("the current generation's answer is written",
          w._day_table.item(1, col).text() == "no image",
          w._day_table.item(1, col).text())
    w._hide_day_panel()
    w.deleteLater()


def test_temp_folders(app):
    print("\nPer-send temp folders: listed, replaced, removed at exit")
    w = new_widget()
    slider, tabs = StubSlider(), StubTabs()
    w._slider_ref, w._tab_widget, w._slider_tab_idx = slider, tabs, 1
    src = TMP / "src"
    src.mkdir(exist_ok=True)

    def fake_find(dr, cam, dt_obj, ts_ns, hour_cache, scan_cache=None):
        p = src / f"{cam}_-_{ts_ns}.png"
        if not p.exists():
            p.write_bytes(b"png")
        return p

    w._find_image_for_shot = fake_find
    w._rebuild_result_tabs([CAMS[0]])
    w._on_day_result(ok_result(PAST_DAYS[0], CAMS[0]))
    dr = w._day_results[0]
    plan = [(dr, CAMS[0], r, None) for r in dr.rows_in_tol]
    w._send_plan_to_slider(plan)
    wait_job(app, w)
    first = Path(w._temp_dir) if w._temp_dir else None
    check("the first send landed in the Slider", slider.got and
          len(slider.got[-1]["files"]) == 4, str(slider.got[-1:]))
    check("its folder is listed", first is not None and str(first) in w._temp_dirs)
    w._send_plan_to_slider(plan[:2])
    wait_job(app, w)
    second = Path(w._temp_dir)
    check("the second send replaced it: the first folder is gone",
          first is not None and not first.exists(), str(first))
    check("only the live folder is listed", w._temp_dirs == [str(second)],
          str(w._temp_dirs))

    # A send that finds nothing leaves no folder behind (it used to leak one).
    w._find_image_for_shot = lambda *a, **k: None
    n_before = len(w._temp_dirs)
    w._send_plan_to_slider(plan)
    wait_job(app, w)
    check("a send with no image leaves no folder", len(w._temp_dirs) == n_before
          and second.exists(), str(w._temp_dirs))

    # A folder not made by the tab is never touched.
    other = Path(tempfile.mkdtemp(prefix="not_ours_"))
    w._drop_temp_dir(other)
    check("a folder it did not make is left alone", other.exists())
    other.rmdir()                     # made by this test, removed by it

    w._cleanup_temp()
    check("exit removes every send folder", not second.exists() and not w._temp_dirs)
    w.deleteLater()


def test_export(app):
    print("\nResults: Copy (Ctrl+C) and Save as CSV")
    w = new_widget()
    w._rebuild_result_tabs([CAMS[0]])
    for d in PAST_DAYS[:3]:
        w._on_day_result(ok_result(d, CAMS[0], status="data"))
    t = w._table
    t.clearSelection()
    t.selectRow(1)
    text = t.copy_rows()
    lines = text.split("\n")
    check("the header comes first, tab-separated",
          lines[0].split("\t") == sf_t.RES_HEADERS, lines[0])
    check("one selected row is one line", len(lines) == 2, str(len(lines)))
    check("the row is the selected day", lines[1].startswith("2026-08-18\t"), lines[1])
    check("the clipboard holds the same", QApplication.clipboard().text() == text)
    from PySide6.QtGui import QKeyEvent, QKeySequence
    from PySide6.QtCore import QEvent, Qt
    QApplication.clipboard().setText("")
    t.selectAll()
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    t.keyPressEvent(ev)
    check("Ctrl+C copies the selected rows", QApplication.clipboard().text().count("\n")
          == 3, repr(QApplication.clipboard().text()[:80]))
    out = TMP / "export.csv"
    n = t.save_csv(out)
    import csv
    with open(out, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    check("Save as CSV writes every row", n == 3 and len(rows) == 4, f"{n}, {len(rows)}")
    check("with the header", rows[0] == sf_t.RES_HEADERS, str(rows[0]))
    menu = t.build_context_menu(0)
    labels = [a.text() for a in menu.actions() if a.text()]
    check("the right-click menu has Copy and Save as CSV",
          labels[:2] == ["Copy", "Save as CSV"], str(labels))
    check("and Pin for compare", "Pin for compare" in labels, str(labels))
    check("no '…' on a menu label", not any("…" in l for l in labels), str(labels))
    w.deleteLater()


def test_settings_round_trip(app):
    print("\nRemembered choices: cameras, save folder, time window, rotation")
    from daypicker import PickSeg
    w = new_widget("rt_state.json")
    w._set_selected_cameras(CAMS)
    w._set_last_save_dir(TMP / "saved_here")
    segs = [PickSeg(date(2026, 9, 1), 8, 0, 12, 30), PickSeg(date(2026, 9, 3), 9, 15, 20, 0)]
    w._apply_sent_segments(segs)
    w._rot_by_cam[CAMS[0]] = [90, True]        # the Rot row, for one camera
    w._remember_choice("rot_by_cam", {CAMS[0]: [90, True]})
    windows = list(w._tw_windows)
    w.deleteLater()

    w2 = new_widget("rt_state.json")
    # Every start begins with no camera picked (user, 22.12.2026): a saved set of
    # cameras is a preset, not the last session.
    check("the cameras do NOT come back", not w2._selected_cameras,
          str(w2._selected_cameras))
    check("the save folder comes back", w2._last_save_dir == TMP / "saved_here",
          str(w2._last_save_dir))
    check("the time window comes back", w2._tw_windows == windows and w2._tw_picked,
          f"{w2._tw_windows} vs {windows}")
    check("each camera's rotation comes back", w2._rotation_for(CAMS[0]) == (90, True)
          and w2._rotation_for("other camera") == (0, False),
          str(w2._rot_by_cam))
    w2.deleteLater()

    print("\nA settings write that fails is said")
    blocker = TMP / "blocker.txt"
    blocker.write_text("x")
    w3 = new_widget("ok3.json")
    w3._UI_STATE_PATH = blocker / "cannot" / "state.json"
    ok = w3._write_ui_state_file({"x": 1})
    check("the write reports failure", ok is False)
    check("the status line shows it", not w3._warn_lbl.isHidden()
          and "could not be saved" in w3._warn_lbl.text(), w3._warn_lbl.text())
    check("and the Log says why", "Settings not saved" in w3._log_box.toPlainText())
    check("its ink is dark red on a light ground",
          "color: #8d1c12" in w3._warn_lbl.styleSheet()
          and "background: #fdecea" in w3._warn_lbl.styleSheet())
    w3.deleteLater()


def test_no_data_reason(app):
    print("\nA day without data says why, on the row")
    w = new_widget()
    w._rebuild_result_tabs([CAMS[0]])
    w._on_day_result({"day": PAST_DAYS[0], "status": "no_data",
                      "reason": "archiver did not answer for this day (SBW4)",
                      "detail": "SBW4: archiver did not answer",
                      "search_cols": [COL], "extra_cols": [],
                      "criteria_csv": [{"col": COL, "target_csv": 10.0}],
                      "cam": CAMS[0]})
    t = w._table
    st = t.item(0, sf_t.RES_COL_STATUS)
    check("the Status cell carries the reason", "archiver did not answer" in st.text(),
          st.text())
    tip = t.item(0, sf_t.RES_COL_DATE).toolTip()
    check("any cell's tooltip names it, PV by PV",
          "archiver did not answer" in tip and "SBW4:" in tip, tip)
    fg = t.item(0, sf_t.RES_COL_DATE).foreground().color().name()
    check("dark ink on the light red row", fg == "#16202c", fg)
    w.deleteLater()


def test_compare(app):
    print("\nCompare: one column per pinned shot, Δ to the first")
    rows_a = ok_result(PAST_DAYS[0], CAMS[0], value0=10.0)
    rows_b = ok_result(PAST_DAYS[1], CAMS[0], value0=10.5)
    rows_c = ok_result(PAST_DAYS[2], CAMS[0], value0=9.75)
    drs = []
    for r in (rows_a, rows_b, rows_c):
        drs.append(sf_t._DayResult(
            day=r["day"], best_row=r["best_row"], col=COL, actual=None, diff=None,
            target_csv=10.0, hour_folder=None, rows_in_tol=r["rows_in_tol"],
            per_col=r["per_col"], search_cols=[COL], extra_cols=[], cam=CAMS[0],
            col_meta=r["col_meta"], status="ok"))
    pins = [{"dr": d, "row": d.best_row, "cam": CAMS[0]} for d in drs]
    headers, rows, deltas = sf_t.compare_table(pins, lambda c: c.upper())
    check("headers: PV, shot 1, shot 2, Δ, shot 3, Δ",
          len(headers) == 6 and headers[0] == "PV" and headers[3].startswith("Δ")
          and headers[5].startswith("Δ"), str(headers))
    d = deltas[COL]
    check("Δ of shot 2 to shot 1 is +0.5", d[0] is None and abs(d[1] - 0.5) < 1e-9,
          str(d))
    check("Δ of shot 3 to shot 1 is −0.25", abs(d[2] + 0.25) < 1e-9, str(d))
    check("the Δ cell is signed in the PV's unit",
          rows[0][3].startswith("+") and rows[0][5].startswith("−"), str(rows[0]))

    w = new_widget()
    w._rebuild_result_tabs([CAMS[0]])
    for r in (rows_a, rows_b):
        w._on_day_result(r)
    check("the Compare panel is hidden with nothing pinned", w._cmp_box.isHidden())
    w._pin_rows([0, 1])
    check("two pinned → the panel shows", not w._cmp_box.isHidden())
    check("its table: PV + 2 shots + 1 Δ", w._cmp_table.columnCount() == 4,
          str(w._cmp_table.columnCount()))
    check("the pinned rows wear the dot",
          not w._table.item(0, sf_t.RES_COL_DATE).icon().isNull())
    w._pin_rows([0])
    check("pinning twice adds nothing", len(w._pins) == 2, str(len(w._pins)))
    w._unpin_rows([0])
    check("Unpin takes one away", len(w._pins) == 1)
    w._unpin_all()
    check("Unpin all hides the panel", w._cmp_box.isHidden() and not w._pins)
    w.deleteLater()


def test_disk_cache(app):
    print("\nArchiver results on disk")
    folder = TMP / "pvcache"
    c = sf_t.PvDiskCache(folder=folder, cap_mb=1)
    k1 = ((("a", 1, 2),), ("sbw4",), (), (), ())
    k2 = ((("b", 1, 2),), ("sbw4",), (), (), ())
    good = {"col_meta": {COL: {"status": "ok"}}, "best_row": {"x": 1}}
    bad = {"col_meta": {COL: {"status": "error"}}}
    check("a miss before anything is kept", c.load(k1) is None and not c.has(k1))
    check("save keeps the answered days", c.save(k1, {date(2026, 8, 17): good,
                                                     date(2026, 8, 18): bad}))
    got = c.load(k1)
    check("a hit gives them back", got is not None and date(2026, 8, 17) in got)
    check("a day the archiver failed on is not kept", date(2026, 8, 18) not in got)
    check("another key is a miss", c.load(k2) is None)
    check("nothing worth keeping writes nothing", not c.save(k2, {date(2026, 8, 18): bad}))

    # Eviction: three files of ~0.5 MB under a 1 MB cap → the oldest goes.
    blob = {"col_meta": {COL: {"status": "ok"}}, "pad": "x" * 500_000}
    keys = [((("e%d" % i, 1, 2),), (), (), (), ()) for i in range(3)]
    for i, k in enumerate(keys):
        c.save(k, {date(2026, 8, 17): dict(blob)})
        p = c.path_for(k)
        os.utime(p, (time.time() - 100 + i * 10, time.time() - 100 + i * 10))
    c.evict()
    check("over the cap the oldest file is evicted first",
          not c.has(keys[0]) and c.has(keys[2]),
          f"{[c.has(k) for k in keys]}, {c.size_bytes()} bytes")
    check("the size stays under the cap", c.size_bytes() <= c.cap_bytes,
          str(c.size_bytes()))
    n = c.clear()
    check("Clear removes every cache file", n >= 1 and c.size_bytes() == 0, str(n))

    now = time.time_ns()
    past_key = (((1, now - 10 * 86400 * 10**9, now - 9 * 86400 * 10**9),),)
    live_key = (((1, now - 3600 * 10**9, now + 3600 * 10**9),),)
    check("a window that ended days ago counts as past", sf_t._run_key_in_past(past_key))
    check("a window that reaches now does not", not sf_t._run_key_in_past(live_key))

    print("\nA search of a past window: kept, then answered from disk")
    w = new_widget()
    w._pv_disk = sf_t.PvDiskCache(folder=TMP / "pvcache2")
    setup_search(w, PAST_DAYS[:3], cams=[CAMS[0]])
    API_CALLS.clear()
    check("the first run ends", run_search(app, w, False))
    check("it read the archiver", len(API_CALLS) == 3, str(API_CALLS))
    t0 = time.monotonic()
    while not w._pv_disk.has(w._pv_run_key) and time.monotonic() - t0 < 10:
        time.sleep(0.05)
    check("the numbers were kept on disk", w._pv_disk.has(w._pv_run_key))
    w._clear_results()
    API_CALLS.clear()
    check("the second run ends", run_search(app, w, False))
    check("it read nothing from the archiver", not API_CALLS, str(API_CALLS))
    rows = w._cam_results[CAMS[0]]
    check("and the rows are all there", len(rows) == 3 and
          all(r.status == "data" for r in rows), str([r.status for r in rows]))
    check("the Log says where they came from",
          "disk cache" in w._log_box.toPlainText())
    w.deleteLater()

    print("\nA window that reaches now is never kept")
    w = new_widget()
    w._pv_disk = sf_t.PvDiskCache(folder=TMP / "pvcache3")
    today = datetime.now(sf_t.PRAGUE).date()
    w._pv_run_key = ((today.toordinal(), now - 2 * 3600 * 10**9,
                      now + 3600 * 10**9),), (COL,), (), (), ()
    w._pv_payload = {today: good}
    stored = w._store_pv_payload_on_disk({})
    time.sleep(0.3)
    check("the store refuses a window that reaches now", stored is False)
    check("nothing was written for it", w._pv_disk.size_bytes() == 0,
          str(w._pv_disk.size_bytes()))
    w._pv_run_key = past_key + ((COL,), (), (), ())
    check("the same numbers of a past window are kept",
          w._store_pv_payload_on_disk({}) is True)
    check("but not after a Stop", w._store_pv_payload_on_disk({"stopped": True}) is False)
    w.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    test_piece_ns()
    test_search_warm_piece_and_stop(app)
    test_eta_seed_not_written_by_worker()
    test_stale_day_gen(app)
    test_temp_folders(app)
    test_export(app)
    test_settings_round_trip(app)
    test_no_data_reason(app)
    test_compare(app)
    test_disk_cache(app)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
