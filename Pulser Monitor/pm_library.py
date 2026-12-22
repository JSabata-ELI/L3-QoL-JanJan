"""Pulser Monitor's data library: every scanned or imported stretch, kept on this PC.

The operator (30 Nov 2026) scans month by month, in pieces, and wants to look at ANY range
later (7.11.–14.11., 24.9.–15.11.) without importing or scanning again. So every result —
a finished scan, an imported report — is cut into Prague days and written here:

    <folder>/<YYYY-MM-DD>_<DAk>.npz     the measured frames of one array on one day
    <folder>/<YYYY-MM-DD>_head.json     what the archiver said that day (full power,
                                        analysed time, repetition rate)
    <folder>/library_index.json         which part of each day is held, per array

What is kept are the INPUTS of the analysis (every frame's per-pulser brightness and the
archiver's answers), not its results: a range is shown by joining its days and analysing
them anew, so a stop or a blink across midnight is one event, and the current settings
apply. Days are merged, never thrown away: a new scan of part of a day replaces exactly
the time it covered, the rest of the day stays.

Nothing here knows Qt or the program's classes. Files hold only numbers, text and JSON
(no pickle), so a library file can never run code.

Two programs may use the folder at once (11 Dec 2026): the night scan (`--night-scan`)
runs while the Pulser Monitor window stays open. Every read-merge-write of a day and of
the index runs under one named mutex (`cross_process_lock`), and the index is never
written blind: what another program wrote since is read back and merged
(`DayLibrary._merged`). The open window notices a changed index within
`_RELOAD_CHECK_S`, so the night's days appear in its calendar without a restart.
"""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Prague")
except Exception:          # no tz database: UTC days (only off by an hour or two)
    TZ = timezone.utc

LIB_VERSION = 1
INDEX_NAME = "library_index.json"
NS = 1_000_000_000

# ── one writer at a time, across programs ────────────────────────────────────────────────

WRITE_MUTEX = "Local\\ELIBeamlines.PulserMonitor.LibraryWrite"
_WRITE_WAIT_S = 600          # the longest a day save waits for the other program's save
_mutex_handle = None
_mutex_guard = threading.Lock()


def _write_mutex():
    """The named mutex's handle, made once per process; None off Windows or on failure."""
    global _mutex_handle
    if os.name != "nt":
        return None
    with _mutex_guard:
        if _mutex_handle is None:
            try:
                import ctypes
                from ctypes import wintypes
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.CreateMutexW.restype = wintypes.HANDLE
                k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
                k32.WaitForSingleObject.restype = wintypes.DWORD
                k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
                k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
                h = k32.CreateMutexW(None, False, WRITE_MUTEX)
                _mutex_handle = (k32, h) if h else False
            except Exception:
                _mutex_handle = False
        return _mutex_handle or None


@contextmanager
def cross_process_lock(timeout_s: float = _WRITE_WAIT_S):
    """Hold the library's write mutex. A Windows mutex belongs to a thread and may be taken
    again by it, so nested use is fine. After `timeout_s` (a hung other program) the write
    goes ahead anyway — a late write is better than a lost one. Lock order everywhere:
    this mutex first, then `DayLibrary._lock`."""
    m = _write_mutex()
    if m is None:
        yield
        return
    k32, h = m
    r = k32.WaitForSingleObject(h, int(timeout_s * 1000))
    got = r in (0, 0x80)            # WAIT_OBJECT_0, WAIT_ABANDONED (the holder died)
    try:
        yield
    finally:
        if got:
            k32.ReleaseMutex(h)


def _replace(tmp: Path, dst: Path, tries: int = 40) -> None:
    """os.replace that waits out a reader. On Windows a file another program (or the virus
    scanner, which opens every new file) has open cannot be replaced for a moment; the
    write used to fail silently then (11 Dec 2026: an index write lost now and then in
    testing/test_library_two_programs.py). Up to ~2 s, then the error goes up."""
    for i in range(tries):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05)


# Span fields of one array's archiver answer (CamPower) — clipped and merged by time.
CP_SPAN_FIELDS = ("full_spans", "lit_spans", "warm_spans", "judged_spans", "low_spans",
                  "lit_all", "full_all", "warm_all")


