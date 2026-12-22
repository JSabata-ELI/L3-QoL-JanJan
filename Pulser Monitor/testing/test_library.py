"""The data library (pm_library + the window's "Show from library").

1. pm_library on its own, in a temp folder: a result cut at Prague midnight; two partial
   scans of one day merged (neither thrown away); a re-scan replacing exactly the time it
   covered; what is missing of a window; the index rebuilt from the files; the archiver
   answers (full power, rate) merged by time; day states for the calendar.
2. The window (offscreen, nothing on screen, focus never taken): a synthetic scan saved
   into the library, then a FRESH window shows the same time window from the library —
   same frames, same stops and events as analysing the original frames.
3. The Time window calendar tints scanned days and the delegate finds each cell's date.

    python testing/test_library.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "library"
OUT.mkdir(parents=True, exist_ok=True)
LIB_DIR = Path(tempfile.mkdtemp(prefix="pm_library_test_"))
os.environ["PULSER_MONITOR_LIBRARY_DIR"] = str(LIB_DIR)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import pm_library as pl  # noqa: E402

failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


H = 3600 * pl.NS


def frames(ts, n_rois=3, val=0.5):
    ts = np.asarray(ts, np.int64)
    n = ts.size
    return dict(ts=ts, means=np.full((n, n_rois), val, np.float32),
                frame=np.full(n, 0.4, np.float32),
                contrasts=np.full((n, n_rois), val / 2, np.float32),
                has_c=np.ones(n, bool), paths=np.asarray([f"f{t}.png" for t in ts.tolist()]))


ROIS = [dict(name=f"P{i}", x=i * 10, y=0, w=8, h=8) for i in range(3)]


def unit():
    print("pm_library")
    folder = Path(tempfile.mkdtemp(prefix="pm_lib_unit_"))
    lib = pl.DayLibrary(folder, labels={"PD1M1": "DA1", "PD2M1": "DA2"})
    d0, d1 = pl.day_bounds("2026-10-14")
    # 22:00 on the 14th to 02:00 on the 15th, a frame a minute.
    lo, hi = d1 - 2 * H, d1 + 2 * H
    ts = np.arange(lo, hi, 60 * pl.NS)
    head = dict(active=[[lo, hi]], power={"PD1M1": dict(cam="PD1M1", full_spans=[[lo, hi]])},
                rates={"0.2 Hz": [[lo, d1]], "3.3 Hz": [[d1, hi]]})
    res = lib.save({"PD1M1": dict(frames=frames(ts), rois=ROIS)}, head, [[lo, hi]])
    check("result over midnight → two days", res["days"] == 2, str(res))
    a = lib.read_day("2026-10-14", "PD1M1")
    b = lib.read_day("2026-10-15", "PD1M1")
    check("each day holds only its own frames",
          a is not None and b is not None and a["frames"]["ts"].max() < d1
          and b["frames"]["ts"].min() >= d1
          and len(a["frames"]["ts"]) + len(b["frames"]["ts"]) == len(ts))
    check("file named by array label", (folder / "2026-10-14_DA1.npz").exists())
    # A second scan of the 15th, 02:00–04:00: added, the first two hours stay.
    ts2 = np.arange(d1 + 2 * H, d1 + 4 * H, 60 * pl.NS)
    lib.save({"PD1M1": dict(frames=frames(ts2), rois=ROIS)}, dict(active=[[d1 + 2 * H, d1 + 4 * H]]),
             [[d1 + 2 * H, d1 + 4 * H]])
    b = lib.read_day("2026-10-15", "PD1M1")
    check("two partial scans of a day both kept",
          len(b["frames"]["ts"]) == 240 and b["meta"]["covered"] == [[d1, d1 + 4 * H]],
          f"{len(b['frames']['ts'])} frames, covered {b['meta']['covered']}")
    # A re-scan of 01:00–03:00 with other values: replaces exactly that time.
    ts3 = np.arange(d1 + H, d1 + 3 * H, 60 * pl.NS)
    lib.save({"PD1M1": dict(frames=frames(ts3, val=0.9), rois=ROIS)}, {}, [[d1 + H, d1 + 3 * H]])
    b = lib.read_day("2026-10-15", "PD1M1")
    t, v = b["frames"]["ts"], b["frames"]["means"][:, 0]
    inside = (t >= d1 + H) & (t < d1 + 3 * H)
    check("re-scan replaces exactly the time it covered",
          len(t) == 240 and np.allclose(v[inside], 0.9) and np.allclose(v[~inside], 0.5)
          and len(np.unique(t)) == len(t))
    # Full power: the third scan read none → that time is no longer known.
    h = lib.read_head("2026-10-15")
    check("full power kept where read, dropped where re-scanned without it",
          h["power_cov"] == [[d1, d1 + H]], str(h.get("power_cov")))
    check("rate merged by time", h["rates"]["3.3 Hz"] == [[d1, d1 + H]], str(h.get("rates")))
    # What is missing.
    miss = lib.missing(["PD1M1"], lo, d1 + 5 * H)
    check("missing = the hour after the last scan", miss == [[d1 + 4 * H, d1 + 5 * H]], str(miss))
    miss2 = lib.missing(["PD1M1", "PD2M1"], lo, d1 + 4 * H)
    check("an array never scanned is missing all of it", miss2 == [[lo, d1 + 4 * H]], str(miss2))
    # A re-scan of 00:00–04:00 that could not read the 02:00 hour folder: what the earlier
    # scans read there stays, and that hour is not marked unreadable.
    ts4 = np.concatenate([np.arange(d1, d1 + 2 * H, 60 * pl.NS),
                          np.arange(d1 + 3 * H, d1 + 4 * H, 60 * pl.NS)])
    lib.save({"PD1M1": dict(frames=frames(ts4, val=0.7), rois=ROIS,
                            unreadable=[[d1 + 2 * H, d1 + 3 * H]])}, {}, [[d1, d1 + 4 * H]])
    b = lib.read_day("2026-10-15", "PD1M1")
    t, v = b["frames"]["ts"], b["frames"]["means"][:, 0]
    hole = (t >= d1 + 2 * H) & (t < d1 + 3 * H)
    check("unreadable hour keeps the earlier frames",
          len(t) == 240 and hole.sum() == 60 and np.allclose(v[hole], 0.9)
          and np.allclose(v[~hole], 0.7), f"{len(t)} frames, {hole.sum()} in the hole")
    check("...and is not marked unreadable", not b["meta"].get("unreadable"),
          str(b["meta"].get("unreadable")))
    # Unreadable where nothing was held before: marked, nothing invented.
    lib_u = pl.DayLibrary(Path(tempfile.mkdtemp(prefix="pm_lib_unread_")),
                          labels={"PD1M1": "DA1"})
    d2 = pl.day_bounds("2026-10-16")[0]
    lib_u.save({"PD1M1": dict(frames=frames(np.arange(d2, d2 + H, 60 * pl.NS)), rois=ROIS)},
               {}, [[d2, d2 + H]])
    lib_u.save({"PD1M1": dict(frames=frames(np.arange(d2, d2 + H, 60 * pl.NS), val=0.7),
                              rois=ROIS, unreadable=[[d2 + H, d2 + 2 * H]])}, {},
               [[d2, d2 + 2 * H]])
    c = lib_u.read_day("2026-10-16", "PD1M1")
    check("unreadable new time is marked", c["meta"].get("unreadable") == [[d2 + H, d2 + 2 * H]],
          str(c["meta"].get("unreadable")))
    check("...and the readable part is replaced", np.allclose(c["frames"]["means"][:, 0], 0.7))
    # Day states.
    st, txt = lib.day_state("2026-10-15", ["PD1M1"], 0, 24)
    check("part of a day → 'part'", st == "part" and "DA1 00:00–04:00" in txt, f"{st} {txt!r}")
    st2, _ = lib.day_state("2026-10-15", ["PD1M1"], 1, 3)
    # Held in full — but one frame a minute where the head says 3.3 Hz is a day read only
    # in part (since 3 Dec 2026 the calendar says so: "thin").
    check("a day holding the needed hours → held ('thin': one frame a minute at 3.3 Hz)",
          st2 == "thin", st2)
    st3, _ = lib.day_state("2026-10-16", ["PD1M1"], 0, 24)
    check("a day not scanned → 'none'", st3 == "none")
    # Range across the two days.
    rng = lib.load_range(["PD1M1"], lo + H, d1 + 3 * H)
    fr = rng["cams"]["PD1M1"]["frames"]
    check("range joins days, cut to the window",
          fr["ts"].min() >= lo + H and fr["ts"].max() < d1 + 3 * H
          and len(fr["ts"]) == 240 and np.all(np.diff(fr["ts"]) > 0), str(len(fr["ts"])))
    check("range: paths come back", fr["paths"][0].startswith("f"))
    check("frames_in about right", abs(lib.frames_in(["PD1M1"], lo + H, d1 + 3 * H) - 240) < 5,
          str(lib.frames_in(["PD1M1"], lo + H, d1 + 3 * H)))
    # Other pulser boxes: the day is replaced, with a note.
    rois2 = ROIS[:2]
    res = lib.save({"PD1M1": dict(frames=frames(ts3, n_rois=2), rois=rois2)}, {},
                   [[d1 + H, d1 + 3 * H]])
    check("other boxes → day replaced, noted", len(res["replaced"]) == 1
          and len(lib.read_day("2026-10-15", "PD1M1")["frames"]["ts"]) == 120)
    # Index rebuilt from the files.
    (folder / pl.INDEX_NAME).unlink()
    lib2 = pl.DayLibrary(folder, labels={"PD1M1": "DA1", "PD2M1": "DA2"})
    idx = lib2.index()
    check("index rebuilt from the files", set(idx) == {"2026-10-14", "2026-10-15"}
          and idx["2026-10-15"]["PD1M1"]["frames"] == 120, str(idx.get("2026-10-15")))
    check("summary", lib2.summary() == ("2026-10-14", "2026-10-15", 2), str(lib2.summary()))
    # Hours of a day across the DST change (25 Oct 2026, 25 h).
    a, b = pl.day_bounds("2026-10-25")
    check("DST day is 25 h", b - a == 25 * H)
    looked_at()
    thin_days()


def thin_days():
    """Days read only in part (the guided reading before 3 Dec 2026) are told apart from
    days read in full: by the `every` mark of a scan, else by frames held / frames
    expected (full power × rate from the head, or the frames' own spacing)."""
    print("thin days")
    folder = Path(tempfile.mkdtemp(prefix="pm_lib_thin_"))
    lib = pl.DayLibrary(folder, labels={"PD1M1": "DA1", "PD2M1": "DA2"})
    d0, _d1 = pl.day_bounds("2026-08-04")
    lo, hi = d0 + 8 * H, d0 + 10 * H                       # two hours at 3.3 Hz
    step = int(0.3 * pl.NS)
    every = np.arange(lo, hi, step)
    head = dict(active=[[lo, hi]], rates={"3.3 Hz": [[lo, hi]]},
                power={c: dict(cam=c, full_spans=[[lo, hi]]) for c in ("PD1M1", "PD2M1")})
    # DA1: an imported report holding a fifth of the frames (guided). DA2: all of them.
    lib.save({"PD1M1": dict(frames=frames(every[::5]), rois=ROIS),
              "PD2M1": dict(frames=frames(every), rois=ROIS)}, head, [[lo, hi]])
    c1 = lib.completeness("2026-08-04", "PD1M1")
    c2 = lib.completeness("2026-08-04", "PD2M1")
    check("a fifth of the frames → thin", c1 is not None and 0.15 < c1 < 0.25, str(c1))
    check("every frame held → not thin", c2 is not None and c2 > 0.95, str(c2))
    thin = lib.thin_days(["PD1M1", "PD2M1"], lo, hi)
    check("thin_days names DA1 only", [(d, c) for d, c, _r in thin]
          == [("2026-08-04", "PD1M1")], str(thin))
    st, txt = lib.day_state("2026-08-04", ["PD1M1", "PD2M1"], 8, 10)
    check("calendar: thin state and a hover line", st == "thin" and "scan again" in txt, st)
    # A scan since 3 Dec marks its time as read in full: no longer thin, even though the
    # same (sparse) frames were saved.
    lib.save({"PD1M1": dict(frames=frames(every[::5]), rois=ROIS, every=[[lo, hi]])},
             head, [[lo, hi]])
    check("marked as read in full → complete",
          lib.completeness("2026-08-04", "PD1M1") == 1.0)
    # ...but a fifth of the frames the diodes' running time asks for: the images are not
    # on the share (8 Dec 2026, 6 May 2026) — purple, not orange, nothing to scan again.
    g = lib.images_missing("2026-08-04", "PD1M1")
    check("read in full, few images → images missing", g is not None and g < 0.3, str(g))
    check("all images there → nothing missing",
          lib.images_missing("2026-08-04", "PD2M1") is None)
    st, txt = lib.day_state("2026-08-04", ["PD1M1", "PD2M1"], 8, 10)
    check("calendar: nodata state and a hover line",
          st == "nodata" and "images missing" in txt, f"{st} {txt!r}")
    check("not offered for scanning again",
          lib.thin_days(["PD1M1", "PD2M1"], lo, hi) == [])
    # Read in full only over the full-power time (old scan's night hours outside `every`).
    lib.save({"PD1M1": dict(frames=frames(every[::5]), rois=ROIS)}, head,
             [[d0, d0 + 7 * H]])
    lib.save({"PD1M1": dict(frames=frames(every[::5]), rois=ROIS, every=[[d0 + 7 * H,
                                                                          d0 + 21 * H]])},
             head, [[d0 + 7 * H, d0 + 21 * H]])
    check("full power inside the time read in full → complete",
          lib.completeness("2026-08-04", "PD1M1") == 1.0)
    st, _txt = lib.day_state("2026-08-04", ["PD1M1", "PD2M1"], 8, 10)
    check("...and nodata, not thin", st == "nodata", st)
    # An old import over the same time takes the mark away again (newer save wins).
    lib.save({"PD1M1": dict(frames=frames(every[::5]), rois=ROIS)}, head, [[lo, hi]])
    c1b = lib.completeness("2026-08-04", "PD1M1")
    check("an import over it → thin again", c1b is not None and c1b < 0.3, str(c1b))
    # No archiver answers saved: the frames' own spacing (0.2 Hz, every other frame).
    d0b, _ = pl.day_bounds("2026-03-13")
    slow = np.arange(d0b + 8 * H, d0b + 12 * H, 10 * pl.NS)
    lib.save({"PD1M1": dict(frames=frames(slow), rois=ROIS)}, {},
             [[d0b + 8 * H, d0b + 12 * H]])
    c3 = lib.completeness("2026-03-13", "PD1M1")
    check("no head: every other 5 s frame → about half", c3 is not None and 0.4 < c3 < 0.6,
          str(c3))
    # Index rebuilt from the files keeps the mark.
    (folder / pl.INDEX_NAME).unlink()
    lib2 = pl.DayLibrary(folder, labels={"PD1M1": "DA1", "PD2M1": "DA2"})
    check("index rebuilt: completeness the same",
          abs((lib2.completeness("2026-08-04", "PD2M1") or 0) - (c2 or 0)) < 1e-9)
    # The answer is kept in the index (8 Dec 2026: the calendar's first paint read every
    # day's files): a fresh library on the same folder answers without reading any file.
    lib2.completeness("2026-08-04", "PD1M1")
    lib2.flush_held()
    on_disk = json.loads((folder / pl.INDEX_NAME).read_text(encoding="utf-8"))
    check("answer written to the index",
          "held" in on_disk["days"]["2026-08-04"]["PD2M1"], str(on_disk["days"]["2026-08-04"]))
    lib3 = pl.DayLibrary(folder, labels={"PD1M1": "DA1", "PD2M1": "DA2"})

    def no_read(*_a, **_k):
        raise AssertionError("a day file was read")

    lib3.read_head = no_read
    lib3.read_day = no_read
    try:
        c2c = lib3.completeness("2026-08-04", "PD2M1")
        st3, _t = lib3.day_state("2026-08-04", ["PD1M1", "PD2M1"], 8, 10)
        ok = abs((c2c or 0) - (c2 or 0)) < 1e-9
    except AssertionError as exc:
        ok, st3 = False, str(exc)
    check("fresh library: calendar answers from the index, no file read", ok, str(st3))
    # A save drops the stored answer of every array of that day (the head changed).
    lib4 = pl.DayLibrary(folder, labels={"PD1M1": "DA1", "PD2M1": "DA2"})
    lib4.completeness("2026-08-04", "PD2M1")
    lib4.save({"PD1M1": dict(frames=frames(every), rois=ROIS)}, head, [[lo, hi]])
    check("save drops the stored answers of that day",
          "held" not in lib4.index()["2026-08-04"]["PD2M1"])
    check("...and they are worked out again", lib4.completeness("2026-08-04", "PD2M1")
          is not None)


def looked_at():
    """A scan that found no frame (a weekend): kept as looked at — not missing on the next
    Scan, never wiping what a day already holds (2 Dec 2026: the weekends 31.01.–01.02. and
    01.08.–02.08. were offered again after every 'Scan missing')."""
    print("looked at, no frames")
    lib = pl.DayLibrary(Path(tempfile.mkdtemp(prefix="pm_lib_empty_")),
                        labels={"PD1M1": "DA1"})
    sat, _e = pl.day_bounds("2026-01-31")
    _s, sun_end = pl.day_bounds("2026-02-01")
    lo, hi = sat + 7 * H, sun_end - 3 * H
    empty = dict(frames=pl.empty_frames(3), rois=ROIS)
    real_power = {"PD1M1": dict(cam="PD1M1", full_spans=[])}
    lib.save({"PD1M1": empty}, dict(active=[[lo, hi]], power=real_power), [[lo, hi]])
    check("empty weekend not missing any more", lib.missing(["PD1M1"], lo, hi) == [],
          str(lib.missing(["PD1M1"], lo, hi)))
    check("empty day file holds 0 frames",
          lib.index()["2026-01-31"]["PD1M1"]["frames"] == 0, str(lib.index().get("2026-01-31")))
    # A day with frames, then an empty re-scan of part of it: the frames stay.
    mon, _e = pl.day_bounds("2026-02-02")
    ts = np.arange(mon + 8 * H, mon + 10 * H, 60 * pl.NS)
    lib.save({"PD1M1": dict(frames=frames(ts), rois=ROIS)}, {}, [[mon + 8 * H, mon + 10 * H]])
    lib.save({"PD1M1": dict(frames=pl.empty_frames(2), rois=ROIS[:2])}, {},
             [[mon + 7 * H, mon + 12 * H]])
    d = lib.read_day("2026-02-02", "PD1M1")
    check("empty scan never wipes a day's frames or boxes",
          len(d["frames"]["ts"]) == 120 and len(d["meta"]["rois"]) == 3
          and d["meta"]["covered"] == [[mon + 7 * H, mon + 12 * H]],
          f"{len(d['frames']['ts'])} frames, covered {d['meta']['covered']}")
    # Unreadable hours of an empty scan stay missing (asked for again).
    tue, _e = pl.day_bounds("2026-02-03")
    lib.save({"PD1M1": dict(frames=pl.empty_frames(3), rois=ROIS,
                            unreadable=[[tue + 9 * H, tue + 10 * H]])}, {},
             [[tue + 7 * H, tue + 12 * H]])
    check("unreadable hour of an empty scan stays missing",
          lib.missing(["PD1M1"], tue + 7 * H, tue + 12 * H) == [[tue + 9 * H, tue + 10 * H]],
          str(lib.missing(["PD1M1"], tue + 7 * H, tue + 12 * H)))
    # A real scan later over an empty day: its frames are taken.
    ts2 = np.arange(sat + 9 * H, sat + 10 * H, 60 * pl.NS)
    res = lib.save({"PD1M1": dict(frames=frames(ts2), rois=ROIS)}, {},
                   [[sat + 9 * H, sat + 10 * H]])
    d = lib.read_day("2026-01-31", "PD1M1")
    check("real scan over an empty day: frames kept, looked-at time kept, no note",
          len(d["frames"]["ts"]) == 60 and not res["replaced"]
          and d["meta"]["covered"] == [[lo, pl.day_bounds("2026-01-31")[1]]],
          f"{len(d['frames']['ts'])} frames, {res['replaced']}, {d['meta']['covered']}")
    # A range across days with and without frames: the empty ones never skip the others.
    rng = lib.load_range(["PD1M1"], lo, mon + 12 * H)
    c = rng["cams"]["PD1M1"]
    check("range over empty days: frames of the others, nothing skipped",
          len(c["frames"]["ts"]) == 180 and not c["skipped"]
          and lib.missing(["PD1M1"], lo, hi) == [],
          f"{len(c['frames']['ts'])} frames, skipped {c['skipped']}")
    # Gated out entirely (no archiver answer): the day's full power stays known.
    wed, _e = pl.day_bounds("2026-02-04")
    p_head = dict(active=[[wed + 7 * H, wed + 9 * H]],
                  power={"PD1M1": dict(cam="PD1M1", full_spans=[[wed + 7 * H, wed + 9 * H]])},
                  rates={"3.3 Hz": [[wed + 7 * H, wed + 9 * H]]})
    lib.save({"PD1M1": dict(frames=frames(np.arange(wed + 7 * H, wed + 9 * H, 60 * pl.NS)),
                            rois=ROIS)}, p_head, [[wed + 7 * H, wed + 9 * H]])
    lib.save({"PD1M1": dict(frames=pl.empty_frames(3), rois=ROIS)},
             dict(active=[], looked_only=True), [[wed + 9 * H, wed + 21 * H]])
    h = lib.read_head("2026-02-04")
    check("looked-only head: power kept and the time counts as read",
          h["power_cov"] == [[wed + 7 * H, wed + 21 * H]]
          and h["power"]["PD1M1"]["full_spans"] == [[wed + 7 * H, wed + 9 * H]]
          and h["rates"]["3.3 Hz"] == [[wed + 7 * H, wed + 9 * H]]
          and "looked_only" not in h, str(h))
    rng = lib.load_range(["PD1M1"], wed, wed + 24 * H)
    check("range head over a looked-only time: full power known for all of it",
          not pl.subtract(rng["covered"], rng["head"].get("power_cov", [])),
          f"{rng['covered']} vs {rng['head'].get('power_cov')}")


def gui():
    print("window")
    import test_pulser as tp
    import main as pm
    from PySide6.QtCore import QDate, Qt
    from PySide6.QtWidgets import QAbstractItemView, QApplication, QMessageBox

    app = QApplication.instance() or QApplication([])
    msgs = []
    QMessageBox.information = staticmethod(lambda *a, **k: msgs.append(a[2]))
    QMessageBox.warning = staticmethod(lambda *a, **k: msgs.append(a[2]))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)

    rois = tp.load_rois()
    ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
    for r in rois:
        t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
        r.ref_brightness, r.ref_contrast = t, c
    rng = np.random.default_rng(5)
    samples = tp.build(rois, ref, [
        (20, "ok", None), (1, "dark", ["C4"]), (15, "ok", None), (6, "dark", ["C4"]),
        (20, "blank", None), (20, "ok", None)], rng)
    t0, t1 = samples[0].ts_ns, samples[-1].ts_ns + pm._NS_PER_S
    lib = pm._library()
    check("library on in the test (own folder)", lib.enabled and lib.folder == LIB_DIR)

    w = pm.PulserMonitorWidget()
    for k, chk in w._cam_checks.items():
        chk.setChecked(k == "PD1M1")
    w._gate_hours_chk.setChecked(False)
    params = w._analysis_params()
    w._results_by_camera = {"PD1M1": list(samples)}
    w._scan_rois = {"PD1M1": list(rois)}
    w._scan_params = params
    w._start_dt, w._end_dt = pm._ns_to_dt(t0), pm._ns_to_dt(t1)
    w._scan_start_dt, w._scan_end_dt = w._start_dt, w._end_dt
    w._tw_picked = True
    w._power_info, w._active_spans, w._excluded_spans = None, None, None
    w._rate_key, w._rate_table = None, {}
    w._analysis_by_camera = {"PD1M1": pm._analyse_leaving_tests(w._analysis_job("PD1M1"))}
    v0 = lib.version
    w._maybe_save_history()
    t_end = time.monotonic() + 60
    while lib.version == v0 and time.monotonic() < t_end:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()
    cov = lib.covered("PD1M1", t0 - pm._NS_PER_S, t1 + pm._NS_PER_S)
    check("scan saved into the library", lib.version > v0 and len(cov) == 1
          and abs(cov[0][0] - t0) < 1e6 and abs(cov[0][1] - t1) < 1e6, str(cov))
    check("Show from library enabled for the window", w._btn_lib.isEnabled())
    check("sidebar library line", "Library:" in w._lib_lbl.text() and "1 file" in w._lib_lbl.text(),
          w._lib_lbl.text())
    check("window text: all held",
          "holds all" in w._library_window_text(["PD1M1"], w._start_dt, w._end_dt))

    # A fresh window shows it from the library.
    w2 = pm.PulserMonitorWidget()
    for k, chk in w2._cam_checks.items():
        chk.setChecked(k == "PD1M1")
    w2._gate_hours_chk.setChecked(False)
    w2._start_dt, w2._end_dt = w._start_dt, w._end_dt
    w2._tw_picked = True
    w2._sync_time_buttons()
    w2._show_from_library()
    t_end = time.monotonic() + 120
    while (w2._report_busy or w2._scanning) and time.monotonic() < t_end:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()
    a2 = w2._analysis_by_camera.get("PD1M1")
    check("shown from the library", a2 is not None and w2._from_library, str(msgs[-1:]))
    if a2 is not None:
        got = w2._results_by_camera["PD1M1"]
        check("same frames back", len(got) == len(samples)
              and [s.ts_ns for s in got] == [s.ts_ns for s in samples])
        check("library frames are read on demand (only times kept in memory)",
              isinstance(got, pm._LibFrames) and got.ts.dtype == np.int64
              and isinstance(got[0].roi_means, np.ndarray)
              and got[0].roi_means.dtype == np.float32
              and (got[0].path is None or isinstance(got[0].path, str)))
        check("path of a frame from its day file",
              got.path_at(samples[3].ts_ns) == (str(samples[3].path)
                                                if samples[3].path else None),
              f"{got.path_at(samples[3].ts_ns)!r} vs {samples[3].path!r}")
        check("a copy of the list never reads every day (kept as it is)",
              pm._samples_of(got) is got)
        check("brightness back to float32 precision",
              max(abs(x - y) for s, q in zip(samples, got)
                  for x, y in zip(s.roi_means, q.roi_means)) < 1e-6)
        job = w2._analysis_job("PD1M1")
        job["sample_points"] = list(samples)
        exp = pm._analyse_leaving_tests(job)
        check("same stops as the original frames",
              [t.kind for t in a2.trips] == [t.kind for t in exp.trips],
              f"{[t.kind for t in a2.trips]} vs {[t.kind for t in exp.trips]}")
        check("same events as the original frames",
              [[e.kind for e in s.events] for s in a2.stats]
              == [[e.kind for e in s.events] for s in exp.stats])
        check("tabs filled", w2._result_cam_combo.count() >= 1)
    # Memory per frame shown from the library: 01.01.–30.11.2026 (4.3 million frames,
    # 40 boxes) once needed ≈3 KB a frame and ended in MemoryError on a 16 GB PC.
    import tracemalloc
    n_big, n_box = 100_000, 40
    big = dict(ts=np.arange(n_big, dtype=np.int64) * pm._NS_PER_S,
               means=np.full((n_big, n_box), 0.5, np.float32),
               frame=np.full(n_big, 0.4, np.float32),
               contrasts=np.full((n_big, n_box), 0.2, np.float32),
               has_c=np.ones(n_big, bool),
               paths=np.asarray([rf"\\share\cam\C03-027-PD4M1DF-_-IMG_-_{17951 + i:019d}.png"
                                 for i in range(n_big)]))
    tracemalloc.start()
    m0 = tracemalloc.get_traced_memory()[0]
    big_s = pm._samples_from_frames(big)
    per = (tracemalloc.get_traced_memory()[0] - m0) / n_big
    tracemalloc.stop()
    check("library frame costs under 1 KB in memory", per < 1000, f"{per:.0f} B a frame")
    del big_s, big
    # A result shown from the library is not saved into it again.
    v1 = lib.version
    w2._maybe_save_history(force=True)
    app.processEvents()
    check("library result not saved again", lib.version == v1)

    # "Scan missing" over two weekends with no frames: each piece is kept as looked at and
    # the chain goes on to show the whole window (2 Dec 2026: the second weekend was not
    # saved — both empty results had the same key — and the question came back).
    shown = []
    w._show_from_library = lambda: shown.append(True)
    for day in ("2026-01-31", "2026-08-01"):
        a0, _b0 = pl.day_bounds(day)
        p_lo, p_hi = a0 + 7 * H, a0 + 21 * H
        w._gap_chain = dict(window=(w._start_dt, w._end_dt), gaps=[], n=2)
        w._from_library = False
        w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(p_lo), pm._ns_to_dt(p_hi)
        w._results_by_camera = {"PD1M1": []}
        w._analysis_by_camera = {"PD1M1": None}
        w._unreadable_by_camera = {}
        w._picked_spans = []
        v0 = lib.version
        n_shown = len(shown)
        w._maybe_save_library()
        t_end = time.monotonic() + 30
        while len(shown) == n_shown and time.monotonic() < t_end:
            app.processEvents()
            time.sleep(0.02)
        check(f"empty piece {day}: kept as looked at, chain went on",
              lib.version > v0 and len(shown) == n_shown + 1
              and lib.missing(["PD1M1"], p_lo, p_hi) == [],
              f"version {v0}→{lib.version}, shown {len(shown)}, "
              f"missing {lib.missing(['PD1M1'], p_lo, p_hi)}")
    del w._show_from_library

    # A year shown: every page drawn ahead as well, the History included (operator, 2 Dec
    # 2026: everything ready once the result is shown, switching tabs without waiting).
    y0, _e = pl.day_bounds("2026-01-01")
    w._scan_start_dt, w._scan_end_dt = pm._ns_to_dt(y0), pm._ns_to_dt(y0 + 330 * 24 * H)
    w._results_by_camera = {"PD1M1": list(samples)}
    w._queue_prebuild()
    check("long window: every page drawn ahead, History too",
          len(w._prebuild) >= 4 and ("hist", None) in w._prebuild, str(w._prebuild))
    w._scan_start_dt, w._scan_end_dt = w._start_dt, w._end_dt
    w._queue_prebuild()
    check("short window: pages still drawn ahead", len(w._prebuild) > 0, str(len(w._prebuild)))
    w._prebuild = []

    # Calendar: the day is tinted, the delegate knows each cell's date.
    dlg = pm._TimeWindowDialog(
        w._start_dt, w._end_dt, None,
        day_state=lambda d: lib.day_state(d.toString("yyyy-MM-dd"), ["PD1M1"], 0, 24),
        describe=lambda s, e: w._library_window_text(["PD1M1"], s, e))
    view = dlg._cal_start.findChild(QAbstractItemView, "qt_calendar_calendarview")
    dele = view.itemDelegate()
    model = view.model()
    day = w._start_dt.date()
    found = None
    for r in range(1, model.rowCount()):
        for c in range(model.columnCount()):
            d = dele.date_at(model.index(r, c))
            if d == QDate(day.year, day.month, day.day):
                found = (r, c, model.index(r, c).data(Qt.ItemDataRole.DisplayRole))
    check("delegate finds the cell of the scanned day", found is not None and found[2] == day.day,
          str(found))
    st, _t = dele.state(QDate(day.year, day.month, day.day))
    check("scanned day tinted (part of the day)", st == "part", st)
    # The dialog picks whole hours: the scanned 7 minutes are part of the hour.
    check("window line says what is held and what is missing",
          "In the library: 6m" in dlg._lib_info.text() and "Missing: 24.06." in
          dlg._lib_info.text(), dlg._lib_info.text())
    # 1 June 2026 is a Monday: Qt shows the week before first.
    dlg._cal_start.setCurrentPage(2026, 6)
    d = dele.date_at(model.index(1, 1))     # column 0 = the week numbers
    check("month starting on Monday: first row is the week before",
          d == QDate(2026, 5, 25), d.toString("yyyy-MM-dd"))
    dlg.deleteLater()
    w.deleteLater()
    w2.deleteLater()


