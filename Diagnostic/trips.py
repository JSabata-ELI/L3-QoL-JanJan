"""Trip record: every Warning/Alarm episode of every monitored PV, kept on disk.

A *trip* is one episode: from the moment a PV leaves OK until it is back on OK.
One row holds its start, end, the worst level reached (Warning or Alarm), the
reading furthest past the limit, the limit itself, the time spent at Alarm, the
rule in force and how many chat messages went out about it.

What decides the level is the same raw-threshold verdict the State column
shows (``PVRuntime.live_level``) with the same debounce as the alerts: a trip
starts after ``debounce`` readings in a row outside the limits and ends after
``debounce`` readings in a row back inside. A PV that comes back and leaves
again within ``merge_s`` stays ONE trip — a value hovering on its limit is one
event, not forty.

The record is kept whether alerting is armed or not: the Start button gates
messages, never the record (see feedback_reading_vs_alerting). It is kept
apart from the messages too, so a snooze, a quiet rule or a 'Never repeat'
changes nothing here.

No Qt in this module: the recorder, the filters and the statistics are plain
functions over plain data, tested in testing/test_trips.py.

Files, beside the program (like bot_history.jsonl):
  trips.jsonl       one finished trip per line, appended as it finishes
  trips_open.jsonl  the trips still going, rewritten when they change, so a
                    restart continues them instead of cutting them in two
"""
from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable, Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Prague")

WARNING, ALARM = 1, 2
LEVEL_NAME = {WARNING: "Warning", ALARM: "Alarm"}

# Back inside the limits for less than this and out again = the same trip.
MERGE_S = 120.0
# A finished trip waits this long before it is written, so the "Recovered"
# message (sent once OK has held for the stability time) is still counted.
KEEP_OPEN_S = 900.0
# A trip still open in trips_open.jsonl whose last reading is older than this
# when the program starts again is closed at that last reading: nobody knows
# what the PV did while the program was not running.
RESUME_MAX_GAP_S = 1800.0


@dataclass
class Trip:
    pv: str                              # PV name
    name: str = ""                       # display name
    group: str = ""
    units: str = ""
    start_ns: int = 0
    end_ns: int = 0                      # 0 = still going
    level: int = WARNING                 # worst level reached
    side: str = ""                       # "high" | "low" — which limit
    limit: Optional[float] = None        # the limit crossed at the worst level
    worst: Optional[float] = None        # reading furthest past that limit
    alarm_ns: int = 0                    # time spent at Alarm
    messages: int = 0                    # chat messages sent about it
    rule: str = ""                       # limits rule in force ("" = Global)
    note: str = ""                       # how it ended, when not by itself
    last_seen_ns: int = 0                # newest reading folded in
    # Working state, not shown: the level of the newest reading and the
    # lowest/highest reading outside the limits.
    cur_level: int = WARNING
    vmin: Optional[float] = None
    vmax: Optional[float] = None

    @property
    def ongoing(self) -> bool:
        return self.end_ns == 0

    def duration_ns(self, now_ns: int) -> int:
        return max(0, (self.end_ns or now_ns) - self.start_ns)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Trip":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def _side_and_limit(value: float, level: int, thr) -> tuple:
    """Which limit a reading at `level` is past: ("high"|"low", limit)."""
    if level >= ALARM:
        lo, hi = thr.alarm_low, thr.alarm_high
    else:
        lo, hi = thr.warn_low, thr.warn_high
    if hi is not None and value >= hi:
        return "high", hi
    if lo is not None and value <= lo:
        return "low", lo
    # Past the other level's limit only (e.g. an Alarm limit with no Warning
    # one on that side) — fall back to whichever bound is set.
    if hi is not None:
        return "high", hi
    return "low", lo


