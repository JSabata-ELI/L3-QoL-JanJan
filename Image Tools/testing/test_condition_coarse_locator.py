"""Image Finder PV-condition search, 03.11.2026: find the region first, then read.

1. **ONE THINNED REQUEST SAYS WHERE TO LOOK.** The archiver's per-minute minimum and
   maximum (`cpva.fetch_minmax`) tell which minutes CAN pass the condition; only
   those are read sample by sample. A match at 14:30 costs the thinned request and a
   read around 14:30 — not 07:00–14:30.
2. **A THINNED ANSWER THAT LIES IS NOT BELIEVED.** Flat (never changes) or stopping
   short of the window's end → the window is read the old way, hour slices from the
   start.
3. **A WINDOW THE ARCHIVER ANSWERS RAW IS USED AS IT IS** (an hour or less): one
   request, no second read.
4. **TWO PVs: ONLY WHERE BOTH CAN HOLD.** Each row's thinned picture narrows the
   windows; the reads go only where they overlap.
5. **"≈" (TARGET ± %):** the first shot inside the band; a day with none gets its
   CLOSEST shot, found by reading the nearest minutes first — and it says so.
6. **THE "≈" ROW** has a "± [1] %" box as wide as its number, and the condition
   carries the per cent.

Requests are counted, never seconds. Offscreen, no share and no archiver.

    python testing/test_condition_coarse_locator.py
"""
import sys
import types
from datetime import date, datetime
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []
DAY = date(2026, 9, 1)
A_CH = "TEST:SBW4LIKE"
B_CH = "TEST:PTM1LIKE"
ARCHIVE: dict = {}
RAW_REQ: list = []            # (channel, a, b) of every sample-by-sample read
MM_REQ: list = []             # (channel, a, b) of every thinned request
MODE = {"minmax": "honest"}   # honest | flat | short | raw | fail


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns_at(hour: int, minute: int = 0, sec: int = 0) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime(DAY.year, DAY.month, DAY.day, hour, minute, sec,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


MIN = 60_000_000_000


def fake_values(channel, a, b, **_k):
    RAW_REQ.append((channel, a, b))
    return [(t, v) for t, v in ARCHIVE.get(channel, []) if a <= t <= b]


def fake_minmax(channel, a, b, bins=0, **_k):
    """An honest per-minute level: each bin's min/max of the samples in it, a bin
    with none carrying the last value (what the real archiver does)."""
    MM_REQ.append((channel, a, b))
    mode = MODE["minmax"]
    if mode == "fail":
        raise B_CPVA.CpvaError("HTTP 500")
    data = ARCHIVE.get(channel, [])
    if mode == "raw":
        return "raw", [(t, v) for t, v in data if a <= t <= b]
    out = []
    last = None
    for t, v in data:
        if t < a:
            last = v
    t0 = a
    while t0 <= b:
        inside = [v for t, v in data if t0 <= t < t0 + MIN]
        if inside:
            out.append((t0, min(inside), max(inside)))
            last = inside[-1]
        elif last is not None:
            out.append((t0, last, last))
        t0 += MIN
    if mode == "flat":
        out = [(t, 10.0, 10.0) for t, _lo, _hi in out]
    elif mode == "short":
        out = [p for p in out if p[0] < a + (b - a) // 3]
    return "minmax", out


B_CPVA = None


def install(m):
    global B_CPVA
    B_CPVA = m.cpva
    m.cpva.fetch_values = fake_values
    m.cpva.fetch_minmax = fake_minmax
    m.cpva.peek_day = lambda *a, **k: None
    m.cpva.is_step_channel = lambda *a, **k: False
    m.cpva.classify_step_channel = lambda *a, **k: False
    m.cpva.value_at_or_before = (
        lambda ch, ts_ns, **kw: types.SimpleNamespace(ts_ns=None, value=None,
                                                      status="ok"))
    m._cam_totalpower_channel = lambda cam: None


def base(t) -> float:
    """10 J with a little noise, as a real energy reading has — a perfectly flat
    thinned piece is the archiver's tell of an invented level, and is not
    believed (13.11.2026: the pieces are short enough to be flat otherwise)."""
    return 10.0 + ((t // 5_000_000_000) % 3) * 0.01


def series(channel, start, end, every_s, value_at):
    t = start
    while t <= end:
        ARCHIVE.setdefault(channel, []).append((t, value_at(t)))
        t += every_s * 1_000_000_000


def reset():
    RAW_REQ.clear()
    MM_REQ.clear()


def find(w, m, cond, win=(7, 21), after_ns=0):
    windows = {DAY: [(ns_at(win[0]), ns_at(win[1]))]}
    tally: dict = {}
    res = w._find_condition_moment([DAY], [], cond, {}, after_ns=after_ns,
                                   windows_by_day=windows, tally=tally)
    return res, tally


def hm(t_ns):
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(t_ns / 1e9, tz=ZoneInfo("Europe/Prague")
                                  ).strftime("%H:%M:%S")


def check_single(m, w):
    print("\n=== one PV: the thinned picture says where to read ===")
    ARCHIVE.clear()
    # A shot every 5 s from 06:55, 10 J all day, one 16 J shot at 14:30:00.
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5,
           lambda t: 16.0 if t == ns_at(14, 30) else base(t))
    cond = {"channel": A_CH, "op": ">=", "value": 15.0, "scope": "days"}

    MODE["minmax"] = "honest"
    reset()
    res, tally = find(w, m, cond)
    check("finds the 16 J shot at 14:30:00",
          res.get("status") == "found" and hm(res["target_ns"]) == "14:30:00",
          repr(res.get("status")) + (f" {hm(res['target_ns'])}" if res.get("target_ns")
                                     else ""))
    # 13.11.2026: the thinned look comes in pieces from 07:00 — 2 h, 4 h, 8 h — so
    # 14:30 is in the third (13:00–21:00).
    check("three thinned pieces: 07–09, 09–13, 13–21",
          [(hm(a)[:5], hm(b)[:5]) for _c, a, b in MM_REQ]
          == [("07:00", "09:00"), ("09:00", "13:00"), ("13:00", "21:00")],
          repr([(hm(a), hm(b)) for _c, a, b in MM_REQ]))
    far = [r for r in RAW_REQ if r[1] < ns_at(14, 20) or r[2] > ns_at(14, 40)]
    check("every sample read is within 10 min of 14:30",
          RAW_REQ and not far, f"{len(RAW_REQ)} read(s), {len(far)} far away")
    check("the tally counts them", tally.get("requests") == len(MM_REQ) + len(RAW_REQ),
          repr(tally.get("requests")))

    print("\n=== the rough pass stops at the first piece holding a shot ===")
    ARCHIVE.clear()
    early = {ns_at(8, 10), ns_at(16)}
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5,
           lambda t: 16.0 if t in early else base(t))
    reset()
    res, _t = find(w, m, cond)
    check("finds 08:10:00, the first", res.get("status") == "found"
          and hm(res["target_ns"]) == "08:10:00")
    check("…from ONE thinned piece (07–09), nothing after 09:00 asked",
          len(MM_REQ) == 1 and all(b <= ns_at(9) + 1 for _c, _a, b in MM_REQ + RAW_REQ),
          f"{len(MM_REQ)} piece(s), {len(RAW_REQ)} read(s)")

    print("\n=== a candidate minute that holds no shot: on to the next piece ===")
    ARCHIVE.clear()
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5,
           lambda t: 16.0 if t == ns_at(11) else base(t))
    orig_mm = m.cpva.fetch_minmax

    def lying_first_piece(channel, a, b, bins=0, **k):
        kind, pts = orig_mm(channel, a, b, bins=bins, **k)
        if a == ns_at(7):               # a spike the raw samples do not have
            pts = [(t, lo, 20.0 if t == ns_at(8) else hi) for t, lo, hi in pts]
        return kind, pts
    m.cpva.fetch_minmax = lying_first_piece
    reset()
    res, _t = find(w, m, cond)
    m.cpva.fetch_minmax = orig_mm
    check("the false 08:00 candidate is read, then 09–13 finds 11:00",
          res.get("status") == "found" and hm(res["target_ns"]) == "11:00:00"
          and len(MM_REQ) == 2,
          f"{res.get('status')} {len(MM_REQ)} piece(s)")
    ARCHIVE.clear()
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5,
           lambda t: 16.0 if t == ns_at(14, 30) else base(t))

    MODE["minmax"] = "flat"
    reset()
    res, _t = find(w, m, cond)
    check("a flat thinned answer is not believed — the old walk still finds it",
          res.get("status") == "found" and hm(res["target_ns"]) == "14:30:00")
    check("…reading from 07:00 in hour slices",
          RAW_REQ and RAW_REQ[0][1] == ns_at(7) and RAW_REQ[0][2] == ns_at(8),
          repr([(hm(a), hm(b)) for _c, a, b in RAW_REQ[:2]]))

    MODE["minmax"] = "short"
    reset()
    res, _t = find(w, m, cond)
    check("a thinned answer stopping short is not believed either",
          res.get("status") == "found" and hm(res["target_ns"]) == "14:30:00"
          and RAW_REQ and RAW_REQ[0][1] == ns_at(7))

    MODE["minmax"] = "fail"
    reset()
    res, _t = find(w, m, cond)
    check("a failing thinned request falls back to the walk",
          res.get("status") == "found" and hm(res["target_ns"]) == "14:30:00")

    MODE["minmax"] = "honest"
    reset()
    res, _t = find(w, m, dict(cond, value=20.0))
    check("never above 20 → never met, from the thinned picture alone",
          res.get("status") == "never_met" and not RAW_REQ,
          f"{res.get('status')} {len(RAW_REQ)} read(s)")

    MODE["minmax"] = "raw"
    reset()
    res, _t = find(w, m, cond, win=(14, 15))
    check("an hour answered raw is used as it is: one request, no second read",
          res.get("status") == "found" and hm(res["target_ns"]) == "14:30:00"
          and len(MM_REQ) == 1 and not RAW_REQ, f"{len(MM_REQ)} + {len(RAW_REQ)}")

    MODE["minmax"] = "honest"
    reset()
    res, _t = find(w, m, cond, after_ns=ns_at(14, 30))
    check("after the 14:30 shot (all cameras blank) there is no next one",
          res.get("status") == "never_met")


