"""
pulser_night.py — Lab Assistant's nightly job: start Pulser Monitor's night scan.

Between 02:00 and 05:00 (local time) Lab Assistant starts the newest built Pulser Monitor
with `--night-scan`. Pulser Monitor, without a window, scans every day of the last week its
data library still lacks — the same scan as its Scan button — and writes what came of it to
%APPDATA%\\PulserMonitor\\night\\last_run.json. When it ends, a short summary is posted to
Webex (when that is switched on).

Qt-free and small on purpose: Lab Assistant is the always-on process, and the scan itself
(numpy, images, Qt) lives in the Pulser Monitor process it starts.

The switches are kept in %APPDATA%\\PulserMonitor\\night\\state.json, shared with Pulser
Monitor's own "Night scan" section (pm_night.py there reads and writes the same file):
    enabled      the night scan runs at all
    notify       the summary is posted to Webex
    last_night   the date of the morning the night scan last ran (done once per night)

Webex: `/pulser` (last result), `/pulser on|off`, `/pulser notify on|off`,
`/pulser now [YYYY-MM-DD …]`, `/pulser help`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

NIGHT_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "PulserMonitor" / "night"
STATE_FILE = NIGHT_DIR / "state.json"
RESULT_FILE = NIGHT_DIR / "last_run.json"
LOG_FILE = NIGHT_DIR / "last_log.txt"
STATE_DEFAULTS = {"enabled": True, "notify": True}

BUILD_ROOT = Path(r"C:\Dev\dist\Pulser Monitor")
VERSION_RE = re.compile(r"^v(\d+)(?:\.(\d+))*$")
# The first build that knows `--night-scan`. An older one ignores the flag and just opens
# its window, which then sits there until somebody closes it (15 Dec 2026: v1.0.2 was
# started at 02:00, nothing was scanned, the failure was reported at 09:06).
MIN_NIGHT_BUILD = (1, 0, 3)
# A started Pulser Monitor writes its night log first thing. No log after this long: it
# is not doing a night scan, so it is stopped and reported at once.
LOG_WAIT_S = 300

# The night: the scan is begun only inside this window of local hours, never on the
# first pass after a daytime start. A scan already running when it closes runs on —
# Pulser Monitor itself begins no new day after 06:00 (`--stop-at`).
NIGHT_FROM_H = 2
NIGHT_TO_H = 5
# A run Pulser Monitor skipped (another night scan was still running): try again after this.
# An open Pulser Monitor window no longer stops it (11 Dec 2026).
RETRY_S = 15 * 60

NIGHT_WORDS = ("/pulser",)

_HELP = ("🌙 **Pulser night scan** — every night between 02:00 and 05:00 I start Pulser "
         "Monitor without a window; it scans every day of the last week its library still "
         "lacks, exactly as its Scan button does.\n"
         "- `/pulser` — the last night's result and the switches\n"
         "- `/pulser on` / `/pulser off` — the night scan itself\n"
         "- `/pulser notify on` / `off` — this summary every morning (trips = stops a "
         "pulser caused)\n"
         "- `/pulser now` — scan the missing days now (by day only the days you "
         "name: `/pulser now 2026-12-09`)")


# ── the shared state file ───────────────────────────────────────────────────────────────

def load_state() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    out = dict(STATE_DEFAULTS)
    out.update(data)
    return out


def save_state(**changes) -> dict:
    st = load_state()
    st.update(changes)
    try:
        NIGHT_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_FILE)
    except OSError as e:
        print(f"[lab_assistant] night scan: could not save {STATE_FILE}: {e}")
    return st


def load_result() -> dict:
    try:
        data = json.loads(RESULT_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# ── when ────────────────────────────────────────────────────────────────────────────────

def in_night(now: datetime) -> bool:
    return NIGHT_FROM_H <= now.hour < NIGHT_TO_H


def due(now: datetime, state: dict) -> bool:
    """Time to begin tonight's scan: switched on, inside the night window, not yet done
    this night. `last_night` is written when a scan has ENDED, so a PC restarted half-way
    tries again the same night."""
    return (bool(state.get("enabled", True)) and in_night(now)
            and state.get("last_night") != now.date().isoformat())


# ── which Pulser Monitor ────────────────────────────────────────────────────────────────

def _version_key(name: str) -> "tuple[int, ...] | None":
    if not VERSION_RE.match(name):
        return None
    try:
        return tuple(int(p) for p in name[1:].split("."))
    except ValueError:
        return None


def newest_build(root: Path = BUILD_ROOT) -> "Path | None":
    """The .exe of the highest version folder under `root` (one that really holds one)."""
    if not root.is_dir():
        return None
    cands = []
    try:
        for d in root.iterdir():
            key = _version_key(d.name) if d.is_dir() else None
            if key is None:
                continue
            exe = next(iter(sorted(d.glob("*.exe"))), None)
            if exe is not None:
                cands.append((key, exe))
    except OSError:
        return None
    return max(cands, key=lambda c: c[0])[1] if cands else None


def knows_night_scan(exe: Path) -> bool:
    """The build's version folder is at least MIN_NIGHT_BUILD."""
    key = _version_key(exe.parent.name)
    return key is not None and key >= MIN_NIGHT_BUILD


