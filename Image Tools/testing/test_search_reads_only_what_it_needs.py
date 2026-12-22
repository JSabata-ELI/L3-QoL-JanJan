"""The searches read only what they need (user, 21.12.2026: "Image Finder must not
download data it does not need; one image, one condition, and it takes forever").

1. PV values of a few found images: a short slice round each image is read from the
   archiver, never the whole day; a value just before the image held in that slice
   is shown without a whole-day look-back.
2. `_image_beam_state` takes the peak from the PNG head (MaxValue) and does not
   read the whole file when that is there. (The searches' empty-frame check no
   longer trusts MaxValue alone — see test_totalpower_check.py.)
3. The condition search's image must be AT the moment: no walk out to a day each
   side when the camera has none there.

Runs offscreen, no share, no network:

    python testing/test_search_reads_only_what_it_needs.py
"""
import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def load_finder():
    B.load_slider()
    if "image_finder" in sys.modules:
        return sys.modules["image_finder"]
    argv, sys.argv = sys.argv, ["if_t.py"]
    try:
        spec = importlib.util.spec_from_file_location(
            "image_finder", str(B.HERE / "if_t.py"))
        m = importlib.util.module_from_spec(spec)
        sys.modules["image_finder"] = m
        spec.loader.exec_module(m)
        return m
    finally:
        sys.argv = argv


def ns_of(h, mi, s=0):
    return int(datetime(2026, 8, 17, h, mi, s, tzinfo=timezone.utc).timestamp() * 1e9)


def check_pv_slice(m):
    print("\n=== PV values of a few images: a slice round each, not the day ===")
    cpva = m.cpva
    asked = []
    lookbacks = []
    img_ns = ns_of(10, 0, 0)
    shot_ns = img_ns - 90 * 1_000_000_000       # the last shot 90 s before the image

    def fake_get_day(channel, date_key, **kw):
        asked.append(kw.get("span_ns"))
        return cpva.DayResult([(shot_ns, 12.5)], "ok", 0.0)

    def fake_lookback(*a, **k):
        lookbacks.append(a)
        return None

    real = (cpva.get_day, cpva.value_at_or_before)
    cpva.get_day, cpva.value_at_or_before = fake_get_day, fake_lookback
    try:
        w = m.ImageFinderWidget.__new__(m.ImageFinderWidget)
        w._energy_cache, w._energy_per_col_cache = {}, {}
        w._energy_selected_cols = ["SBW4"]
        w._pv_fetch_cols = lambda: ["SBW4"]
        w._log_safe = lambda *_a: None
        p = Path(f"C03-040-PFM13NF-_-IMG_-_{img_ns}.png")
        res = m.ImageFinderWidget._lookup_energy_for_files(w, [p])
        check("the archiver was asked for a slice, not the day",
              asked and all(s is not None for s in asked), str(asked))
        if asked and asked[0]:
            lo, hi = asked[0]
            check("the slice is minutes round the image",
                  lo == img_ns - m._PV_NARROW_BEFORE_NS
                  and hi == img_ns + m._PV_NARROW_AFTER_NS,
                  f"{(img_ns - lo) / 60e9:.0f} min before, "
                  f"{(hi - img_ns) / 60e9:.0f} min after")
        vals = m.ImageFinderWidget._pv_values_for_ns(
            w, img_ns, ["SBW4"], res[0][6], match=res[0][1], allow_network=True)
        check("the shot before it is the value",
              vals and vals[0][1] == "12.5" and vals[0][2] in ("ok", "held"),
              str(vals))
        check("no whole-day look-back was needed", not lookbacks, str(len(lookbacks)))

        print("\n=== many images of one day: the day, read once ===")
        asked.clear()
        many = [Path(f"C03-040-CAM{i}-_-IMG_-_{img_ns + i}.png")
                for i in range(m._PV_NARROW_MAX_FRAMES + 1)]
        w._get_energy_rows_for_dt = lambda dt: []
        m.ImageFinderWidget._lookup_energy_for_files(w, many)
        check("no slices for a full day of images", not asked, str(asked[:3]))
    finally:
        cpva.get_day, cpva.value_at_or_before = real


def check_png_head(m):
    print("\n=== the empty-image check reads the PNG head only ===")
    sl = m._get_slider_module()
    reads = []
    real_rb = sl._read_frame_bytes
    real_mv = m.img_scale.read_max_value
    sl._read_frame_bytes = lambda p: reads.append(p) or b""
    try:
        m.img_scale.read_max_value = lambda p: 2400.0
        check("a peak of 2400 counts: beam", m._image_beam_state(Path("a.png")) is True)
        m.img_scale.read_max_value = lambda p: 30.0
        check("a peak of 30 counts: empty", m._image_beam_state(Path("b.png")) is False)
        check("no file was read whole", not reads, str(reads))
        m.img_scale.read_max_value = lambda p: None
        m._image_beam_state(Path("c.png"))
        check("without MaxValue the file is read", len(reads) == 1, str(reads))
    finally:
        sl._read_frame_bytes = real_rb
        m.img_scale.read_max_value = real_mv


def check_at_the_moment(m):
    print("\n=== the condition search's image is AT the moment ===")
    sf = m._get_shot_finder_module()
    seen = {}
    far = []
    real_find, real_far = sf._find_image_in_day, m._nearest_frame_any_distance

    def fake_find(*a, **kw):
        seen["tol"] = kw.get("tol_ns")
        return None, None

    def fake_far(*a, **kw):
        far.append(a)
        return None, None

    sf._find_image_in_day, m._nearest_frame_any_distance = fake_find, fake_far
    try:
        res = m._resolve_moment_one(ns_of(10, 0), "PFM13NF", scan_cache=object(),
                                    max_off_ns=m._COND_FRAME_MAX_OFF_NS)
        check("looked for within the limit", seen.get("tol") == m._COND_FRAME_MAX_OFF_NS,
              str(seen))
        check("no walk out to a day each side", not far, str(len(far)))
        check("and it says so", "within 5 min" in res.get("note", ""), res.get("note"))
        far.clear()
        m._resolve_moment_one(ns_of(10, 0), "PFM13NF", scan_cache=object())
        check("without a limit (plain search) the far walk still runs", len(far) == 1)
    finally:
        sf._find_image_in_day, m._nearest_frame_any_distance = real_find, real_far


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    check_pv_slice(m)
    check_png_head(m)
    check_at_the_moment(m)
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
