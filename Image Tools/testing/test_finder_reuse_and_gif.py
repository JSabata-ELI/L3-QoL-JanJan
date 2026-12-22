"""Image Finder, 13.11.2026.

1. **A WIDENED SEARCH DOES NOT SEARCH THE OLD DAYS AGAIN.** Search 3 weeks, then 5
   weeks with the same condition: the first 3 weeks come from memory, the archiver is
   asked only about the new days. Same for marked-region searches.
2. **"Search this day again (same settings)"** forgets what was remembered about
   that day and runs the same search for it again.
3. **Make a GIF**: frames in time order, marked ones only when some are marked, one
   camera; every frame of the GIF has the picture, its caption and the strip with the
   current frame outlined; the file has the asked frame time and loops. The GIF
   plays in place of the tabs (the button turns into Close the GIF), Save GIF
   under it writes the frames on screen, Close the GIF brings the tabs back.

Offscreen, no share and no archiver.

    python testing/test_finder_reuse_and_gif.py
"""
import sys
import tempfile
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []
D0 = date(2026, 9, 1)
CAM = ("C03-040-PTM11WNF-_-IMG", "PTM11WNF", Path("x"))
CAM2 = ("C03-030-PAP1FF-_-IMG", "PAP1FF", Path("y"))


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns(day, h, mi=0):
    from zoneinfo import ZoneInfo
    return int(datetime(day.year, day.month, day.day, h, mi,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


def check_condition_reuse(m):
    print("\n=== condition search: a widened search reuses the days it has seen ===")
    w = m.ImageFinderWidget()
    w._ensure_scan_cache = lambda: None
    w._frame_is_blank = lambda p, cam=None: False
    asked: list = []

    def fake_moment(days, cams, cond, regs, cancelled=None, log_fn=None, after_ns=0,
                    windows_by_day=None, tally=None):
        asked.append(days[0])
        d = days[0]
        if d.day % 3 == 0:
            return {"status": "never_met"}
        return {"status": "found", "target_ns": ns(d, 10), "value": 12.0, "day": d}
    w._find_condition_moment = fake_moment
    w._resolve_frame_at = lambda cam, t, c, l, max_off_ns=None: (Path(f"{cam}_{t:019d}.png"), 10)
    cond = {"channel": m.CPVA_SBW4_CHANNEL, "op": ">", "value": 10.0, "scope": "days"}

    def win(d):
        return [m.daypicker.seg_bounds_ns(m.daypicker.PickSeg(d, 7, 0, 21, 0))]

    days3 = [D0 + timedelta(days=i) for i in range(21)]
    days5 = [D0 + timedelta(days=i) for i in range(35)]
    r1, p1 = w._condition_results(days3, [CAM, CAM2], cond, {},
                                  {d: win(d) for d in days3}, threading.Event(),
                                  lambda s: None)
    check("first search asks every one of the 21 days", len(asked) == 21,
          f"{len(asked)}")
    asked.clear()
    logs: list = []
    r2, p2 = w._condition_results(days5, [CAM, CAM2], cond, {},
                                  {d: win(d) for d in days5}, threading.Event(),
                                  logs.append)
    check("the widened search asks only the 14 new days", len(asked) == 14
          and min(asked) == D0 + timedelta(days=21), f"{len(asked)}")
    check("the log says how many came from memory",
          any("21 day(s) from memory" in ln for ln in logs))
    check("the remembered days give the same frames",
          [r[2] for r in r2[CAM[0]] if r[0] in days3] == [r[2] for r in r1[CAM[0]]])
    check("no-match days are remembered too",
          p2[D0 + timedelta(days=2)]["status"] == "never_met")

    asked.clear()
    cond2 = dict(cond, value=11.0)
    w._condition_results(days3, [CAM, CAM2], cond2, {}, {d: win(d) for d in days3},
                         threading.Event(), lambda s: None)
    check("a different condition is searched in full", len(asked) == 21, f"{len(asked)}")
    asked.clear()
    w._condition_results(days3, [CAM], cond, {}, {d: win(d) for d in days3},
                         threading.Event(), lambda s: None)
    check("a different camera set is searched in full", len(asked) == 21,
          f"{len(asked)}")

    asked.clear()
    today = date.today()
    w._condition_results([today], [CAM], cond, {}, {today: win(today)},
                         threading.Event(), lambda s: None)
    w._condition_results([today], [CAM], cond, {}, {today: win(today)},
                         threading.Event(), lambda s: None)
    if datetime.now().hour < 21:
        check("a window still running (today) is never remembered", len(asked) == 2,
              f"{len(asked)}")

    print("\n=== Search this day again forgets that day only ===")
    n = w._forget_day_results(D0)
    check("entries of that day were dropped", n >= 1, f"{n}")
    asked.clear()
    w._condition_results(days3, [CAM, CAM2], cond, {}, {d: win(d) for d in days3},
                         threading.Event(), lambda s: None)
    check("only that day is asked again", asked == [D0], repr(asked))

    # The tile update after "Search this day again".
    cells = [{"day": D0, "cam": "PTM11WNF", "cam_folder": CAM[0], "region": None,
              "path": Path("old.png")},
             {"day": D0 + timedelta(days=1), "cam": "PTM11WNF", "cam_folder": CAM[0],
              "region": None, "path": Path("keep.png")}]

    class FakeWall:
        def __init__(self):
            self._cells = cells
            self._pix = {}
            self._load_gen = 0

        def _kick_load(self, g): pass
        def _relayout(self): pass
        def update(self): pass

    fw = FakeWall()
    w._all_walls = lambda: [fw, fw]
    new_p = f"{CAM[0]}_{ns(D0, 11):019d}.png"
    k = w._apply_day_results(D0, {CAM[0]: [(D0, 11, new_p, {"source": "pv_cond"},
                                             "found")]})
    check("the day's tile got the new frame, counted once", k == 1
          and str(cells[0]["path"]) == new_p, f"{k} {cells[0]['path']}")
    check("the other day's tile is untouched", str(cells[1]["path"]) == "keep.png")
    w.deleteLater()


def check_region_reuse(m):
    print("\n=== region search: remembered per day and camera ===")
    w = m.ImageFinderWidget()
    w._ensure_scan_cache = lambda: None
    reads: list = []
    finds: list = []

    def fake_targets(day, regs, ch, cancelled=None, log_fn=None):
        reads.append(day)
        return [{"target_ns": ns(day, 10), "region": (ns(day, 9), ns(day, 11)),
                 "info": {"index": 1, "t_start_ns": ns(day, 9),
                          "t_end_ns": ns(day, 11)}}]
    w._region_targets = fake_targets

    def fake_find(day, cam, _r, ch, cancelled=None, log_fn=None, targets=None):
        finds.append((day, cam))
        return [(Path(f"{cam}_{ns(day, 10):019d}.png"), 10,
                 {"source": "pv", "region": {"index": 1}}, "found")]
    w._find_image_for_regions = fake_find
    regs = {D0 + timedelta(days=i): [{"t_start_ns": 1, "t_end_ns": 2, "index": 1}]
            for i in range(5)}
    cfg = {"cameras": [CAM, CAM2], "days": sorted(regs)[:3], "regions": regs,
           "primary_channel": m.CPVA_SBW4_CHANNEL, "start_hour": 7, "max_hour": 21}
    w._run_search_units(cfg, threading.Event(), lambda s: None, lambda *a: None)
    check("first: 3 days read, 6 day/camera units", len(reads) == 3 and len(finds) == 6)
    reads.clear(); finds.clear()
    cfg5 = dict(cfg, days=sorted(regs))
    res = w._run_search_units(cfg5, threading.Event(), lambda s: None, lambda *a: None)
    check("widened: only the 2 new days are read", len(reads) == 2, f"{len(reads)}")
    check("widened: only the 4 new units searched", len(finds) == 4, f"{len(finds)}")
    check("all 5 days on the result", len(res[CAM[0]]) == 5, f"{len(res[CAM[0]])}")
    w.deleteLater()


def check_gif(m):
    print("\n=== Make a GIF ===")
    from PySide6.QtGui import QImage, QColor
    from PIL import Image

    # Frames as the wall would draw them: plain grey levels, different per frame.
    def fake_frame(f, snap):
        img = QImage(320, 240, QImage.Format.Format_RGB888)
        img.fill(QColor(f["level"], f["level"], f["level"]))
        return img
    m._save_frame_image = fake_frame

    class FakeShared:
        sel = set()

    class FakeWall:
        def __init__(self, cells):
            self._c = cells

        def cells(self):
            return self._c

        def caption_tags(self, c):
            return []

    w = m.ImageFinderWidget()
    cells = []
    for i in range(5):
        d = D0 + timedelta(days=4 - i)          # out of time order on purpose
        for cam in (CAM, CAM2):
            p = Path(f"{cam[0]}_{ns(d, 10):019d}.png")
            cells.append({"day": d, "cam": cam[1], "cam_folder": cam[0], "path": p,
                          "ts_ns": ns(d, 10), "region": None})
    wall = FakeWall(cells)
    w._wall_shared = FakeShared()
    fr = w._gif_frames_for(wall, CAM[0])
    check("one camera's frames only, in time order",
          len(fr) == 5 and all(CAM[0] in str(f["path"]) for f in fr)
          and [f["ts_ns"] for f in fr] == sorted(f["ts_ns"] for f in fr))
    FakeShared.sel = {cells[0]["path"], cells[4]["path"]}
    fr2 = w._gif_frames_for(wall, CAM[0])
    check("with images marked, only the marked ones", len(fr2) == 2, f"{len(fr2)}")
    FakeShared.sel = set()

    for i, f in enumerate(fr):
        f["level"] = 40 + 40 * i
    arrs = m._gif_compose(fr, {})
    check("one GIF frame per image", len(arrs) == 5, f"{len(arrs)}")
    h, wd = arrs[0].shape[:2]
    check("frames are all one size", all(a.shape == arrs[0].shape for a in arrs))
    # The strip: the outline colour sits under thumbnail i in frame i only.
    mark = (0xe6, 0x7e, 0x22)
    import numpy as np

    def mark_cols(a):
        hit = np.all(np.abs(a.astype(int) - mark) < 20, axis=2)
        cols = np.where(hit.any(axis=0))[0]
        return (int(cols.min()), int(cols.max())) if len(cols) else None
    spans = [mark_cols(a) for a in arrs]
    check("each frame outlines a different thumbnail, left to right",
          all(spans) and all(spans[i][0] < spans[i + 1][0] for i in range(4)),
          repr(spans))
    # The big picture shows that frame's own grey level.
    big = [int(a[30 + h // 4, wd // 2, 0]) for a in arrs]
    check("the big picture is the frame's own image", big == [40, 80, 120, 160, 200],
          repr(big))

    out = Path(tempfile.mkdtemp(prefix="finder_gif_")) / "t.gif"
    err = m._gif_write(arrs, out, 700, True)
    check("the GIF is written", err == "" and out.exists(), err)
    im = Image.open(out)
    check("5 frames in the file", getattr(im, "n_frames", 1) == 5)
    check("700 ms per frame", im.info.get("duration") == 700, repr(im.info.get("duration")))
    check("loops for ever", im.info.get("loop") == 0, repr(im.info.get("loop")))
    im.close()
    err = m._gif_write(arrs, out.with_name("once.gif"), 500, False)
    im = Image.open(out.with_name("once.gif"))
    check("Loop off: played once", "loop" not in im.info, repr(im.info.get("loop")))
    im.close()
    check("one image is refused with words", m._gif_write(arrs[:1], out, 500, True) != "")

    # Many frames: the time line instead of thumbnails.
    many = []
    for i in range(30):
        d = D0 + timedelta(days=i)
        many.append({"path": Path(f"a_{i}.png"), "cam": "PTM11WNF", "day": d,
                     "pick": None, "ts_ns": ns(d, 10), "tags": [], "level": 100})
    arrs = m._gif_compose(many, {})
    spans = [mark_cols(a) for a in arrs]
    check("30 frames: a marker that moves along the time line",
          len(arrs) == 30 and all(spans) and spans[0][0] < spans[15][0] < spans[29][0],
          repr(spans[:3]))
    w.deleteLater()
    check_gif_player(m, cells, FakeWall, FakeShared)


def _pump(cond, timeout_s=10.0):
    import time
    from PySide6.QtWidgets import QApplication
    end = time.time() + timeout_s
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    QApplication.processEvents()
    return cond()


def check_gif_player(m, cells, FakeWall, FakeShared):
    print("\n=== Make a GIF plays in the tab ===")
    from PIL import Image
    # No folder scan of the real share: this test waits on the event loop, and
    # the start-up load would run (and list the share) in the meantime.
    m.ImageFinderWidget.load_folders = lambda self, *a, **k: None
    w = m.ImageFinderWidget()
    one_cam = [dict(c) for c in cells if c["cam_folder"] == CAM[0]]
    for i, c in enumerate(sorted(one_cam, key=lambda c: c["ts_ns"])):
        c["level"] = 40 + 40 * i
    w._wall = FakeWall(one_cam)
    w._wall_shared.sel = set()
    w._save_snapshot = lambda: {}
    shown: list = []
    w._show_saved = lambda ok, errs, where: shown.append((list(ok), list(errs)))
    # _gif_frames_for builds new frame dicts; carry the grey level over by path.
    lv = {str(c["path"]): c["level"] for c in one_cam}
    real_frames_for = w._gif_frames_for

    def frames_for(wall, cam):
        fr = real_frames_for(wall, cam)
        for f in fr:
            f["level"] = lv[str(f["path"])]
        return fr
    w._gif_frames_for = frames_for

    player = w._gif_player
    w.make_gif()
    check("Make a GIF: the player takes the place of the tabs",
          w._view_stack.currentWidget() is player)
    check("…and the button says Close the GIF", w._btn_gif.text() == "Close the GIF",
          w._btn_gif.text())
    check("the frames are drawn and shown",
          _pump(lambda: player.frame_count() == 5), f"{player.frame_count()}")
    check("the same frames as the file is made of",
          len(w._gif_arrs) == 5 and w._gif_arrs[0].shape == m._gif_compose(
              w._gif_frames, {})[0].shape)
    check("it plays at once", player.is_playing())

    player._ms.setValue(40)
    i0 = player.index()
    check("the timer steps the frames", _pump(lambda: player.index() != i0, 3))
    player._loop.setChecked(False)
    check("Loop off: stops on the last frame",
          _pump(lambda: not player.is_playing(), 3) and player.index() == 4,
          f"{player.index()} playing={player.is_playing()}")
    player.step(+1)
    check("next after the last frame goes to the first", player.index() == 0)
    player.toggle_play()
    check("Play again from the start", player.is_playing())
    player.pause()

    out = Path(tempfile.mkdtemp(prefix="finder_gif_play_")) / "played.gif"
    m.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out), ""))
    player._ms.setValue(300)
    w._save_gif()
    check("Save GIF writes the file", _pump(lambda: bool(shown), 10) and out.exists(),
          repr(shown))
    if out.exists():
        im = Image.open(out)
        check("5 frames, the frame time from the player",
              getattr(im, "n_frames", 1) == 5 and im.info.get("duration") == 300,
              f"{getattr(im, 'n_frames', 1)} {im.info.get('duration')}")
        check("Loop off in the player: played once in the file", "loop" not in im.info)
        im.close()
    check("the GIF stays on screen after saving", player.frame_count() == 5
          and w._view_stack.currentWidget() is player)

    w.make_gif()
    check("Close the GIF: the tabs are back", w._view_stack.currentWidget() is w._view_tabs)
    check("…the button says Make a GIF", w._btn_gif.text() == "Make a GIF")
    check("…the frames are dropped", player.frame_count() == 0 and not w._gif_arrs)

    # No real message window may ever block the test.
    msgs: list = []
    m.QMessageBox.information = staticmethod(lambda *a, **k: msgs.append(a[2]))

    # Closing while the frames are still being drawn cancels quietly. (Closing
    # put the real wall on screen back; the test wall goes in again.)
    w._wall = FakeWall(one_cam)
    w.make_gif()
    w.make_gif()
    _pump(lambda: False, 0.5)
    check("closed while drawing: stays closed",
          w._view_stack.currentWidget() is w._view_tabs and player.frame_count() == 0)

    msgs.clear()
    w._wall = FakeWall(one_cam[:1])
    w.make_gif()
    check("one image: refused with words, the tabs stay",
          msgs and w._view_stack.currentWidget() is w._view_tabs, repr(msgs))
    w.deleteLater()


def main():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    m = load_finder()
    check_condition_reuse(m)
    check_region_reuse(m)
    check_gif(m)
    app.processEvents()
    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S):\n  "
          + "\n  ".join(FAILURES))
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
