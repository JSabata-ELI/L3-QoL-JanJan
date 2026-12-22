"""Shot Finder speed fixes and its PV list (user, 10.12.2026).

  * A found frame's size comes from the folder listing already read, not from
    a second question to the share per row.
  * The condition loop's look-up builds each column's time list once.
  * A camera's TotalPower day is the first to leave the archiver cache, so it
    never pushes out the PV days a search has warmed.
  * The file-size judge (which lists every hour folder of a camera) runs only
    when TotalPower cannot tell.
  * The Image Slider's computed values ("Compressed SBW4", formulas) are not
    offered in the Shot Finder picker, and a saved one is dropped.

No share, no archiver, no window shown:

    python testing/test_shot_finder_speed_and_pv_list.py
"""
import inspect
import os
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from PySide6.QtWidgets import QApplication          # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

import cpva_client as cpva                           # noqa: E402
import sf_t                                          # noqa: E402

FAILED: list = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILED.append(f"{name} {detail}")


def test_known_size():
    print("\nFrame size from the folder listing")
    tmp = Path(tempfile.mkdtemp(prefix="sf_known_size_"))
    t0 = 1_765_000_000_000_000_000
    full = tmp / f"cam_{t0}.png"
    empty = tmp / f"cam_{t0 + 1_000_000_000}.png"
    full.write_bytes(b"x" * 1234)
    empty.write_bytes(b"")
    cache = sf_t.DayScanCache()
    check("unread folder → unknown", cache.known_size(full) is None)
    stamps, paths = cache.frames(tmp, closed=True)
    check("listing holds both frames", len(stamps) == 2, len(stamps))
    reads = cache.listings
    check("size of a listed frame", cache.known_size(full) == 1234,
          cache.known_size(full))
    check("empty frame reads 0", cache.known_size(empty) == 0)
    check("no extra folder read", cache.listings == reads)
    check("unlisted name → unknown",
          cache.known_size(tmp / f"cam_{t0 + 5}.png") is None)
    check("size 0 → 'image file is empty'",
          sf_t._image_problem(empty, size=0) == "image file is empty")
    ghost = tmp / "not_there.png"
    check("known size → share not asked (missing file still fine)",
          sf_t._image_problem(ghost, size=500) is None)
    check("unknown size → falls back to stat",
          (sf_t._image_problem(ghost) or "").startswith("image file unreadable"))


def test_col_stamps():
    print("\nCondition look-up builds each column's times once")
    rows = [{"_ns": i * 1000, "sbw4": str(i)} for i in range(100)]
    per_col = {"sbw4": rows}
    raw, st = sf_t._lookup_col_value(per_col, {}, "sbw4", 41_200, tol_s=1.0,
                                     allow_network=False)
    check("nearest sample found", (raw, st) == ("41", "ok"), (raw, st))
    first = sf_t._col_stamps(rows)
    check("same list served again", sf_t._col_stamps(rows) is first)
    rows.append({"_ns": 200_000, "sbw4": "x"})
    check("a list that grew is rebuilt", len(sf_t._col_stamps(rows)) == 101)
    raw, st = sf_t._lookup_col_value(per_col, {}, "sbw4", 199_900, tol_s=1.0,
                                     allow_network=False)
    check("look-up sees the new sample", (raw, st) == ("x", "ok"), (raw, st))


