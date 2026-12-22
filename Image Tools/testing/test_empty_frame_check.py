"""Is there anything on a frame? (user, 16.11.2026)

  * The camera's TotalPower gives the background and the lit level of the day;
    a frame at the background is empty, a flat series cannot tell.
  * FrameJudge reads the day once and judges a moment by the nearest reading
    (held forward when the channel is archived on change).
  * The pixel test for a camera whose TotalPower cannot tell: noise is empty,
    noise + a spot is not, hot pixels alone are empty.
  * Shot Finder: when the best shot's image is empty the next shot of the band is
    taken, with its own time and values; when every one is empty the row says so.

No share, no archiver, no window:

    python testing/test_empty_frame_check.py
"""
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import numpy as np                                   # noqa: E402

import cpva_client as cpva                           # noqa: E402

FAILED: list = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILED.append(f"{name} {detail}")


def test_levels():
    print("\nTotalPower levels")
    check("channel from the folder name",
          cpva.totalpower_channel("C03-033-PAM1FF-_-IMG") == "C03-033-PAM1FF:TotalPower")
    check("unknown folder name → no channel",
          cpva.totalpower_channel("L3-BRNF-C393") is None)
    onoff = [100.0] * 60 + [5000.0] * 40
    lv = cpva.totalpower_levels(onoff)
    check("on/off series has a threshold", lv is not None and lv[2] is not None, lv)
    empty_at = cpva.totalpower_empty_level(lv)
    check("background is empty, a lit frame is not",
          100.0 <= empty_at < 5000.0 and 120.0 > 100.0, empty_at)
    check("a weak shot (20 % up) is still a picture", 100 + 0.2 * 4900 > empty_at)
    flat = [5000.0 + i for i in range(100)]
    check("flat series cannot tell", cpva.totalpower_empty_level(
        cpva.totalpower_levels(flat)) is None)
    check("no samples, no levels", cpva.totalpower_levels([]) is None)


def test_judge():
    """22.12.2026: the background is the TotalPower at the day's first image, a
    frame is lit above 2 × that, and each reading is one small request."""
    print("\nFrameJudge")
    s = 1_000_000_000
    # 10 Hz readings: background 100 until 600 s, then 5000; 150 (1.5 ×) at
    # 200–210 s, 250 (2.5 ×) at 300–310 s; nothing at all 900–1000 s.
    samples = []
    for i in range(0, 12000):
        t = i * s // 10
        if 900 * s <= t < 1000 * s:
            continue
        v = 100.0
        if 200 * s <= t < 210 * s:
            v = 150.0
        elif 300 * s <= t < 310 * s:
            v = 250.0
        elif t >= 600 * s:
            v = 5000.0
        samples.append((t, v))
    real = cpva.fetch_values_ex
    calls = []

    def fake_fetch(channel, lo, hi, **k):
        calls.append((lo, hi))
        return [p for p in samples if lo <= p[0] <= hi], channel
    cpva.fetch_values_ex = fake_fetch
    try:
        j = cpva.FrameJudge("C03-033-PAM1FF-_-IMG", "2026-11-16",
                            first_frame=lambda: 5 * s)
        check("background from the first image", j.can_tell()
              and j.background == 100.0 and j.empty_level == 200.0,
              (j.background, j.empty_level, j.why))
        check("background read once, ±1 s round the first image",
              calls == [(4 * s, 6 * s)], calls)
        check("dark moment is empty", j.is_empty(100 * s) is True)
        check("1.5 × background is still empty", j.is_empty(205 * s) is True)
        check("2.5 × background is a beam", j.is_empty(305 * s) is False)
        check("lit moment is not", j.is_empty(700 * s + 3 * s) is False)
        n = len(calls)
        j.is_empty(703 * s)
        check("one small request per frame", len(calls) == n + 1
              and calls[-1][1] - calls[-1][0] == 2 * s, calls[-1])
        check("a gap round the moment widens to ±30 s",
              j.is_empty(925 * s) is False)
        check("nothing within ±30 s → cannot tell", j.is_empty(950 * s) is None)
        nj = cpva.FrameJudge("L3-BRNF-C393", "2026-11-16")
        check("no channel → cannot tell", nj.is_empty(700 * s) is None, nj.why)
        nf = cpva.FrameJudge("C03-033-PAM1FF-_-IMG", "2026-11-16",
                             first_frame=lambda: None)
        check("no first image → cannot tell", nf.is_empty(700 * s) is None
              and "background" in nf.why, nf.why)
    finally:
        cpva.fetch_values_ex = real