def _version_txt(key: tuple) -> str:
    return "v" + ".".join(str(k) for k in key)


def command_line(args: list, app_dir: Path) -> "tuple[list, Path] | str | None":
    """([program, …, '--night-scan', *args], working folder) — the newest build, or, when
    this assistant runs from source, the Pulser Monitor source beside its folder.
    A str is the reason nothing can be started (the newest build is too old); None: no
    Pulser Monitor at all."""
    exe = newest_build()
    if exe is not None and knows_night_scan(exe):
        return [str(exe), "--night-scan", *args], exe.parent
    if not getattr(sys, "frozen", False):
        src = app_dir.parent / "Pulser Monitor" / "main.py"
        if src.exists():
            py = Path(sys.executable)
            pyw = py.with_name("pythonw.exe")
            return [str(pyw if pyw.exists() else py), str(src), "--night-scan", *args], \
                src.parent
    if exe is not None:
        return (f"the newest Pulser Monitor build is {exe.parent.name}; the night scan "
                f"needs {_version_txt(MIN_NIGHT_BUILD)} or newer — build a new version")
    return None


def wait_for_log(proc, since: float, wait_s: float = None) -> bool:
    """True once the night log has been written after `since` (a time.time()), or the
    process has ended by itself; False when `wait_s` passed without either."""
    wait_s = LOG_WAIT_S if wait_s is None else wait_s
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        try:
            if LOG_FILE.stat().st_mtime >= since - 2:
                return True
        except OSError:
            pass
        try:
            proc.wait(timeout=min(5.0, max(0.05, end - time.monotonic())))
            return True
        except subprocess.TimeoutExpired:
            pass
    return False


