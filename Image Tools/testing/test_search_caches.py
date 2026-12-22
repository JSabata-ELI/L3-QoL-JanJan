"""What a search asks the archiver and the share for a SECOND time: nothing.

Both finders slowed down after the empty-frame check (16.11.2026) was put in
front of every frame lookup. The check stays; these pins keep it cheap. Each
claim is counted, never timed:

  * **TotalPower once per (camera, past day, window).** `cpva.frame_judge`
    hands every lookup and both tools the same judge; the archiver is asked once.
    Today is not shared (still being written), and a judge whose read FAILED is
    rebuilt so the next search tries again.
  * **One archiver window once.** `_cpva_fetch_samples` remembers a window that
    closed over an hour ago; a recent window and a failure are asked again.
  * **Closed hours survive a new search.** `DayScanCache.forget(open_only=True)`
    drops only the hour still being written.
  * **The size judge lists the hours side by side**, in hour order, each once.
  * **No Salvation CSV after 19.08.2026**: the share is not asked about a file
    that is never written.

Runs offscreen, no share, no archiver:

    python testing/test_search_caches.py
"""
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def test_frame_judge(cpva):
    print("[1] TotalPower judge shared per past day")
    calls = []
    samples = [(i * 10**8, 1.0 if i % 2 else 50.0) for i in range(2000)]

    def fake_fetch(channel, lo, hi, **kw):
        calls.append((channel, lo, hi))
        return [p for p in samples if lo <= p[0] <= hi], channel

    first = lambda: 0                                   # noqa: E731
    real_fetch, real_tp = cpva.fetch_values_ex, cpva.totalpower_channel
    cpva.fetch_values_ex = fake_fetch
    cpva.totalpower_channel = lambda cam: "TEST:" + cam + ":TotalPower"
    cpva._JUDGE_MEMO.clear()
    try:
        span = (0, 200 * 10**9)
        a = cpva.frame_judge("CAM1", "2026-11-03", span_ns=span, first_frame=first)
        b = cpva.frame_judge("cam1", "2026-11-03", span_ns=span, first_frame=first)
        check("same object for the same past camera/day/window", a is b)
        a.is_empty(5 * 10**9)
        b.is_empty(7 * 10**9)
        cpva.frame_judge("CAM1", "2026-11-03", span_ns=span,
                         first_frame=first).is_empty(9 * 10**9)
        # 22.12.2026: the background once, then one small read per moment.
        check("background read once, then one read per moment", len(calls) == 4,
              f"{len(calls)}")

        c = cpva.frame_judge("CAM1", "2026-11-03", span_ns=(0, 100 * 10**9))
        check("a different window is its own judge", c is not a)

        today = datetime.now().strftime("%Y-%m-%d")
        t1 = cpva.frame_judge("CAM1", today, span_ns=span)
        t2 = cpva.frame_judge("CAM1", today, span_ns=span)
        check("today is never shared", t1 is not t2)

        def boom(*_a, **_k):
            raise TimeoutError("archiver down")
        cpva.fetch_values_ex = boom
        f1 = cpva.frame_judge("CAM2", "2026-11-04", span_ns=span, first_frame=first)
        f1.is_empty(5 * 10**9)
        cpva.fetch_values_ex = fake_fetch
        f2 = cpva.frame_judge("CAM2", "2026-11-04", span_ns=span, first_frame=first)
        check("a failed read is rebuilt, not kept", f2 is not f1, f1.why)
    finally:
        cpva.fetch_values_ex, cpva.totalpower_channel = real_fetch, real_tp
        cpva._JUDGE_MEMO.clear()


