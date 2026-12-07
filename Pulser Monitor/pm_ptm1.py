"""PTM1 — the laser's output energy per shot — as a reference for Pulser Monitor's blinks.

One pulser going out takes about 2 % off PTM1 (−1 … −6.5 %; measured 3 Dec 2026 on 160
days against the shot log: 98 % of the blinks a logged shot fell on dipped PTM1 by more
than 1 %, and no blink was found false). So for every blink the program can say how much
PTM1 dropped on the shot(s) it fell on, and list the PTM1 dips no pulser explains.

Two sources, never mixed within an hour (each has its own clock and its own gaps):
  * the shot log  Z:\\PythonWorkspace\\data\\shots\\YYYY-MM-DD.parquet — one row per
    logged shot (Timestamp in naive Prague time, waveplate, ptm1); most days only one shot
    per ~15 s, every shot only on some 3.3 Hz days;
  * the archiver  HAPLS-ENER_IN_PTM1_LT7_DIAG2:Energy (+ the waveplate
    L3-PFWP6-MTR03-1:RawPos, archived only when it moves) — about every shot at 0.2 Hz,
    often thinned to one per 1–5 s at 3.3 Hz.
Each hour takes whichever source holds more shots there.

A dip: PTM1 below the median of its ±6 nearest shots at the same waveplate (within
600 s, the shot itself left out, at least 4 of them) by more than 1 %.

The camera clocks and the shot clock differ a little, per array (DA2 ≈ 0.4 s, the others
≈ 0.05 s) and on 3.3 Hz days per day too, so the offset is fitted per array and day: the
shift that puts the most dips and the fewest clean shots on dark frames. With too few
blinks the measured defaults are used.

Nothing here knows Qt or the program's classes; files hold only numbers and JSON.
pyarrow is needed for the shot log only — without it the archiver alone is used.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Prague")
except Exception:          # no tz database: times taken as UTC (off by an hour or two)
    TZ = timezone.utc

NS = 1_000_000_000
PTM1_PV = "HAPLS-ENER_IN_PTM1_LT7_DIAG2:Energy"
WAVEPLATE_PV = "L3-PFWP6-MTR03-1:RawPos"
SHOT_LOG_DIR = Path(os.environ.get("PULSER_MONITOR_SHOT_LOG_DIR")
                    or r"Z:\PythonWorkspace\data\shots")
CACHE_VERSION = 1

DIP_PCT = -1.0             # PTM1 this far below its neighbours = a dip
NEIGH = 6                  # neighbours each side for the expected value
MAX_GAP_S = 600            # … within this time of the shot
MIN_NEIGH = 4              # … at least this many
FAST_STEP_S = 1.0          # median shot spacing below this = a 3.3 Hz day
TOL_FAST_S = 0.15          # a shot falls on a dark frame within this (3.3 Hz) …
TOL_SLOW_S = 0.6           # … or this (0.2 Hz, the frame comes ~0.5 s after the shot)
OFFSET_RANGE_S = 1.5       # the clock offset is looked for in ±this
OFFSET_STEP_S = 0.05
MIN_BLINKS_FOR_FIT = 3     # fewer blinks than this (slow day): the default offset
DEFAULT_OFFSET_S = {"PD2M1": 0.42}
DEFAULT_OFFSET_OTHER_S = 0.07

SRC_LOG, SRC_ARCHIVER = 0, 1
SRC_NAME = {SRC_LOG: "shot log", SRC_ARCHIVER: "archiver"}

# What a blink's PTM1 check can say.
ST_DIP = "dip"              # a shot on the dark frame dipped ≥ 1 %
ST_WEAK = "below"           # shot(s) on it, none dipped 1 % — below what PTM1 can see
ST_NO_SHOT = "no shot"      # no PTM1 value on that shot (not logged / not archived)
ST_UNKNOWN = "n/a"          # no PTM1 data at all for that time


# ── shots ────────────────────────────────────────────────────────────────────────────────

@dataclass
class Shots:
    """PTM1 per shot, time-sorted. ts: true UTC ns · e: PTM1 · wp: waveplate · src."""
    ts: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))
    e: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float64))
    wp: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float64))
    src: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int8))
    notes: list = field(default_factory=list)

    def __len__(self) -> int:
        return int(self.ts.size)

    def take(self, m) -> "Shots":
        return Shots(self.ts[m], self.e[m], self.wp[m], self.src[m], list(self.notes))

    @staticmethod
    def join(parts: list) -> "Shots":
        notes = [n for p in parts if p is not None for n in p.notes]
        parts = [p for p in parts if p is not None and len(p)]
        if not parts:
            return Shots(notes=notes)
        s = Shots(np.concatenate([p.ts for p in parts]),
                  np.concatenate([p.e for p in parts]),
                  np.concatenate([p.wp for p in parts]),
                  np.concatenate([p.src for p in parts]),
                  [n for p in parts for n in p.notes])
        return s.take(np.argsort(s.ts, kind="stable"))


def day_bounds(day: str) -> tuple:
    d = datetime.strptime(day, "%Y-%m-%d")
    a = datetime(d.year, d.month, d.day, tzinfo=TZ)
    n = d + timedelta(days=1)
    b = datetime(n.year, n.month, n.day, tzinfo=TZ)
    return int(round(a.timestamp())) * NS, int(round(b.timestamp())) * NS


def days_between(lo: int, hi: int) -> list:
    if hi <= lo:
        return []
    d = datetime.fromtimestamp(lo / NS, tz=TZ).date()
    last = datetime.fromtimestamp((hi - 1) / NS, tz=TZ).date()
    out = []
    while d <= last:
        out.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return out


def prague_naive_to_utc_ns(naive_ns: np.ndarray) -> np.ndarray:
    """Naive Prague wall-clock times (ns, in logging order) → true UTC ns.

    The offset is looked up once per wall-clock hour. On the autumn change the hour
    02:00–03:00 comes twice; the log is in real time order, so from the first step
    backwards in wall-clock time on, that hour is the second (winter) one."""
    t = np.asarray(naive_ns, dtype=np.int64)
    if t.size == 0 or TZ is timezone.utc:
        return t.copy()
    hours = t // (3600 * NS)
    out = np.empty_like(t)
    back = np.nonzero(np.diff(t) < -30 * 60 * NS)[0]
    first_back = int(back[0]) + 1 if back.size else t.size
    for h in np.unique(hours):
        dt = datetime(1970, 1, 1) + timedelta(hours=int(h))
        m = hours == h
        for fold, sel in ((0, m & (np.arange(t.size) < first_back)),
                          (1, m & (np.arange(t.size) >= first_back))):
            if not sel.any():
                continue
            off = dt.replace(tzinfo=TZ, fold=fold).utcoffset() or timedelta(0)
            out[sel] = t[sel] - int(off.total_seconds()) * NS
    return out


def shots_from_log(day: str, folder: "Path | None" = None) -> Shots:
    """One day of the shot log. An empty result carries a note saying why."""
    p = Path(folder or SHOT_LOG_DIR) / f"{day}.parquet"
    try:
        import pyarrow.parquet as pq
    except Exception:
        return Shots(notes=["shot log: pyarrow is not available — archiver only"])
    try:
        schema = pq.read_schema(p)
    except FileNotFoundError:
        return Shots(notes=[f"shot log: no file for {day}"])
    except Exception as exc:
        return Shots(notes=[f"shot log {day}: unreadable ({exc})"])
    names = set(schema.names)
    if "ptm1" not in names or "Timestamp" not in names:
        return Shots(notes=[f"shot log {day}: no ptm1 column"])
    cols = ["Timestamp", "ptm1"] + (["waveplate"] if "waveplate" in names else [])
    try:
        tab = pq.read_table(p, columns=cols)
    except Exception as exc:
        return Shots(notes=[f"shot log {day}: unreadable ({exc})"])
    ts = tab.column("Timestamp").to_numpy().astype("datetime64[ns]").astype(np.int64)
    e = np.asarray(tab.column("ptm1").to_numpy(zero_copy_only=False), dtype=np.float64)
    wp = (np.asarray(tab.column("waveplate").to_numpy(zero_copy_only=False), np.float64)
          if "waveplate" in cols else np.zeros(ts.size))
    ts = prague_naive_to_utc_ns(ts)
    ok = np.isfinite(e) & np.isfinite(wp)
    s = Shots(ts[ok], e[ok], wp[ok], np.full(int(ok.sum()), SRC_LOG, np.int8))
    return s.take(np.argsort(s.ts, kind="stable"))


def shots_from_archiver(lo: int, hi: int, fetch) -> Shots:
    """PTM1 and the waveplate from the archiver. `fetch(channel, spans) -> [(ts_ns, v)]`
    is the program's archiver reader (raw values — never a thinned read). The waveplate
    is archived only when it moves: read from a day earlier and carried forward."""
    try:
        e = fetch(PTM1_PV, [(int(lo), int(hi))])
    except Exception as exc:
        return Shots(notes=[f"archiver: {PTM1_PV} unavailable ({exc})"])
    e = [(int(t), float(v)) for t, v in e if lo <= t < hi]
    if not e:
        return Shots(notes=[f"archiver: no {PTM1_PV} samples"])
    ts = np.asarray([t for t, _ in e], np.int64)
    ev = np.asarray([v for _, v in e], np.float64)
    notes = []
    try:
        w = fetch(WAVEPLATE_PV, [(int(lo) - 24 * 3600 * NS, int(hi))])
    except Exception as exc:
        w = []
        notes.append(f"archiver: waveplate unavailable ({exc}) — all shots taken as one "
                     f"waveplate position")
    if w:
        wt = np.asarray([int(t) for t, _ in w], np.int64)
        wv = np.asarray([float(v) for _, v in w], np.float64)
        o = np.argsort(wt, kind="stable")
        wt, wv = wt[o], wv[o]
        k = np.searchsorted(wt, ts, side="right") - 1
        wp = np.where(k >= 0, wv[np.maximum(k, 0)], np.nan)
    else:
        wp = np.zeros(ts.size)
    ok = np.isfinite(ev) & np.isfinite(wp) & (ev > 0)
    s = Shots(ts[ok], ev[ok], np.round(wp[ok], 0), np.full(int(ok.sum()), SRC_ARCHIVER,
                                                         np.int8), notes)
    return s.take(np.argsort(s.ts, kind="stable"))


# PTM1 below this share of the day's median is no shot through the amplifier at all (the
# archiver keeps writing ~ −1.7 J of detector offset while nothing is fired, 3 Dec 2026).
IDLE_SHARE = 0.2


def _drop_idle(s: Shots) -> Shots:
    """The shots that were real shots: PTM1 above IDLE_SHARE of the median of the
    positive values. Counting the idle readings would decide the per-hour source wrongly
    and give dips no laser shot made."""
    if not len(s):
        return s
    pos = s.e[s.e > 0]
    if not pos.size:
        return s.take(np.zeros(len(s), bool))
    return s.take(s.e > IDLE_SHARE * float(np.median(pos)))


def pick_per_hour(log: Shots, arch: Shots) -> Shots:
    """Each UTC hour from the source that holds more shots there — never both."""
    if not len(log):
        return Shots.join([arch]) if len(arch) else Shots(notes=log.notes + arch.notes)
    if not len(arch):
        return Shots.join([log])
    h_log = log.ts // (3600 * NS)
    h_arc = arch.ts // (3600 * NS)
    keep_log = np.zeros(len(log), bool)
    keep_arc = np.zeros(len(arch), bool)
    for h in np.union1d(h_log, h_arc):
        ml, ma = h_log == h, h_arc == h
        if int(ml.sum()) >= int(ma.sum()):
            keep_log |= ml
        else:
            keep_arc |= ma
    out = Shots.join([log.take(keep_log), arch.take(keep_arc)])
    out.notes = log.notes + arch.notes
    return out


# ── dips ─────────────────────────────────────────────────────────────────────────────────

def deviation_pct(s: Shots) -> np.ndarray:
    """Per shot: (PTM1 / median of its ±NEIGH nearest shots at the same waveplate within
    MAX_GAP_S, the shot itself left out) − 1, in %. NaN without MIN_NEIGH neighbours."""
    n = len(s)
    out = np.full(n, np.nan)
    if n == 0:
        return out
    offs = np.r_[-NEIGH:0, 1:NEIGH + 1]
    for w in np.unique(s.wp):
        idx = np.nonzero(s.wp == w)[0]
        m = idx.size
        if m <= MIN_NEIGH:
            continue
        tt, ee = s.ts[idx], s.e[idx]
        j = np.arange(m)[:, None] + offs[None, :]
        valid = (j >= 0) & (j < m)
        jc = np.clip(j, 0, m - 1)
        valid &= np.abs(tt[jc] - tt[:, None]) <= MAX_GAP_S * NS
        vals = np.where(valid, ee[jc], np.nan)
        enough = valid.sum(1) >= MIN_NEIGH
        if not enough.any():
            continue
        with np.errstate(all="ignore"):
            med = np.nanmedian(vals[enough], axis=1)
            out[idx[enough]] = (ee[enough] / med - 1.0) * 100.0
    return out


def is_fast(s: Shots) -> bool:
    """A 3.3 Hz stretch of shots: median spacing under a second."""
    if len(s) < 3:
        return False
    d = np.diff(s.ts)
    d = d[d > 0]
    return bool(d.size) and float(np.median(d)) < FAST_STEP_S * NS


# ── matching blinks and shots ────────────────────────────────────────────────────────────

def blink_spans(starts, recoveries, dark_frames, tol_ns: int) -> tuple:
    """(a, b) arrays of the times a shot must fall into to sit on a blink's dark frames:
    a one-frame blink only around its dark frame (±tol), a longer one from its first dark
    frame to its last (the frame before recovery)."""
    st = np.asarray(starts, np.int64)
    rec = np.asarray([(r if r is not None else s0 + 4 * NS) for s0, r in
                      zip(st.tolist(), list(recoveries))], np.int64)
    one = np.asarray(dark_frames, np.int64) <= 1
    a = st - tol_ns
    b = np.where(one, st + tol_ns, np.maximum(rec - tol_ns, st + tol_ns))
    return a, b


def _merged(a: np.ndarray, b: np.ndarray) -> tuple:
    if a.size == 0:
        return a, b
    o = np.argsort(a, kind="stable")
    a, b = a[o], b[o]
    ma, mb = [int(a[0])], [int(b[0])]
    for x, y in zip(a[1:].tolist(), b[1:].tolist()):
        if x <= mb[-1]:
            mb[-1] = max(mb[-1], y)
        else:
            ma.append(x)
            mb.append(y)
    return np.asarray(ma, np.int64), np.asarray(mb, np.int64)


def inside_any(x: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Per x: inside any [a, b)."""
    x = np.asarray(x, np.int64)
    if a.size == 0 or x.size == 0:
        return np.zeros(x.shape, bool)
    ma, mb = _merged(np.asarray(a, np.int64), np.asarray(b, np.int64))
    k = np.searchsorted(ma, x, side="right") - 1
    return (k >= 0) & (x < mb[np.maximum(k, 0)])