def check_retry_reuse(m, w):
    print("\n=== every camera blank: the next try reuses what was read (11.12.2026) ===")
    ARCHIVE.clear()
    hi = {ns_at(8, 10), ns_at(8, 10, 40), ns_at(16)}
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5,
           lambda t: 16.0 if t in hi else base(t))
    cond = {"channel": A_CH, "op": ">=", "value": 15.0, "scope": "days"}
    windows = {DAY: [(ns_at(7), ns_at(21))]}
    MODE["minmax"] = "honest"
    tally: dict = {}                    # one day's tally, kept across its tries
    reset()
    res = w._find_condition_moment([DAY], [], cond, {}, windows_by_day=windows,
                                   tally=tally)
    check("first try: 08:10:00", res.get("status") == "found"
          and hm(res["target_ns"]) == "08:10:00")
    reset()
    res = w._find_condition_moment([DAY], [], cond, {}, after_ns=ns_at(8, 10, 20),
                                   windows_by_day=windows, tally=tally)
    check("second try: 08:10:40 ...", res.get("status") == "found"
          and hm(res["target_ns"]) == "08:10:40",
          hm(res["target_ns"]) if res.get("target_ns") else repr(res))
    check("... with no new request at all", not MM_REQ and not RAW_REQ,
          f"{len(MM_REQ)} overview(s), {len(RAW_REQ)} read(s)")
    reset()
    res = w._find_condition_moment([DAY], [], cond, {}, after_ns=ns_at(8, 10, 50),
                                   windows_by_day=windows, tally=tally)
    check("third try: 16:00", res.get("status") == "found"
          and hm(res["target_ns"]) == "16:00:00",
          hm(res["target_ns"]) if res.get("target_ns") else repr(res))
    check("... the 07–09 overview is not asked for again",
          MM_REQ and all(a > ns_at(9) - MIN for _c, a, _b in MM_REQ),
          repr([(hm(a), hm(b)) for _c, a, b in MM_REQ]))
    check("the tally says how much was reused", tally.get("reused", 0) >= 2,
          repr(tally.get("reused")))

    print("\n=== the day's time line in the Log ===")
    line = m._cond_day_time_line(DAY, 6.2, tally, 2.4, 1.9, 0.8, 12, 3)
    print("   ", line)
    check("names overviews, sample reads, the slowest request",
          "overview(s)" in line and "sample read(s)" in line and "slowest" in line)
    check("names what was reused", "answered from data already read" in line)
    check("splits images into finding and the empty-image check",
          "finding them 1.9 s" in line and "empty-image check 0.8 s" in line)
    check("counts the blank tries", "3 tries (2 × every camera blank)" in line)
    one = m._cond_day_time_line(DAY, 0.0, {}, 0.0, 0.0, 0.0, 1, 1)
    check("one try, no requests: no try count, no request breakdown",
          "tries" not in one and "slowest" not in one, one)


