"""Image Finder, 13.11.2026 — the second round.

1. **A STRAIGHT-LINE FORMULA IS SEARCHED AS ITS SOURCE.** "compressed SBW4 ≥ 15"
   (SBW4 × 0.749) becomes "SBW4 ≥ 20.03", so the thinned picture of SBW4 can say
   where to look; the value found is told back as the formula's own number. A
   negative factor flips the test; a curve is not rewritten.
2. **"DIFFERENT IMAGE" POINT.** Past the midpoint between an image and the
   camera's next stored one (in the same hour folder, else the next hour's), any
   shot lands on another image.
3. **SEARCH NEXT (THIS CAMERA)** skips the shots that give the same image and an
   empty image, and answers the next shot meeting the condition on another image.
4. **WHAT IS ON THE WALL IS NOT SEARCHED AGAIN** by Load data, when the tile came
   from the same search over the same hours.
5. **GIF PLAYER**: a click on a frame in the strip shows that frame (and pauses); a
   click on the big picture pauses / plays, like the button. The room around the
   frame is the Slider's dark grey.

Offscreen, no share and no archiver.

    python testing/test_finder_search_next.py
"""
import sys
import tempfile
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []
D0 = date(2026, 9, 1)
CAM = ("C03-040-PTM11WNF-_-IMG", "PTM11WNF", Path("x"))
CAM2 = ("C03-039-PAM10NF-_-IMG", "PAM10NF", Path("y"))
SBW4 = "TEST:SBW4"


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns(day, h, mi=0, s=0):
    from zoneinfo import ZoneInfo
    return int(datetime(day.year, day.month, day.day, h, mi, s,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


def formula_row(m, expr, op=">=", value=15.0, value2=20.0):
    return {"channel": m._DERIVED_PREFIX + "compressed SBW4", "label": "compressed SBW4",
            "op": op, "value": value, "value2": value2,
            "plan": [{"name": "compressed SBW4", "expr": expr, "letters": ["I"],
                      "bindings": {"I": "SBW4"}, "sources": ["SBW4"],
                      "unbound": [], "chained": False}],
            "src_channels": {"SBW4": SBW4}}


def check_formula(m):
    print("\n=== a straight-line formula is searched as its source ===")
    r = m._formula_as_source_row(formula_row(m, "I*0.749"))
    check("× 0.749 ≥ 15 → SBW4 ≥ 20.03",
          r is not None and r["channel"] == SBW4 and r["op"] == ">="
          and abs(r["value"] - 15 / 0.749) < 1e-9,
          repr(r and (r["channel"], r["op"], r["value"])))
    r = m._formula_as_source_row(formula_row(m, "-2*I+1", value=5.0))
    check("−2·x + 1 ≥ 5 → x ≤ −2 (the test flips)",
          r is not None and r["op"] == "<=" and abs(r["value"] + 2.0) < 1e-9,
          repr(r and (r["op"], r["value"])))
    r = m._formula_as_source_row(formula_row(m, "I*0.5", op="between",
                                             value=10.0, value2=5.0))
    check("between keeps its two ends, in order",
          r is not None and (r["value"], r["value2"]) == (10.0, 20.0),
          repr(r and (r["value"], r["value2"])))
    check("x·x is not a line → not rewritten",
          m._formula_as_source_row(formula_row(m, "I*I")) is None)
    check("≈ with an offset is not rewritten",
          m._formula_as_source_row(formula_row(m, "I*2+3", op="near")) is None)

    w = m.ImageFinderWidget()
    seen: list = []

    def fake_hit(channel, key, windows, test, after_ns=0, is_cancelled=None,
                 row=None, tally=None, log=None):
        seen.append((channel, row))
        return ns(D0, 10, 5), 21.0
    w._first_condition_hit = fake_hit
    row = formula_row(m, "I*0.749")
    cond = dict(row, rows=[row], scope="days")
    res = w._find_condition_moment([D0], [], cond, {},
                                   windows_by_day={D0: [(ns(D0, 7), ns(D0, 21))]})
    check("the search asks the SOURCE channel, not the formula",
          seen and seen[0][0] == SBW4 and abs(seen[0][1]["value"] - 15 / 0.749) < 1e-9,
          repr(seen[:1] and seen[0][0]))
    check("…and tells the formula's value back (21 × 0.749)",
          res.get("status") == "found" and abs(res["value"] - 21.0 * 0.749) < 1e-9
          and abs(res["values"][row["channel"]] - 21.0 * 0.749) < 1e-9
          and res["values"][SBW4] == 21.0, repr(res.get("value")))
    w.deleteLater()


def check_after_point(m):
    print("\n=== the point past which a shot lands on another image ===")
    root = Path(tempfile.mkdtemp(prefix="finder_next_"))
    sl = m._get_slider_module()
    sl.container_root_for_year = lambda y: root
    t8 = datetime(2026, 9, 1, 8, tzinfo=timezone.utc)
    stamps8 = [int((t8 + timedelta(seconds=s)).timestamp() * 1e9) for s in (100, 135, 3590)]
    stamps9 = [int((t8 + timedelta(hours=1, seconds=s)).timestamp() * 1e9) for s in (20, 55)]
    cam_dir = "C03-040-PTM11WNF-_-IMG"
    for hour, stamps in ((8, stamps8), (9, stamps9)):
        d = root / "2026" / "9" / "1" / str(hour) / cam_dir
        d.mkdir(parents=True)
        for s in stamps:
            (d / f"{cam_dir}_{s}.png").write_bytes(b"x")
    w = m.ImageFinderWidget()
    f0 = root / "2026" / "9" / "1" / "8" / cam_dir / f"{cam_dir}_{stamps8[0]}.png"
    got = w._after_ns_past_frame(f0)
    check("midway to the next image in the same hour",
          got == stamps8[0] + (stamps8[1] - stamps8[0]) // 2 + 1,
          f"{(got - stamps8[0]) / 1e9:.1f} s after")
    last = f0.with_name(f"{cam_dir}_{stamps8[2]}.png")
    got = w._after_ns_past_frame(last)
    check("the hour's last image: midway to the next hour's first",
          got == stamps8[2] + (stamps9[0] - stamps8[2]) // 2 + 1,
          f"{(got - stamps8[2]) / 1e9:.1f} s after")
    w.deleteLater()


def check_search_next(m):
    print("\n=== Search next (this camera) ===")
    w = m.ImageFinderWidget()
    frames = [ns(D0, 10) + i * 35_000_000_000 for i in range(10)]
    path = {t: Path(f"{CAM[0]}_{t:019d}.png") for t in frames}
    blank = {frames[1]}
    w._last_search_cfg = {"cameras": [CAM, CAM2], "days": [D0],
                          "condition": {"channel": SBW4, "op": ">=", "value": 15.0,
                                        "label": "SBW4"}}
    w._cond_inputs = lambda cfg, cond: ([D0], {}, {D0: [(ns(D0, 7), ns(D0, 21))]})
    asked: list = []

    def fake_moment(days, cams, cond, regs, cancelled=None, log_fn=None, after_ns=0,
                    windows_by_day=None, tally=None):
        asked.append(after_ns)
        t = max(after_ns + 1, frames[0])
        t = ((t - frames[0]) // 1_000_000_000 + 1) * 1_000_000_000 + frames[0]
        return {"status": "found", "target_ns": t, "value": 16.0, "day": D0,
                "values": {}}                                  # a shot every second
    w._find_condition_moment = fake_moment

    def nearest(t):
        return min(frames, key=lambda f: abs(f - t))
    w._resolve_frame_at = lambda cam, t, c=None, log=None: (path[nearest(t)], 10)
    w._frame_is_blank = lambda p, cam=None: any(path[b] == p for b in blank)

    def after_point(p):
        t = int(Path(p).stem.split("_")[-1])
        i = frames.index(t)
        return t + (frames[i + 1] - t) // 2 + 1
    w._after_ns_past_frame = after_point

    cell = {"day": D0, "cam": CAM[1], "cam_folder": CAM[0], "path": path[frames[0]],
            "meta": {"source": "pv_cond"}, "region": None, "pick": None}
    check("offered on a condition tile", w._can_search_next(cell))
    check("not on a tile picked by hand",
          not w._can_search_next(dict(cell, meta={"source": "manual"})))
    out = w._search_next_result(cell, threading.Event(), lambda s: None)
    check("the next shot on ANOTHER image, past the empty one: image 3",
          out.get("status") == "found" and out["path"] == path[frames[2]],
          f"{out.get('status')} {out.get('path') and out['path'].name}")
    check("…in two condition searches (one landed on the empty image)",
          len(asked) == 2, f"{len(asked)}")
    check("…not the very next shot: the first search starts half way to image 2",
          asked and asked[0] == frames[0] + 17_500_000_001, repr(asked[:1]))
    check("the tile keeps saying it is a condition shot",
          out.get("meta", {}).get("source") == "pv_cond")
    w.deleteLater()


def check_wall_reuse(m):
    print("\n=== Load data: what is on the wall is not searched again ===")
    w = m.ImageFinderWidget()
    w._ensure_scan_cache = lambda: None
    calls: list = []

    def fake_find(day, cam, h0, h1, cancelled=None, log_fn=None):
        calls.append((day, cam, h0, h1))
        return Path(f"{cam}_{ns(day, 12):019d}.png"), 12, {"source": "sbw4"}, "found"
    w._find_image_for_day_cam = fake_find
    p1 = Path(f"{CAM[0]}_{ns(D0, 11):019d}.png")
    p2 = Path(f"{CAM2[0]}_{ns(D0, 11):019d}.png")

    class FakeWall:
        _cells = [
            {"day": D0, "cam": CAM[1], "cam_folder": CAM[0], "path": p1,
             "ts_ns": ns(D0, 11), "status": "found", "region": None, "pick": None,
             "meta": {"source": "sbw4", "search": ("auto", 7, 20)}},
            {"day": D0, "cam": CAM2[1], "cam_folder": CAM2[0], "path": p2,
             "ts_ns": ns(D0, 11), "status": "found", "region": None, "pick": None,
             "meta": {"source": "sbw4", "search": ("auto", 8, 20)}},
        ]
    w._all_walls = lambda: [FakeWall()]
    known = w._wall_known_units()
    check("both tiles are known", set(known) == {(D0, CAM[0]), (D0, CAM2[0])})
    cfg = {"cameras": [CAM, CAM2], "days": [D0], "hours_by_day": {D0: (7, 20)},
           "start_hour": 7, "max_hour": 20, "_known": known}
    res = w._run_search_units(cfg, threading.Event(), lambda s: None, lambda *a: None)
    check("same hours: taken from the wall, not searched",
          res[CAM[0]][0][2] == p1 and not any(c[1] == CAM[0] for c in calls))
    check("other hours: searched again",
          [c[1] for c in calls] == [CAM2[0]], repr(calls))
    check("a found image carries what search found it",
          res[CAM2[0]][0][3].get("search") == ("auto", 7, 20))
    w.deleteLater()


def check_gif_strip(m):
    print("\n=== GIF player: a click on the strip shows that frame ===")
    from PySide6.QtCore import QPoint, QPointF, QEvent, Qt
    from PySide6.QtGui import QImage, QColor, QMouseEvent
    from PySide6.QtWidgets import QApplication

    def fake_frame(f, snap):
        img = QImage(320, 240, QImage.Format.Format_RGB888)
        img.fill(QColor(f["level"], f["level"], f["level"]))
        return img
    m._save_frame_image = fake_frame
    frames = [{"path": Path(f"a_{i}.png"), "cam": "PTM11WNF", "day": D0 + timedelta(days=i),
               "pick": None, "ts_ns": ns(D0 + timedelta(days=i), 10), "tags": [],
               "level": 40 + 40 * i} for i in range(5)]
    geom: dict = {}
    arrs = m._gif_compose(frames, {}, geom=geom)
    check("the strip geometry comes back", geom.get("thumbs") is True
          and len(geom.get("hits") or []) == 5)
    p = m._GifPlayer()
    p.resize(900, 700)
    p.show()                           # offscreen platform: laid out, nothing on screen
    QApplication.processEvents()
    p.set_frames(arrs, geom)
    QApplication.processEvents()
    p._show()
    r = p._pix_rect
    sx, sy = r.width() / geom["W"], r.height() / geom["H"]
    box = geom["hits"][3][0]
    at = QPoint(int(r.x() + box.center().x() * sx), int(r.y() + box.center().y() * sy))
    check("the 4th thumbnail is under its own place", p.strip_index_at(at) == 3,
          repr(p.strip_index_at(at)))

    def click(pt):
        ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(pt), QPointF(pt),
                         Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier)
        return p.eventFilter(p._pic, ev)
    check("playing before the click", p.is_playing())
    click(at)
    check("a click on it shows frame 4 and pauses",
          p.index() == 3 and not p.is_playing(), f"{p.index()} {p.is_playing()}")
    big = QPoint(int(r.x() + r.width() / 2), int(r.y() + r.height() * 0.2))
    click(big)
    check("a click on the big picture plays, from the frame on screen",
          p.is_playing() and p.index() == 3)
    click(big)
    check("…and another click pauses", not p.is_playing())
    p.toggle_play()
    check("the button plays", p.is_playing())
    p.pause()
    check("the ground around the frame is the Slider's dark grey",
          "#222222" in p._pic.styleSheet(), p._pic.styleSheet())
    p.deleteLater()


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    m.ImageFinderWidget.load_folders = lambda self, *a, **k: None
    check_formula(m)
    check_after_point(m)
    check_search_next(m)
    check_wall_reuse(m)
    check_gif_strip(m)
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
