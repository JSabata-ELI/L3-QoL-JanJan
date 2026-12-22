"""Sending one shot, a stretch or a whole day to the Workshop.

Checked:

  * Workshop.receive_paths: thirty 16-bit frames come in on workers, each with its
    counts (no second read), in the order sent, and the last one is on screen.
  * More than 200 frames: the operator is asked first; No sends nothing.
  * Shot Finder, opened day: From here / To here make a range between two shots,
    Whole day a range of all, This shot a range of the shot on screen; with a range
    the buttons act on the ranges; the Acts on line and the "➤ Workshop (n)"
    button say how many; the button sends exactly the ranges' frames; Undo.
  * Shot Finder, Whole day(s): the Send to Workshop window counts each choice;
    "best shot" sends the day's matched image, "every shot in range" all of them.
  * Shot Finder, a histogram bar's list: ➤ Workshop sends every shot of the bar,
    or only the rows picked there when several are.
  * Image Slider: the frames between From and To, for one camera.

Nothing reads the share: the frame finder is replaced, frames are temp files.
The windows are never shown on screen (offscreen platform, no focus taken).

Not shipped: the builder keeps test_* out of the bundle.

    python testing/test_send_many_to_workshop.py
"""

import os
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_send_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
from PIL import Image                                           # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QMessageBox,   # noqa: E402
                               QTableWidgetSelectionRange)

import wk_t                                                     # noqa: E402
import sf_t                                                     # noqa: E402
import is_t                                                     # noqa: E402

FAILURES: list = []
CAM = "C02-101-SHG-NF"
DAY = date(2026, 9, 2)


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def pump_until(cond, timeout=30.0):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def make_frames(n: int) -> list:
    folder = _TMP / CAM
    folder.mkdir(exist_ok=True)
    out = []
    for i in range(n):
        p = folder / f"{CAM}-_-IMG_-_{1756800000000000000 + i * 10**9}.png"
        Image.fromarray(np.full((24, 32), 1000 + 50 * i, np.uint16)).save(p)
        out.append(p)
    return out


def workshop_batch(frames):
    print("Workshop.receive_paths")
    wk = wk_t.WorkshopWidget()
    wk.resize(1300, 800)
    started = wk.receive_paths(frames)
    check(started, "the batch starts")
    pump_until(lambda: not wk._recv_jobs.busy())
    check(len(wk._slots) == len(frames), f"all {len(frames)} frames arrived",
          f"{len(wk._slots)}")
    check(all(s.raw is not None for s in wk._slots), "every one with its counts")
    order = [s.source_path for s in wk._slots]
    check(order == frames, "in the order sent")
    check(wk._active == len(frames) - 1, "the last one is on screen")
    check(wk._recv_bar.isHidden(), "the bar is gone when done")

    print("More than 200")
    asked = []
    QMessageBox.question = staticmethod(
        lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""),
                         QMessageBox.StandardButton.No)[1])
    before = len(wk._slots)
    many = frames * 7                                   # 210 paths
    started = wk.receive_paths(many)
    check(asked and "210" in asked[0], "the operator is asked", asked[0] if asked else "")
    check(not started and len(wk._slots) == before, "No sends nothing")
    check(asked and "free right now" in asked[0], "and told what the computer has free",
          asked[0] if asked else "")

    print("Not fitting in the free memory")
    warned = []
    QMessageBox.warning = staticmethod(
        lambda *a, **k: (warned.append((a[2], a[4] if len(a) > 4 else None)),
                         QMessageBox.StandardButton.No)[1])
    asked.clear()
    real_free = wk_t.free_memory_bytes
    wk_t.free_memory_bytes = lambda: 1_000           # 1 kB free: nothing fits
    try:
        started = wk.receive_paths(frames[:3])       # few frames, still asked
    finally:
        wk_t.free_memory_bytes = real_free
    check(warned and "does not fit" in warned[0][0],
          "even three frames: a warning that it does not fit",
          warned[0][0] if warned else "")
    check(warned and warned[0][1] == QMessageBox.StandardButton.No,
          "with No as the default")
    check(not started and not asked, "No sends nothing")
    return wk