def history_model():
    """_HistModel on hand-made segments: range, alive shots, trend warning, stops."""
    print("history model")
    import main as pm
    from datetime import date, timedelta
    segs = []
    d0 = date(2026, 9, 1)
    for i in range(40):
        day = (d0 + timedelta(days=i)).isoformat()
        a, _b = pl.day_bounds(day)
        blinks = []
        # A3 blinks once every 4 days for 26 days, then 3 a day: "likely to go".
        if i < 26 and i % 4 == 0 or i >= 26:
            for k in range(1 if i < 26 else 3):
                blinks.append(["A3", a + (8 + k) * H, 0.5, False, ""])
        seg = dict(span=[a + 7 * H, a + 21 * H], op_s=36000.0, op_rr={}, shots=10000.0,
                   blinks=blinks, dead=[], stops={"pulser trip": 1},
                   stop_list=[[a + 10 * H, 600.0, "pulser trip", ["B2"], True, True]],
                   full_below=0.5)
        if i == 5:      # B1 dead half of day 5: 6000 shots alive that day
            seg["dead"] = [["B1", a + 15 * H, 0.3]]
            seg["alive_shots"] = {"B1": {"all": 6000.0}}
            seg["blinks"].append(["B1", a + 9 * H, 0.4, False, ""])
        segs.append((day, "PD1M1", seg))
    m = pm._HistModel(segs, None)
    rows = {r["name"]: r for r in m.ranking()}
    check("alive shots: dead half-day counted by its alive part",
          abs(m.alive_shots("PD1M1", "B1") - (39 * 10000 + 6000)) < 1e-6,
          str(m.alive_shots("PD1M1", "B1")))
    check("likely to go: A3 flagged", rows["A3"]["warn"], rows["A3"]["warn_txt"])
    check("B1 (dead now? no, dead once) not flagged", not rows["B1"]["warn"])
    check("stops per day from the saved counts", m.stops_per_day("PD1M1").get("2026-09-03") == 1)
    check("downtime by culprit", m.downtime_by_culprit()[0][:3] == ("PD1M1", "B2", 40),
          str(m.downtime_by_culprit()[:1]))
    check("full line from the saved days", m.full_line == 0.5)
    m2 = pm._HistModel(segs, None, day_from="2026-09-10", day_to="2026-09-19")
    check("range: only those days", m2.days[0] == "2026-09-10" and m2.days[-1] == "2026-09-19"
          and len(m2.days) == 10)


unit()
history_model()
gui()
print(f"\n{'ALL PASS' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
sys.exit(1 if failures else 0)