class TripRecorder:
    """Turns each poll's verdict per PV into trips.

    `update()` once per PV per poll, `tick()` once per poll; `finished` then
    holds the trips that are complete, which the caller writes and clears.
    `dirty` says the set of open trips changed and should be saved."""

    def __init__(self, debounce: int = 2, merge_s: float = MERGE_S,
                 keep_open_s: float = KEEP_OPEN_S):
        self.debounce = max(1, int(debounce))
        self.merge_s = float(merge_s)
        self.keep_open_s = float(keep_open_s)
        self.open: dict[str, Trip] = {}          # ongoing or just ended
        self._bad: dict[str, list] = {}          # pv -> [count, first_ns, first value, level]
        self._good: dict[str, list] = {}         # pv -> [count, first_ns]
        self.finished: list[Trip] = []
        self.dirty = False

    # --- per reading ----------------------------------------------------
    def update(self, pv: str, level: Optional[int], value: Optional[float],
               thr, now_ns: int, name: str = "", group: str = "",
               units: str = "", rule: str = "") -> None:
        """Fold one poll's verdict for one PV in. `level` None (no reading,
        not live, held after a rule change) changes nothing."""
        if level is None or value is None:
            return
        level = int(level)
        trip = self.open.get(pv)
        if trip is not None and trip.ongoing:
            self._update_ongoing(trip, level, value, thr, now_ns, units)
            return
        # No trip going (none at all, or one that just ended).
        if level == 0:
            self._bad.pop(pv, None)
            return
        run = self._bad.get(pv)
        if run is None:
            run = self._bad[pv] = [0, now_ns]
        run[0] += 1
        if run[0] < self.debounce:
            return
        first_ns = run[1]
        self._bad.pop(pv, None)
        if trip is not None and first_ns - trip.end_ns < self.merge_s * 1e9:
            # Out again right after it came back: the same trip goes on.
            trip.end_ns = 0
            trip.note = ""
            self._good.pop(pv, None)
            self._fold(trip, level, value, thr, now_ns)
            self.dirty = True
            return
        if trip is not None:
            self._finish(pv)
        trip = Trip(pv=pv, name=name or pv, group=group, units=units,
                    start_ns=first_ns, level=level, rule=rule,
                    last_seen_ns=first_ns, cur_level=level)
        self.open[pv] = trip
        self._fold(trip, level, value, thr, now_ns)
        self.dirty = True

    def _update_ongoing(self, trip: Trip, level: int, value: float, thr,
                        now_ns: int, units: str) -> None:
        if units and not trip.units:
            trip.units = units
        if level > 0:
            self._good.pop(trip.pv, None)
            self._fold(trip, level, value, thr, now_ns)
            return
        # Back inside the limits: the time up to now still counts.
        self._advance(trip, now_ns)
        run = self._good.get(trip.pv)
        if run is None:
            run = self._good[trip.pv] = [0, now_ns]
        run[0] += 1
        trip.cur_level = 0
        if run[0] >= self.debounce:
            self._good.pop(trip.pv, None)
            trip.end_ns = run[1]
            self.dirty = True

    def _advance(self, trip: Trip, now_ns: int) -> None:
        """Count the time since the last reading at the level it was at."""
        if trip.cur_level >= ALARM and now_ns > trip.last_seen_ns:
            trip.alarm_ns += now_ns - trip.last_seen_ns
        trip.last_seen_ns = max(trip.last_seen_ns, now_ns)

    def _fold(self, trip: Trip, level: int, value: float, thr,
              now_ns: int) -> None:
        self._advance(trip, now_ns)
        trip.cur_level = level
        trip.vmin = value if trip.vmin is None else min(trip.vmin, value)
        trip.vmax = value if trip.vmax is None else max(trip.vmax, value)
        # "Worst" is judged among the readings at the trip's worst level, with
        # the limit they were judged by (a rule change can move the limit).
        side, lim = _side_and_limit(value, level, thr)
        if level > trip.level:
            trip.level = level
            trip.side, trip.limit, trip.worst = side, lim, value
            self.dirty = True
        elif level == trip.level:
            if trip.worst is None:
                trip.side, trip.limit, trip.worst = side, lim, value
            elif side == trip.side and (
                    (side == "high" and value > trip.worst)
                    or (side == "low" and value < trip.worst)):
                trip.worst, trip.limit = value, lim

    # --- per poll ---------------------------------------------------------
    def tick(self, now_ns: int) -> None:
        """Write out trips that ended long enough ago."""
        for pv, trip in list(self.open.items()):
            if not trip.ongoing and \
                    now_ns - trip.end_ns >= self.keep_open_s * 1e9:
                self._finish(pv)

    def stop(self, pv: str, now_ns: int, note: str) -> None:
        """The PV is no longer judged (alerting off for it, limits removed,
        PV deleted): an ongoing trip ends here."""
        self._bad.pop(pv, None)
        self._good.pop(pv, None)
        trip = self.open.get(pv)
        if trip is None:
            return
        if trip.ongoing:
            self._advance(trip, now_ns)
            trip.end_ns = now_ns
            trip.note = note
        self._finish(pv)

    def note_message(self, pv: str) -> None:
        """One chat message about this PV went out."""
        trip = self.open.get(pv)
        if trip is not None:
            trip.messages += 1
            self.dirty = True

    def _finish(self, pv: str) -> None:
        trip = self.open.pop(pv, None)
        if trip is not None:
            self.finished.append(trip)
            self.dirty = True

    # --- restart ----------------------------------------------------------
    def snapshot(self) -> list[dict]:
        return [t.to_dict() for t in self.open.values()]

    def restore(self, rows: Iterable[dict], now_ns: int,
                max_gap_s: float = RESUME_MAX_GAP_S) -> None:
        """Take back the trips that were open when the program stopped. One
        whose last reading is too old is closed at that reading."""
        for d in rows:
            try:
                trip = Trip.from_dict(d)
            except TypeError:
                continue
            if not trip.pv or not trip.start_ns:
                continue
            if now_ns - (trip.last_seen_ns or trip.start_ns) > max_gap_s * 1e9:
                if trip.ongoing:
                    trip.end_ns = trip.last_seen_ns or trip.start_ns
                    trip.note = "program was not running"
                self.finished.append(trip)
            else:
                self.open[trip.pv] = trip
        self.dirty = True


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

