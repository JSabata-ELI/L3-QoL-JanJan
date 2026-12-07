"""The Workshop's picker window and readable image names.

Checked:

  * **Names.** An archive frame is named by its camera and moment —
    'C03-039-PAM10NF-_-IMG' at 14:23:05.834 is "PAM10_NF  14:23:05.834"; the date
    comes in only when the images span more than one day; a file from the computer
    keeps its label.
  * **Nothing picked on arrival** — neither collage nor combine.
  * **The picker.** Click picks one, Ctrl+click adds, Shift+click a run; Select all,
    Deselect all, Invert; Undo / Redo step through the picks of the job on screen;
    each job keeps its own picks while switching; Reference is one image, and
    clicking it again takes it away; OK hands everything over, Cancel nothing.
  * **Many images.** 300 frames: the window opens at once and fills its tiles in
    while it can be used.

Runs on the minimal platform with fonts: nothing is put on the real screen, no focus
is taken.

Not shipped: the builder keeps test_* out of the bundle.

    python testing/test_workshop_picker.py
    python testing/test_workshop_picker.py --shot out.png   # save renders
"""

import argparse
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_picker_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtCore import Qt                                   # noqa: E402
from PySide6.QtTest import QTest                                # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def _pump(seconds: float = 0.0):
    end = time.monotonic() + seconds
    while True:
        QApplication.processEvents()
        if time.monotonic() >= end:
            break
        time.sleep(0.01)


def _ns(day: int, h: int, m: int, s: int, ms: int) -> int:
    dt = datetime(2026, 10, day, h, m, s, tzinfo=wk_t._TZ_PRAGUE)
    return int(dt.timestamp()) * 10**9 + ms * 10**6


