"""A load decodes the archiver's samples once (8.12.2026).

The load worker decodes every chunk as it arrives (for the picture that fills
in while loading). At the end it used to decode the whole result a second time.
Now a signal the fetch reports as "exact" (its result is exactly the chunks it
handed over) is built by merging the rows already decoded.

What this pins: for every "exact" signal, merging the decoded chunks gives
EXACTLY what decoding the result gives — on a plain load, a sparse signal read
as archived, a day-cache reload, and next to a signal that was read again. And
a signal whose result was replaced (re-read, thinned after all) is NOT exact.

Headless, network faked, temporary cache folder.

Run:   python testing/test_load_decode_once.py
"""
import os
import pathlib
import sys
import tempfile
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
_HERE = pathlib.Path(__file__).resolve().parent
_APP = _HERE.parent
for p in (str(_APP), str(_HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import cpva_cache                               # noqa: E402
import cpva_core                                # noqa: E402
import main                                     # noqa: E402
import test_thinned_series_is_checked as T      # noqa: E402
import test_day_cache_and_tiles as D            # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def _load(channels, start, end, **kw):
    chunks = {}
    lock = threading.Lock()

    def on_chunk(ch, raw):
        rows = main._decode_samples(raw)
        if rows:
            with lock:
                chunks.setdefault(ch, []).append(rows)
    kw.setdefault("preflight", False)
    res, err, rep = cpva_core.cpva_fetch_many_adaptive(
        channels, start, end, count=2000, chunk_fn=on_chunk, **kw)
    return res, rep, chunks


def _same(res, rep, chunks, label):
    for ch in rep.exact:
        a = main._merge_rows(chunks.get(ch, []))
        b = main._decode_samples(res.get(ch, []))
        check(f"{label}: {ch} merged from chunks == decoded result",
              a == b, f"{len(a)} vs {len(b)} rows")


def test_plain_and_sparse():
    real = [(T.START + 10 * T.HOUR + i * int(3e9), 1000.0 + i) for i in range(400)]
    T._Fake({"MOTOR": T._Chan(real, level="real"),
             "METER": T._Chan(T._dense_raw(), level="real")}).install()
    res, rep, chunks = _load(["MOTOR", "METER"], T.START, T.END)
    check("plain load: both signals exact", set(rep.exact) == {"MOTOR", "METER"},
          str(rep.exact))
    _same(res, rep, chunks, "plain load")


def test_reread_is_not_exact():
    # The re-read itself is faked: SHORT's thinned series is judged suspect
    # and replaced by other samples, as _recheck_decimated does.
    T._Fake({"SHORT": T._Chan(T._dense_raw(), level="real"),
             "METER": T._Chan(T._dense_raw(), level="real")}).install()
    saved = cpva_core._decimated_is_suspect, cpva_core._recheck_decimated

    def recheck(suspects, out, gaps, boundaries, *a, **k):
        for ch, _why in suspects:
            out[ch] = [{"time": T.START + 5, "value": 42.0}]
        return [ch for ch, _w in suspects], 0
    orig_suspect = saved[0]

    def suspect_wrap(samples, a, b):
        # Flag the series that belongs to SHORT (identified by its list).
        return (True, "test") if samples and samples[0].get("_ch") == "SHORT" \
            else orig_suspect(samples, a, b)
    real_fetch = cpva_core.cpva_fetch_samples

    def tagged(channel, *a, **k):
        out = real_fetch(channel, *a, **k)
        if channel == "SHORT":
            for s in out:
                s["_ch"] = "SHORT"
        return out
    cpva_core.cpva_fetch_samples = tagged
    cpva_core._decimated_is_suspect = suspect_wrap
    cpva_core._recheck_decimated = recheck
    try:
        res, rep, chunks = _load(["SHORT", "METER"], T.START, T.END)
    finally:
        cpva_core._decimated_is_suspect, cpva_core._recheck_decimated = saved
        cpva_core.cpva_fetch_samples = real_fetch
    check("SHORT was read again", "SHORT" in rep.rechecked, str(rep.rechecked))
    check("and its merged chunks would now be wrong",
          main._merge_rows(chunks.get("SHORT", []))
          != main._decode_samples(res["SHORT"]))
    check("a re-read signal is not exact",
          set(rep.exact).isdisjoint(rep.rechecked),
          f"exact {rep.exact}, re-read {rep.rechecked}")
    check("its neighbour still is", "METER" in rep.exact, str(rep.exact))
    _same(res, rep, chunks, "re-read")


def test_thinned_after_all_is_not_exact():
    saved = cpva_core.VERIFY_MAX_SAMPLES
    cpva_core.VERIFY_MAX_SAMPLES = 50
    try:
        real = [(T.START + i * int(6e9), float(i % 3)) for i in range(4000)]
        T._Fake({"BIG": T._Chan(real, level="flat", level_value=1.0,
                                level_ends=T.START + T.HOUR)}).install()
        res, rep, chunks = _load(["BIG"], T.START, T.END)
        check("a signal thinned after all is not exact", "BIG" not in rep.exact,
              str(rep.exact))
    finally:
        cpva_core.VERIFY_MAX_SAMPLES = saved


def test_cache_reload():
    root = tempfile.mkdtemp(prefix="css_logger_decode_once_")
    names = ["L3-TEST:Energy"]
    start, end = D._midnight(4), D._midnight(0) + 10 * D.HOUR
    D._install(D._Fake())
    cache = cpva_cache.DayCache(root)
    res, rep, chunks = _load(names, start, end, cache=cache)
    _same(res, rep, chunks, "first load")
    deadline = time.time() + 10
    while time.time() < deadline and cache.stored < 4:    # written in the background
        time.sleep(0.05)
    D._install(D._Fake())
    cache2 = cpva_cache.DayCache(root)
    res, rep, chunks = _load(names, start, end, cache=cache2)
    check("reload: days came from the cache", rep.cached > 0, str(rep.cached))
    check("reload: signal exact", set(rep.exact) == set(names), str(rep.exact))
    _same(res, rep, chunks, "cache reload")


def main_() -> int:
    real = cpva_core.cpva_fetch_samples
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_") and callable(fn):
                fn()
    finally:
        cpva_core.cpva_fetch_samples = real
    print("all checks passed." if not FAILURES else f"{len(FAILURES)} FAILED")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main_())