class TripStore:
    """trips.jsonl + trips_open.jsonl. Writing goes through `submit` (the
    program's file-writer thread); reading happens once, at start."""

    def __init__(self, folder: Path,
                 submit: Callable[[Callable[[], None]], None] | None = None):
        self.done_path = Path(folder) / "trips.jsonl"
        self.open_path = Path(folder) / "trips_open.jsonl"
        self._submit = submit or (lambda job: job())

    @staticmethod
    def _read(path: Path) -> list[dict]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except OSError:
            return []
        out = []
        for ln in lines:
            try:
                d = json.loads(ln)
            except ValueError:
                continue                     # a half-written last line
            if isinstance(d, dict) and d.get("pv"):
                out.append(d)
        return out

    def load_done(self) -> list[Trip]:
        out = []
        for d in self._read(self.done_path):
            try:
                out.append(Trip.from_dict(d))
            except TypeError:
                continue
        return out

    def load_open(self) -> list[dict]:
        return self._read(self.open_path)

    def append(self, trips: list[Trip]) -> None:
        if not trips:
            return
        text = "".join(json.dumps(t.to_dict(), ensure_ascii=False) + "\n"
                       for t in trips)
        path = self.done_path

        def job():
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
        self._submit(job)

    def write_open(self, rows: list[dict]) -> None:
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        path = self.open_path

        def job():
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        self._submit(job)


# ---------------------------------------------------------------------------
# Filtering and statistics
# ---------------------------------------------------------------------------

def overlaps(trip: Trip, windows: list[tuple[int, int]], now_ns: int) -> bool:
    """True if the trip touches any (start_ns, end_ns) window."""
    end = trip.end_ns or now_ns
    return any(trip.start_ns < hi and end >= lo for lo, hi in windows)


def filter_trips(trips: Iterable[Trip], now_ns: int,
                 windows: Optional[list[tuple[int, int]]] = None,
                 level: Optional[int] = None, group: str = "",
                 text: str = "") -> list[Trip]:
    """The trips matching every filter given. `level` = only that level;
    `text` = every word must appear in the display name or PV name (any
    case), so a fragment gives every PV it fits."""
    words = [w for w in (text or "").lower().split() if w]
    out = []
    for t in trips:
        if windows is not None and not overlaps(t, windows, now_ns):
            continue
        if level is not None and t.level != level:
            continue
        if group and t.group != group:
            continue
        if words:
            hay = f"{t.name} {t.pv}".lower()
            if not all(w in hay for w in words):
                continue
        out.append(t)
    return out


