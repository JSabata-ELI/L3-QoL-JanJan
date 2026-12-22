"""
Lab Assistant (until Dec 2026 "Diagnostic Webex listener"): the always-on
helper that launches the Diagnostic app (main.py) on command, and every night
starts Pulser Monitor's night scan (pulser_night.py).

Meant to run continuously in the background — separate from main.py so a
command can be answered even while the app itself is closed (main.py's own
command listener, in monitor_tab.py, only runs once the app is already open).
Reuses the bot token / room / allowlist configured in monitor_config.json
(PV Monitor -> Settings -> Notifications -> Webex) so there is only one bot
identity to manage.

Deliberately Qt-free and importing only alerting.WebexNotifier (no PySide6,
no matplotlib) so it stays a lightweight, always-on process.

Command (send in the room marked "Listen for commands"): /run
("/rundiagnostic" is still accepted — it is what this listener used to answer to.)
Also: /ping (always answered here — is the listener alive, what is the app
doing), /food while the app is closed, /pulser (the night scan: last result,
on/off, summary on/off, start now — see pulser_night.py), and one unprompted
line when an app that was tracking has vanished without a clean close.

Every night between 02:00 and 05:00 it starts the newest built Pulser Monitor
with --night-scan (no window): the days of the last week its library lacks are
scanned exactly as its Scan button does, and a short summary is posted here.

In a room with other people in it the command must TAG THE BOT first —
"@Diagnostics /run". Webex shows a bot only the messages that mention
it (the Messages API answers 403 for the rest), so an untagged command never
arrives here at all, which looks exactly like this listener not running. The
leading mention is stripped below before the command is matched.

What /run does, in order:
  1. Picks the NEWEST BUILT version under C:\\Dev\\dist\\Diagnostic (v1.0.7,
     v1.0.8, …) and starts its .exe. That build carries its own libraries in
     `_internal`, so nothing has to be installed for it to run. Only when there
     is no build at all does it fall back to the source main.py next to this
     file, run with pythonw.
  2. Asks for monitoring to arm itself on that launch (DIAGNOSTIC_START_MONITORING),
     so "/run" gives a program that is actually tracking, without any setting
     having to be turned on for good.
  3. WAITS until the app reports it is tracking and only then replies "done".
     The waiting happens on its own thread, so the bot keeps answering while a
     cold start takes its minute.

To run at Windows logon:
    pythonw.exe "<this file's full path>" --install-startup
drops a shortcut in the current user's Startup folder (no admin rights needed);
--uninstall-startup removes it again. Nothing is installed unless asked.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import memstats
import notify_provision
import pulser_night
from alerting import (WebexNotifier, read_run_status, status_pid_alive,
                      write_run_status)
from cpva_api import get_app_dir

# Where this listener's own files live. get_app_dir is the app's one rule for
# it (the exe's folder when frozen, this file's folder otherwise) and is used
# rather than a second copy of the same three lines. It matters here: built as
# a single-file exe, __file__ points into the temporary folder Windows unpacks
# the bundle into, so monitor_config.json would be looked for in a directory
# that is empty and thrown away — the listener would report "not configured"
# on a PC where it is configured perfectly well.
APP_DIR = get_app_dir()
CONFIG_FILE = APP_DIR / "monitor_config.json"
LOCK_FILE = APP_DIR / "diagnostic.lock"
MAIN_SCRIPT = APP_DIR / "main.py"

# Where the built versions live. Each vX.Y.Z folder is a complete, runnable copy
# (exe + its `_internal` libraries), so starting one needs nothing installed on
# the PC — which is the point of preferring a build over the source.
BUILD_ROOT = Path(r"C:\Dev\dist\Diagnostic")
VERSION_RE = re.compile(r"^v(\d+)(?:\.(\d+))*$")
# How the builder names the copy of the entry script it puts in a version
# folder: "Diagnostic v1.0.7.py". Nothing else there is named that way.
ENTRY_COPY_RE = re.compile(r" v\d+(?:\.\d+)*\.py$", re.IGNORECASE)

COMMANDS = ("/run", "/rundiagnostic")
# The canteen menu, answered from the saved copy (okbase_menu.py) — no OKbase
# sign-in happens here. This listener answers it only while the app is CLOSED:
# the app answers its own /food, and both replying would double every menu.
FOOD_COMMANDS = ("/food", "/menu", "/lunch")
# Answered by this listener ALWAYS, also while the app is open: it is the way
# to tell "the listener is dead" from "nobody tagged the bot".
PING_COMMANDS = ("/ping",)
POLL_FETCH_COUNT = 20

# How long to wait for a launched app to report that it is tracking. A cold
# start pays for importing PySide6 and matplotlib off a cold file cache
# and can take the better part of a minute; the app answers as soon as it is up,
# so this ceiling only decides when to stop hoping.
READY_TIMEOUT_S = 240
READY_POLL_S = 2

# This listener is the process that really stays up for weeks, so its console
# gets a memory line once an hour: its own committed memory (does it grow?) and
# how full the PC's commit limit is (RAM + page file promised to everything —
# the limit that, once reached, stops any program from starting).
MEM_LOG_INTERVAL_S = 3600.0


def _split_command(raw: str | None) -> tuple[str, str]:
    """(command_word, everything_after_it) with the @mention taken off.

    The mention strip is the part that matters. In a group space Webex only
    delivers messages that @mention the bot, and it puts that mention INTO the
    text — the room shows "@Diagnostics /run" and the API hands over
    "Diagnostics /run". Comparing the whole string to the command therefore
    never matched in the one kind of room where the tag is compulsory, and the
    command looked ignored (fixed 2026-08-19). monitor_tab does the same strip
    for its own commands.

    Only the first word has to be the command, so a trailing "please" or a full
    stop does not lose it — and the rest is handed back, because `/food week`
    needs its argument.
    """
    text = (raw or "").strip()
    if "/" in text and not text.startswith("/"):
        text = text[text.index("/"):]
    parts = text.split()
    if not parts:
        return "", ""
    return parts[0].lower().rstrip(".,!:;"), " ".join(parts[1:])


def _pid_alive(pid: int) -> bool:
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    return False


def is_app_running() -> bool:
    """Is a copy of the app up right now?

    The shared status file is asked FIRST because it is the only answer that
    holds whichever way the app was started — from the source folder here or
    from a build under C:\\Dev\\dist. The lock file beside this script is only
    a fallback for a copy started by an older version that did not write the
    status file yet.
    """
    # status_pid_alive also checks the process start time recorded with the
    # PID, so a PID Windows has handed to another program after a crash does
    # not read as "Diagnostic is running" for ever.
    if status_pid_alive(read_run_status()):
        return True
    if not LOCK_FILE.exists():
        return False
    try:
        pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        return False
    if _pid_alive(pid):
        return True
    LOCK_FILE.unlink(missing_ok=True)   # stale lock from a crashed run
    return False


def is_tracking() -> bool:
    """Is the running app actually monitoring (not just open)?"""
    st = read_run_status()
    return bool(st.get("monitoring")) and status_pid_alive(st)


def _filetime_text(ft) -> str:
    """'08.12. 07:42' for a Windows FILETIME (100 ns ticks since 1601), or ""."""
    try:
        secs = (int(ft) - 116444736000000000) / 1e7
        return datetime.fromtimestamp(secs).strftime("%d.%m. %H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def stopped_message(status: dict) -> str:
    """The chat line for an app that was tracking and is gone, or "" when there
    is nothing to say (not tracking, still alive, or already reported)."""
    pid = status.get("pid")
    if not isinstance(pid, int) or not status.get("monitoring"):
        return ""
    if status.get("stop_reported") == pid:
        return ""
    if status_pid_alive(status):
        return ""
    started = _filetime_text(status.get("pid_start"))
    when = f", started {started}" if started else ""
    return ("⚠️ Diagnostic is no longer running (it was tracking" + when
            + "). Send `@Diagnostics /run` to start it again.")


def check_stopped(webex) -> bool:
    """Post the "no longer running" line once per vanished app. True if posted.

    The run-status file is removed on a clean close, so a file that still says
    "tracking" while its process is gone means the app did not close normally
    (a crash, a kill, a PC restart). Marked in the same file once said, so a
    restarted listener does not say it again."""
    if launch_in_progress():
        return False
    status = read_run_status()
    text = stopped_message(status)
    if not text:
        return False
    if webex.post_text(text):
        write_run_status(stop_reported=status.get("pid"))
        return True
    return False


# The one launch this listener has under way: a second `/run` while a cold
# start is still loading must not start a second copy. Guarded because
# _wait_and_report clears it from its own thread.
_launch_lock = threading.Lock()
_launch: dict = {"proc": None, "deadline": 0.0}


def launch_in_progress() -> bool:
    with _launch_lock:
        proc = _launch["proc"]
        if proc is None:
            return False
        if time.monotonic() >= _launch["deadline"]:
            _launch["proc"] = None
            return False
        return True


def _set_launch(proc) -> None:
    with _launch_lock:
        _launch["proc"] = proc
        _launch["deadline"] = time.monotonic() + READY_TIMEOUT_S


def _end_launch(proc) -> None:
    with _launch_lock:
        if _launch["proc"] is proc:
            _launch["proc"] = None


def _version_key(name: str) -> "tuple[int, ...] | None":
    """(1, 0, 7) for "v1.0.7", None for a folder that is not a version.
    Compared as numbers, so v1.0.10 correctly beats v1.0.9 — sorting the names
    as text would not."""
    if not VERSION_RE.match(name):
        return None
    try:
        return tuple(int(p) for p in name[1:].split("."))
    except ValueError:
        return None


def newest_build() -> "Path | None":
    """The .exe of the highest version folder under BUILD_ROOT, or None.

    A version folder only counts when it really holds an exe — a half-finished
    or emptied build directory must not shadow the working version below it.
    """
    if not BUILD_ROOT.is_dir():
        return None
    candidates = []
    try:
        for d in BUILD_ROOT.iterdir():
            if not d.is_dir():
                continue
            key = _version_key(d.name)
            if key is None:
                continue
            exe = next((e for e in sorted(d.glob("*.exe"))), None)
            if exe is not None:
                candidates.append((key, exe))
    except OSError:
        return None
    if not candidates:
        return None
    return max(candidates, key=lambda c: c[0])[1]


def _source_script() -> "Path | None":
    """The app's own .py beside this listener, when there is one.

    Two spellings, because this listener ships in two places: `main.py` in the
    source folder, and `Diagnostic v1.0.7.py` in a built version folder, where
    the builder renames the entry script after the version. Without the second
    spelling the exe would have no fallback at all on a PC that has no
    C:\\Dev\\dist — which is every PC but this one.
    """
    if MAIN_SCRIPT.exists():
        return MAIN_SCRIPT
    # In a build folder every module of the app sits beside the entry copy, so
    # "some .py that is not me" would just as happily pick shared_pvs.py. Only
    # the entry copy carries the version in its name — that is the whole match.
    cands = sorted(q for q in APP_DIR.glob("*.py") if ENTRY_COPY_RE.search(q.name))
    return cands[-1] if cands else None


def _python_runner() -> "Path | None":
    """An interpreter that can run the source, or None when there is none.

    Frozen, `sys.executable` is THIS listener — starting the source with it
    would relaunch the listener with a file name as an argument instead of
    opening the app. So when frozen the answer is a real python from PATH, or
    nothing at all.
    """
    if not getattr(sys, "frozen", False):
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe")   # no console window flashing up
        return pyw if pyw.exists() else py
    from shutil import which
    found = which("pythonw") or which("python")
    return Path(found) if found else None


def launch_diagnostic() -> "tuple[subprocess.Popen | None, str]":
    """Start the app. Returns (process, what was started) for the reply text.

    The environment variable asks that launch — and only that launch — to arm
    monitoring, so "/run" delivers a program that is tracking without the
    Settings checkbox having to be left on for every manual start too.
    """
    env = dict(os.environ)
    env["DIAGNOSTIC_START_MONITORING"] = "1"

    exe = newest_build()
    if exe is not None:
        try:
            p = subprocess.Popen([str(exe)], cwd=str(exe.parent), env=env)
            return p, f"{exe.parent.name} ({exe.name})"
        except OSError as e:
            print(f"[lab_assistant] cannot start {exe}: {e}")

    # No build (or it would not start) — run the source next to this listener.
    script = _source_script()
    runner = _python_runner()
    if script is None:
        why = f"no built version under {BUILD_ROOT} and no source script beside me"
    elif runner is None:
        why = f"no built version under {BUILD_ROOT} and no Python to run the source with"
    else:
        why = ""
    if why:
        print(f"[lab_assistant] {why}")
        return None, why
    # A console python (the frozen fallback when no pythonw is on PATH) would
    # open a console window beside the app; the app is windowed and needs none.
    flags = 0
    if runner.name.lower() != "pythonw.exe":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        p = subprocess.Popen([str(runner), str(script)],
                             cwd=str(APP_DIR), env=env, creationflags=flags)
        return p, f"source {script.name}"
    except OSError as e:
        print(f"[lab_assistant] cannot start {script}: {e}")
        return None, str(e)


def _wait_and_report(webex: WebexNotifier, proc: "subprocess.Popen", what: str) -> None:
    """_report_launch, then the launch is no longer "under way" — whatever the
    ending, so the next `/run` is answered normally."""
    try:
        _report_launch(webex, proc, what)
    finally:
        _end_launch(proc)


def _report_launch(webex: WebexNotifier, proc: "subprocess.Popen", what: str) -> None:
    """Wait for the launched app to say it is tracking, then post the result.

    Runs on its own thread: a cold start can take a minute and the poll loop
    must keep answering meanwhile — a bot that goes deaf while it works looks
    exactly like a bot that has died.

    Four distinct endings, because each needs a different reaction — and the
    process handle is what tells the last two apart. A build made BEFORE the
    run-status file existed starts perfectly well and simply never reports, and
    without the handle that is indistinguishable from a program that died on
    startup; the operator would go looking for a crash that never happened.
    """
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if is_tracking():
            webex.post_text(f"✅ Done — Diagnostic is running and tracking. [{what}]")
            return
        if proc.poll() is not None and not is_app_running():
            webex.post_text(
                "❌ Diagnostic quit right after starting "
                f"(exit code {proc.returncode}). [{what}]")
            return
        time.sleep(READY_POLL_S)

    if is_app_running():
        webex.post_text(
            "⚠️ Diagnostic is running, but tracking did not arm itself — "
            "send `@Diagnostics /start` to arm it (or use the Start "
            f"monitoring button). [{what}]")
    elif proc.poll() is None:
        webex.post_text(
            "⚠️ Diagnostic is running but does not report its state — this "
            "build is older than that feature. Rebuild Diagnostic. "
            f"[{what}]")
    else:
        webex.post_text(
            f"❌ Diagnostic did not come up within {READY_TIMEOUT_S} s. [{what}]")


def _save_okbase_cookies(cookies: str, settings: dict | None = None) -> None:
    """Store a renewed OKbase session in the Windows account's own file.

    Not in monitor_config.json: that file sits next to the program, and the
    program has several homes (source, and every version under C:\\Dev\\dist), so
    a sign-in written there would be invisible to all the others — see
    okbase_menu.OKBASE_KEYS.

    Only ever called while Diagnostic is closed (see _menu_upkeep): if the app
    were open it would hold its own copy in memory, so the two must never both
    write.

    `settings` is the live dict main() holds, and it MUST be given: the file was
    being updated while the dict was not, so this process renewed a session,
    saved it, and then went straight back to using the original paste on the next
    tick. It limped along only because the revive path works, and it died the
    moment that stopped.
    """
    if not cookies:
        return
    try:
        import okbase_menu
        from secrets_util import encrypt_secret, resolve_secret
        stored = okbase_menu.load_user_settings().get("okbase_session_cookie", "")
        if resolve_secret(stored) == cookies:
            return
        encrypted = encrypt_secret(cookies)
        problem = okbase_menu.save_user_settings(
            {"okbase_session_cookie": encrypted})
        if settings is not None:
            settings["okbase_session_cookie"] = encrypted
        print(f"[lab_assistant] could not save the OKbase session: {problem}"
              if problem else "[lab_assistant] OKbase session renewed and saved.")
    except Exception as e:  # noqa: BLE001 - never worth stopping the loop for
        print(f"[lab_assistant] could not save the OKbase session: {e}")


def _reload_okbase_settings(settings: dict) -> bool:
    """Pick up a sign-in pasted in while this listener is running.

    Updates the dict IN PLACE and never rebinds it: main() holds this exact
    object and hands it to both _menu_upkeep and _food_answer, so a fresh dict
    would heal neither. Diagnostic's own _reload_okbase_sign_in does the same job
    for the app; without this the listener kept using whatever sign-in it read at
    startup and a re-paste needed the listener restarted to take effect.

    Only okbase.json is re-read, not the whole of load_webex_settings(): the bot
    token and the room do not change under a running listener, and re-reading
    monitor_config.json every pass would be disk traffic for nothing.

    Returns True when the sign-in itself moved.
    """
    try:
        import okbase_menu
        disk = okbase_menu.load_user_settings()
    except Exception:  # noqa: BLE001 - never worth stopping the loop for
        return False
    if not disk:
        return False
    before = settings.get("okbase_session_cookie") or ""
    settings.update(disk)
    return bool(disk.get("okbase_session_cookie")) and \
        disk.get("okbase_session_cookie") != before


def _menu_upkeep(settings: dict, state: dict, webex=None) -> None:
    """Keep the canteen sign-in alive, and read the menu once a day.

    This is why a pasted OKbase session does not have to be refilled by hand:
    the session dies of being UNUSED, and this process is the one that is always
    up. Diagnostic does the same job while it is open, so this stands down while
    the app is running — exactly like /food itself.
    """
    if not settings.get("okbase_enabled"):
        return
    if is_app_running():
        return
    try:
        import okbase_menu
    except Exception:  # noqa: BLE001
        return

    # ONE clock for both jobs. A due-but-failing fetch used to skip this check,
    # so a dead sign-in was retried on every pass of the poll loop — every 10 s,
    # not every 10 min — and said so in the console each time.
    now = time.monotonic()
    if now < state.get("next_try", 0.0):
        return
    every = max(60.0, float(settings.get("okbase_keepalive_min")
                            or okbase_menu.KEEPALIVE_MINUTES_DEFAULT) * 60.0)
    state["next_try"] = now + every

    # Behind the interval gate on purpose: once per keepalive, not once per pass
    # of the 5 s poll loop.
    if _reload_okbase_settings(settings):
        print("[lab_assistant] picked up a renewed OKbase sign-in.")
        state["ok"] = None          # a fresh paste is a fresh chance to report

    today = datetime.now()
    due_fetch = (state.get("day") != today.date().isoformat()
                 and today.hour >= int(settings.get("okbase_refresh_hour", 6) or 0))

    # The lunch reminder first — it has a deadline; the menu read waits a tick.
    if (webex is not None
            and state.get("lunch_day") != today.date().isoformat()
            and okbase_menu.lunch_reminder_due(settings, today)):
        out = {}
        verdict, err = okbase_menu.check_lunch_today(settings, today, out)
        _save_okbase_cookies(out.get("cookies", ""), settings)
        _report_menu_state(state, not verdict, err)
        if verdict == okbase_menu.REMIND_SEND:
            # Marked only once the message is really out: marking first meant a
            # failed post cost that day its reminder for good. Not marked, the
            # next keepalive tick tries again.
            if webex.post_text(okbase_menu.lunch_reminder_text(settings, today)):
                state["lunch_day"] = today.date().isoformat()
                okbase_menu.mark_lunch_reminded(today)
                print("[lab_assistant] lunch check for today: reminder sent.")
            else:
                print(f"[lab_assistant] lunch reminder could not be posted "
                      f"({webex.last_error}); will try again.")
        elif verdict:
            state["lunch_day"] = today.date().isoformat()
            okbase_menu.mark_lunch_reminded(today)
            print(f"[lab_assistant] lunch check for today: {verdict}.")
        return

    if due_fetch:
        out: dict = {}
        cache, err = okbase_menu.refresh(settings, session_out=out)
        no_menu = okbase_menu.is_no_menu(err)
        if cache:
            state["day"] = today.date().isoformat()
            print(f"[lab_assistant] canteen menu: read "
                  f"{len(cache.get('days') or {})} day(s) from OKbase.")
        elif no_menu:
            # Answered by a signed-in portal: nothing published (holidays).
            # Asked for today; the next try is tomorrow's read.
            state["day"] = today.date().isoformat()
            print(f"[lab_assistant] canteen menu: {err}.")
        _save_okbase_cookies(out.get("cookies", ""), settings)
        _report_menu_state(state, not cache and not no_menu, err)
        return

    cookies, err = okbase_menu.keepalive(settings)
    _save_okbase_cookies(cookies, settings)
    _report_menu_state(state, bool(err), err)


def _report_menu_state(state: dict, failed: bool, err: str) -> None:
    """Write to the console only when the outcome CHANGES.

    At one attempt every ten minutes, repeating the same line would bury the
    console — and the chat is never told at all: the canteen menu is not
    something anybody waits on, so it answers when asked and stays quiet
    otherwise.
    """
    ok = not failed
    was = state.get("ok")
    if ok == was:
        return
    state["ok"] = ok
    if ok:
        if was is False:      # not on the first success of a fresh start
            print("[lab_assistant] canteen sign-in works again.")
        return
    print(f"[lab_assistant] canteen menu: reading it failed — {err}")
    # Nothing is posted to the chat about it. The canteen menu is a convenience
    # nobody is waiting on, so an unprompted "the sign-in has expired" is pure
    # noise; it belongs in the answer to /status and /food, which is where a
    # person is actually asking. This console line is the whole record.


def _food_order(req, settings: dict, email: str, om) -> str:
    """`/food order` / `/food cancel` from the listener. Never raises.

    Runs on the /food worker thread (see _start_food_job): with a lapsed
    sign-in it can take a minute and more, and on the poll loop that left
    `/run` unanswered all that time.
    """
    if req.error:
        return f"⚠ {req.error}"
    # Read live: the number typed back is resolved against the PORTAL's list,
    # so a list from hours ago would have somebody order by a number that no
    # longer points at the meal they read.
    cache, _err = _fresh_cache(om, settings)
    day = req.day or om.next_food_day(cache)
    if req.mode == "order" and not req.picks:
        # Changes nothing, so no password — same reasoning as the app's copy.
        return (om.answer_food(day.isoformat(), cache)
                + "\n\nPick with `/food order " + day.strftime("%d.%m.")
                + " 1 pin:yourword` (main course 1), or `… soup 2 main 1 "
                  "pin:yourword`.")
    allowed, why = om.may_order(settings, email, req.password)
    if not allowed:
        return f"⛔ {why}."
    if not settings.get("okbase_enabled"):
        return ("⚠ The canteen menu is switched off in Settings, so I cannot "
                "order anything.")
    out: dict = {}

    def attempt(s):
        o = om.change_order(
            s, day, req.picks, req.mode == "cancel", session_out=out,
            authorise=lambda: om.spend_order_code(s, req.password))
        return o, o.error

    import edge_cdp
    outcome, _err, note = edge_cdp.retry_signed_in(settings, attempt)
    if note:
        print(f"[lab_assistant] canteen sign-in, tried by itself: {note}")
    _save_okbase_cookies(out.get("cookies", ""), settings)
    if outcome.already:
        # Nothing changed, no code spent — answer with the day's list, which is
        # what the person was choosing from.
        return (om.render_already_ordered(outcome, req.lang) + "\n\n"
                + om.answer_food(outcome.day, cache))
    reply = om.render_order_outcome(outcome, req.mode == "cancel", req.lang)
    if note and note != edge_cdp.SIGNED_IN_AGAIN and outcome.error:
        reply += "\n\n" + edge_cdp.renewal_note(note)
    if not outcome.error:
        left = om.codes_left(settings)
        if left <= om.CODES_LOW_AT:
            reply += (f"\n\n_{left} ordering code(s) left — make a new list in "
                      "Settings → Canteen menu._")
        # Read the week again so the saved copy — the one the app and `/food
        # orders` both read — agrees with what was just done.
        om.refresh(settings)
    return reply


def _fresh_cache(om, settings: dict) -> tuple[dict, str]:
    """The menu read from OKbase now; the saved copy if that fails.

    Every reading reply goes through here, so nobody is handed a menu from
    hours ago as though it were today's. A read that fails is not a refusal —
    the saved copy is still the answer, and it carries its own note about how
    old it is — so the reason comes back as the second value for the caller to
    put underneath. Reading the portal only works where the saved sign-in
    decrypts, because the credentials belong to one Windows account.

    An expired sign-in is renewed on the spot (edge_cdp.quiet_renew) and the
    read tried once more; what that attempt did comes back in the error slot
    when it is worth a line under the menu, already worded for the chat
    (it starts with "_").
    """
    note = ""
    try:
        import edge_cdp
        cache, err, note = edge_cdp.retry_signed_in(settings, om.refresh)
        if note:
            print(f"[lab_assistant] canteen sign-in, tried by itself: {note}")
            note = edge_cdp.renewal_note(note)
    except Exception as e:  # noqa: BLE001 - must keep listening no matter what
        cache, err = {}, str(e)
    if cache:
        return cache, note
    return om.load_cache(settings), note or err


def _food_here(settings: dict) -> bool:
    """False when the listen room has its "/food" box unticked (Settings →
    Webex rooms). Same rule as the app's, so the two can never disagree."""
    try:
        import okbase_menu
        return okbase_menu.food_in_listen_room(settings)
    except Exception:  # noqa: BLE001 - an unreadable rule keeps the old behaviour
        return True