def test_pixels():
    print("\nPixel test")
    rng = np.random.default_rng(1)
    noise = rng.normal(200, 10, (256, 256)).clip(0, 4095)
    check("noise only is empty", cpva.frame_looks_empty(noise, 4095.0))
    spot = noise.copy()
    yy, xx = np.mgrid[:256, :256]
    spot += 1500 * np.exp(-((yy - 128) ** 2 + (xx - 100) ** 2) / (2 * 8 ** 2))
    check("noise + a spot is not", not cpva.frame_looks_empty(spot, 4095.0))
    hot = noise.copy()
    hot[10, 10] = hot[200, 50] = hot[90, 240] = 4095
    check("a few hot pixels are still empty", cpva.frame_looks_empty(hot, 4095.0))
    check("all zero is empty", cpva.frame_looks_empty(np.zeros((64, 64))))
    wide = noise + 800 * np.exp(-((yy - 128) ** 2 + (xx - 128) ** 2) / (2 * 60 ** 2))
    check("a wide dim beam is not", not cpva.frame_looks_empty(wide, 4095.0))
    # A real empty frame (SFM6NF, 13.11.2026): zero background, sparse bright dots.
    dots = np.zeros((1024, 1280), dtype=np.float32)
    idx = rng.choice(dots.size, 4000, replace=False)
    dots.ravel()[idx] = rng.uniform(1000, 3000, 4000)
    check("sparse bright dots on black are empty",
          cpva.frame_looks_empty(dots, 65535.0))
    yy2, xx2 = np.mgrid[:1024, :1280]
    disc = dots + 20000 * (((yy2 - 500) ** 2 + (xx2 - 640) ** 2) < 350 ** 2)
    check("a beam on the same dots is not", not cpva.frame_looks_empty(disc, 65535.0))
    small = dots + 30000 * np.exp(-((yy2 - 600) ** 2 + (xx2 - 800) ** 2) / (2 * 25 ** 2))
    check("a small focused spot (σ 25 px) is not",
          not cpva.frame_looks_empty(small, 65535.0))


def test_shot_finder_walk():
    print("\nShot Finder: the walk over the band")
    import sf_t
    rows = [{"_ns": n, "_dt": datetime(2026, 11, 16, 10, 0, n), "sbw4": str(v)}
            for n, v in ((1, 20.0), (2, 19.0), (3, 23.5), (4, 20.4))]
    best = rows[0]
    base = {"best_row": best, "rows_in_tol": rows, "col": "sbw4",
            "target_csv": 20.0, "search_cols": ["sbw4"], "extra_cols": ["ptm1"]}
    ranked = sf_t._ranked_candidates(base)
    check("best first, then by closeness to the target",
          [r["_ns"] for r in ranked] == [1, 4, 2, 3], [r["_ns"] for r in ranked])

    def find(row):
        return Path(f"f{row['_ns']}.png"), Path("cam"), None

    empty_tp = {1: True, 4: None, 2: False}
    px_calls = []

    def px(p):
        px_calls.append(p.name)
        return True                       # shot 4's pixels are empty too
    row, path, folder, problem, n_empty = sf_t._pick_lit_frame(
        ranked, find, lambda r: empty_tp.get(r["_ns"]), px)
    check("empty best and empty next are passed over",
          row["_ns"] == 2 and path.name == "f2.png" and problem is None, row)
    check("two empties counted", n_empty == 2, n_empty)
    check("pixels only where TotalPower could not tell", px_calls == ["f4.png"],
          px_calls)

    row, path, _f, problem, n_empty = sf_t._pick_lit_frame(
        ranked, find, lambda r: True, px)
    check("all empty → no image, the row says why",
          path is None and row is best and "image is empty" in problem
          and "TotalPower" in problem, problem)

    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked[:1], lambda r: (None, None, "this camera was not recording then"),
        lambda r: False, px)
    check("one shot, no frame: the shot's own reason",
          path is None and problem == "this camera was not recording then", problem)

    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, lambda r: (None, None, "this camera was not recording then"),
        lambda r: False, px)
    check("no frame for any shot: the row says how many were tried",
          path is None and row is best
          and problem == "no image for any of the 4 shots in range", problem)

    decodes = []
    sf_t._pick_lit_frame(ranked, find, lambda r: None,
                         lambda p: decodes.append(p) or True, max_decodes=2)
    check("pixel reads are capped", len(decodes) == 2, len(decodes))

    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, find, lambda r: None, lambda p: True, max_decodes=2)
    check("pixel budget spent: an unjudged frame is never taken",
          path is None and "image is empty" in problem, problem)

    same_px = []

    def find_same(row):
        return Path("one_frame_a_minute.png"), Path("cam"), None
    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, find_same, lambda r: None,
        lambda p: same_px.append(p) or True)
    check("one file serving many shots is judged once", len(same_px) == 1,
          len(same_px))

    fields = sf_t._shot_fields(base, rows[1], lambda cc, ns: ("7.5", "ok"))
    check("another shot brings its own value and Δ",
          fields["best_row"] is rows[1] and fields["actual"] == 19.0
          and fields["diff"] == 1.0, fields)
    check("and its own values in the other columns",
          fields["display_vals"] == {"sbw4": ("19.0", "ok"), "ptm1": ("7.5", "ok")},
          fields["display_vals"])


