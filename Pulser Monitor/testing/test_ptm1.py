"""PTM1 as the reference for blinks (pm_ptm1), on made-up shots — no share, no archiver.

1. Naive Prague shot-log times → UTC, the autumn hour that comes twice included.
2. Dips: PTM1 against its ±6 neighbours at the same waveplate; another waveplate is never
   a neighbour.
3. Source per hour: the denser of shot log / archiver, never both in one hour.
4. Matching: the clock offset of each array is found (DA2 0.4 s), every blink gets its
   PTM1 drop, a weak pulser is "below what PTM1 shows", a blink with no shot is "no shot",
   and a dip no blink explains is listed — with the arrays that had no frame read there.
5. The archiver reader: waveplate carried forward from before the window.
6. The cache round-trip (and an open day is never taken from the cache).

    python testing/test_ptm1.py
"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402

import pm_ptm1 as P  # noqa: E402

NS = P.NS
failures = []


def check(label, cond, detail=""):
    line = f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(line.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not cond:
        failures.append(label)


def naive_ns(s: str) -> int:
    return int(np.datetime64(s, "ns").astype(np.int64))


def test_time_zone():
    print("time zone")
    # Summer: Prague = UTC+2.
    t = P.prague_naive_to_utc_ns(np.asarray([naive_ns("2026-08-04T12:00:00")]))
    check("summer 12:00 Prague = 10:00 UTC",
          int(t[0]) == naive_ns("2026-08-04T10:00:00"))
    t = P.prague_naive_to_utc_ns(np.asarray([naive_ns("2026-03-13T12:00:00")]))
    check("winter 12:00 Prague = 11:00 UTC", int(t[0]) == naive_ns("2026-03-13T11:00:00"))
    # 25 Oct 2026: 02:30 comes twice; the log is in real time order.
    seq = np.asarray([naive_ns(x) for x in ("2026-10-25T01:59:00", "2026-10-25T02:30:00",
                                            "2026-10-25T02:59:00", "2026-10-25T02:01:00",
                                            "2026-10-25T02:30:00", "2026-10-25T03:10:00")])
    u = P.prague_naive_to_utc_ns(seq)
    check("the twice-come hour: real time keeps going forward", bool(np.all(np.diff(u) > 0)),
          str(np.diff(u) / NS))
    check("first 02:30 is summer time, second is winter time",
          int(u[4] - u[1]) == 3600 * NS)


def make_shots(n=2000, step_s=5.0, wp_change=None, seed=1):
    rng = np.random.default_rng(seed)
    t0 = naive_ns("2026-08-04T08:00:00")
    ts = t0 + (np.arange(n) * step_s * NS).astype(np.int64)
    e = 50.0 * (1 + rng.normal(0, 0.002, n))
    wp = np.full(n, 100000.0)
    if wp_change is not None:
        wp[wp_change:] = 125000.0
        e[wp_change:] *= 1.3
    return P.Shots(ts, e, wp, np.full(n, P.SRC_ARCHIVER, np.int8))


def test_dips():
    print("dips")
    s = make_shots(wp_change=1000)
    s.e[500] *= 0.98                          # one pulser out: −2 %
    dev = P.deviation_pct(s)
    check("the −2 % shot is a dip", dev[500] < -1.5, f"{dev[500]:.2f}")
    check("clean shots are not", float(np.nanmax(np.abs(np.delete(dev, 500)))) < 1.0,
          f"{np.nanmax(np.abs(np.delete(dev, 500))):.2f}")
    check("the waveplate step (+30 %) is no dip and no peak", abs(dev[1000]) < 1.0
          and abs(dev[999]) < 1.0, f"{dev[999]:.2f} {dev[1000]:.2f}")
    s2 = make_shots(n=8)
    s2.ts[4:] += 3600 * NS                    # an hour's pause: 3 neighbours near, not 4
    d2 = P.deviation_pct(s2)
    check("no value without enough neighbours within 600 s", bool(np.isnan(d2).all()))


def test_pick_per_hour():
    print("source per hour")
    h = 3600 * NS
    t0 = naive_ns("2026-08-04T08:00:00")
    log_ts = [t0 + 10 * NS] + [t0 + h + i * NS for i in range(100)]
    log = P.Shots(np.asarray(log_ts, np.int64), np.ones(101), np.zeros(101),
                  np.full(101, P.SRC_LOG, np.int8))
    arc = P.Shots(np.asarray([t0 + i * NS for i in range(50)] + [t0 + h + 5 * NS], np.int64),
                  np.ones(51), np.zeros(51), np.full(51, P.SRC_ARCHIVER, np.int8))
    s = P.pick_per_hour(log, arc)
    hours = s.ts // h
    first = s.src[hours == hours.min()]
    second = s.src[hours == hours.max()]
    check("hour 1: the archiver (50 vs 1)", bool((first == P.SRC_ARCHIVER).all())
          and first.size == 50)
    check("hour 2: the shot log (100 vs 1)", bool((second == P.SRC_LOG).all())
          and second.size == 100)


def test_match():
    print("matching")
    s = make_shots(n=3000, step_s=5.0)
    s.ts = P.prague_naive_to_utc_ns(s.ts)
    off2 = int(0.4 * NS)                      # DA2's camera clock 0.4 s late
    blinks = {"PD1M1": [], "PD2M1": []}
    frames = {}
    for cam, off, idxs in (("PD1M1", int(0.05 * NS), range(100, 2900, 300)),
                           ("PD2M1", off2, range(175, 2900, 250))):
        for i in idxs:
            s.e[i] *= 0.98
            blinks[cam].append((int(s.ts[i]) + off, None, 1))
        frames[cam] = np.sort(s.ts + off)
    s.e[2950] *= 0.999                        # a weak pulser: −0.1 %
    blinks["PD1M1"].append((int(s.ts[2950]) + int(0.05 * NS), None, 1))
    blinks["PD1M1"].append((int(s.ts[-1]) + 3 * NS, None, 1))   # between shots: no shot
    s.e[2000] *= 0.97                         # a dip nobody explains …
    frames["PD2M1"] = frames["PD2M1"][np.abs(frames["PD2M1"] - (s.ts[2000] + off2))
                                      > 2 * NS]                  # … DA2 has no frame there
    m = P.match_day(s, blinks, frames)
    check("DA2's offset found (0.4 s)", abs(m.offsets_ns["PD2M1"] - off2) <= 0.1 * NS,
          f"{m.offsets_ns['PD2M1'] / NS:.2f} s")
    st1 = [m.checks[("PD1M1", k)] for k in range(len(blinks["PD1M1"]))]
    st2 = [m.checks[("PD2M1", k)] for k in range(len(blinks["PD2M1"]))]
    check("every real DA2 blink: a PTM1 dip", all(c.status == P.ST_DIP for c in st2),
          str([c.status for c in st2]))
    check("DA1 blinks: dips, ~ −2 %", all(c.status == P.ST_DIP and -2.6 < c.dev_pct < -1.4
                                          for c in st1[:-2]))
    check("the weak pulser: below what PTM1 shows", st1[-2].status == P.ST_WEAK,
          st1[-2].status)
    check("a blink with no shot on it: 'no shot'", st1[-1].status == P.ST_NO_SHOT,
          st1[-1].status)
    un = [u for u in m.unexplained if abs(u[0] - int(s.ts[2000])) < NS]
    check("the unexplained dip is listed", len(un) == 1, str(m.unexplained[:3]))
    check("… with DA2 named as having no frame there", un and un[0][3] == ["PD2M1"],
          str(un))
    check("texts", st2[0].text().startswith("PTM1 -") and "below" in st1[-2].text()
          and "no shot" in st1[-1].text())


def test_archiver():
    print("archiver reader")
    lo = naive_ns("2026-08-04T08:00:00")
    hi = lo + 3600 * NS

    def fetch(ch, spans):
        a, b = spans[0]
        if ch == P.PTM1_PV:
            return [(lo - NS, 1.0)] + [(lo + i * 5 * NS, 50.0) for i in range(720)] + \
                   [(hi + NS, 1.0)]
        check("waveplate read from a day before", a <= lo - 24 * 3600 * NS + NS)
        return [(lo - 7200 * NS, 100000.0), (lo + 1800 * NS, 125000.0)]

    s = P.shots_from_archiver(lo, hi, fetch)
    check("the samples just outside the window are dropped", len(s) == 720, str(len(s)))
    check("waveplate carried forward", s.wp[0] == 100000.0 and s.wp[-1] == 125000.0)

    def broken(ch, spans):
        raise RuntimeError("HTTP 500")
    s2 = P.shots_from_archiver(lo, hi, broken)
    check("archiver down: empty, with a note", len(s2) == 0 and "unavailable" in s2.notes[0])


def test_cache():
    print("cache")
    folder = Path(tempfile.mkdtemp(prefix="pm_ptm1_"))
    s = make_shots(n=50)
    P.save_cached(folder, "2026-08-04", s, log_folder=folder)
    got = P.load_cached(folder, "2026-08-04", log_folder=folder)
    check("a finished day comes back from the cache", got is not None and len(got) == 50
          and np.array_equal(got.ts, s.ts))
    today = datetime.now().strftime("%Y-%m-%d")
    P.save_cached(folder, today, s, log_folder=folder)
    check("today is never taken from the cache",
          P.load_cached(folder, today, log_folder=folder) is None)
    (folder / "2026-08-04.parquet").write_bytes(b"x")       # the shot log changed since
    check("a changed shot log is read again",
          P.load_cached(folder, "2026-08-04", log_folder=folder) is None)


def test_real_log():
    """The real shot log when the share is there (read only); skipped otherwise."""
    print("real shot log (read only)")
    if not P.SHOT_LOG_DIR.exists():
        print("  skipped: the share is not reachable")
        return
    s = P.shots_from_log("2026-08-04")
    if not len(s):
        print("  skipped: " + "; ".join(s.notes))
        return
    a, b = P.day_bounds("2026-08-04")
    check("4.8.: shots inside the Prague day", bool(((s.ts >= a) & (s.ts < b)).all()))
    check("4.8. is a 3.3 Hz day", P.is_fast(s))
    d = P.deviation_pct(s)
    check("most shots are within ±1 % of their neighbours",
          float(np.nanmean(np.abs(d) < 1.0)) > 0.9, f"{np.nanmean(np.abs(d) < 1.0):.2f}")


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    test_time_zone()
    test_dips()
    test_pick_per_hour()
    test_match()
    test_archiver()
    test_cache()
    test_real_log()
    print(f"\n{'ALL PASS' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    sys.exit(1 if failures else 0)