def check_near(m, w):
    print("\n=== '≈ 15 ± 1 %': first shot inside the band, else the closest ===")
    ARCHIVE.clear()
    vals = {ns_at(9): 15.4, ns_at(10): 14.0, ns_at(12): 15.1, ns_at(13): 15.05}
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5, lambda t: vals.get(t, base(t) - 5.0))
    cond = {"channel": A_CH, "op": "near", "value": 15.0, "pct": 1.0,
            "scope": "days"}
    reset()
    res, _t = find(w, m, cond)
    check("15.4 (2.7 %) is passed by, 15.1 at 12:00 is the first inside ± 1 %",
          res.get("status") == "found" and hm(res["target_ns"]) == "12:00:00"
          and not res.get("closest"),
          f"{hm(res['target_ns']) if res.get('target_ns') else res}")

    ARCHIVE.clear()
    vals = {ns_at(9): 15.4, ns_at(10): 14.0, ns_at(11): 16.0}
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5, lambda t: vals.get(t, base(t) - 5.0))
    reset()
    res, _t = find(w, m, cond)
    check("nothing inside ± 1 % → the closest, 15.4 at 09:00, marked closest",
          res.get("status") == "found" and hm(res["target_ns"]) == "09:00:00"
          and res.get("closest") is True and abs(res["value"] - 15.4) < 1e-9,
          f"{res.get('status')} {hm(res['target_ns']) if res.get('target_ns') else ''}"
          f" closest={res.get('closest')}")
    check("…from a handful of reads, nearest minutes first",
          len(RAW_REQ) <= 3, f"{len(RAW_REQ)} read(s)")

    MODE["minmax"] = "flat"
    reset()
    res, _t = find(w, m, cond)
    check("without a thinned picture the walk still gets the closest",
          res.get("status") == "found" and hm(res["target_ns"]) == "09:00:00"
          and res.get("closest") is True)
    MODE["minmax"] = "honest"

    check("the condition in words",
          w._cond_text(cond) == f"{A_CH} ≈ 15 ± 1 %", repr(w._cond_text(cond)))