def test_wide_band_keeps_looking():
    """0 ± 2 J over a day (user, 16.11.2026): thousands of shots read the same
    two values, the camera recorded only in the afternoon. The first twenty
    shots after 07:00 used to be all that was tried."""
    print("\nShot Finder: a wide band is walked to a frame")
    import sf_t
    s = 1_000_000_000
    h = sf_t._HOUR_NS
    t0 = 1_762_495_200 * s                      # a whole UTC hour
    rows = []
    for k in range(8 * 3600 // 5):              # a shot every 5 s for 8 hours
        ns = t0 + k * 5 * s
        rows.append({"_ns": ns, "_dt": datetime(2026, 11, 7, 7, 0),
                     "sbw4": "0.01846" if k % 2 else "0.01575"})
    base = {"best_row": rows[0], "rows_in_tol": rows, "col": "sbw4",
            "target_csv": 0.0, "search_cols": ["sbw4"], "extra_cols": []}
    ranked = sf_t._ranked_candidates(base)
    check("the whole band is offered", len(ranked) == len(rows), len(ranked))
    hours = [(r["_ns"] - t0) // h for r in ranked[1:9]]
    check("tied shots are spread over the hours, not the first seconds",
          sorted(hours) == list(range(8)), hours)

    lit_from = t0 + 6 * h                       # camera folder only from hour 6 on
    looked = []

    def find(row):
        looked.append(row["_ns"])
        if row["_ns"] < lit_from:
            return None, None, "this camera was not recording then"
        return Path(f"f{row['_ns']}.png"), Path("cam"), None
    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, find, lambda r: False, lambda p: False)
    check("a frame later in the day is found",
          path is not None and problem is None and row["_ns"] >= lit_from, problem)
    check("a dead hour is looked into once, not per shot", len(looked) <= 8,
          len(looked))

    looked.clear()

    def find_none(row):
        looked.append(row["_ns"])
        return None, Path("cam"), "no image within 30 s of the shot"
    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, find_none, lambda r: False, lambda p: False, max_lookups=50)
    check("the look-ups stop at the safety cap", len(looked) == 50, len(looked))
    check("and the row says how many were checked",
          path is None and problem.startswith("no image for the 50 shots checked of "),
          problem)
    # 14.12.2026: a shot near a missed one is looked up again — a miss at A says
    # nothing about a frame 25 s after a shot 20 s later. Only the SAME moment is
    # never looked up twice.
    check("no moment looked up twice", len(set(looked)) == len(looked))