def test_cold_eviction():
    print("\nTotalPower days leave the cache first")
    saved = OrderedDict(cpva._day_cache)
    saved_cold = set(cpva._cold_keys)
    try:
        cpva._day_cache.clear()
        cpva._cold_keys.clear()
        ent = cpva._Entry([], [], 0.0, False, "", ())
        with cpva._day_cache_lock:
            cpva._day_cache[("TP", "d")] = ent
            cpva._cold_keys.add(("TP", "d"))
            for i in range(cpva._DAY_CACHE_MAX):
                cpva._day_cache[(f"PV{i}", "d")] = ent
            cpva._evict_over_cap()
        check("cold entry evicted", ("TP", "d") not in cpva._day_cache)
        check("oldest PV day kept", ("PV0", "d") in cpva._day_cache)
        check("cold set emptied", not cpva._cold_keys)
        with cpva._day_cache_lock:
            cpva._day_cache[("PVx", "d")] = ent
            cpva._evict_over_cap()
        check("no cold entry → oldest goes", ("PV0", "d") not in cpva._day_cache)
        # 22.12.2026: the judge reads single moments, never a day into the cache.
        check("FrameJudge never reads a whole day",
              "get_day" not in inspect.getsource(cpva.FrameJudge))
    finally:
        cpva._day_cache.clear()
        cpva._day_cache.update(saved)
        cpva._cold_keys.clear()
        cpva._cold_keys.update(saved_cold)


def test_size_judge_gated():
    print("\nFile-size judge only when TotalPower cannot tell")
    src = inspect.getsource(sf_t.ShotFinderWidget)
    i = src.find("_day_size_judge(cam")
    gate = src.rfind("if not judge.can_tell():", 0, i)
    check("size judge sits under the TotalPower gate",
          i > 0 and gate > 0 and i - gate < 200, (i, gate))


class _Stub:
    _name_for_col = staticmethod(sf_t.ShotFinderWidget._name_for_col)
    _is_slider_formula = staticmethod(sf_t.ShotFinderWidget._is_slider_formula)

    def __init__(self):
        self.logged = []

    def _log(self, msg):
        self.logged.append(msg)


def test_slider_formulas_dropped():
    print("\nShot Finder leaves out the Image Slider's computed values")
    sl = sf_t._get_slider_module()
    saved = list(sl.PV_DERIVED)
    try:
        sl.PV_DERIVED[:] = [{"name": "Ratio", "expr": "A/B", "unit": "",
                             "bindings": {}}]
        check("recipe is a Slider value",
              sf_t.ShotFinderWidget._is_slider_formula("Compressed SBW4"))
        check("formula is a Slider value",
              sf_t.ShotFinderWidget._is_slider_formula("Ratio"))
        check("SBW4 is not", not sf_t.ShotFinderWidget._is_slider_formula("SBW4"))
        st = _Stub()
        st._pv_registered = ["SBW4", "L3-SPFE-AOD03-002:Order2_RB",
                             "Compressed SBW4", "Ratio"]
        st._pv_cfg = [{"col": "sbw4"}, {"col": "Ratio"}]
        st._pv_hidden = {"Compressed SBW4", "SBW4"}
        sf_t.ShotFinderWidget._drop_slider_formulas(st)
        check("registered list cleaned",
              st._pv_registered == ["SBW4", "L3-SPFE-AOD03-002:Order2_RB"],
              st._pv_registered)
        check("rows cleaned", [c["col"] for c in st._pv_cfg] == ["sbw4"],
              st._pv_cfg)
        check("hidden cleaned", st._pv_hidden == {"SBW4"}, st._pv_hidden)
        check("logged once", len(st.logged) == 1
              and "Compressed SBW4" in st.logged[0], st.logged)

        dlg = sl.PvConfigDialog(["SBW4"], {}, [], {}, formulas=False,
                                show_limits=False, show_kind=False)
        check("picker offers no recipe",
              "Compressed SBW4" not in dlg._preset_boxes,
              list(dlg._preset_boxes))
        check("picker returns no formulas", dlg.derived_defs() == [])
        dlg.deleteLater()
        dlg2 = sl.PvConfigDialog(["SBW4"], {}, [], {})
        check("Slider picker still offers the recipe",
              "Compressed SBW4" in dlg2._preset_boxes)
        dlg2.deleteLater()
    finally:
        sl.PV_DERIVED[:] = saved


if __name__ == "__main__":
    test_known_size()
    test_col_stamps()
    test_cold_eviction()
    test_size_judge_gated()
    test_slider_formulas_dropped()
    print()
    if FAILED:
        print(f"FAILED {len(FAILED)}:")
        for f in FAILED:
            print("  " + f)
        sys.exit(1)
    print("ALL PASS")
