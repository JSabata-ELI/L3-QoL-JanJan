"""Lab Assistant's command handling and the canteen file guard — offline.

Covers: /run silent while the app answers it, "already starting" instead of a
second launch, the "no longer running" line said once, /ping, one /food at a
time, `/food skip [N|off]`, two threads spending one ordering code, and the
okbase_capture save path (which used to die on an undefined name).

Never touches the real %APPDATA%: APPDATA is pointed at a scratch folder first.
Run: python testing/test_listener_commands.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from datetime import date, datetime
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

_TMP = tempfile.mkdtemp(prefix="diag_listener_test_")
os.environ["APPDATA"] = _TMP

import alerting  # noqa: E402
import okbase_menu  # noqa: E402
import remote_launcher as rl  # noqa: E402

FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


class FakeWebex:
    def __init__(self):
        self.sent = []
        self.last_error = ""

    def post_text(self, md):
        self.sent.append(md)
        return True


# --- /run ----------------------------------------------------------------------
state = {"running": False, "tracking": False}
rl.is_app_running = lambda: state["running"]
rl.is_tracking = lambda: state["tracking"]

check("app closed -> launch", rl.run_reply({}) is None)
state["running"] = True
check("app open, its commands on -> silent", rl.run_reply({}) == "")
check("app open, its commands off -> listener answers",
      "already running" in (rl.run_reply({"webex_commands_enabled": False}) or ""))
state["running"] = False


class FakeProc:
    def poll(self):
        return None


proc = FakeProc()
rl._set_launch(proc)
check("second /run while starting -> already starting",
      "already starting" in (rl.run_reply({}) or ""))
rl._end_launch(proc)
check("after the report -> launch again", rl.run_reply({}) is None)
rl._set_launch(proc)
rl._launch["deadline"] = time.monotonic() - 1
check("past the deadline -> not starting any more", not rl.launch_in_progress())

# --- the "no longer running" line ---------------------------------------------
DEAD_PID = 999_999_99      # no such process
alerting.write_run_status(pid=DEAD_PID, monitoring=True,
                          pid_start=133_000_000_000_000_000)
wx = FakeWebex()
check("vanished tracking app -> posted", rl.check_stopped(wx) and len(wx.sent) == 1)
check("text says how to restart", "/run" in wx.sent[0] and "no longer" in wx.sent[0])
check("not posted twice", not rl.check_stopped(wx) and len(wx.sent) == 1)
check("marked in the status file",
      alerting.read_run_status().get("stop_reported") == DEAD_PID)
alerting.write_run_status(pid=DEAD_PID + 1, monitoring=False, stop_reported=None)
check("not tracking -> nothing said", not rl.check_stopped(wx))
alerting.write_run_status(pid=os.getpid(), monitoring=True,
                          pid_start=alerting.process_start_time(os.getpid()))
check("alive -> nothing said", not rl.check_stopped(wx))
alerting.write_run_status(pid=os.getpid(), monitoring=True, pid_start=12345)
check("PID reused by another process -> counts as gone",
      not alerting.status_pid_alive(alerting.read_run_status()))
alerting.clear_run_status(only_pid=os.getpid() + 1)
check("clear for another PID keeps the file", alerting.read_run_status() != {})
alerting.clear_run_status(only_pid=os.getpid())
check("clear for our PID removes it", alerting.read_run_status() == {})

# --- /ping ---------------------------------------------------------------------
text = rl.ping_text(time.monotonic() - 3 * 3600 - 120, {"error": "", "error_at": 0})
check("ping: uptime", "3 h 2 min" in text)
check("ping: app state", "not running" in text)
check("ping: polls ok", "polls OK" in text)
text = rl.ping_text(time.monotonic(), {"error": "HTTP 403", "error_at": time.monotonic()})
check("ping: poll error shown", "HTTP 403" in text)

# --- one /food at a time -------------------------------------------------------
gate = threading.Event()
rl._food_answer = lambda rest, s, e: (gate.wait(5), "menu")[1]
rl._reload_okbase_settings = lambda s: False
wx = FakeWebex()
check("first /food starts", rl.start_food_job(wx, "", {}, "a@b"))
check("second /food while busy refused", not rl.start_food_job(wx, "", {}, "a@b"))
check("busy reported", rl.food_busy())
gate.set()
for _ in range(100):
    if not rl.food_busy():
        break
    time.sleep(0.02)
check("job posted its reply", wx.sent == ["menu"])
check("free again afterwards", not rl.food_busy())

# --- /food skip -----------------------------------------------------------------
P = okbase_menu.parse_food_args
check("skip -> 1 day", P("skip").mode == "skip" and P("skip").skip_days == 1)
check("skip 5 -> 5 days", P("skip 5").skip_days == 5)
check("skip off -> 0", P("skip off").mode == "skip" and P("skip off").skip_days == 0)
check("skip nonsense -> error", bool(P("skip banana").error))
MON = datetime(2026, 10, 5, 9, 0)
reply = okbase_menu.answer_food_skip(P("skip 5", MON.date()), MON)
check("skip 5 stored until Friday",
      okbase_menu.load_user_settings().get("okbase_remind_skip_until") == "2026-10-09")
check("skip 5 reply names the day", "Fri 9.10." in reply)
ON = {"okbase_enabled": True}
check("reminder held off on Wednesday",
      not okbase_menu.lunch_reminder_due(ON, datetime(2026, 10, 7, 9, 0)))
check("reminder back the Monday after",
      okbase_menu.lunch_reminder_due(ON, datetime(2026, 10, 12, 9, 0)))
check("answer_food routes skip too",
      "back on" in okbase_menu.answer_food("skip off", {}, MON))
check("skip off clears it",
      not okbase_menu.load_user_settings().get("okbase_remind_skip_until"))
check("today's skip", "today" in okbase_menu.answer_food("skip", {}, MON))

# --- two threads spending the same code -------------------------------------------
codes, blob = okbase_menu.new_order_codes(3)
okbase_menu.save_user_settings({"okbase_order_codes": blob})
results = []


def spend():
    results.append(okbase_menu.spend_order_code({}, codes[0])[0])


threads = [threading.Thread(target=spend) for _ in range(2)]
for t in threads:
    t.start()
for t in threads:
    t.join()
check("one code spent exactly once", sorted(results) == [False, True])
check("two codes left", okbase_menu.codes_left(okbase_menu.load_user_settings()) == 2)
# A cookie save running alongside must not bring the spent code back.
okbase_menu.save_user_settings({"okbase_session_cookie": "x"})
check("cookie save keeps the code spent",
      not okbase_menu.code_on_list({}, codes[0])
      and okbase_menu.code_on_list({}, codes[1]))
check("lock file released",
      not okbase_menu.user_settings_path().with_suffix(".lock").exists())

# --- okbase_capture save path ---------------------------------------------------------
import okbase_capture as cap  # noqa: E402

saved = {}
paste = os.path.join(_TMP, "paste.txt")
with open(paste, "w", encoding="utf-8") as f:
    f.write("curl ...")
cap.om = SimpleNamespace(**{k: getattr(okbase_menu, k) for k in dir(okbase_menu)
                            if not k.startswith("__")})
cap.om.read_paste = lambda text: SimpleNamespace(
    problem="", source="a file", base="", jar={}, cookies="SID=1",
    filter_body=None, user_id="7", canteen_id="")
cap.om.describe_cookies = lambda jar: []
cap.om.session_from_cookie = lambda cookies, base: (object(), "")
today = date.today().isoformat()
cap.om.fetch_weeks = lambda *a, **k: ({today: []}, {"f": 1}, "")
cap.om.save_user_settings = lambda values: (saved.update(values), "")[1]
cap.om.build_cache = lambda *a, **k: {}
cap.om.write_cache = lambda cache, paths: ""
cap.om.local_cache_path = lambda: os.path.join(_TMP, "menu.json")
cap.om.shared_cache_path = lambda *a, **k: None
cap.encrypt_secret = lambda s: "enc:" + s
try:
    rc = cap.main(["okbase_capture.py", "--file", paste])
except Exception as exc:  # noqa: BLE001
    rc = f"raised {exc!r}"
check("okbase_capture reaches the save", rc == 0)
check("cookie saved encrypted", saved.get("okbase_session_cookie") == "enc:SID=1")

print()
print("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
