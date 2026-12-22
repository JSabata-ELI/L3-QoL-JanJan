"""The 8.12.2026 hardening round.

  * Spectra does not split its requests when the archiver cannot be reached
    (only "too many samples" / slow answers are split),
  * formulas: the checker refuses anything outside the formula language, and
    min(A, B, C) over columns leaves C untouched,
  * a long view code is found in the middle of a chat message,
  * two cache flushes at once keep both days,
  * a shared settings file that exists but cannot be read is never saved over.

Headless, no network, no window. Temporary files only.

Run:   python testing/test_hardening_0812.py      (or pytest)
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="css_logger_hardening_")
os.environ["CSS_LOGGER_SHARE_DIR"] = os.path.join(_TMP, "share")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import requests


# ── Spectra: no splitting on an unreachable archiver ─────────────────────────

def test_spectra_does_not_split_when_unreachable():
    import sp_t
    calls = []

    def refuse(ch, a, b):
        calls.append((a, b))
        raise requests.ConnectionError("refused")

    orig = sp_t._cpva_fetch
    sp_t._cpva_fetch = refuse
    try:
        try:
            sp_t._cpva_fetch_split("X:Y", 0, int(3600e9))
        except requests.ConnectionError:
            pass
        assert len(calls) == 1, f"{len(calls)} requests for one refused hour"

        calls.clear()

        def too_big(ch, a, b):
            calls.append((a, b))
            if b - a > int(900e9):
                resp = requests.Response()
                resp.status_code = 500
                raise requests.HTTPError("500", response=resp)
            return [{"time": a, "value": 1.0}]

        sp_t._cpva_fetch = too_big
        out = sp_t._cpva_fetch_split("X:Y", 0, int(3600e9))
        assert len(out) == 4 and len(calls) == 7, (len(out), len(calls))
    finally:
        sp_t._cpva_fetch = orig


def test_connect_timeout_is_not_splittable():
    import cpva_core
    assert not cpva_core._is_splittable_error(requests.ConnectTimeout("x"))
    assert cpva_core._is_splittable_error(requests.ReadTimeout("x"))


# ── formulas ─────────────────────────────────────────────────────────────────

def test_formula_checker():
    import cpv_eval
    ok = ["F+H", "A/(F+H)*100", "E/(0.749*A)*100", "min(A, B, C)",
          "A if A > 0 else B", "math.sqrt(A)", "abs(A-B)", "round(A, 2)",
          "A**2", "A**-0.5", "max(A, 0) + math.pi"]
    bad = ["__import__('os')", "A.__class__", "().__class__", "open('x')",
           "math.__dict__", "9**9**9", "A**B", "[A for A in B]", "lambda: 1",
           "'text'", "x", "math.load", "min(*A)", "round(A, ndigits=2)"]
    for e in ok:
        assert cpv_eval.problem(e) == "", (e, cpv_eval.problem(e))
    for e in bad:
        assert cpv_eval.problem(e) != "", e


def test_three_way_min_leaves_sources_alone():
    import cpv_eval
    code = cpv_eval.compile_formula("min(A, B, C)")
    a = np.array([1.0, 5.0, 3.0])
    b = np.array([2.0, 1.0, 9.0])
    c = np.array([3.0, 4.0, 0.5])
    c_before = c.copy()
    out = cpv_eval.eval_columns(code, {"A": a, "B": b, "C": c}, 3)
    assert np.allclose(out, [1.0, 1.0, 0.5]), out
    assert np.array_equal(c, c_before), "C was written into"
    code = cpv_eval.compile_formula("A if A > 2 else B")
    out = cpv_eval.eval_columns(code, {"A": a, "B": b}, 3)
    assert np.allclose(out, [2.0, 5.0, 3.0]), out


# ── view codes ───────────────────────────────────────────────────────────────

def test_long_view_code_mid_text():
    import view_code
    code = view_code.pack({"tab": {"pvs": ["A:B"]}, "format": 1})
    for text in (code, f"here you go: {code}", f"here you go: {code} thanks",
                 f"here:\n{code[:40]}\n{code[40:]}\nbye",
                 f"look {code.lower()[:5]}{code[5:]}"):
        found = view_code.find_code(text)
        assert view_code.unpack(found)["tab"]["pvs"] == ["A:B"], text
    assert view_code.find_code("see CSSL-7K4QX2 please") == "CSSL-7K4QX2"
    assert view_code.find_code("no code") == ""


# ── cache: two flushes at once ───────────────────────────────────────────────

def test_parallel_flush_keeps_both_days():
    import cpva_cache
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Prague")
    root = Path(_TMP) / "cache"
    cache = cpva_cache.DayCache(root=str(root))
    orig_read = cache._read_month_file

    def slow_read(path):
        r = orig_read(path)
        time.sleep(0.2)          # widen the read-merge-write window
        return r
    cache._read_month_file = slow_read
    now = int(time.time() * 1e9)
    day1 = int(time.mktime((2026, 1, 5, 0, 0, 0, 0, 0, -1)) * 1e9)
    day2 = int(time.mktime((2026, 1, 6, 0, 0, 0, 0, 0, -1)) * 1e9)
    span = 86_400 * 10**9

    def samples(lo):
        return [{"time": lo + i * 10**9, "value": float(i),
                 "metaData": {"units": ""}, "quality": "Original"} for i in range(5)]
    assert cache.put("X:Y", day1, day1 + span, samples(day1), None, "X:Y", tz, now)
    t1 = threading.Thread(target=cache.flush)
    t1.start()
    time.sleep(0.05)
    assert cache.put("X:Y", day2, day2 + span, samples(day2), None, "X:Y", tz, now)
    t2 = threading.Thread(target=cache.flush)
    t2.start()
    t1.join()
    t2.join()
    fresh = cpva_cache.DayCache(root=str(root))
    days = fresh._read_month_file(fresh._month_path("X:Y", "2026-01"))
    assert {"2026-01-05", "2026-01-06"} <= set(days), sorted(days)


# ── shared settings ──────────────────────────────────────────────────────────

def test_unreadable_shared_file_is_not_saved_over():
    import cpva_core
    path = Path(_TMP) / "presets.json"
    path.write_text('{"presets": [{"name": "keep me"', encoding="utf-8")  # cut off
    orig = cpva_core.PRESETS_FILE
    cpva_core.PRESETS_FILE = path
    try:
        assert cpva_core.load_presets() == []
        cpva_core.save_presets([{"name": "default only"}])
        assert "keep me" in path.read_text(encoding="utf-8"), "saved over a bad read"
        # Once it reads again, saving works — and leaves no temporary file.
        path.write_text('{"presets": []}', encoding="utf-8")
        assert cpva_core.load_presets() == []
        cpva_core.save_presets([{"name": "new"}])
        assert "new" in path.read_text(encoding="utf-8")
        assert not list(path.parent.glob("presets.json.*.tmp"))
    finally:
        cpva_core.PRESETS_FILE = orig


def test_old_notes_and_views_copied_into_shared():
    """Notes/views from the pre-10.12.2026 folders reach CSS Logger\\shared;
    a file already there is not overwritten and the old files stay."""
    import shared_store
    base = Path(_TMP) / "share_move"
    old = base / "CSS Logger"
    new = base / "CSS Logger" / "shared"
    (old / "notes").mkdir(parents=True, exist_ok=True)
    (old / "views").mkdir(parents=True, exist_ok=True)
    (old / "notes" / "n1.json").write_text('{"id": "n1"}', encoding="utf-8")
    (old / "notes" / "n2.json").write_text('{"id": "old n2"}', encoding="utf-8")
    (old / "views" / "CSSL-AAAAAA.json").write_text("{}", encoding="utf-8")
    (new / "notes").mkdir(parents=True, exist_ok=True)
    (new / "notes" / "n2.json").write_text('{"id": "new n2"}', encoding="utf-8")
    copied = shared_store._copy_old_folders(old, new)
    assert copied == 2, copied
    assert (new / "notes" / "n1.json").is_file()
    assert (new / "views" / "CSSL-AAAAAA.json").is_file()
    assert "new n2" in (new / "notes" / "n2.json").read_text(encoding="utf-8")
    assert (old / "notes" / "n1.json").is_file(), "old file must stay"
    assert shared_store._copy_old_folders(old, new) == 0   # nothing twice
    assert not list(new.rglob("*.tmp"))


def main() -> int:
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS  {name}")
            except Exception as exc:
                import traceback
                traceback.print_exc()
                print(f"FAIL  {name} — {exc}")
                failed += 1
    print("all checks passed." if not failed else f"{failed} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