def _food_off_text() -> str:
    try:
        import okbase_menu
        return okbase_menu.FOOD_OFF_HERE
    except Exception:  # noqa: BLE001
        return "🍽 `/food` is not available in this room."


def _food_answer(args: str, settings: dict, email: str = "") -> str:
    """The /food reply, read from OKbase and falling back to the saved menu.

    Imported here rather than at the top so a problem in the menu reader can
    never stop this listener doing its main job, which is starting the app.

    `/food order` and `/food cancel` are done here too — the person asking for
    lunch should not have to start the app first — but only for the sender the
    canteen sign-in belongs to, and never from the words alone: the day's state
    is read from the portal at that moment (see okbase_menu.change_order).
    """
    try:
        import okbase_menu
    except Exception as e:  # noqa: BLE001
        return f"⚠ I cannot read the menu right now ({e})."
    try:
        req = okbase_menu.parse_food_args(args)
        if req.mode == "skip":
            return okbase_menu.answer_food_skip(req)
        if req.mode in ("order", "cancel"):
            return _food_order(req, settings, email, okbase_menu)
        wanted = "" if req.mode == "refresh" else args
        cache, err = _fresh_cache(okbase_menu, settings)
        text = okbase_menu.answer_food(wanted, cache)
        if err.startswith("_"):
            text += f"\n\n{err}"         # the sign-in note, worded already
        elif err:
            text += f"\n\n_Could not read OKbase again: {err}_"
        return text
    except Exception as e:  # noqa: BLE001 - must keep listening no matter what
        return f"⚠ I could not put the menu together ({e})."