def test_file_size_judge():
    """Real sizes of L3-SCG1TDBFF-C308 (user, 16.11.2026): empty frames
    ~122.4–123.2 kB, a dim beam 124 kB (5.11. 10:08), a bright one 140 kB."""
    print("\nShot Finder: beam told by the file size")
    import sf_t
    s = 1_000_000_000
    stamps, sizes, paths = [], [], []
    for k in range(3000):
        stamps.append(k * s)
        paths.append(Path(f"f{k}.png"))
        if k < 1000:
            sizes.append(125244 + (k % 7) * 60)        # laser off: ~122.3–122.7 kB
        elif k < 2000:
            sizes.append(127055 + (k % 5) * 50)        # dim beam: ~124.1 kB
        else:
            sizes.append(125980 + (k % 3) * 40)        # empty again: ~123.0 kB
    j = sf_t.FrameSizeJudge(stamps, sizes, paths)
    check("the day can be told apart", j.can_tell, (j.empty_size, j.lit_from))
    check("laser-off frame is empty", j.is_empty_size(j.size_at(10 * s)) is True)
    check("dim beam (+1.5 kB) is a beam", j.is_empty_size(j.size_at(1500 * s)) is False)
    check("the later empty stretch (+0.7 kB) is empty",
          j.is_empty_size(j.size_at(2500 * s)) is True)
    check("by path too", j.is_empty_path(Path("f1500.png")) is False)
    check("no frame within 30 s → no size", j.size_at(5000 * s) is None)
    flat = sf_t.FrameSizeJudge(stamps, [125000 + (k % 9) * 50 for k in range(3000)],
                               paths)
    check("a flat day cannot be told", not flat.can_tell
          and flat.is_empty_size(126000) is None)

    rows = [{"_ns": k * s, "_dt": datetime(2026, 11, 5, 9, 0), "sbw4": "0.02"}
            for k in (5, 1500, 2500, 1700)]
    base = {"best_row": rows[0], "rows_in_tol": rows, "col": "sbw4",
            "target_csv": 0.0, "search_cols": ["sbw4"], "extra_cols": []}
    ranked = sf_t._ranked_candidates(base, size_of=lambda r: j.size_at(r["_ns"]))
    check("tied shots go biggest frame first",
          [r["_ns"] // s for r in ranked] == [5, 1500, 1700, 2500],
          [r["_ns"] // s for r in ranked])

    def find(row):
        return Path(f"f{row['_ns'] // s}.png"), Path("cam"), None
    px = []
    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, find, lambda r: None, lambda p: px.append(p) or True,
        sz_empty=j.is_empty_path)
    check("the size picks the beam frame, no pixel read",
          problem is None and row["_ns"] // s in (1500, 1700) and not px,
          (problem, px))
    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        ranked, find, lambda r: False, lambda p: True, sz_empty=j.is_empty_path)
    check("TotalPower, when it can tell, still goes first",
          problem is None and row is ranked[0], problem)


def test_rows_in_date_order():
    print("\nShot Finder: rows in date order")
    from datetime import date
    from PySide6.QtWidgets import QApplication, QTableWidget
    import sf_t
    _app = QApplication.instance() or QApplication([])
    table = QTableWidget(0, 1)
    results: list = []

    class _DR:
        def __init__(self, d):
            self.day = d
    for d in (5, 2, 9, 3, 5):
        dr = _DR(date(2026, 11, d))
        r = sf_t.ShotFinderWidget._row_slot(None, table, results, dr.day, dr)
        from PySide6.QtWidgets import QTableWidgetItem
        table.setItem(r, 0, QTableWidgetItem(str(d)))
    check("results sorted by date, one per day",
          [dr.day.day for dr in results] == [2, 3, 5, 9],
          [dr.day.day for dr in results])
    check("table rows follow the results",
          [table.item(i, 0).text() for i in range(table.rowCount())]
          == ["2", "3", "5", "9"])


def main():
    test_levels()
    test_judge()
    test_pixels()
    test_shot_finder_walk()
    test_wide_band_keeps_looking()
    test_file_size_judge()
    test_rows_in_date_order()
    if FAILED:
        print(f"\n{len(FAILED)} FAILED:")
        for f in FAILED:
            print(f"  - {f}")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