def check_joint(m, w):
    print("\n=== two PVs: read only where both can hold ===")
    ARCHIVE.clear()
    # A ≥ 15 at 09:00 and 13:00; B (40 ms later, same shot) ≥ 5 only at 13:00.
    a_hi = {ns_at(9), ns_at(13)}
    series(A_CH, ns_at(6, 55), ns_at(21, 5), 5,
           lambda t: 16.0 if t in a_hi else base(t))
    series(B_CH, ns_at(6, 55) + 40_000_000, ns_at(21, 5), 5,
           lambda t: 6.0 if t - 40_000_000 == ns_at(13) else 1.0)
    rows = [{"channel": A_CH, "op": ">=", "value": 15.0},
            {"channel": B_CH, "op": ">=", "value": 5.0}]
    cond = dict(rows[0], rows=rows, scope="days")
    reset()
    res, _t = find(w, m, cond)
    check("both hold at 13:00 (not 09:00, where only A does)",
          res.get("status") == "found" and hm(res["target_ns"])[:5] == "13:00",
          f"{res.get('status')} {hm(res['target_ns']) if res.get('target_ns') else ''}")
    check("one thinned request per PV", len(MM_REQ) == 2, f"{len(MM_REQ)}")
    far = [r for r in RAW_REQ if r[1] < ns_at(12, 50) or r[2] > ns_at(13, 10)]
    check("every sample read is near 13:00",
          RAW_REQ and not far, f"{len(RAW_REQ)} read(s), {len(far)} far away")

    MODE["minmax"] = "fail"
    reset()
    res, _t = find(w, m, cond)
    check("no thinned picture: the slices still stop at 13:00",
          res.get("status") == "found" and hm(res["target_ns"])[:5] == "13:00")
    late = [r for r in RAW_REQ if r[1] > ns_at(15)]
    check("…and nothing after it is read", not late, f"{len(late)} late read(s)")
    MODE["minmax"] = "honest"

    print("\n=== two PVs with '≈': closest when no moment is inside every band ===")
    rows_n = [{"channel": A_CH, "op": "near", "value": 15.0, "pct": 1.0},
              {"channel": B_CH, "op": ">=", "value": 5.0}]
    m._fetch_window_samples = lambda ch, a, b: (
        [(t, v) for t, v in ARCHIVE.get(ch, []) if a <= t <= b], "ok", "")
    reset()
    res, _t = find(w, m, dict(rows_n[0], rows=rows_n, scope="days"))
    check("A ≈ 15 never inside ± 1 % where B holds → the closest such moment, 13:00",
          res.get("status") == "found" and hm(res["target_ns"])[:5] == "13:00"
          and res.get("closest") is True,
          f"{res.get('status')} {hm(res['target_ns']) if res.get('target_ns') else ''}"
          f" closest={res.get('closest')}")