def best_offset_ns(t: np.ndarray, dev: np.ndarray, a: np.ndarray, b: np.ndarray) -> int:
    """The shift (shot clock → camera clock) that puts the most dips and the fewest clean
    shots on dark frames, looked for in ±OFFSET_RANGE_S."""
    td = t[dev < DIP_PCT]
    tk = t[np.abs(dev) < 0.3]
    offs = [int(round(o * NS)) for o in
            np.arange(-OFFSET_RANGE_S, OFFSET_RANGE_S + 1e-9, OFFSET_STEP_S)]
    sc = np.asarray([(inside_any(td + o, a, b).mean() if td.size else 0.0)
                     - (inside_any(tk + o, a, b).mean() if tk.size else 0.0) for o in offs])
    # Every shift within the tolerance window scores the same (a shot 5 s apart lands on
    # the frame anywhere in ±0.6 s): the middle of the best run is the offset.
    best = np.nonzero(sc >= sc.max() - 1e-12)[0]
    run = best[: int(np.argmax(np.diff(np.r_[best, best[-1] + 2]) > 1)) + 1]
    return int(offs[int(run[len(run) // 2])])


@dataclass
class BlinkCheck:
    status: str = ST_UNKNOWN     # ST_DIP / ST_WEAK / ST_NO_SHOT / ST_UNKNOWN
    dev_pct: float = float("nan")  # the deepest PTM1 deviation on its shot(s)
    shots: int = 0               # shots on its dark frames
    source: str = ""             # "shot log" / "archiver"

    def text(self) -> str:
        if self.status == ST_DIP:
            return f"PTM1 {self.dev_pct:+.1f} %"
        if self.status == ST_WEAK:
            return f"PTM1 {self.dev_pct:+.1f} % (below what PTM1 shows)"
        if self.status == ST_NO_SHOT:
            return "PTM1: no shot recorded"
        return "PTM1: no data"


@dataclass
class DayMatch:
    """One day's PTM1 against the blinks of every array."""
    shots: Shots
    dev: np.ndarray
    fast: bool
    offsets_ns: dict             # cam → fitted (or default) offset
    fitted: dict                 # cam → True when fitted, False when the default
    covered: np.ndarray          # per shot: on some array's dark frame
    checks: dict                 # (cam, event index) → BlinkCheck
    unexplained: list            # [(ts_ns, dev_pct, src)] dips no blink explains
    notes: list


def match_day(shots: Shots, blinks: dict, frame_ts: "dict | None" = None) -> DayMatch:
    """`blinks` = {cam: [(start_ns, recovery_ns | None, dark_frames)]} of one day (event
    index = position in the list). `frame_ts` = {cam: sorted frame times read} — a dip
    with no frame read near it on some array is unexplained for lack of frames, not
    because nothing was dark (the shot is marked so in `unexplained`)."""
    dev = deviation_pct(shots)
    fast = is_fast(shots)
    tol = int((TOL_FAST_S if fast else TOL_SLOW_S) * NS)
    offsets, fitted, checks = {}, {}, {}
    covered = np.zeros(len(shots), bool)
    for cam, evs in blinks.items():
        if not evs:
            continue
        a, b = blink_spans([e[0] for e in evs], [e[1] for e in evs], [e[2] for e in evs],
                           tol)
        if fast or len(evs) >= MIN_BLINKS_FOR_FIT:
            off = best_offset_ns(shots.ts, dev, a, b)
            fitted[cam] = True
        else:
            off = int(DEFAULT_OFFSET_S.get(cam, DEFAULT_OFFSET_OTHER_S) * NS)
            fitted[cam] = False
        offsets[cam] = off
        t = shots.ts + off
        covered |= inside_any(t, a, b)
        lo_i = np.searchsorted(t, a, side="left")
        hi_i = np.searchsorted(t, b, side="left")
        for k in range(len(evs)):
            i0, i1 = int(lo_i[k]), int(hi_i[k])
            if i1 <= i0:
                # Is there any PTM1 at all around this time? Else "no data".
                near = np.searchsorted(t, [a[k] - 60 * NS, b[k] + 60 * NS])
                checks[(cam, k)] = BlinkCheck(ST_NO_SHOT if near[1] > near[0] else ST_UNKNOWN)
                continue
            d = dev[i0:i1]
            src = SRC_NAME.get(int(shots.src[i0]), "")
            if not np.isfinite(d).any():
                checks[(cam, k)] = BlinkCheck(ST_NO_SHOT, shots=i1 - i0, source=src)
                continue
            dmin = float(np.nanmin(d))
            checks[(cam, k)] = BlinkCheck(ST_DIP if dmin < DIP_PCT else ST_WEAK, dmin,
                                          i1 - i0, src)
    unexplained = []
    for i in np.nonzero((dev < DIP_PCT) & ~covered)[0].tolist():
        t0 = int(shots.ts[i])
        missing = []
        for cam, ft in (frame_ts or {}).items():
            ft = np.asarray(ft, np.int64)
            off = offsets.get(cam, int(DEFAULT_OFFSET_S.get(cam, DEFAULT_OFFSET_OTHER_S) * NS))
            j = np.searchsorted(ft, t0 + off)
            gap = min([abs(int(ft[x]) - (t0 + off)) for x in (j - 1, j) if 0 <= x < ft.size]
                      or [10 ** 18])
            # The frame of that very shot: within the matching tolerance (+50 ms). At
            # 3.3 Hz the neighbouring frame 0.3 s away is another shot.
            if gap > tol + int(0.05 * NS):
                missing.append(cam)
        unexplained.append((t0, float(dev[i]), int(shots.src[i]), missing))
    return DayMatch(shots, dev, fast, offsets, fitted, covered, checks, unexplained,
                    list(shots.notes))


# ── cache ────────────────────────────────────────────────────────────────────────────────

def cache_path(folder: Path, day: str) -> Path:
    return Path(folder) / f"{day}_ptm1.npz"


def load_cached(folder: Path, day: str, log_folder: "Path | None" = None) -> "Shots | None":
    """A day's PTM1 saved earlier — None when missing, from an older format, saved while
    the day was still running, or when the shot log file changed since."""
    p = cache_path(folder, day)
    try:
        with np.load(p, allow_pickle=False) as z:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            s = Shots(z["ts"].astype(np.int64), z["e"].astype(np.float64),
                      z["wp"].astype(np.float64), z["src"].astype(np.int8),
                      list(meta.get("notes", [])))
    except Exception:
        return None
    if meta.get("version") != CACHE_VERSION or not meta.get("complete", False):
        return None
    lp = Path(log_folder or SHOT_LOG_DIR) / f"{day}.parquet"
    try:
        mt = lp.stat().st_mtime
    except OSError:
        mt = None
    if mt != meta.get("log_mtime"):
        return None
    return s


def save_cached(folder: Path, day: str, s: Shots, log_folder: "Path | None" = None) -> None:
    lp = Path(log_folder or SHOT_LOG_DIR) / f"{day}.parquet"
    try:
        mt = lp.stat().st_mtime
    except OSError:
        mt = None
    _a, b = day_bounds(day)
    import time
    meta = dict(version=CACHE_VERSION, day=day, log_mtime=mt, notes=list(s.notes),
                complete=time.time_ns() > b + 3600 * NS)
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        p = cache_path(folder, day)
        tmp = p.with_name(p.name + ".tmp")
        with open(tmp, "wb") as f:
            np.savez_compressed(f, ts=s.ts, e=s.e, wp=s.wp, src=s.src,
                                meta=np.frombuffer(json.dumps(meta).encode("utf-8"),
                                                   dtype=np.uint8))
        os.replace(tmp, p)
    except OSError:
        pass


def shots_for_day(day: str, fetch, cache_folder: "Path | None" = None,
                  log_folder: "Path | None" = None) -> Shots:
    """PTM1 of one Prague day: cached, else shot log + archiver, the denser per hour."""
    if cache_folder is not None:
        got = load_cached(cache_folder, day, log_folder)
        if got is not None:
            return got
    a, b = day_bounds(day)
    log = shots_from_log(day, log_folder)
    arch = shots_from_archiver(a, b, fetch) if fetch is not None else \
        Shots(notes=["archiver: not asked"])
    s = pick_per_hour(_drop_idle(log), _drop_idle(arch))
    s = s.take((s.ts >= a) & (s.ts < b))
    if cache_folder is not None and (len(s) or s.notes):
        save_cached(cache_folder, day, s, log_folder)
    return s