def start_process(cmd: list, cwd: Path) -> subprocess.Popen:
    """Started out of the way: no console, below-normal priority (its measuring processes
    inherit it), and a window — there is none — would not take the focus."""
    flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
             | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    si = None
    if hasattr(subprocess, "STARTUPINFO"):
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 4                     # SW_SHOWNOACTIVATE
    return subprocess.Popen(cmd, cwd=str(cwd), creationflags=flags, startupinfo=si,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


# ── the summary ─────────────────────────────────────────────────────────────────────────

def _span(seconds) -> str:
    s = max(0, int(seconds or 0))
    h, rest = divmod(s, 3600)
    m = rest // 60
    return f"{h} h {m} min" if h else f"{m} min"


def _day_txt(day: str) -> str:
    try:
        return datetime.strptime(day, "%Y-%m-%d").strftime("%a %d.%m.")
    except (TypeError, ValueError):
        return str(day)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def cam_line(label: str, c: dict) -> str:
    """One array's line. Only trips are counted — stops a pulser caused (pulser trip, dead
    pulser, restart attempt). A stop with no pulser to blame is left out: one short stop
    of 2–3 min, all four arrays in the same second, comes nearly every day (Dec 2026)
    and is not a diode fault."""
    if not c.get("frames"):
        line = f"- {label}: no frames"
    else:
        trips = int(c.get("pulser_stops", 0))
        line = (f"- {label}: {_span(c.get('full_power_s'))} at full power, "
                f"{_plural(trips, 'trip', 'trips')}"
                f", {_plural(int(c.get('blinks', 0)), 'blink', 'blinks')}")
    dead = c.get("dead") or []
    if dead:
        line += ", dead: " + ", ".join(dead)
    if c.get("unreadable_hours"):
        line += f" — ⚠ {_plural(int(c['unreadable_hours']), 'hour', 'hours')} unreadable"
    return line


def summary_text(res: dict) -> str:
    """The Webex message for one night scan (`last_run.json`)."""
    status = res.get("status", "")
    note = res.get("note") or ""
    if not res:
        return "🌙 Pulser night scan: no result was written."
    if status == "nothing":
        return ("🌙 Pulser night scan: nothing to do — every day of the last week is "
                "already in the library.")
    if status == "skipped":
        return f"🌙 Pulser night scan skipped: {note or 'see the log'}."
    lines = []
    for d in res.get("days") or []:
        lines.append(f"🌙 **Pulser night scan — {_day_txt(d.get('day', ''))}** "
                     f"({d.get('from', '')}–{d.get('to', '')}), took {_span(d.get('took_s'))}")
        for label in sorted(d.get("cams") or {}):
            lines.append(cam_line(label, d["cams"][label]))
    if not lines:
        lines.append("🌙 **Pulser night scan**")
    left = res.get("remaining") or []
    if left:
        lines.append("⏭ Not scanned yet (next night): "
                     + ", ".join(_day_txt(x) for x in left))
    if status == "error":
        lines.append(f"❌ Failed: {note or 'see the log'}")
    for e in (res.get("errors") or [])[:3]:
        if e and e not in note:
            lines.append(f"⚠ {e[:200]}")
    return "\n".join(lines)


def status_text(state: "dict | None" = None, res: "dict | None" = None,
                running: bool = False) -> str:
    state = load_state() if state is None else state
    res = load_result() if res is None else res
    head = (f"🌙 Night scan **{'on' if state.get('enabled', True) else 'off'}**, "
            f"Webex summary **{'on' if state.get('notify', True) else 'off'}**"
            + (" — a scan is running now." if running else "."))
    if not res.get("started"):
        return head + "\nNo night scan has run yet."
    try:
        when = datetime.fromisoformat(res["started"]).strftime("%d.%m. %H:%M")
    except (TypeError, ValueError):
        when = str(res["started"])
    return head + f"\nLast one started {when}:\n" + summary_text(res)


def ping_line(state: "dict | None" = None, res: "dict | None" = None) -> str:
    state = load_state() if state is None else state
    res = load_result() if res is None else res
    on = "on" if state.get("enabled", True) else "off"
    if not res.get("started"):
        return f"- Pulser night scan: {on}, not run yet"
    try:
        when = datetime.fromisoformat(res["started"]).strftime("%d.%m.")
    except (TypeError, ValueError):
        when = "?"
    return f"- Pulser night scan: {on}, last {when} {res.get('status', '?')}"


# ── room ────────────────────────────────────────────────────────────────────────────────

# Pulser messages belong in the testing room only ("PV alerts, diagnostics -TESTING", named
# TEST in Settings → Webex rooms); the alert room gets PV alerts and nothing else (17 Dec
# 2026). Changed in Settings → Webex rooms → "Pulser night scan goes to".
DEFAULT_REPORT_ROOM = "TEST"


def report_room(settings: dict) -> str:
    """The room the summary goes to: `pulser_night_room` (a room's name in Settings →
    Webex rooms; TEST when not set). A name no room has: the room Lab Assistant listens
    in. '' = the listen room."""
    want = str(settings.get("pulser_night_room") or DEFAULT_REPORT_ROOM).strip().lower()
    for r in settings.get("webex_rooms") or []:
        if str(r.get("name") or "").strip().lower() == want and r.get("room_id"):
            return r["room_id"]
    return ""


def post(webex, settings: dict, markdown: str) -> bool:
    room = report_room(settings)
    if not room or room == getattr(webex, "listen_room_id", ""):
        return webex.post_text(markdown)
    try:
        import requests
        from alerting import WEBEX_MESSAGES_URL
        r = requests.post(WEBEX_MESSAGES_URL, headers=webex._bot_headers(),
                          json={"roomId": room, "markdown": markdown},
                          timeout=getattr(webex, "timeout", 10.0))
        return 200 <= r.status_code < 300
    except Exception as e:  # noqa: BLE001
        print(f"[lab_assistant] night scan: could not post ({e})")
        return False


# ── the job ─────────────────────────────────────────────────────────────────────────────

class NightJob:
    """One night scan at a time, run on its own thread so the poll loop never waits."""

    def __init__(self, app_dir: Path):
        self.app_dir = app_dir
        self._lock = threading.Lock()
        self._thread: "threading.Thread | None" = None
        self.next_try = 0.0              # monotonic; after a skipped night (PM open)

    def running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def upkeep(self, webex, settings: dict, now: "datetime | None" = None) -> bool:
        """Called on every pass of the poll loop. True when a scan was started."""
        now = now or datetime.now()
        if self.running() or time.monotonic() < self.next_try:
            return False
        if not due(now, load_state()):
            return False
        return self.start(webex, settings, [], night_of=now.date())

    def start(self, webex, settings: dict, args: list,
              night_of: "date | None" = None) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._thread = threading.Thread(
                target=self._run, args=(webex, settings, list(args), night_of),
                daemon=True, name="pulser-night")
            self._thread.start()
            return True

    def _run(self, webex, settings: dict, args: list, night_of) -> None:
        try:
            got = command_line(args, self.app_dir)
            if got is None or isinstance(got, str):
                why = got or f"no built Pulser Monitor under {BUILD_ROOT}"
                msg = f"🌙 Pulser night scan could not start: {why}."
                # No emoji in the print: a cp1252 console cannot write one.
                print(f"[lab_assistant] night scan could not start: "
                      f"{why.encode('ascii', 'replace').decode()}")
                if night_of is not None:
                    save_state(last_night=night_of.isoformat())
                if load_state().get("notify", True):
                    post(webex, settings, msg)
                return
            cmd, cwd = got
            print(f"[lab_assistant] night scan: starting {Path(cmd[0]).name} "
                  f"{' '.join(cmd[1:])}")
            t0 = datetime.now()
            proc = start_process(cmd, cwd)
            no_log = not wait_for_log(proc, time.time())
            if no_log:
                # Not a night scan (a program that ignores --night-scan opens its window
                # and waits for somebody to close it): stopped now, reported now.
                try:
                    proc.terminate()
                except OSError:
                    pass
            code = proc.wait()
            res = load_result()
            try:
                fresh = datetime.fromisoformat(res.get("started", "")) >= t0.replace(
                    microsecond=0)
            except (TypeError, ValueError):
                fresh = False
            if no_log and not fresh:
                res = {"started": t0.isoformat(timespec="seconds"), "status": "error",
                       "note": (f"Pulser Monitor did not start the night scan (no log "
                                f"after {LOG_WAIT_S // 60} min) — stopped"),
                       "days": []}
            elif not fresh:
                res = {"started": t0.isoformat(timespec="seconds"), "status": "error",
                       "note": f"Pulser Monitor ended (exit code {code}) without a result",
                       "days": []}
            print(f"[lab_assistant] night scan: {res.get('status')} "
                  f"(exit code {code}). {res.get('note') or ''}")
            if res.get("status") == "skipped" and night_of is not None:
                # Another night scan was running: tried again in a while, still tonight.
                self.next_try = time.monotonic() + RETRY_S
            elif night_of is not None:
                save_state(last_night=night_of.isoformat(), last_status=res.get("status"))
            # A skipped night that will be tried again tonight is not worth a message.
            retry_tonight = (res.get("status") == "skipped" and night_of is not None
                             and in_night(datetime.now() + timedelta(seconds=RETRY_S)))
            if load_state().get("notify", True) and not retry_tonight:
                post(webex, settings, summary_text(res))
        except Exception as e:  # noqa: BLE001 - a thread must never die loudly
            print(f"[lab_assistant] night scan error: {e}")

    # ── /pulser ────────────────────────────────────────────────────────────────────────
    def command(self, webex, settings: dict, rest: str,
                now: "datetime | None" = None) -> str:
        """The reply to `/pulser …` ('' = nothing to post)."""
        now = now or datetime.now()
        words = rest.lower().split()
        if not words or words[0] in ("status", "stats", "last"):
            return status_text(running=self.running())
        if words[0] in ("help", "?"):
            return _HELP
        if words[0] in ("on", "off"):
            save_state(enabled=words[0] == "on")
            return (f"🌙 Night scan switched **{words[0]}**."
                    + (" Next run between 02:00 and 05:00." if words[0] == "on" else ""))
        if words[0] == "notify" and len(words) > 1 and words[1] in ("on", "off"):
            save_state(notify=words[1] == "on")
            return f"🌙 Webex summary of the night scan switched **{words[1]}**."
        if words[0] == "now":
            days = words[1:]
            for d in days:
                try:
                    datetime.strptime(d, "%Y-%m-%d")
                except ValueError:
                    return f"⚠ `{d}` is not a date — write it as 2026-12-09."
            if not days and not (in_night(now) or now.hour >= 22):
                return ("⚠ A scan of the whole last week slows this PC down for an hour "
                        "or more, so by day it runs only for days named: "
                        "`/pulser now 2026-12-09`.")
            if self.running():
                return "⏳ A night scan is already running."
            if not self.start(webex, settings, days):
                return "⏳ A night scan is already running."
            return ("▶️ Pulser night scan started"
                    + (f" for {', '.join(days)}" if days else "")
                    + ". I post the result when it has finished.")
        return "❓ " + _HELP