def default_folder() -> Path:
    env = os.environ.get("PULSER_MONITOR_LIBRARY_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "PulserMonitor" / "library"


# ── spans: half-open [a, b) integer ns ───────────────────────────────────────────────────

def merge(spans) -> list:
    out: list = []
    for a, b in sorted((int(a), int(b)) for a, b in spans if int(b) > int(a)):
        if out and a <= out[-1][1]:
            out[-1] = [out[-1][0], max(out[-1][1], b)]
        else:
            out.append([a, b])
    return out


def clip(spans, lo: int, hi: int) -> list:
    out = []
    for a, b in spans:
        a2, b2 = max(int(a), lo), min(int(b), hi)
        if b2 > a2:
            out.append([a2, b2])
    return out


def invert(spans, lo: int, hi: int) -> list:
    out, cur = [], lo
    for a, b in merge(clip(spans, lo, hi)):
        if a > cur:
            out.append([cur, a])
        cur = max(cur, b)
    if cur < hi:
        out.append([cur, hi])
    return out


def intersect(a_spans, b_spans) -> list:
    a_l, b_l = merge(a_spans), merge(b_spans)
    out, i, j = [], 0, 0
    while i < len(a_l) and j < len(b_l):
        lo, hi = max(a_l[i][0], b_l[j][0]), min(a_l[i][1], b_l[j][1])
        if hi > lo:
            out.append([lo, hi])
        if a_l[i][1] <= b_l[j][1]:
            i += 1
        else:
            j += 1
    return out


def subtract(spans, minus) -> list:
    """`spans` less `minus`."""
    out = []
    for a, b in merge(spans):
        out.extend(invert(minus, a, b))
    return merge(out)


def total(spans) -> int:
    return sum(b - a for a, b in merge(spans))


def _replace_in(old, new, cov) -> list:
    """Old spans outside `cov`, new spans inside it: a newer scan wins the time it covered."""
    return merge(subtract(old or [], cov) + intersect(new or [], cov))


# ── Prague days ──────────────────────────────────────────────────────────────────────────

def day_of(ts_ns: int) -> str:
    return datetime.fromtimestamp(ts_ns / NS, tz=TZ).strftime("%Y-%m-%d")


def day_bounds(day: str) -> tuple:
    """[start, end) of a Prague day in ns (23 or 25 h on a DST change)."""
    d = datetime.strptime(day, "%Y-%m-%d")
    a = datetime(d.year, d.month, d.day, tzinfo=TZ)
    n = d + timedelta(days=1)
    b = datetime(n.year, n.month, n.day, tzinfo=TZ)
    return int(round(a.timestamp())) * NS, int(round(b.timestamp())) * NS


def days_between(lo: int, hi: int) -> list:
    """Every Prague day [lo, hi) touches, in order."""
    if hi <= lo:
        return []
    d = datetime.fromtimestamp(lo / NS, tz=TZ).date()
    last = datetime.fromtimestamp((hi - 1) / NS, tz=TZ).date()
    out = []
    while d <= last:
        out.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return out


def hours_spans(lo: int, hi: int, h0: int, h1: int) -> list:
    """[h0:00, h1:00) Prague of every day in [lo, hi)."""
    out = []
    for day in days_between(lo, hi):
        d = datetime.strptime(day, "%Y-%m-%d")
        a = datetime(d.year, d.month, d.day, h0, tzinfo=TZ)
        b = (datetime(d.year, d.month, d.day, tzinfo=TZ) + timedelta(days=1)) if h1 >= 24 \
            else datetime(d.year, d.month, d.day, h1, tzinfo=TZ)
        out.append([int(round(a.timestamp())) * NS, int(round(b.timestamp())) * NS])
    return clip(out, lo, hi)


# ── frames ───────────────────────────────────────────────────────────────────────────────

FRAME_FIELDS = ("ts", "means", "frame", "contrasts", "has_c", "paths")


def empty_frames(n_rois: int) -> dict:
    return dict(ts=np.zeros(0, np.int64), means=np.zeros((0, n_rois), np.float32),
                frame=np.zeros(0, np.float32), contrasts=np.zeros((0, n_rois), np.float32),
                has_c=np.zeros(0, bool), paths=np.zeros(0, dtype="<U1"))


def take(fr: dict, mask) -> dict:
    return {k: v[mask] for k, v in fr.items()}


def concat(parts: list, n_rois: int) -> dict:
    parts = [p for p in parts if len(p["ts"])]
    if not parts:
        return empty_frames(n_rois)
    out = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    t = out["ts"]
    if t.size < 2 or bool(np.all(t[1:] >= t[:-1])):
        return out          # already in order: no second copy (a stable sort would keep it)
    order = np.argsort(t, kind="stable")
    return take(out, order)


def _in_spans(ts: np.ndarray, spans) -> np.ndarray:
    sp = merge(spans)
    if not sp or ts.size == 0:
        return np.zeros(ts.shape, bool)
    starts = np.asarray([a for a, _ in sp], np.int64)
    ends = np.asarray([b for _, b in sp], np.int64)
    k = np.searchsorted(starts, ts, side="right") - 1
    return (k >= 0) & (ts < ends[np.maximum(k, 0)])


def _roi_key(rois) -> list:
    return [(str(r.get("name")), int(r.get("x", 0)), int(r.get("y", 0)), int(r.get("w", 0)),
             int(r.get("h", 0))) for r in rois or []]


# ── the library ──────────────────────────────────────────────────────────────────────────

class DayLibrary:
    def __init__(self, folder=None, labels: "dict | None" = None, enabled: bool = True):
        self.folder = Path(folder) if folder else default_folder()
        self.labels = dict(labels or {})        # cam key → "DA1"
        self.enabled = enabled
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._index: "dict | None" = None
        self.version = 0                        # bumped on every write
        # Cross-program index (11 Dec 2026): {day: arrays} this copy saved since its last
        # write (they win over the file), the file's stamp as last seen, when last looked at.
        self._dirty_days: dict = {}
        self._dirty_all = False
        self._seen_stamp = None
        self._checked_at = 0.0

    # names
    def _label(self, cam: str) -> str:
        return self.labels.get(cam, cam)

    def _cam_of(self, label: str) -> str:
        for k, v in self.labels.items():
            if v == label:
                return k
        return label

    def _day_path(self, day: str, cam: str) -> Path:
        return self.folder / f"{day}_{self._label(cam)}.npz"

    def _head_path(self, day: str) -> Path:
        return self.folder / f"{day}_head.json"

    # ── index ──
    # Another program's write to the index is looked for at most this often.
    _RELOAD_CHECK_S = 2.0

    def index(self) -> dict:
        """{day: {cam: {"covered": [[s, e]], "frames": n}}} — read once, kept up to date,
        and read again when another program (the night scan) has written it."""
        if not self.enabled:
            return {}
        with self._lock:
            if self._index is None:
                stamp = self._disk_stamp()
                disk = self._read_disk()
                if disk is not None:
                    self._index, self._seen_stamp = disk, stamp
                    self._checked_at = time.monotonic()
                    return self._index
            else:
                now = time.monotonic()
                if now - self._checked_at >= self._RELOAD_CHECK_S:
                    self._checked_at = now
                    stamp = self._disk_stamp()
                    if stamp is not None and stamp != self._seen_stamp:
                        disk = self._read_disk()
                        if disk is not None:
                            self._index = self._merged(disk)
                            self._seen_stamp = stamp
                            self.version += 1
                return self._index
        # No readable index: rebuilt from the day files (outside the lock — see
        # `cross_process_lock` for the order).
        return self.rebuild_index()

    def _disk_stamp(self):
        try:
            st = (self.folder / INDEX_NAME).stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _read_disk(self) -> "dict | None":
        try:
            data = json.loads((self.folder / INDEX_NAME).read_text(encoding="utf-8"))
            return dict(data.get("days", {}))
        except (OSError, ValueError, AttributeError):
            return None

    @staticmethod
    def _same_entry(a: dict, b: dict) -> bool:
        return (isinstance(a, dict) and isinstance(b, dict)
                and a.get("covered") == b.get("covered") and a.get("frames") == b.get("frames")
                and a.get("every") == b.get("every"))

    def _merged(self, disk: dict) -> dict:
        """The file's index with this copy's own changes on top: an array this copy saved
        since its last write wins; the other arrays of such a day come from the file, their
        completeness answer dropped (the day's head changed); a completeness answer ("held")
        worked out here is kept where the file's entry is the same one; an entry only this
        copy holds is kept (nothing ever removes a day). Everything else — another
        program's days — comes from the file."""
        own = self._index or {}
        out = dict(disk)
        for day, cams in own.items():
            if self._dirty_all or day not in out or not isinstance(out[day], dict) \
                    or not isinstance(cams, dict):
                out[day] = cams
                continue
            saved = self._dirty_days.get(day)
            row = None
            for cam, ent in cams.items():
                d = out[day].get(cam)
                if (saved is not None and cam in saved) or d is None:
                    row = row if row is not None else dict(out[day])
                    row[cam] = ent
                elif saved is None and "held" in ent and "held" not in d \
                        and self._same_entry(ent, d):
                    row = row if row is not None else dict(out[day])
                    row[cam] = ent
            if saved is not None:
                row = row if row is not None else dict(out[day])
                for cam, d in list(row.items()):
                    if cam not in saved and isinstance(d, dict) and "held" in d:
                        row[cam] = {k: v for k, v in d.items() if k != "held"}
            if row is not None:
                out[day] = row
        return out

    def rebuild_index(self) -> dict:
        idx: dict = {}
        try:
            files = sorted(self.folder.glob("*_*.npz"))
        except OSError:
            files = []
        for f in files:
            day, _, lab = f.stem.partition("_")
            try:
                with np.load(f, allow_pickle=False) as z:
                    meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            except Exception:
                continue
            idx.setdefault(day, {})[self._cam_of(lab)] = dict(
                covered=merge(meta.get("covered", [])), frames=int(meta.get("frames", 0)),
                every=merge(meta.get("every", [])))
        with self._lock:
            self._index = idx
            self._dirty_all = True
        self._write_index()
        with self._lock:
            return self._index

    def _write_index(self) -> None:
        """Write the index, merged with what another program wrote since this copy last
        looked. Never call it while holding `_lock` (lock order: the mutex first)."""
        with cross_process_lock(), self._lock:
            if self._index is None:
                return
            stamp = self._disk_stamp()
            if stamp is not None and stamp != self._seen_stamp:
                disk = self._read_disk()
                if disk is not None:
                    self._index = self._merged(disk)
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                p = self.folder / INDEX_NAME
                tmp = p.with_name(f"{INDEX_NAME}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps(dict(version=LIB_VERSION, days=self._index)),
                               encoding="utf-8")
                _replace(tmp, p)
                self._dirty_days.clear()
                self._dirty_all = False
                self._seen_stamp = self._disk_stamp()
                self._checked_at = time.monotonic()
            except OSError:
                pass

    # ── what is held ──
    def covered(self, cam: str, lo: int, hi: int) -> list:
        idx = self.index()
        out = []
        for day in days_between(lo, hi):
            ent = idx.get(day, {}).get(cam)
            if ent:
                out.extend(ent.get("covered", []))
        return clip(merge(out), lo, hi)

    def missing(self, cams, lo: int, hi: int, needed=None) -> list:
        """The part of `needed` (default [lo, hi)) that some of `cams` do not hold."""
        need = merge(needed) if needed is not None else [[lo, hi]]
        out = []
        for cam in cams:
            out.extend(subtract(need, self.covered(cam, lo, hi)))
        return merge(out)

    def frames_in(self, cams, lo: int, hi: int) -> int:
        """About how many frames [lo, hi) holds (whole days counted in proportion)."""
        idx = self.index()
        n = 0.0
        for day in days_between(lo, hi):
            a, b = day_bounds(day)
            for cam in cams:
                ent = idx.get(day, {}).get(cam)
                if not ent:
                    continue
                cov = merge(ent.get("covered", []))
                part = total(clip(cov, lo, hi))
                n += ent.get("frames", 0) * (part / max(1, total(cov)))
        return int(n)

    def day_state(self, day: str, cams, h0: int = 0, h1: int = 24) -> tuple:
        """("full" | "part" | "thin" | "nodata" | "none", text) of one day for these
        arrays: "full" when every one holds [h0, h1) of it; "thin" when one of them was
        read only in part (scan again); "nodata" when all were read in full but one has far
        fewer images than the diodes' running time asks for (the images do not exist)."""
        ent = self.index().get(day, {})
        a, b = day_bounds(day)
        need = hours_spans(a, b, h0, h1) or [[a, b]]
        lines, states = [], []
        thin, gone = [], []
        for cam in cams:
            cov = merge((ent.get(cam) or {}).get("covered", []))
            if not cov:
                states.append("none")
                continue
            states.append("full" if not subtract(need, cov) else "part")
            parts = ", ".join(
                f"{datetime.fromtimestamp(s / NS, tz=TZ):%H:%M}–"
                f"{'24:00' if e >= b else datetime.fromtimestamp(e / NS, tz=TZ).strftime('%H:%M')}"
                for s, e in cov)
            line = f"{self._label(cam)} {parts}"
            c = self.completeness(day, cam)
            if c is not None and c < self.THIN_BELOW:
                thin.append(cam)
                line += f" — only {100 * c:.0f} % of the frames read: scan again"
            else:
                g = self.images_missing(day, cam)
                if g is not None:
                    gone.append(cam)
                    line += (f" — images missing: only {100 * g:.0f} % of the frames "
                             f"expected while the diodes ran (no use scanning again)")
            lines.append(line)
        if not cams or all(s == "none" for s in states):
            return "none", ""
        st = "full" if all(s == "full" for s in states) else "part"
        if st == "full":        # a "part" day is scanned anyway (its missing hours)
            if thin:
                st = "thin"
            elif gone:
                st = "nodata"   # read in full, but the camera images are not there
        return st, "\n".join(lines)

    # ── how completely a day was read ──
    # Until 3 Dec 2026 a scan read only part of the frames (around energy / file-size dips,
    # one every 5 s elsewhere; some older 0.2 Hz days every other frame). Such a day is
    # "thin": blinks may sit in the frames it never read. Scans since then read every frame
    # at full power and mark the time they read in full (`every` in the day's meta).
    # Frames held / shots expected below this = thin. Days read in full come out 0.83–1.0
    # (camera gaps, stops inside full power), guided ones 0.12–0.65 (measured 3 Dec 2026).
    THIN_BELOW = 0.8
    _RATE_HZ = {"0.2 Hz": 0.2, "3.3 Hz": 10.0 / 3.0}
    # The answer of `_held_vs_expected` is kept in the day's index entry ("held"), so the
    # calendar's first paint of a month reads no day files (8 Dec 2026: over OneDrive it
    # froze for seconds). A save drops it for the days it touches; new answers are written
    # to the index at most every `_HELD_FLUSH_S` and by `flush_held()`.
    _HELD_FLUSH_S = 5.0
    _HELD_RULES = 1          # raise when the rules below change: stored answers are dropped
    _held_dirty = False
    _held_flushed_at = 0.0

    def completeness(self, day: str, cam: str) -> "float | None":
        """Frames held / camera frames expected for one array on one day (1.0 for time
        marked as read in full); None when it cannot be told (nothing held, or too little
        full-power time). Expected = full-power time × repetition rate, both from the
        day's archiver answers; where those were not saved (old imported reports) the
        frames' own timestamps tell it (`_completeness_from_ts`)."""
        held = self._held_vs_expected(day, cam)
        if held is None:
            return None
        read_full, share = held
        return 1.0 if read_full else share

    def images_missing(self, day: str, cam: str) -> "float | None":
        """For a day read in full: the share of the expected camera frames the share held,
        when it is below `THIN_BELOW` — the diodes ran (full power in the archiver), but
        the camera's images are not there (camera or its folder not running). Nothing to
        scan again: the data does not exist. None otherwise."""
        held = self._held_vs_expected(day, cam)
        if held is None:
            return None
        read_full, share = held
        if read_full and share is not None and share < self.THIN_BELOW:
            return share
        return None

    def _held_vs_expected(self, day: str, cam: str) -> "tuple | None":
        """(read in full?, frames held / frames expected or None) for one array on one day;
        None when nothing is held. Expected = full-power time × repetition rate, both from
        the day's archiver answers; where those were not saved (old imported reports) the
        frames' own timestamps tell it (`_completeness_from_ts`)."""
        ent = self.index().get(day, {}).get(cam)
        if not ent or not ent.get("frames"):
            return None
        held = ent.get("held")
        if isinstance(held, list) and len(held) == 3 and held[2] == self._HELD_RULES:
            return (bool(held[0]), None if held[1] is None else float(held[1]))
        cov = merge(ent.get("covered", []))
        every = merge(ent.get("every", []))
        head = self.read_head(day)
        p = (head.get("power") or {}).get(cam) or {}
        full = intersect(p.get("full_spans") or [], cov)
        # Read in full: the whole held time, or at least every full-power moment of it,
        # lies in time read frame by frame. 6 May 2026: re-scanned 07–21 h, the old guided
        # scan's 00–07 / 21–24 h hold no full power — and the camera wrote almost nothing
        # 10–16 h, so frames / expected stays at 26 % however often the day is scanned.
        read_full = bool(cov) and (not subtract(cov, every)
                                   or (bool(full) and not subtract(full, every)))
        rates = head.get("rates") or {}
        exp = 0.0
        for r, hz in self._RATE_HZ.items():
            exp += total(intersect(full, rates.get(r) or [])) / NS * hz
        if exp >= 50:
            share = float(ent.get("frames", 0)) / exp
        elif read_full:
            share = None        # the timestamps cannot tell missing images apart
        else:
            share = self._completeness_from_ts(day, cam)
        out = (read_full, share)
        with self._lock:
            # Only into the entry it was worked out from (a save may have replaced it).
            if self.index().get(day, {}).get(cam) is ent:
                ent["held"] = [bool(read_full), None if share is None else float(share),
                               self._HELD_RULES]
                self._held_dirty = True
        if time.monotonic() - self._held_flushed_at >= self._HELD_FLUSH_S:
            self.flush_held()
        return out

    def flush_held(self) -> None:
        """Write the index when it holds completeness answers not yet on disk."""
        if not self._held_dirty or not self.enabled:
            return
        with self._lock:
            self._held_dirty = False
            self._held_flushed_at = time.monotonic()
        self._write_index()

    def _completeness_from_ts(self, day: str, cam: str) -> "float | None":
        """The share of camera frames held, from the timestamps alone: runs of frames
        (split at gaps over 60 s) each expect one frame per camera spacing — 0.3 s when the
        fastest spacing is under a second (3.3 Hz), else 5 s (0.2 Hz)."""
        d = self.read_day(day, cam, fields=("ts",))
        if d is None:
            return None
        t = np.sort(np.asarray(d["frames"]["ts"], dtype=np.int64))
        if t.size < 20:
            return None
        gaps = np.diff(t)
        pos = gaps[gaps > 0]
        if not pos.size:
            return None
        cad = 0.3 * NS if np.percentile(pos, 10) < NS else 5.0 * NS
        within = gaps[gaps <= 60 * NS]
        exp = float(within.sum()) / cad + 1.0
        if exp < 50:
            return None
        return min(1.0, float(t.size) / exp)

    def thin_days(self, cams, lo: int, hi: int, needed=None) -> list:
        """[(day, cam, share held)] of the days in [lo, hi) (only those touching `needed`)
        held but read only in part — they should be scanned again."""
        need = merge(needed) if needed is not None else [[lo, hi]]
        out = []
        for day in days_between(lo, hi):
            a, b = day_bounds(day)
            if not intersect(need, [[a, b]]):
                continue
            for cam in cams:
                c = self.completeness(day, cam)
                if c is not None and c < self.THIN_BELOW:
                    out.append((day, cam, c))
        return out

    def summary(self) -> tuple:
        """(first day, last day, files) or (None, None, 0)."""
        idx = self.index()
        days = sorted(d for d, v in idx.items() if v)
        n = sum(len(v) for v in idx.values())
        return (days[0], days[-1], n) if days else (None, None, 0)

    # ── reading one day ──
    def read_day(self, day: str, cam: str, fields=None) -> "dict | None":
        """One day of one array. `fields`: only these frame arrays (the others are not
        even decompressed) — "ts" is always read."""
        p = self._day_path(day, cam)
        keys = FRAME_FIELDS if fields is None else \
            ("ts",) + tuple(k for k in fields if k != "ts" and k in FRAME_FIELDS)
        try:
            with np.load(p, allow_pickle=False) as z:
                meta = json.loads(bytes(z["meta"]).decode("utf-8"))
                fr = {k: z[k] for k in keys}
        except (OSError, KeyError, ValueError):
            return None
        return dict(meta=meta, frames=fr)

    def read_head(self, day: str) -> dict:
        try:
            data = json.loads(self._head_path(day).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    # ── writing ──
    def save(self, cams: dict, head: dict, covered, progress=None) -> dict:
        """Add a result. `cams` = {cam: dict(frames=…, rois=[dict], unreadable=[[s,e]])},
        `head` = what the archiver said (see `_merge_head`), `covered` = the time the
        result looked at. Returns {"days": n, "replaced": [notes]}."""
        if not self.enabled:
            return dict(days=0, replaced=[])
        cov_all = merge(covered)
        if not cov_all:
            return dict(days=0, replaced=[])
        lo, hi = cov_all[0][0], cov_all[-1][1]
        days = days_between(lo, hi)
        notes: list = []
        n_steps = max(1, len(days) * (len(cams) + 1))
        step = 0
        # One save at a time (each day is read, merged and written back); the index is
        # locked only while it changes, so the calendar never waits for a long save.
        with self._write_lock:
            self.index()
            for day in days:
                a, b = day_bounds(day)
                cov = clip(cov_all, a, b)
                if not cov:
                    continue
                # The day's files are read, merged and written back with no other program
                # (the night scan, the open window) doing the same in between.
                with cross_process_lock():
                    self._put_head(day, cov, head)
                    with self._lock:
                        # The head (full power, rates) changed: every array's answer is stale.
                        for e in (self.index().get(day) or {}).values():
                            if isinstance(e, dict):
                                e.pop("held", None)
                        self._dirty_days.setdefault(day, set())
                    step += 1
                    for cam, c in cams.items():
                        if progress:
                            progress(step / n_steps, f"saving {day} {self._label(cam)}")
                        step += 1
                        ent = self._put_day(day, cam, cov, c, notes)
                        if ent is not None:
                            with self._lock:
                                self.index().setdefault(day, {})[cam] = ent
                                self._dirty_days.setdefault(day, set()).add(cam)
                    self._write_index()
            with self._lock:
                self.version += 1
        return dict(days=len(days), replaced=notes)

    def _put_day(self, day: str, cam: str, cov: list, c: dict, notes: list) -> "dict | None":
        fr = c["frames"]
        new = take(fr, _in_spans(fr["ts"], cov))
        rois = list(c.get("rois") or [])
        unread = intersect(c.get("unreadable") or [], cov)
        # The time this result read every frame of (a scan since 3 Dec 2026; an imported
        # report says nothing, so its time counts as not read in full).
        every_new = intersect(c.get("every") or [], cov)
        old = self.read_day(day, cam)
        if not len(new["ts"]):
            return self._put_looked_at(day, cam, cov, rois, unread, old, every_new)
        # A day only looked at (no frame) fits any boxes: its covered time is kept.
        if old is not None and (_roi_key(old["meta"].get("rois")) == _roi_key(rois)
                                or not len(old["frames"]["ts"])):
            o_fr = old["frames"]
            # An hour folder the new scan could not read (share busy, network dropped) must
            # not wipe what an earlier scan read there: the old frames of that time stay,
            # and the time is not marked unreadable where the old scan held it.
            old_cov = old["meta"].get("covered", [])
            cov = subtract(cov, intersect(unread, old_cov))
            unread = subtract(unread, old_cov)
            new = take(new, _in_spans(new["ts"], cov))
            keep = take(o_fr, ~_in_spans(o_fr["ts"], cov))
            merged = concat([keep, new], len(rois))
            # The same frame from two scans: the newer measurement only.
            if merged["ts"].size:
                _u, first = np.unique(merged["ts"][::-1], return_index=True)
                merged = take(merged, np.sort(len(merged["ts"]) - 1 - first))
            covered = merge(old["meta"].get("covered", []) + cov)
            unread = _replace_in(old["meta"].get("unreadable", []), unread, cov)
            every = _replace_in(old["meta"].get("every", []), every_new, cov)
        else:
            if old is not None:
                notes.append(f"{day} {self._label(cam)}: other pulser boxes than the saved "
                             f"day — the day now holds only the new scan")
            merged = concat([new], len(rois))
            covered = merge(cov)
            every = merge(every_new)
        meta = dict(version=LIB_VERSION, day=day, cam=cam, covered=covered, rois=rois,
                    unreadable=unread, frames=int(merged["ts"].size), every=every,
                    saved_at=datetime.now().astimezone().isoformat(timespec="seconds"))
        if not self._write_npz(self._day_path(day, cam), merged, meta):
            return None
        return dict(covered=covered, frames=int(merged["ts"].size), every=every)

    def _put_looked_at(self, day: str, cam: str, cov: list, rois: list, unread: list,
                       old: "dict | None", every_new=None) -> "dict | None":
        """A scan that found no frame in `cov` (a weekend, the laser off): the time is
        marked as looked at, so it is not reported missing again. It never removes or
        replaces what an earlier scan saved there — that day's frames and boxes stay.
        Time the share would not list is not marked: it is asked for again."""
        cov = subtract(cov, unread)
        if not cov:
            return None
        if old is not None:
            o_meta = old["meta"]
            covered = merge(o_meta.get("covered", []) + cov)
            if covered == merge(o_meta.get("covered", [])):
                return None                     # nothing new to note
            frames = old["frames"]
            rois = list(o_meta.get("rois") or rois)
            unread = subtract(o_meta.get("unreadable", []), cov)
            every = merge(list(o_meta.get("every", [])) + list(every_new or []))
        else:
            covered = merge(cov)
            frames = empty_frames(len(rois))
            unread = []
            every = merge(every_new or [])
        meta = dict(version=LIB_VERSION, day=day, cam=cam, covered=covered, rois=rois,
                    unreadable=unread, frames=int(frames["ts"].size), every=every,
                    saved_at=datetime.now().astimezone().isoformat(timespec="seconds"))
        if not self._write_npz(self._day_path(day, cam), frames, meta):
            return None
        return dict(covered=covered, frames=int(frames["ts"].size), every=every)

    def _write_npz(self, path: Path, fr: dict, meta: dict) -> bool:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            paths = np.asarray([str(p) for p in fr["paths"]]) if len(fr["paths"]) \
                else np.zeros(0, dtype="<U1")
            with open(tmp, "wb") as f:
                np.savez_compressed(
                    f, ts=fr["ts"].astype(np.int64), means=fr["means"].astype(np.float32),
                    frame=fr["frame"].astype(np.float32),
                    contrasts=fr["contrasts"].astype(np.float32),
                    has_c=fr["has_c"].astype(bool), paths=paths,
                    meta=np.frombuffer(json.dumps(meta).encode("utf-8"), dtype=np.uint8))
            _replace(tmp, path)
            return True
        except OSError:
            return False

    def _put_head(self, day: str, cov: list, new: dict) -> None:
        old = self.read_head(day)
        data = _merge_head(old, new, cov)
        data.update(version=LIB_VERSION, day=day)
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            p = self._head_path(day)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            _replace(tmp, p)
        except OSError:
            pass

    # ── reading a range ──
    def load_range(self, cams, lo: int, hi: int, progress=None, fields=None,
                   heads: bool = True) -> dict:
        """Everything held for [lo, hi): {"cams": {cam: dict(frames, rois, unreadable,
        covered, skipped=[days], days=[(day, frames in the window)] oldest first)}, "head":
        merged archiver answer, "covered": [[s, e]]}. `fields`: only these frame arrays
        (see `read_day`); `heads=False`: the archiver answers are not read."""
        days = days_between(lo, hi)
        out_cams: dict = {}
        n_steps = max(1, len(days) * (len(cams) + 1))
        step = 0
        head: dict = {}
        head_cov: list = []
        for day in (days if heads else []):
            # Shown too (9 Dec 2026: a year's archiver answers took 1.5 minutes with the
            # line standing still at "Reading the window").
            if progress:
                progress(step / n_steps, f"reading {day}: archiver answers")
            a, b = day_bounds(day)
            h = self.read_head(day)
            if h:
                cov = clip(h.get("covered", []), max(a, lo), min(b, hi))
                head = _merge_head(head, _clip_head(h, lo, hi), cov) if cov else head
                head_cov = merge(head_cov + cov)
            step += 1
        for cam in cams:
            # Cut to the window as each day is read, so a long range never holds the
            # days' whole arrays at once (a year of four arrays did not fit, 2 Dec 2026).
            rois, key = None, None
            parts, covered, unread, skipped, held = [], [], [], [], []
            for day in reversed(days):            # newest first: its boxes win
                step += 1
                if progress:
                    progress(step / n_steps, f"reading {day} {self._label(cam)}")
                d = self.read_day(day, cam, fields)
                if d is None:
                    continue
                if not len(d["frames"]["ts"]):
                    # Looked at, no frame there: its time counts as held, its boxes do
                    # not decide which days fit (nothing was measured with them).
                    covered.extend(clip(d["meta"].get("covered", []), lo, hi))
                    held.append((day, 0))
                    continue
                if key is None:
                    rois = d["meta"].get("rois", [])
                    key = _roi_key(rois)
                if _roi_key(d["meta"].get("rois")) != key:
                    skipped.append(day)
                    continue
                meta, fr = d["meta"], d["frames"]
                part = take(fr, (fr["ts"] >= lo) & (fr["ts"] < hi))
                d = fr = None
                parts.append(part)
                held.append((day, int(len(part["ts"]))))
                covered.extend(clip(meta.get("covered", []), lo, hi))
                unread.extend(clip(meta.get("unreadable", []), lo, hi))
            if key is None:
                continue
            frames = concat(parts[::-1], len(rois))      # oldest first
            parts = None
            if fields is not None:
                frames = {k: v for k, v in frames.items()
                          if k == "ts" or k in fields}
            out_cams[cam] = dict(frames=frames, rois=rois,
                                 covered=merge(covered), unreadable=merge(unread),
                                 skipped=sorted(skipped), days=sorted(held))
        return dict(cams=out_cams, head=head, covered=head_cov)


# ── archiver answers of a day ────────────────────────────────────────────────────────────
# head = {
#   "covered":   [[s, e]]  time looked at
#   "active":    [[s, e]]  analysed time (hour / high-power rules, PV picks)
#   "low_all":   [[s, e]]  low-power stretches of all arrays together
#   "gate_notes": [str], "gate_hpe_failed": bool, "power_notes": [str],
#   "power":     {cam: CamPower as dict} | None,  "power_cov": [[s, e]] time it was read for
#   "rates":     {rate: [[s, e]]} | None,         "rates_cov": [[s, e]] time it was read for
# }

def _merge_cp(old: "dict | None", new: "dict | None", cov: list) -> dict:
    old = old or {}
    new = new or {}
    out = {}
    for f in CP_SPAN_FIELDS:
        out[f] = _replace_in(old.get(f), new.get(f), cov)
    dips = [d for d in old.get("dips", []) if not _in_spans(np.asarray([int(d[0])]), cov)[0]]
    dips += [d for d in new.get("dips", []) if _in_spans(np.asarray([int(d[0])]), cov)[0]]
    out["dips"] = sorted(([int(d[0]), int(d[1]), float(d[2])] for d in dips),
                         key=lambda d: d[0])
    for k in ("cam", "has_energy", "note", "whole_read", "failed", "energy_samples"):
        out[k] = new.get(k, old.get(k))
    if old and new:
        out["has_energy"] = bool(old.get("has_energy")) or bool(new.get("has_energy"))
        out["whole_read"] = bool(old.get("whole_read")) and bool(new.get("whole_read"))
        out["failed"] = bool(old.get("failed")) and bool(new.get("failed"))
        out["energy_samples"] = int(old.get("energy_samples") or 0) + \
            int(new.get("energy_samples") or 0)
    return out


def _merge_head(old: dict, new: dict, cov: list) -> dict:
    old = old or {}
    new = new or {}
    if new.get("looked_only"):
        # Looked at, nothing to judge and nothing read from the archiver (the whole piece
        # outside the analysed time): what was known stays; the time counts as read, so a
        # range shown across it is still judged with the archiver's full power.
        out = {k: v for k, v in old.items() if k not in ("version", "day")}
        out["covered"] = merge(list(old.get("covered", [])) + cov)
        out.setdefault("active", [])
        out.setdefault("low_all", [])
        out["power"] = old.get("power") or {}
        out["power_cov"] = merge(list(old.get("power_cov", [])) + cov)
        out["rates"] = old.get("rates") or {}
        out["rates_cov"] = merge(list(old.get("rates_cov", [])) + cov)
        return out
    out = dict(covered=merge(list(old.get("covered", [])) + cov))
    out["active"] = _replace_in(old.get("active"), new.get("active"), cov)
    out["low_all"] = _replace_in(old.get("low_all"), new.get("low_all"), cov)
    notes = list(old.get("gate_notes", []))
    notes += [n for n in new.get("gate_notes", []) if n not in notes]
    out["gate_notes"] = notes[-40:]
    out["gate_hpe_failed"] = bool(old.get("gate_hpe_failed")) or bool(new.get("gate_hpe_failed"))
    pn = list(old.get("power_notes", []))
    pn += [n for n in new.get("power_notes", []) if n not in pn]
    out["power_notes"] = pn[-40:]
    # Full power: replaced inside `cov` when the new result read it, else that time is
    # no longer known (the old answer belonged to the frames now replaced).
    if new.get("power") is not None:
        cams = set(old.get("power") or {}) | set(new["power"])
        out["power"] = {c: _merge_cp((old.get("power") or {}).get(c), new["power"].get(c), cov)
                        for c in cams}
        out["power_cov"] = merge(list(old.get("power_cov", [])) + cov)
    else:
        out["power"] = {c: _merge_cp(cp, None, cov) for c, cp in (old.get("power") or {}).items()} \
            or None
        out["power_cov"] = subtract(old.get("power_cov", []), cov)
    if new.get("rates") is not None:
        rates = set(old.get("rates") or {}) | set(new["rates"])
        out["rates"] = {r: _replace_in((old.get("rates") or {}).get(r), new["rates"].get(r), cov)
                        for r in rates}
        out["rates_cov"] = merge(list(old.get("rates_cov", [])) + cov)
    else:
        out["rates"] = {r: subtract(sp, cov) for r, sp in (old.get("rates") or {}).items()} \
            or None
        out["rates_cov"] = subtract(old.get("rates_cov", []), cov)
    return out


def _clip_head(h: dict, lo: int, hi: int) -> dict:
    out = dict(h)
    for k in ("covered", "active", "low_all", "power_cov", "rates_cov"):
        out[k] = clip(h.get(k, []), lo, hi)
    if h.get("power") is not None:
        out["power"] = {}
        for c, cp in h["power"].items():
            cp2 = dict(cp)
            for f in CP_SPAN_FIELDS:
                cp2[f] = clip(cp.get(f, []), lo, hi)
            cp2["dips"] = [d for d in cp.get("dips", []) if lo <= int(d[0]) < hi]
            out["power"][c] = cp2
    if h.get("rates") is not None:
        out["rates"] = {r: clip(sp, lo, hi) for r, sp in h["rates"].items()}
    return out