# One /food at a time, on its own thread. A lapsed sign-in makes a /food read
# sign in again first (up to a minute and more), and on the poll loop that
# meant `/run` went unanswered all that time.
_food_lock = threading.Lock()
_food_thread: "threading.Thread | None" = None


def food_busy() -> bool:
    with _food_lock:
        return _food_thread is not None and _food_thread.is_alive()


def _food_job(webex, rest: str, settings: dict, email: str) -> None:
    try:
        # A sign-in pasted in a minute ago must not have to wait for the next
        # keepalive before `/food refresh` can use it.
        _reload_okbase_settings(settings)
        webex.post_text(_food_answer(rest, settings, email))
    except Exception as e:  # noqa: BLE001 - a thread must never die loudly
        print(f"[lab_assistant] /food error: {e}")


def start_food_job(webex, rest: str, settings: dict, email: str) -> bool:
    """Start answering a /food on its own thread. False when one is running."""
    global _food_thread
    with _food_lock:
        if _food_thread is not None and _food_thread.is_alive():
            return False
        _food_thread = threading.Thread(
            target=_food_job, args=(webex, rest, settings, email),
            daemon=True, name="food")
        _food_thread.start()
        return True


def _fmt_span(seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


def ping_text(started_mono: float, poll_state: dict,
              now_mono: "float | None" = None) -> str:
    """The `/ping` reply: is the listener alive, how big, what the app is doing."""
    now_mono = time.monotonic() if now_mono is None else now_mono
    if is_tracking():
        app = "running and tracking"
    elif is_app_running():
        app = "running, not tracking"
    elif launch_in_progress():
        app = "starting"
    else:
        app = "not running"
    lines = [f"🏓 Lab Assistant up {_fmt_span(now_mono - started_mono)}.",
             f"- Diagnostic: {app}"]
    try:
        lines.append(pulser_night.ping_line())
    except Exception:  # noqa: BLE001
        pass
    try:
        lines.append(f"- Memory: {memstats.short_line()}")
    except Exception:  # noqa: BLE001
        pass
    err = poll_state.get("error") or ""
    if err:
        ago = _fmt_span(now_mono - float(poll_state.get("error_at") or now_mono))
        lines.append(f"- Last Webex poll error {ago} ago: {err[:160]}")
    else:
        lines.append("- Webex polls OK")
    return "\n".join(lines)


def run_reply(settings: dict) -> "str | None":
    """What the listener says to `/run` when it must not launch, or None when it
    should launch. "" means: stay silent (the app answers it itself)."""
    if launch_in_progress():
        return "⏳ Diagnostic is already starting — I will report when it is up."
    if not is_app_running():
        return None
    # The open app answers /run itself while its own command listener is on;
    # both replying put every answer in the room twice.
    if settings.get("webex_commands_enabled", True):
        return ""
    if is_tracking():
        return "ℹ️ Diagnostic is already running and tracking."
    return ("ℹ️ Diagnostic is already running, but not tracking — send "
            "`@Diagnostics /start` to arm it (or use the Start monitoring "
            "button).")


def load_webex_settings() -> dict:
    settings = {}
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                settings = json.load(f).get("settings") or {}
        except Exception:
            settings = {}
    # Same precedence as the app: channels baked into the build win, so this
    # watcher works on a PC that has never opened Settings.
    settings.update(notify_provision.load())
    # …and the canteen sign-in comes from the Windows account's own file, so
    # this exe and every build of the app share one (see okbase_menu).
    try:
        import okbase_menu
        settings.update(okbase_menu.load_user_settings())
    except Exception:  # noqa: BLE001 - /run must work with or without the menu
        pass
    return settings


def build_webex(settings: dict) -> WebexNotifier:
    rooms = settings.get("webex_rooms", [])
    room_ids = [r["room_id"] for r in rooms if r.get("enabled") and r.get("room_id")]
    listen_room_id = next(
        (r["room_id"] for r in rooms if r.get("listen") and r.get("room_id")), "")
    return WebexNotifier(
        mode=settings.get("webex_mode", "webhook"),
        bot_token=settings.get("webex_bot_token", ""),
        room_ids=room_ids, listen_room_id=listen_room_id,
        timeout=float(settings.get("http_timeout_s", 10.0)))


def main() -> None:
    try:
        ctypes.windll.kernel32.SetConsoleTitleW(APP_NAME)
    except Exception:  # noqa: BLE001
        pass
    settings = load_webex_settings()
    webex = build_webex(settings)
    if not webex.can_listen():
        print("[lab_assistant] Webex bot not configured for listening "
              "(need bot mode + a room with 'Listen for commands' checked "
              "in PV Monitor Settings). Exiting.")
        return

    allow = [e.lower() for e in settings.get("webex_command_allowlist", [])]
    poll_s = max(1, int(settings.get("webex_command_poll_s", 5)))

    bot_id = webex.get_me_id()
    last_id = None
    primed = False
    print(f"[lab_assistant] listening in room {webex.listen_room_id} "
          f"every {poll_s}s — send '{COMMANDS[0]}' to launch Diagnostic, "
          f"'{FOOD_COMMANDS[0]}' for the canteen menu.")

    mem_start = memstats.read()
    started = time.monotonic()
    next_mem = started
    print(f"[lab_assistant] {memstats.long_line(mem_start)}")
    # Canteen upkeep state: when the menu was last read, when the sign-in is
    # next due a touch, and whether it worked last time.
    menu_state: dict = {"day": "", "next_try": 0.0, "ok": None}
    # The last Webex poll error and when it happened, for /ping.
    poll_state: dict = {"error": "", "error_at": 0.0}
    # Pulser Monitor's night scan, begun between 02:00 and 05:00 (pulser_night).
    night = pulser_night.NightJob(APP_DIR)

    while True:
        now = time.monotonic()
        if now >= next_mem:
            next_mem = now + MEM_LOG_INTERVAL_S
            # First pass falls due immediately; skip it, the baseline was just
            # printed above.
            if now > started:
                snap = memstats.read()
                since = mem_start.proc_commit if mem_start else None
                up = int((now - started) / 3600)
                print(f"[lab_assistant] {memstats.long_line(snap, since)} "
                      f"Running for {up} h.")
        try:
            # Its own try: a portal problem must never stop the listener from
            # answering /run, which is its real job. Not while a /food is being
            # answered: both use the one sign-in and the one settings dict.
            if not food_busy():
                _menu_upkeep(settings, menu_state, webex)
        except Exception as e:  # noqa: BLE001
            print(f"[lab_assistant] canteen upkeep error: {e}")
        try:
            if primed:
                check_stopped(webex)
        except Exception as e:  # noqa: BLE001
            print(f"[lab_assistant] stopped-check error: {e}")
        try:
            night.upkeep(webex, settings)
        except Exception as e:  # noqa: BLE001
            print(f"[lab_assistant] night scan upkeep error: {e}")

        try:
            if not bot_id:
                bot_id = webex.get_me_id()

            items = webex.fetch_messages(POLL_FETCH_COUNT)   # newest first
            if webex.last_error:
                poll_state["error"] = webex.last_error
                poll_state["error_at"] = time.monotonic()
            else:
                poll_state["error"] = ""
            if webex.retry_after_s:
                wait = webex.retry_after_s
                webex.retry_after_s = 0.0
                time.sleep(wait)
                continue

            newest_id = items[0]["id"] if items else None

            if not primed:
                # Baseline only on a successful poll, so a transient failure
                # doesn't leave last_id unset and cause the whole backlog to
                # be treated (and re-answered) as new on the next poll.
                if not webex.last_error:
                    last_id = newest_id
                    primed = True
                time.sleep(poll_s)
                continue

            new_items = []
            for it in items:
                if it.get("id") == last_id:
                    break
                new_items.append(it)
            new_items.reverse()   # oldest-first
            if newest_id:
                last_id = newest_id

            for it in new_items:
                if bot_id and it.get("personId") == bot_id:
                    continue
                if webex.is_own_message(it.get("id")):
                    continue
                word, rest = _split_command(it.get("text"))
                is_food = word in FOOD_COMMANDS
                is_ping = word in PING_COMMANDS
                is_night = word in pulser_night.NIGHT_WORDS
                if (word not in COMMANDS and not is_food and not is_ping
                        and not is_night):
                    continue
                email = (it.get("personEmail") or "").lower()
                if allow and email not in allow:
                    webex.post_text(f"⛔ Sorry, {email} is not allowed to command me.")
                    continue
                if is_ping:
                    webex.post_text(ping_text(started, poll_state))
                    continue
                if is_night:
                    # Answered here also while Diagnostic is open (it stays silent).
                    reply = night.command(webex, settings, rest)
                    if reply:
                        webex.post_text(reply)
                    continue
                if is_food:
                    if is_app_running():
                        continue      # the app answers /food itself
                    if not _food_here(settings):
                        webex.post_text(_food_off_text())
                        continue
                    if not start_food_job(webex, rest, settings, email):
                        webex.post_text("⏳ Still working on the previous "
                                        "/food — ask again in a moment.")
                    continue
                reply = run_reply(settings)
                if reply is not None:
                    if reply:
                        webex.post_text(reply)
                    continue
                proc, what = launch_diagnostic()
                if proc is None:
                    webex.post_text(f"❌ Could not start Diagnostic: {what}")
                    continue
                _set_launch(proc)
                webex.post_text(f"▶️ Starting Diagnostic — {what}. "
                                "I will report back when it is up.")
                # Off the poll loop: the "done" message must wait for a cold
                # start, and this loop must not.
                threading.Thread(target=_wait_and_report,
                                 args=(webex, proc, what), daemon=True).start()
        except Exception as e:  # noqa: BLE001 - must keep listening no matter what
            print(f"[lab_assistant] error: {e}")

        time.sleep(poll_s)


APP_NAME = "Lab Assistant"
# The name before the rename (Dec 2026): its Startup shortcut is replaced.
OLD_APP_NAME = "Diagnostic Webex listener"


def _startup_shortcut(name: str = APP_NAME) -> Path:
    """The current user's Startup folder entry. Per-user, so putting a file
    there needs no administrator rights — which is the whole reason this is a
    shortcut in Startup and not a Task Scheduler job or a service."""
    base = os.environ.get("APPDATA") or str(Path.home())
    return (Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            / "Startup" / f"{name}.lnk")


def install_startup() -> None:
    lnk = _startup_shortcut()
    old = _startup_shortcut(OLD_APP_NAME)
    if old.exists():
        # The same program under its old name: two shortcuts would start two
        # copies at logon, both answering every command.
        try:
            old.unlink()
            print(f"[lab_assistant] old autostart removed: {old}")
        except OSError as e:
            print(f"[lab_assistant] could not remove the old autostart {old}: {e}")
    if getattr(sys, "frozen", False):
        # Built as an exe: it IS the thing to start, and it takes no argument.
        target, arg = Path(sys.executable), ""
    else:
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe")   # pythonw: no console window at logon
        target = pyw if pyw.exists() else py
        arg = '"%s"' % Path(__file__).resolve()
    # Built with the Windows shell itself through PowerShell, so no extra
    # package has to be installed for this to work. WindowStyle 7 = minimised,
    # so the listener starts out of the way instead of covering the desktop.
    ps = (
        "$s=(New-Object -COM WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.Arguments='%s';"
        "$s.WorkingDirectory='%s';$s.WindowStyle=7;$s.Save()"
    ) % (lnk, target, arg, APP_DIR)
    try:
        lnk.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(f"[lab_assistant] autostart installed: {lnk}")
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"[lab_assistant] could not install autostart: {e}")


def uninstall_startup() -> None:
    lnk = _startup_shortcut()
    try:
        lnk.unlink(missing_ok=True)
        print(f"[lab_assistant] autostart removed: {lnk}")
    except OSError as e:
        print(f"[lab_assistant] could not remove autostart: {e}")


if __name__ == "__main__":
    if "--install-startup" in sys.argv:
        install_startup()
    elif "--uninstall-startup" in sys.argv:
        uninstall_startup()
    else:
        main()