def _frame(level, w=120, h=80):
    a = np.zeros((h, w), np.uint8)
    a[h // 4: 3 * h // 4, w // 4: 3 * w // 4] = level
    return a


def _cam_path(cam: str, ts: int) -> Path:
    return _TMP / cam / f"{cam}_-_{ts}.png"


def test_names():
    print("Names")
    S = wk_t._WorkshopSlot
    base = np.zeros((4, 4), np.uint8)
    t1 = _ns(27, 14, 23, 5, 834)
    a = S(label="x", base=base, source_base=base, ts_ns=t1,
          source_path=_cam_path("C03-039-PAM10NF-_-IMG", t1))
    b = S(label="C03-079-PCM2NF-_-IMG  |  whatever.png", base=base, source_base=base,
          ts_ns=_ns(27, 14, 23, 6, 7))
    c = S(label="my_picture.png", base=base, source_base=base)
    d = S(label="C03-081_PCW3_NF  2026-10-27 09:00:01.250", base=base, source_base=base)
    names = wk_t.slot_display_names([a, b, c, d])
    check(names[id(a)] == "PAM10_NF  14:23:05.834", "archive frame: camera + time",
          names[id(a)])
    check(names[id(b)] == "PCM2_NF  14:23:06.007", "camera from the label", names[id(b)])
    check(names[id(c)] == "my_picture.png", "a file from the computer keeps its label")
    check(names[id(d)] == "PCW3_NF  09:00:01.250", "the display spelling and the "
          "label's moment", names[id(d)])
    e = S(label="x", base=base, source_base=base, ts_ns=_ns(28, 1, 0, 0, 0),
          source_path=_cam_path("C03-032-PAP1DF-_-IMG", 1))
    names = wk_t.slot_display_names([a, e])
    check(names[id(a)] == "PAM10_NF  2026-10-27 14:23:05.834"
          and names[id(e)] == "PAP1_DF  2026-10-28 01:00:00.000",
          "two days open: the date comes in", f"{names[id(a)]} / {names[id(e)]}")


def _click(win, row, mod=Qt.KeyboardModifier.NoModifier):
    lw = win._list
    pos = lw.visualItemRect(lw.item(row)).center()
    QTest.mouseClick(lw.viewport(), Qt.MouseButton.LeftButton, mod, pos)
    _pump(0.05)


def test_picker(shot):
    print("The picker")
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    cams = ["C03-039-PAM10NF-_-IMG", "C03-079-PCM2NF-_-IMG", "C03-041-PAM1FF-_-IMG"]
    for i in range(9):
        ts = _ns(27, 14, 23, i, 100 * i)
        cam = cams[i % 3]
        panel.receive_image(_frame(30 + 25 * i), f"{cam}_-_{ts}.png",
                            source_path=_cam_path(cam, ts), ts_ns=ts, read_counts=False)
    _pump()
    slots = list(panel._collage_order)
    check(not any(s.in_collage or s.in_combine for s in slots),
          "nothing picked on arrival")
    t = panel._img_table
    check(t.columnCount() == 3 and
          t.item(0, panel._C_NAME).text() == "PAM1_FF  14:23:08.800",
          "the table: marks, readable name, number — the newest at the top",
          t.item(0, panel._C_NAME).text())
    check([t.item(r, panel._C_NUM).text() for r in range(9)]
          == [str(n) for n in range(9, 0, -1)],
          "numbered as they came, the newest highest")
    check(t.item(0, panel._C_MARKS).text() == "" and
          t.item(0, panel._C_MARKS).data(wk_t._PICK_ROLE) == (False, False, False),
          "the marks have a column of their own")

    win = panel._open_picker(wk_t.PICK_COLLAGE, activate=False)
    win.resize(1000, 700)
    win.finish_thumbs()
    _pump(0.1)
    check(win._list.count() == 9 and all(win.thumb(s) is not None for s in slots),
          "a tile with a picture for every image")

    def picked(mode=None):
        return [slots.index(s) for s in win.picks(mode or win.mode())]

    _click(win, 1)
    check(picked() == [1], "click picks one", f"{picked()}")
    _click(win, 3, Qt.KeyboardModifier.ControlModifier)
    check(picked() == [1, 3], "Ctrl+click adds", f"{picked()}")
    _click(win, 6, Qt.KeyboardModifier.ShiftModifier)
    # As in Explorer: the run is added to what was picked before the last click.
    check(picked() == [1, 3, 4, 5, 6], "Shift+click: the run from the last click",
          f"{picked()}")
    win.undo()
    check(picked() == [1, 3], "Undo steps back one", f"{picked()}")
    win.undo()
    check(picked() == [1], "and another", f"{picked()}")
    win.redo()
    check(picked() == [1, 3], "Redo forward again", f"{picked()}")
    win.invert()
    check(picked() == [0, 2, 4, 5, 6, 7, 8], "Invert", f"{picked()}")
    win.select_all()
    check(len(picked()) == 9, "Select all")
    win.deselect_all()
    check(picked() == [], "Deselect all")
    win.undo()
    check(len(picked()) == 9, "Undo after Deselect all")
    _click(win, 0)
    _click(win, 2, Qt.KeyboardModifier.ControlModifier)

    win.set_mode(wk_t.PICK_COMBINE)
    check(picked() == [], "Combine has its own picks")
    win.select_all()
    _click(win, 8, Qt.KeyboardModifier.ControlModifier)
    check(picked() == list(range(8)), "Combine: all but the last", f"{picked()}")
    check(picked(wk_t.PICK_COLLAGE) == [0, 2], "the collage picks are kept",
          f"{picked(wk_t.PICK_COLLAGE)}")

    win.set_mode(wk_t.PICK_REF)
    _click(win, 4)
    _click(win, 5, Qt.KeyboardModifier.ControlModifier)
    check(picked() == [5], "Reference: one image", f"{picked()}")
    _click(win, 5)
    check(picked() == [], "clicked again: no reference", f"{picked()}")
    win.undo()
    check(picked() == [5], "Undo brings it back", f"{picked()}")

    if shot is not None:
        for mode in (wk_t.PICK_COLLAGE, wk_t.PICK_COMBINE, wk_t.PICK_REF):
            win.set_mode(mode)
            _pump(0.05)
            win.grab().save(str(shot.with_name(f"{shot.stem}_{mode}.png")))

    win.accept()
    _pump()
    check(not win.isVisible(), "OK closes the window")
    check([i for i, s in enumerate(slots) if s.in_collage] == [0, 2]
          and [i for i, s in enumerate(slots) if s.in_combine] == list(range(8))
          and panel._combine_ref() is slots[5], "OK hands every job over")
    check(panel._canvas.comparing(), "the new collage is on screen")
    marks = panel._img_table.item(panel._row_offset() + 5, 0).data(wk_t._PICK_ROLE)
    check(marks == (False, True, True), "the table marks the row", f"{marks}")

    if shot is not None:
        panel._sections["images"].set_expanded(True)
        panel._panel_scroll.ensureWidgetVisible(panel._img_table, 0, 0)
        _pump(0.05)
        panel._panel_scroll.grab().save(str(shot.with_name(shot.stem + "_table.png")))

    win = panel._open_picker(wk_t.PICK_COLLAGE, activate=False)
    win.deselect_all()
    win.close()
    _pump()
    check([i for i, s in enumerate(slots) if s.in_collage] == [0, 2],
          "Cancel changes nothing")
    win = panel._open_picker(wk_t.PICK_COLLAGE, activate=False)
    check(picked() == [0, 2], "opened again: the Workshop's picks, not the cancelled",
          f"{picked()}")
    win.close()


def test_many():
    print("Many images")
    panel = wk_t.WorkshopWidget()
    for i in range(300):
        ts = _ns(27, 10, i // 60, i % 60, 0)
        panel.receive_image(_frame(i % 250, 1280, 1024), "f", ts_ns=ts,
                            source_path=_cam_path("C03-039-PAM10NF-_-IMG", ts),
                            activate=False, read_counts=False)
    panel._update_slot_list()
    t0 = time.monotonic()
    win = panel._open_picker(wk_t.PICK_COMBINE, activate=False)
    opened = time.monotonic() - t0
    check(opened < 1.5, "the window opens at once", f"{opened:.2f} s")
    # The tiles are made off the window's thread: the event loop keeps turning.
    t0 = last = time.monotonic()
    longest = 0.0
    while (win._queue or win._thumb_busy) and time.monotonic() - t0 < 30:
        QApplication.processEvents()
        now = time.monotonic()
        longest = max(longest, now - last)
        last = now
        time.sleep(0.002)
    check(not win._queue, "every tile filled in", f"{time.monotonic() - t0:.1f} s")
    check(longest < 0.25, "the window stays usable while it fills",
          f"longest wait {longest * 1000:.0f} ms")
    win.close()


def _timed(fn):
    t = time.monotonic()
    fn()
    QApplication.processEvents()
    return time.monotonic() - t


def test_three_thousand():
    """2.11.2026: 3000 frames sent over, and picking the reference stuck."""
    print("Three thousand images")
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    n = 3000
    for i in range(n):
        ts = _ns(27, 10, (i // 60) % 60, i % 60, i % 1000)
        panel.receive_image(_frame(i % 250, 64, 48), "f", ts_ns=ts,
                            source_path=_cam_path("C03-039-PAM10NF-_-IMG", ts),
                            activate=False, read_counts=False)
    took = _timed(panel._update_slot_list)
    check(took < 3.0, "the table is built", f"{took:.2f} s")
    order = panel._collage_order
    check(order[0] is panel._slots[-1] and order[0].number == n
          and order[-1].number == 1, "the newest first, numbered 3000 … 1")
    took = _timed(lambda: panel._pick_row(10))
    check(took < 0.15, "clicking a row puts it on screen at once",
          f"{took * 1000:.0f} ms")
    took = _timed(lambda: panel._pick_row(2000))
    check(took < 0.15, "and another, far down", f"{took * 1000:.0f} ms")

    t0 = time.monotonic()
    win = panel._open_picker(wk_t.PICK_REF, activate=False)
    win.resize(1000, 700)
    QApplication.processEvents()
    check(time.monotonic() - t0 < 1.5, "the picker opens at once",
          f"{time.monotonic() - t0:.2f} s")
    _pump(0.3)
    first = [s for s in win._slots[:12]]
    check(all(win.thumb(s) is not None for s in first),
          "the tiles on screen come first")
    took = _timed(lambda: _click(win, 3))
    check(took < 0.25 and win.picks(wk_t.PICK_REF) == [win._slots[3]],
          "picking the reference is instant", f"{took * 1000:.0f} ms")
    took = _timed(lambda: win.set_mode(wk_t.PICK_COMBINE))
    check(took < 0.25, "switching to Combine", f"{took * 1000:.0f} ms")
    took = _timed(win.select_all)
    check(took < 0.5 and len(win.picks(wk_t.PICK_COMBINE)) == n, "Select all",
          f"{took * 1000:.0f} ms")
    took = _timed(win.invert)
    check(took < 0.5 and not win.picks(wk_t.PICK_COMBINE), "Invert",
          f"{took * 1000:.0f} ms")
    win.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", type=Path, default=None)
    args = ap.parse_args()
    app = QApplication.instance() or QApplication(sys.argv)
    test_names()
    test_picker(args.shot)
    test_many()
    test_three_thousand()
    _ = app
    print()
    print("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
