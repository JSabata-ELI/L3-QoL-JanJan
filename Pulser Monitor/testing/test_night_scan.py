"""pm_night.py — the parts of the night scan that need no share and no archiver.

Covers: the command line, the morning stop, the shared state file, the one-line result
for the Night scan section, one array's summary, and the window mutex. The scan itself is
the program's own day-by-day library scan; a real run is `--night-scan --hours 10-11
--cams DA1 <day>` (heavy: ask first).

Never touches the real %APPDATA%. No window, no Qt.
Run: python testing/test_night_scan.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
_TMP = tempfile.mkdtemp(prefix="pm_night_test_")
os.environ["APPDATA"] = _TMP

import pm_night as pn  # noqa: E402

FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


check("state folder is the scratch one", str(pn.NIGHT_DIR).startswith(_TMP))

# --- command line ----------------------------------------------------------------
o = pn.parse_args(["main.py", "--night-scan"])
check("no days -> lookback 7", o["days"] == [] and o["lookback"] == 7 and o["stop_at"] == "06:00")
o = pn.parse_args(["x", "--night-scan", "2026-12-09", "2026-12-10", "--hours", "10-11",
                   "--cams", "da1,DA3", "--stop-at", "07:30", "--lookback", "3"])
check("days", o["days"] == ["2026-12-09", "2026-12-10"])
check("hours", o["hours"] == (10, 11))
check("cams", o["cams"] == ["DA1", "DA3"])
check("stop-at / lookback", o["stop_at"] == "07:30" and o["lookback"] == 3)
for bad in (["--night-scan", "9.12."], ["--night-scan", "--hours", "11-10"],
            ["--night-scan", "--stop-at", "25:00"]):
    try:
        pn.parse_args(bad)
        check(f"bad {bad[1:]} refused", False)
    except ValueError:
        check(f"bad {bad[1:]} refused", True)

# --- the morning stop ------------------------------------------------------------
s = datetime(2026, 12, 11, 2, 0)
check("03:00 goes on", not pn.stop_due(datetime(2026, 12, 11, 3, 0), "06:00", s))
check("06:00 stops", pn.stop_due(datetime(2026, 12, 11, 6, 0), "06:00", s))
s = datetime(2026, 12, 10, 22, 30)
check("started 22:30: midnight goes on",
      not pn.stop_due(datetime(2026, 12, 11, 0, 30), "06:00", s))
check("started 22:30: next 06:00 stops",
      pn.stop_due(datetime(2026, 12, 11, 6, 1), "06:00", s))

# --- state + result line ---------------------------------------------------------
check("defaults on", pn.load_state() == {"enabled": True, "notify": True})
pn.save_state(enabled=False)
check("saved", json.loads(pn.STATE_FILE.read_text())["enabled"] is False)
pn.save_state(enabled=True)
check("no result -> ''", pn.result_line({}) == "")
line = pn.result_line({"started": "2026-12-11T02:00:04", "status": "ok",
                       "days": [{"day": "2026-12-10"}]})
check("result line", line == "Last night scan: 11.12. 02:00, 10.12. scanned — OK")
line = pn.result_line({"started": "2026-12-11T02:00:04", "status": "skipped",
                       "note": "Pulser Monitor was open", "days": []})
check("skipped line", "skipped (Pulser Monitor was open)" in line)

# --- one array's numbers ---------------------------------------------------------
Trip = lambda kind_out, day_end=False: SimpleNamespace(is_outage=kind_out,  # noqa: E731
                                                       is_day_end=day_end)
St = lambda name, blinks, dead=False, repl=False: SimpleNamespace(  # noqa: E731
    name=name, blinks=blinks, is_dead=dead, was_replaced=repl)
m = SimpleNamespace(
    _counted_stops=lambda trips: [t for t in trips if not t.is_day_end],
    _all_pulser_name=lambda cam, n: f"PC1{n}")
a = SimpleNamespace(array_up_ns=3600 * 10**9,
                    trips=[Trip(True), Trip(False), Trip(False, True)],
                    stats=[St("A1", 3), St("C4", 10, dead=True), St("B2", 1, True, True)])
c = pn.cam_summary(m, "PD1M1", a, {"measured": 1234}, [(1, 2)])
check("frames", c["frames"] == 1234)
check("full power", c["full_power_s"] == 3600)
check("stops without the day end", c["stops"] == 2 and c["pulser_stops"] == 1)
check("blinks", c["blinks"] == 14)
check("dead, not the replaced one", c["dead"] == ["PC1C4"])
check("unreadable", c["unreadable_hours"] == 1)
c = pn.cam_summary(m, "PD1M1", None, None, None)
check("no analysis -> zeros", c["frames"] == 0 and c["dead"] == [])

# --- mutex -----------------------------------------------------------------------
name = f"Local\\pm_night_test_{os.getpid()}"
check("absent", not pn.mutex_exists(name))
check("held", pn.hold_mutex(name) and pn.mutex_exists(name))
check("second holder refused", not pn.hold_mutex(name))

print()
print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
