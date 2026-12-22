"""Lab Assistant's night scan job (pulser_night.py) — offline, nothing is started.

Covers: the 02:00–05:00 window and once-per-night rule, the switches shared through
state.json, /pulser on|off|notify|now|help, the Webex summary from a last_run.json, the
room the summary goes to, and that a finished job marks the night done (a skipped one
does not).

Never touches the real %APPDATA%: APPDATA is pointed at a scratch folder first.
Run: python testing/test_pulser_night.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

_TMP = tempfile.mkdtemp(prefix="lab_assistant_night_test_")
os.environ["APPDATA"] = _TMP

import pulser_night as pn  # noqa: E402
import remote_launcher as rl  # noqa: E402

FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


class FakeWebex:
    listen_room_id = "LISTEN"

    def __init__(self):
        self.sent = []
        self.last_error = ""

    def post_text(self, md):
        self.sent.append(md)
        return True


check("state folder is the scratch one", str(pn.NIGHT_DIR).startswith(_TMP))

# --- the window ------------------------------------------------------------------
st = {"enabled": True}
check("01:59 not due", not pn.due(datetime(2026, 12, 11, 1, 59), st))
check("02:00 due", pn.due(datetime(2026, 12, 11, 2, 0), st))
check("04:59 due", pn.due(datetime(2026, 12, 11, 4, 59), st))
check("05:00 not due", not pn.due(datetime(2026, 12, 11, 5, 0), st))
check("10:00 not due (a daytime start never scans)",
      not pn.due(datetime(2026, 12, 11, 10, 0), st))
check("done tonight -> not due",
      not pn.due(datetime(2026, 12, 11, 3, 0), {"enabled": True, "last_night": "2026-12-11"}))
check("done last night -> due again",
      pn.due(datetime(2026, 12, 11, 3, 0), {"enabled": True, "last_night": "2026-12-10"}))
check("switched off -> not due", not pn.due(datetime(2026, 12, 11, 3, 0), {"enabled": False}))

# --- state file ------------------------------------------------------------------
check("defaults on", pn.load_state()["enabled"] and pn.load_state()["notify"])
pn.save_state(last_night="2026-12-11")
check("state survives a restart (read from disk)",
      json.loads(pn.STATE_FILE.read_text())["last_night"] == "2026-12-11")

# --- /pulser ---------------------------------------------------------------------
job = pn.NightJob(Path(HERE).parent)
wx = FakeWebex()
r = job.command(wx, {}, "off")
check("/pulser off", "off" in r and pn.load_state()["enabled"] is False)
r = job.command(wx, {}, "on")
check("/pulser on", pn.load_state()["enabled"] is True and "02:00" in r)
job.command(wx, {}, "notify off")
check("/pulser notify off", pn.load_state()["notify"] is False)
job.command(wx, {}, "notify on")
check("/pulser notify on", pn.load_state()["notify"] is True)
check("/pulser help", "/pulser now" in job.command(wx, {}, "help"))
check("/pulser nonsense -> help", "/pulser on" in job.command(wx, {}, "blah"))
check("/pulser now by day refused without days",
      "name" in job.command(wx, {}, "now", now=datetime(2026, 12, 11, 10, 0)))
check("/pulser now bad date",
      "not a date" in job.command(wx, {}, "now 11.12.", now=datetime(2026, 12, 11, 3, 0)))
check("/pulser (no result yet)", "No night scan has run yet" in job.command(wx, {}, ""))

# A started /pulser now goes through start(); stub it.
started = []
job.start = lambda w, s, a, night_of=None: (started.append(a), True)[1]
r = job.command(wx, {}, "now 2026-12-09", now=datetime(2026, 12, 11, 10, 0))
check("/pulser now with a day by day", started == [["2026-12-09"]] and "2026-12-09" in r)
r = job.command(wx, {}, "now", now=datetime(2026, 12, 11, 23, 0))
check("/pulser now at night without days", started[-1] == [] and "started" in r)
del job.start

# --- summary text ----------------------------------------------------------------
res = {"started": "2026-12-11T02:00:05", "status": "ok", "days": [
    {"day": "2026-12-10", "from": "07:00", "to": "21:00", "took_s": 4330, "cams": {
        "DA1": {"frames": 41230, "full_power_s": 34800, "stops": 3, "pulser_stops": 1,
                "blinks": 57, "dead": ["PC1C4"], "unreadable_hours": 0},
        "DA3": {"frames": 0, "full_power_s": 0, "stops": 0, "pulser_stops": 0,
                "blinks": 0, "dead": [], "unreadable_hours": 2}}}],
    "remaining": ["2026-12-09"], "errors": []}
txt = pn.summary_text(res)
check("summary names the day", "10.12." in txt and "07:00–21:00" in txt)
check("summary DA1 line: trips only", "DA1: 9 h 40 min at full power, 1 trip, "
                                      "57 blinks, dead: PC1C4" in txt)
check("summary: stops without a pulser are not mentioned", "stop" not in txt)
check("summary: 0 trips", "0 trips" in pn.cam_line("DA2", {
    "frames": 10, "full_power_s": 22070, "stops": 1, "pulser_stops": 0, "blinks": 0}))
check("summary DA3 no frames + unreadable", "DA3: no frames" in txt and "2 hours" in txt)
check("summary days left", "Not scanned yet" in txt and "09.12." in txt)
check("nothing", "nothing to do" in pn.summary_text({"status": "nothing", "started": "x"}))
check("skipped", "another night scan was running" in pn.summary_text(
    {"status": "skipped", "note": "another night scan was running"}))
check("error", "Failed: boom" in pn.summary_text({"status": "error", "note": "boom",
                                                  "days": []}))
check("ping line", "on, last 11.12. ok" in pn.ping_line({"enabled": True}, res))

# --- room ------------------------------------------------------------------------
rooms = {"webex_rooms": [{"name": "TEST", "room_id": "LISTEN"},
                         {"name": "PV testing", "room_id": "PVT"}]}
check("default room = TEST", pn.report_room(rooms) == "LISTEN")
check("named room", pn.report_room(dict(rooms, pulser_night_room="pv testing")) == "PVT")
check("unknown name -> listen room",
      pn.report_room(dict(rooms, pulser_night_room="nope")) == "")
wx = FakeWebex()
pn.post(wx, rooms, "hello")
check("post to the listen room", wx.sent == ["hello"])
# The alert room listens for commands: the summary still goes to TEST, never to Main.
moved = {"webex_rooms": [{"name": "TEST", "room_id": "TST", "listen": False},
                         {"name": "Main", "room_id": "LISTEN", "listen": True}]}
check("listen room moved to Main -> summary still to TEST", pn.report_room(moved) == "TST")
check("the room setting ships with a build",
      "pulser_night_room" in __import__("notify_provision").PROVISIONED_KEYS)

# --- a finished job marks the night; a skipped one does not ----------------------
pn.save_state(last_night="", notify=True)


class FakeProc:
    def __init__(self, hangs: bool = False):
        self.hangs = hangs              # an old build: its window waits for a click
        self.terminated = False

    def wait(self, timeout=None):
        if self.hangs and not self.terminated:
            raise pn.subprocess.TimeoutExpired("pm.exe", timeout)
        return 0

    def terminate(self):
        self.terminated = True


LAST_PROC = []


def run_job(result: "dict | None", hangs: bool = False) -> FakeWebex:
    pn.RESULT_FILE.parent.mkdir(parents=True, exist_ok=True)
    real_start = pn.start_process

    def fake_start(cmd, cwd):
        if result is not None:
            pn.RESULT_FILE.write_text(json.dumps(result), encoding="utf-8")
        p = FakeProc(hangs)
        LAST_PROC.append(p)
        return p
    pn.start_process = fake_start
    real_cmd = pn.command_line
    pn.command_line = lambda args, d: (["pm.exe", "--night-scan", *args], Path(_TMP))
    try:
        w = FakeWebex()
        j = pn.NightJob(Path(HERE).parent)
        j._run(w, {}, [], date(2026, 12, 11))
        return w, j
    finally:
        pn.start_process = real_start
        pn.command_line = real_cmd


now_iso = datetime.now().isoformat(timespec="seconds")
w, j = run_job({"started": now_iso, "status": "ok", "days": []})
check("finished -> night marked", pn.load_state()["last_night"] == "2026-12-11")
check("finished -> summary posted", len(w.sent) == 1)
pn.save_state(last_night="")
w, j = run_job({"started": now_iso, "status": "skipped",
                "note": "another night scan was running"})
check("skipped -> night not marked", pn.load_state()["last_night"] == "")
check("skipped -> retried later", j.next_try > 0)
w, j = run_job({"started": "2020-01-01T00:00:00", "status": "ok"})
check("stale result -> reported as an error", "without a result" in w.sent[-1])
pn.save_state(notify=False, last_night="")
w, j = run_job({"started": now_iso, "status": "ok", "days": []})
check("notify off -> nothing posted", w.sent == [])
pn.save_state(notify=True, last_night="")

# --- a program that ignores --night-scan (15 Dec 2026: v1.0.2 sat with its window open
# from 02:00 to 09:06): no log within LOG_WAIT_S -> stopped and reported at once ------
real_wait = pn.LOG_WAIT_S
pn.LOG_WAIT_S = 0.3
try:
    if pn.LOG_FILE.exists():
        os.utime(pn.LOG_FILE, (0, 0))          # an old log does not count
    pn.RESULT_FILE.write_text(json.dumps({"started": "2026-12-11T13:19:17",
                                          "status": "ok"}), encoding="utf-8")  # stale
    w, j = run_job(None, hangs=True)
finally:
    pn.LOG_WAIT_S = real_wait
check("no log -> process stopped", LAST_PROC[-1].terminated)
check("no log -> reported", w.sent and "did not start the night scan" in w.sent[-1])
check("no log -> night marked (said once)", pn.load_state()["last_night"] == "2026-12-11")

# --- which build: never one older than MIN_NIGHT_BUILD ---------------------------
root = Path(_TMP) / "dist"
for v in ("v1.0.1", "v1.0.2"):
    (root / v).mkdir(parents=True, exist_ok=True)
    (root / v / f"Pulser Monitor {v}.exe").write_text("x")
check("newest build found", pn.newest_build(root).parent.name == "v1.0.2")
check("v1.0.2 lacks the night scan", not pn.knows_night_scan(pn.newest_build(root)))
real_root, real_frozen = pn.BUILD_ROOT, getattr(sys, "frozen", None)
pn.newest_build.__defaults__ = (root,)
sys.frozen = True
try:
    got = pn.command_line([], Path(HERE).parent)
    check("frozen + old build -> reason, not a command",
          isinstance(got, str) and "v1.0.2" in got and "v1.0.3" in got)
    started_procs = []
    real_start = pn.start_process
    pn.start_process = lambda c, d: started_procs.append(c)
    pn.save_state(last_night="")
    w = FakeWebex()
    pn.NightJob(Path(HERE).parent)._run(w, {}, [], date(2026, 12, 12))
    pn.start_process = real_start
    check("old build -> nothing started", started_procs == [])
    check("old build -> told why", w.sent and "could not start" in w.sent[-1]
          and "v1.0.3" in w.sent[-1])
    check("old build -> said once a night", pn.load_state()["last_night"] == "2026-12-12")
    (root / "v1.0.3").mkdir()
    (root / "v1.0.3" / "Pulser Monitor v1.0.3.exe").write_text("x")
    got = pn.command_line(["2026-12-14"], Path(HERE).parent)
    check("v1.0.3 present -> it is started",
          isinstance(got, tuple) and "v1.0.3" in got[0][0] and got[0][1:] ==
          ["--night-scan", "2026-12-14"])
finally:
    pn.newest_build.__defaults__ = (real_root,)
    if real_frozen is None:
        del sys.frozen
    else:
        sys.frozen = real_frozen

# --- Lab Assistant wiring --------------------------------------------------------
check("startup shortcut renamed", rl._startup_shortcut().name == "Lab Assistant.lnk")
check("/ping has the night line", "Pulser night scan" in rl.ping_text(0.0, {"error": ""}))

print()
print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