def test_fetch_memo(m, cpva):
    print("[2] archiver window remembered once closed")
    calls = []

    def fake_fetch(name, s, e, timeout=None):
        calls.append((name, s, e))
        return [{"time": s + 1, "value": 3.0}]

    real_fetch, real_order = cpva.fetch_samples, cpva.read_order
    cpva.fetch_samples = fake_fetch
    cpva.read_order = lambda ch: [ch]
    m._FETCH_MEMO.clear()
    try:
        old_s = int(datetime(2026, 11, 3, 8, tzinfo=timezone.utc).timestamp() * 1e9)
        old_e = old_s + 3600 * 10**9
        r1 = m._cpva_fetch_samples("TEST:PV", old_s, old_e)
        r2 = m._cpva_fetch_samples("TEST:PV", old_s, old_e)
        check("closed window fetched once", len(calls) == 1, f"{len(calls)}")
        check("same answer both times", r1 == r2 and len(r1) == 1)
        r2.append({"time": 0})
        r3 = m._cpva_fetch_samples("TEST:PV", old_s, old_e)
        check("a caller changing its copy does not change the memo", len(r3) == 1)

        now_e = int(time.time() * 1e9)
        now_s = now_e - 600 * 10**9
        m._cpva_fetch_samples("TEST:PV", now_s, now_e)
        m._cpva_fetch_samples("TEST:PV", now_s, now_e)
        check("a recent window is asked every time", len(calls) == 3, f"{len(calls)}")

        def boom(*_a, **_k):
            raise cpva.CpvaError("down")
        cpva.fetch_samples = boom
        bad_s = old_s + 7200 * 10**9
        try:
            m._cpva_fetch_samples("TEST:PV", bad_s, bad_s + 10**9)
        except cpva.CpvaError:
            pass
        cpva.fetch_samples = fake_fetch
        n = len(calls)
        m._cpva_fetch_samples("TEST:PV", bad_s, bad_s + 10**9)
        check("a failure is not remembered", len(calls) == n + 1)
    finally:
        cpva.fetch_samples, cpva.read_order = real_fetch, real_order
        m._FETCH_MEMO.clear()


def test_forget_open_only(sf):
    print("[3] closed hours kept across searches")
    c = sf.DayScanCache()
    c._put(c._hours, "closed-hour", {"a": 1}, True, c.HOUR_MAX)
    c._put(c._hours, "open-hour", {"b": 1}, False, c.HOUR_MAX)
    c._put(c._cams, "closed-cam", ((), ()), True, c.CAM_MAX)
    c._put(c._cams, "open-cam", ((), ()), False, c.CAM_MAX)
    c.forget(open_only=True)
    check("closed hour kept", "closed-hour" in c._hours)
    check("closed camera folder kept", "closed-cam" in c._cams)
    check("open hour dropped", "open-hour" not in c._hours)
    check("open camera folder dropped", "open-cam" not in c._cams)
    c.forget()
    check("full forget drops everything", not c._hours and not c._cams)


def test_size_judge_parallel(sf):
    print("[4] size judge lists hours side by side, in order")
    asked: "list[str]" = []
    live = [0]
    peak = [0]
    lk = threading.Lock()

    class _Fake:
        def cam_folder(self, hour_dir, cam, closed):
            with lk:
                asked.append(hour_dir.name)
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            time.sleep(0.05)
            with lk:
                live[0] -= 1
            return hour_dir

        def frames(self, folder, closed):
            h = int(folder.name)
            return [h * 10 + 1, h * 10 + 2], [f"{h}a", f"{h}b"]

        def frame_sizes(self, folder, closed):
            return [100, 5000]

    day_dir = Path("Z:/share/cpva-image-2026/2026/11/3")
    s = int(datetime(2026, 11, 3, 6, tzinfo=timezone.utc).timestamp() * 1e9)
    e = int(datetime(2026, 11, 3, 13, 30, tzinfo=timezone.utc).timestamp() * 1e9)
    t0 = time.perf_counter()
    judge = sf._day_size_judge("CAM1", day_dir, (s, e), _Fake())
    took = time.perf_counter() - t0
    check("every hour listed once", sorted(asked, key=int) == [str(h) for h in range(6, 14)],
          str(asked))
    check("hours listed together", peak[0] > 1 and took < 0.3,
          f"peak {peak[0]}, {took:.2f} s")
    check("a judge came back", judge is not None)
    if judge is not None:
        st = getattr(judge, "_ts", None) or getattr(judge, "stamps", None)
        if st is not None:
            check("frames joined in hour order", list(st) == sorted(st))


def test_salvation_skip(m):
    print("[5] no Salvation CSV after 19.08.2026")
    asked = []
    real_load = m._load_energy_csv
    m._load_energy_csv = lambda p: asked.append(p) or []

    class _H:
        pass
    h = _H()
    try:
        fn = m.ImageFinderWidget._energy_rows_for_day_cached
        fn(h, 2026, 11, 3)
        check("a December-era day does not touch the share", not asked)
        fn(h, 2026, 8, 19)
        check("the last Salvation day is still read", len(asked) == 1)
    finally:
        m._load_energy_csv = real_load


def main():
    m = load_finder()
    cpva = sys.modules["cpva_client"]
    sf = m._get_shot_finder_module()
    test_frame_judge(cpva)
    test_fetch_memo(m, cpva)
    test_forget_open_only(sf)
    test_size_judge_parallel(sf)
    test_salvation_skip(m)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