@dataclass
class PVStats:
    pv: str
    name: str
    group: str = ""
    trips: int = 0
    alarms: int = 0
    warnings: int = 0
    total_ns: int = 0
    alarm_ns: int = 0
    longest_ns: int = 0
    messages: int = 0
    last_start_ns: int = 0
    ongoing: int = 0

    @property
    def mean_ns(self) -> int:
        return self.total_ns // self.trips if self.trips else 0


def stats_by_pv(trips: Iterable[Trip], now_ns: int) -> list[PVStats]:
    """One row per PV, most trips first."""
    rows: dict[str, PVStats] = {}
    for t in trips:
        s = rows.get(t.pv)
        if s is None:
            s = rows[t.pv] = PVStats(pv=t.pv, name=t.name, group=t.group)
        d = t.duration_ns(now_ns)
        s.trips += 1
        s.alarms += t.level >= ALARM
        s.warnings += t.level == WARNING
        s.total_ns += d
        s.alarm_ns += t.alarm_ns
        s.longest_ns = max(s.longest_ns, d)
        s.messages += t.messages
        s.ongoing += t.ongoing
        if t.start_ns > s.last_start_ns:
            s.last_start_ns = t.start_ns
            s.name = t.name or s.name
            s.group = t.group or s.group
    return sorted(rows.values(), key=lambda s: (-s.trips, -s.total_ns, s.name))


def totals(trips: list[Trip], now_ns: int) -> dict:
    return {
        "trips": len(trips),
        "alarms": sum(t.level >= ALARM for t in trips),
        "warnings": sum(t.level == WARNING for t in trips),
        "ongoing": sum(t.ongoing for t in trips),
        "total_ns": sum(t.duration_ns(now_ns) for t in trips),
        "messages": sum(t.messages for t in trips),
        "pvs": len({t.pv for t in trips}),
    }


def local_day(ns: int) -> date:
    return datetime.fromtimestamp(ns / 1e9, TZ).date()


def per_day(trips: Iterable[Trip]) -> dict[date, list[int]]:
    """{day: [warnings, alarms]} by the day each trip started (Prague)."""
    out: dict[date, list[int]] = {}
    for t in trips:
        row = out.setdefault(local_day(t.start_ns), [0, 0])
        row[1 if t.level >= ALARM else 0] += 1
    return out


def day_span(first: date, last: date) -> list[date]:
    n = (last - first).days
    return [first + timedelta(days=i) for i in range(max(0, n) + 1)]


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def fmt_time(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, TZ).strftime("%d.%m.%Y %H:%M:%S")


def fmt_span(ns: int) -> str:
    """'3 d 4 h', '5 h 12 min', '45 min', '30 s'."""
    s = int(max(0, ns) / 1e9)
    days, rem = divmod(s, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min"
    return f"{secs} s"


def fmt_num(x: Optional[float]) -> str:
    if x is None:
        return ""
    if x == 0 or abs(x) >= 0.1:
        return f"{x:.1f}"
    return f"{x:.3g}"


CSV_COLUMNS = ("Start", "End", "Duration (min)", "Display name", "PV",
               "Group", "Level", "Worst value", "Limit", "Side", "Units",
               "Time in Alarm (min)", "Messages", "Rule", "Note")


def to_csv(trips: list[Trip], now_ns: int) -> str:
    """The trips as CSV text (semicolon-separated, decimal comma — what Excel
    opens directly on a Czech PC)."""
    def num(x):
        return "" if x is None else f"{x:g}".replace(".", ",")

    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for t in trips:
        w.writerow([
            fmt_time(t.start_ns),
            "ongoing" if t.ongoing else fmt_time(t.end_ns),
            num(round(t.duration_ns(now_ns) / 60e9, 2)),
            t.name, t.pv, t.group, LEVEL_NAME.get(t.level, str(t.level)),
            num(t.worst), num(t.limit), t.side, t.units,
            num(round(t.alarm_ns / 60e9, 2)), t.messages,
            t.rule or "Global", t.note,
        ])
    return buf.getvalue()