def check_row(m):
    print("\n=== the '≈' row ===")
    from PySide6.QtCore import QDate
    t0 = m.cpva.day_bounds_ns(DAY.strftime("%Y-%m-%d"))[0]
    pts = [(t0 + i * MIN, 10.0) for i in range(24 * 60)]
    m.PVRegionSearchDialog._fetch_window = staticmethod(
        lambda channel, start_ns, end_ns: (
            [(t, v) for (t, v) in pts if start_ns <= t <= end_ns], "ok", ""))
    cam = ("C03-040-PTM11WNF-_-IMG", "PTM11WNF", Path("x"))
    dlg = m.PVRegionSearchDialog([cam], [QDate(DAY.year, DAY.month, DAY.day)])
    dlg.resize(1200, 800)
    dlg.show()                         # offscreen platform: laid out, nothing on screen
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    row = next(iter(dlg._cond_rows.values()))
    row["box"].setChecked(True)
    op = row["op"]
    check("≈ is offered", op.findData("near") >= 0)
    op.setCurrentIndex(op.findData("near"))
    QApplication.processEvents()
    pct = row["pct"]
    check("the ± % box shows for ≈", pct.isVisibleTo(dlg))
    check("…holding 1 by default", pct.text() == "1", repr(pct.text()))
    w1 = pct.width()
    fm = pct.fontMetrics()
    check("…as narrow as a 2-digit number", w1 <= fm.horizontalAdvance("88") + 20,
          f"{w1} px")
    pct.lineEdit().setText("12.5")
    QApplication.processEvents()
    check("…and wider for 12.5, never cutting it",
          pct.width() >= fm.horizontalAdvance("12.5") + 6 and pct.width() > w1,
          f"{pct.width()} px")
    pct.setValue(0.5)
    rows = dlg._cond_rows_on()
    check("the condition carries op and per cent",
          rows and rows[0]["op"] == "near" and abs(rows[0]["pct"] - 0.5) < 1e-9,
          repr(rows[:1]))
    cond = dlg.get_config()["condition"]
    check("…at the top level too", cond["op"] == "near" and abs(cond["pct"] - 0.5) < 1e-9)
    op.setCurrentIndex(op.findData(">="))
    QApplication.processEvents()
    check("the box hides again for ≥", not pct.isVisibleTo(dlg))
    dlg.deleteLater()


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    install(m)
    w = m.ImageFinderWidget()
    check_single(m, w)
    check_retry_reuse(m, w)
    check_near(m, w)
    check_joint(m, w)
    check_row(m)
    w.deleteLater()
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