def shot_finder(frames):
    print("Shot Finder: one shot, a stretch, the whole day")
    sf_t.ShotFinderWidget._UI_STATE_PATH = _TMP / "sf_state.json"
    w = sf_t.ShotFinderWidget()
    w.resize(1400, 800)
    rows = []
    for i in range(10):
        dt = datetime(DAY.year, DAY.month, DAY.day, 8 + i // 4, 15 * (i % 4))
        ns = int(dt.replace(tzinfo=timezone.utc).timestamp() * 1e9)
        rows.append({"_dt": dt, "_ns": ns, "sbw4": f"{10.0 + 0.03 * i:.3f}"})
    by_ns = {r["_ns"]: frames[i] for i, r in enumerate(rows)}
    w._find_image_for_shot = lambda dr, cam, dt, ns, hc, scan_cache=None: by_ns.get(ns)
    sf_t._find_image_in_day = (lambda day, cam, dt, ns, hc, **k: (by_ns.get(ns), ""))
    w._load_and_show_preview = lambda *a, **k: None
    res = {"day": DAY, "cam": CAM, "status": "ok", "best_row": rows[3],
           "rows_in_tol": rows, "col": "sbw4", "actual": 10.09, "diff": 0.09,
           "target_csv": 10.0, "hour_folder": None,
           # The day's curve: a sample every ten minutes over the shots' hours, as
           # the archiver gives it (a curve of the shot rows alone has a stray
           # point that stretches the time axis over decades).
           "per_col": {"sbw4": [{"_ns": rows[0]["_ns"] + k * 600 * 10**9,
                                 "sbw4": f"{9.5 + 0.1 * (k % 10):.2f}"}
                                for k in range(20)]},
           "search_cols": ["sbw4"], "extra_cols": [],
           "criteria_csv": [{"col": "sbw4", "target_csv": 10.0, "tol_ui": 1.0}],
           "col_meta": {"sbw4": {"source": "api", "status": "ok"}},
           "img_path": None, "folder_path": None, "display_vals": {}, "reason": ""}
    w._rebuild_result_tabs([CAM])
    w._on_day_result(res)
    QApplication.processEvents()
    w._table.selectRow(0)
    w._on_table_double_clicked(w._table.model().index(0, 0))
    for _ in range(6):
        QApplication.processEvents()
    check(w._day_open(), "the day is open")

    check(w._export_scope() == "day", "no range yet: the buttons act on the day rows")
    w._day_table.selectRow(2)
    QApplication.processEvents()
    w._range_from_here()
    w._day_table.selectRow(6)
    QApplication.processEvents()
    w._range_to_here()
    QApplication.processEvents()
    check(len(w._ranges) == 1, "From here / To here make one range", f"{w._ranges}")
    check(len(w._range_jobs()) == 5, "the range holds shots 2 to 6",
          f"{len(w._range_jobs())}")
    check(w._export_scope() == "shot", "a range: the buttons act on the ranges")
    check(w._acts_on_lbl.text().startswith("Acts on: 5 images of 1 range"),
          "the Acts on line says how many", w._acts_on_lbl.text())
    check(w._btn_send_workshop.text() == "➤ Workshop (5)", "the button says how many",
          w._btn_send_workshop.text())
    check(w._ranges_table.rowCount() == 1, "the range is listed in the ranges table")
    check(len(w._day_range_artists) >= 1, "the range is shaded on the curve")

    w._range_whole_day()
    QApplication.processEvents()
    check(len(w._range_jobs()) == 10, "Whole day: a second range, every shot once",
          f"{len(w._range_jobs())}")

    sent = []

    class FakeWorkshop:
        def receive_paths(self, paths, labels=None, bar=None, parent=None, what="",
                          **_k):
            sent.append(list(paths))
            return True

    w._workshop_ref = FakeWorkshop()
    w._send_to_workshop()
    pump_until(lambda: not w._wk_find_busy)
    check(sent and sent[-1] == frames[:10], "➤ Workshop sends the whole day's frames",
          f"{len(sent[-1]) if sent else 0} sent")

    w._range_clear_all()
    w._day_table.selectRow(4)
    QApplication.processEvents()
    w._range_this_shot()
    QApplication.processEvents()
    check(len(w._range_jobs()) == 1, "This shot: a range of the shot on screen")
    check(w._btn_send_workshop.text() == "➤ Workshop", "the button drops the count",
          w._btn_send_workshop.text())
    w._send_to_workshop()
    pump_until(lambda: not w._wk_find_busy)
    check(sent[-1] == [frames[4]], "and sends that one frame")
    w._range_undo_last()
    check(not w._ranges, "Undo takes the range back")

    print("Shot Finder: day rows through the Send to Workshop window")
    dr = w._day_results[0]
    dr.img_path = frames[20]
    QApplication.processEvents()
    check(w._export_scope() == "day", "no range left: back on the day rows")
    seen = {}

    def answer(days, what):
        def fake_exec(dlg):
            dlg._day_btns[days].setChecked(True)
            dlg._what_btns[what].setChecked(True)
            seen["sum"] = dlg._sum_lbl.text()
            seen["every"] = dlg._what_btns["every"].text()
            return QDialog.DialogCode.Accepted
        sf_t._WorkshopDaysWindow.exec = fake_exec

    answer("sel", "best")
    w._send_to_workshop()
    check(sent[-1] == [frames[20]], "best shot of the day: its one matched image")
    check(seen.get("sum") == "1 image to the Workshop", "the window counts it",
          seen.get("sum", ""))
    check(seen.get("every", "").split("\n")[1].startswith("10 shots"),
          "and offers every shot in range with its count", seen.get("every", ""))
    answer("all", "every")
    w._send_to_workshop()
    pump_until(lambda: not w._wk_find_busy)
    check(sent[-1] == frames[:10], "every shot in range: all ten frames",
          f"{len(sent[-1])} sent")

    print("Shot Finder: a histogram bar's list")
    w._show_bin_shot = lambda *a, **k: None
    shots = [(float(r["sbw4"]), dr, r) for r in reversed(rows)]
    w._open_bin_shots(10.0, 10.3, shots)
    QApplication.processEvents()
    check(w._btn_bin_workshop.text() == "➤ Workshop (10)",
          "nothing picked: the button counts every shot of the bar",
          w._btn_bin_workshop.text())
    w._send_bin_to_workshop()
    pump_until(lambda: not w._wk_find_busy)
    check(sent[-1] == frames[:10], "and sends them, in time order",
          f"{len(sent[-1])} sent")
    w._bin_table.setRangeSelected(QTableWidgetSelectionRange(1, 0, 3, 2), True)
    QApplication.processEvents()
    check(w._btn_bin_workshop.text() == "➤ Workshop (3)", "three picked: the count follows",
          w._btn_bin_workshop.text())
    w._send_bin_to_workshop()
    pump_until(lambda: not w._wk_find_busy)
    check(sent[-1] == frames[1:4], "only the picked shots are sent",
          f"{len(sent[-1])} sent")
    w._close_bin_window()


def slider_stretch():
    print("Image Slider: From–To")

    class Stub:
        _is_multi_cam = lambda self: False
        _cam_name = CAM

    s = Stub()
    s.items = [is_t.Item(path=Path(f"/x/{i}.png"), ts_ns=1000 + 10 * i) for i in range(20)]
    s.ts_list = [it.ts_ns for it in s.items]
    s.mark_a_ns, s.mark_b_ns = 1100, 1050
    got = is_t.Viewer._frames_in_marks(s)
    check([it.ts_ns for it, _n in got] == [1050, 1060, 1070, 1080, 1090, 1100],
          "the frames between From and To, either order", f"{[it.ts_ns for it, _ in got]}")
    s.mark_b_ns = None
    check(is_t.Viewer._frames_in_marks(s) == [], "nothing without both marks")


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    frames = make_frames(30)
    _keep = workshop_batch(frames)
    shot_finder(frames)
    slider_stretch()
    print("FAILED: " + ", ".join(FAILURES) if FAILURES else "all ok")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
