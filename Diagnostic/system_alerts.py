"""Settings for the messages the program sends about itself — "Data connection"
and "Values not refreshing" — kept in system_alerts.json beside the program.

Unlike monitor_config.json (which the program rewrites whenever it saves, so a
hand edit made while it runs is lost), this file is only ever read, and it is
read again whenever it changes: an edit takes effect at the next poll, with no
restart. The program writes it once, with the defaults, when it is missing.

Every text is a template: words in {braces} are filled in when the message
goes out (the "_fields" entry of each section lists which). A text that does
not fill in — a typo in a brace, say — is replaced by the default text for that
message, and the log says so; a broken file keeps the last good settings.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Callable, Optional

import cpva_api as api

FILE: Path = api.APP_DIR / "system_alerts.json"

DEFAULTS: dict = {
    "_help": ("Messages the program sends about itself, not about a PV. "
              "Edit and save: the change is picked up at the next poll "
              "(no restart). Delete this file to get the defaults back."),
    "show_details": False,
    "data_connection": {
        "_help": ("Sent when no monitored PV can be read at all (the archiver "
                  "does not answer). Switch it off with /datawatchdog off."),
        "_fields": ("{since} when reading stopped, {until} when it came back, "
                    "{down_for} how long it lasted so far"),
        "title": "Data connection",
        "alarm_after_minutes": 10.0,
        "fail_polls": 2,
        "remind_hours": 12.0,
        "ok_after_minutes": 15.0,
        "quiet_after_ok_hours": 2.0,
        "send_ok": True,
        "time_format": "%d.%m. %H:%M",
        "until_format": "%H:%M",
        "alarm_text": "PVs are not being read since {since}.",
        "reminder_text": "PVs are still not being read since {since}.",
        "ok_text": "PVs are read again (not read {since} – {until}).",
    },
    "values_not_refreshing": {
        "_help": ("Sent when this program itself has stopped reading. When it "
                  "goes out is set in the window: 'Say it in the chat after'."),
        "_fields": "{fault} what stopped, {gap} how long nothing was read",
        "title": "Values not refreshing",
        "send_ok": True,
        "alarm_text": ("THIS PROGRAM HAS STOPPED READING — {fault}. Every value "
                       "on screen and in every reply is a leftover from that "
                       "time, so no limit is being watched. Restart the "
                       "Diagnostic app."),
        "ok_text": ("Reading resumed — the values on screen and in every reply "
                    "are live again. Nothing was read for {gap}."),
    },
}

_cache: dict = {"mtime": None, "data": copy.deepcopy(DEFAULTS),
                "checked": None}
RECHECK_S = 30.0


def _merge(defaults: dict, user: dict) -> dict:
    """Defaults overlaid with the file's values of the same kind. A value of
    the wrong kind (text where a number belongs) keeps the default."""
    out = copy.deepcopy(defaults)
    for key, dval in defaults.items():
        if key not in user or key.startswith("_"):
            continue
        uval = user[key]
        if isinstance(dval, dict):
            if isinstance(uval, dict):
                out[key] = _merge(dval, uval)
        elif isinstance(dval, bool):
            if isinstance(uval, bool):
                out[key] = uval
        elif isinstance(dval, (int, float)):
            if isinstance(uval, (int, float)) and not isinstance(uval, bool):
                out[key] = max(0.0, float(uval)) if isinstance(dval, float) \
                    else max(1, int(uval))
        elif isinstance(dval, str):
            if isinstance(uval, str):
                out[key] = uval
    return out


def current(log: Optional[Callable[[str], None]] = None) -> dict:
    """The settings in force: the file's, re-read when it has changed since
    the last call; the defaults when there is no file.

    The file is looked at no more than every RECHECK_S seconds. This runs on
    the window's thread on every poll, and when the program is started from
    the share a stat() on a share leg that has gone away can block for tens
    of seconds — an edit to this file is never that urgent."""
    now = time.monotonic()
    if _cache.get("checked") is not None and \
            now - _cache["checked"] < RECHECK_S:
        return _cache["data"]
    _cache["checked"] = now
    try:
        mtime = FILE.stat().st_mtime
    except OSError:
        mtime = None
    if mtime == _cache["mtime"]:
        return _cache["data"]
    _cache["mtime"] = mtime
    if mtime is None:
        _cache["data"] = copy.deepcopy(DEFAULTS)
        return _cache["data"]
    try:
        user = json.loads(FILE.read_text(encoding="utf-8"))
        if not isinstance(user, dict):
            raise ValueError("the file is not a { ... } object")
    except (OSError, ValueError) as e:
        if log:
            log(f"⚠ {FILE.name} could not be read ({e}) — keeping the "
                f"previous settings.")
        return _cache["data"]
    _cache["data"] = _merge(DEFAULTS, user)
    if log:
        log(f"System message settings loaded from {FILE.name}.")
    return _cache["data"]


def ensure_file(seed: Optional[dict] = None,
                log: Optional[Callable[[str], None]] = None) -> None:
    """Write the defaults to FILE if it is missing, so there is something to
    edit. `seed` overrides the data-connection numbers (the values this PC
    had in monitor_config.json before they moved here)."""
    if FILE.exists():
        return
    data = copy.deepcopy(DEFAULTS)
    if seed:
        data["data_connection"] = _merge(DEFAULTS["data_connection"],
                                         {**data["data_connection"], **seed})
        data["data_connection"]["_help"] = DEFAULTS["data_connection"]["_help"]
        data["data_connection"]["_fields"] = \
            DEFAULTS["data_connection"]["_fields"]
    try:
        FILE.write_text(json.dumps(data, indent=4, ensure_ascii=False),
                        encoding="utf-8")
        if log:
            log(f"Wrote {FILE.name} with the default system message settings.")
    except OSError as e:
        if log:
            log(f"⚠ Could not write {FILE.name} ({e}) — the defaults apply.")


def render(section: str, key: str, log: Optional[Callable[[str], None]] = None,
           **fields) -> str:
    """One message text from the settings in force, its {fields} filled in.
    Falls back to the default text when the edited one does not fill in."""
    text = current(log)[section][key]
    try:
        return text.format(**fields)
    except (KeyError, IndexError, ValueError) as e:
        if log:
            log(f"⚠ {FILE.name}: {section} → {key} does not fill in ({e!r}) — "
                f"the default text was sent.")
        return DEFAULTS[section][key].format(**fields)
