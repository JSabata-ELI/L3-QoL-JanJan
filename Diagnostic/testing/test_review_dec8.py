"""Checks for the December 2026 review of Diagnostic.

Covers: an alarm that flaps back inside the stability hold stays one episode;
webhook URLs are cut from error text; one failing Webex room does not stop
the broadcast; the time-axis labels; the calendar's opening state for the
graph's window; the alarm strip's spans; the PV table filter; alert pictures
drawn from memory only when memory covers the window; the CSV export.

No network, no windows (offscreen):

    python testing/test_review_dec8.py
"""
import os
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import numpy as np                                        # noqa: E402
from PySide6.QtWidgets import QApplication               # noqa: E402

_APP = QApplication.instance() or QApplication([])

import alerting                                           # noqa: E402
import cpva_api as api                                    # noqa: E402
import monitor_tab as mt                                  # noqa: E402
from alerting import (AlertEvaluator, AlertLevel, AlertState,  # noqa: E402
                      EvalConfig, Thresholds)

FAILS: list = []
S = 10**9


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


# --- an OK that flaps back to Alarm is the same episode --------------------
print("[episode across a flap]")
ev = AlertEvaluator(EvalConfig(debounce_count=1, settle_minutes=0,
                               stable_seconds=60, renotify_cooldown_minutes=0))
thr = Thresholds(alarm_high=10.0)
st = AlertState()
ev.evaluate(st, 20.0, thr, 1 * S)                 # ALARM, hold starts
n = ev.evaluate(st, 20.0, thr, 70 * S)            # stable 69 s → announced
check("alarm announced after the hold", n is not None and n.level == AlertLevel.ALARM)
first = st.first_notified_ns
check("first alert time kept", first == 70 * S)
ev.evaluate(st, 5.0, thr, 100 * S)                # back to OK (held)
ev.evaluate(st, 20.0, thr, 110 * S)               # …and ALARM again
check("still the same episode after the flap", st.first_notified_ns == first)
n = ev.evaluate(st, 20.0, thr, 200 * S)
check("flap back to where it was stays silent", n is None)
ev.evaluate(st, 5.0, thr, 300 * S)
n = ev.evaluate(st, 5.0, thr, 400 * S)
check("real recovery announced", n is not None and n.level == AlertLevel.OK)
check("episode closed by the announced all-clear", st.first_notified_ns == 0)

# --- secrets out of error text -------------------------------------------
print("[url redaction]")
msg = ("HTTPSConnectionPool(host='webexapis.com'): Max retries exceeded with "
       "url: https://webexapis.com/v1/webhooks/incoming/Y2lzY29zcGFyazovL3Vz "
       "(Caused by ...)")
red = alerting.redact_urls(msg)
check("webhook path removed", "Y2lzY29zcGFyazovL3Vz" not in red, red)
check("host kept", "https://webexapis.com/" in red)
check("plain text untouched", alerting.redact_urls("timed out") == "timed out")

# --- one room failing does not stop the others ---------------------------
print("[per-room broadcast]")
posted = []


class _Resp:
    status_code = 200
    text = ""

    def json(self):
        return {"id": f"m{len(posted)}"}


def fake_post(self, headers, room_id, payload, png):
    if room_id == "R1":
        raise TimeoutError("read timed out")
    posted.append(room_id)
    return _Resp()


wx = alerting.WebexNotifier(mode="bot", bot_token="t",
                            room_ids=["R1", "R2", "R3"])
wx._post_to_room = types.MethodType(fake_post, wx)
_orig_resolve = alerting._resolve_secret
alerting._resolve_secret = lambda s: s
try:
    payload = alerting.AlertPayload(
        level=AlertLevel.ALARM, prev_level=AlertLevel.OK, pv_name="X",
        display_name="X", value=1.0, units="", reason="r",
        timestamp_str="now", kind="transition")
    failed = []
    wx.send(payload, None, failed_out=failed)
    check("rooms after the failing one still got it", posted == ["R2", "R3"],
          str(posted))
    check("the failing room is reported", failed == ["R1"], str(failed))
    posted.clear()
    wx.send(payload, None, rooms=["R3"])
    check("a resend goes only to the rooms named", posted == ["R3"], str(posted))
finally:
    alerting._resolve_secret = _orig_resolve

# --- time axis labels ----------------------------------------------------
print("[time axis]")
import matplotlib.dates as mdates                          # noqa: E402
tz = api.TZ_PRAGUE
fmt = mt._TimeTickFormatter()
ticks = [datetime(2026, 12, 7, h, 0, tzinfo=tz) for h in (18, 20, 22)] + \
    [datetime(2026, 12, 8, h, 0, tzinfo=tz) for h in (0, 2, 4)]
labels = fmt.format_ticks([mdates.date2num(t) for t in ticks])
check("first tick carries the date", labels[0] == "18:00\n07.12.", repr(labels[0]))
check("plain tick is just the time", labels[1] == "20:00", repr(labels[1]))
check("a new day carries its date", labels[3] == "00:00\n08.12.", repr(labels[3]))
check("last tick carries the date", labels[-1] == "04:00\n08.12.", repr(labels[-1]))
days = fmt.format_ticks([mdates.date2num(datetime(2026, 12, d, tzinfo=tz))
                         for d in (1, 3, 5)])
check("all-midnight ticks show the date alone", days == ["01.12.", "03.12.", "05.12."],
      repr(days))
check("no label is tilted text over 2 lines",
      all(lbl.count("\n") <= 1 for lbl in labels))

# --- calendar opening state ---------------------------------------------
print("[calendar for the graph window]")
dp = mt._import_daypicker()
check("the house calendar loads", hasattr(dp, "DayTimePicker"))
lo = datetime(2026, 12, 8, 9, 15, tzinfo=tz)
hi = datetime(2026, 12, 8, 11, 40, tzinfo=tz)
init = mt._picker_init(dp, lo, hi)
check("one day: its From/To",
      (init.get("hour_from_init"), init.get("min_from_init"),
       init.get("hour_to_init"), init.get("min_to_init")) == (9, 15, 11, 40),
      str(init))
init = mt._picker_init(dp, datetime(2026, 12, 6, 20, 0, tzinfo=tz),
                       datetime(2026, 12, 8, 0, 0, tzinfo=tz))
segs = init.get("init_segments") or []
check("over midnight: one row per day, ending at the last real minute",
      [(s.date.day, s.h_from, s.h_to, s.m_to) for s in segs]
      == [(6, 20, 23, 59), (7, 0, 23, 59)], str(segs))
dlg = dp.DayTimePicker(None, title="t", **mt._picker_init(dp, lo, hi))
a, b = dlg.selected_axis()
check("the picker gives the same window back",
      api.ns_to_prague(a).strftime("%H:%M") == "09:15"
      and api.ns_to_prague(b).strftime("%H:%M") == "11:40")
dlg.deleteLater()

# --- alarm strip spans ---------------------------------------------------
print("[alarm strip]")
w = types.SimpleNamespace(_state_log={
    "A": [(0, None), (10, "warn"), (20, "alarm"), (30, None)],
    "B": [(0, None), (15, "frozen"), (40, None)],
}, _STATE_RANK=mt.MonitorWidget._STATE_RANK)
w.state_spans = types.MethodType(mt.MonitorWidget.state_spans, w)
spans = w.state_spans(["A", "B"], 0, 50)
check("worst state wins at every moment",
      spans == [(10, 15, "warn"), (15, 20, "frozen"), (20, 30, "alarm"),
                (30, 40, "frozen")], str(spans))
check("unknown PVs give nothing", w.state_spans(["Z"], 0, 50) == [])
check("cut to the window", w.state_spans(["A"], 25, 50) == [(25, 30, "alarm")],
      str(w.state_spans(["A"], 25, 50)))

# --- table filter ----------------------------------------------------------
print("[table filter]")
from PySide6.QtWidgets import QCheckBox, QLineEdit         # noqa: E402

pv1 = mt.PVConfig(name="L3:TEMP1", display_name="Chiller temp", group="DA1")
pv2 = mt.PVConfig(name="L3:FLOW", display_name="Flow", group="DA1")
pv3 = mt.PVConfig(name="L3:PRESS", display_name="Pressure", group="DA2")
rt1 = mt.PVRuntime(current_value=30.0)
rt1.alert.level = AlertLevel.ALARM
rt2 = mt.PVRuntime(current_value=1.0)
rt3 = mt.PVRuntime(current_value=1.0)
rt3.frozen = True
fw = types.SimpleNamespace(
    pvs=[pv1, pv2, pv3], runtime={"L3:TEMP1": rt1, "L3:FLOW": rt2, "L3:PRESS": rt3},
    filter_edit=QLineEdit(), filter_alarms=QCheckBox(), filter_stale=QCheckBox())
fw.model = types.SimpleNamespace(
    stale=False,
    _display=[("header", "DA1"), ("pv", pv1), ("pv", pv2),
              ("header", "DA2"), ("pv", pv3)])
hidden = {}
fw.table = types.SimpleNamespace(
    isRowHidden=lambda r: hidden.get(r, False),
    setRowHidden=lambda r, h: hidden.__setitem__(r, h))
fw.filter_count = types.SimpleNamespace(text="", setText=lambda t: None)
for meth in ("_filter_active", "_row_passes", "_apply_table_filter",
             "_collapsed_group_passes"):
    setattr(fw, meth, types.MethodType(getattr(mt.MonitorWidget, meth), fw))


def shown():
    return [r for r in range(5) if not hidden.get(r, False)]


fw._apply_table_filter()
check("no filter: every row", shown() == [0, 1, 2, 3, 4], str(shown()))
fw.filter_edit.setText("flow")
fw._apply_table_filter()
check("text: the matching PV and its group header", shown() == [0, 2], str(shown()))
fw.filter_edit.setText("")
fw.filter_alarms.setChecked(True)
fw._apply_table_filter()
check("alarms only", shown() == [0, 1], str(shown()))
fw.filter_alarms.setChecked(False)
fw.filter_stale.setChecked(True)
fw._apply_table_filter()
check("not updating only", shown() == [3, 4], str(shown()))

# --- alert pictures from memory ------------------------------------------
print("[alert picture from memory]")
now = api.now_ns()
hist = mt._SampleHistory(span_ns=24 * 3600 * S, cap=200000)
t = np.arange(now - 13 * 3600 * S, now, 30 * S, dtype=np.int64)
hist.append_samples(t, np.sin(np.arange(len(t)) / 50.0))
mw = types.SimpleNamespace(
    runtime={"P": types.SimpleNamespace(history=hist, current_units="°C")},
    settings={"poll_interval_s": 30},
    _sample_age_limit_s=lambda: 300.0)
mw._alert_memory = types.MethodType(mt.MonitorWidget._alert_memory, mw)
mem = mw._alert_memory("P", 12)
check("memory covering 12 h is used", mem is not None and len(mem[0]) > 1000)
check("units come with it", mem is not None and mem[2] == "°C")
short = mt._SampleHistory(span_ns=24 * 3600 * S, cap=200000)
short.append_samples(t[-100:], np.zeros(100))
mw.runtime["Q"] = types.SimpleNamespace(history=short, current_units="")
check("memory starting late is not used", mw._alert_memory("Q", 12) is None)
holey = mt._SampleHistory(span_ns=24 * 3600 * S, cap=200000)
keep = (t < now - 8 * 3600 * S) | (t > now - 6 * 3600 * S)
holey.append_samples(t[keep], np.zeros(int(keep.sum())))
mw.runtime["H"] = types.SimpleNamespace(history=holey, current_units="")
check("memory with a 2 h hole is not used", mw._alert_memory("H", 12) is None)
png = mt.render_pv_png("P", "P", 12, Thresholds(warn_high=0.5), 1.0,
                       memory=mem, dpi=100)
check("picture drawn without the archive",
      isinstance(png, bytes) and png[:4] == b"\x89PNG")

# --- CSV of the graph --------------------------------------------------------
print("[csv export]")
gp = types.SimpleNamespace(
    ax=types.SimpleNamespace(get_xlim=lambda: (mdates.date2num(lo),
                                               mdates.date2num(hi))),
    _snap_series=[(np.array([mdates.date2num(lo + timedelta(minutes=5)),
                             mdates.date2num(hi + timedelta(hours=1))]),
                   np.array([1.5, 2.5]), "#000", "Temp")])
gp.csv_text = types.MethodType(mt.GraphPanel.csv_text, gp)
text = gp.csv_text().splitlines()
check("header + only the rows inside the window",
      text == ["time;pv;value", "2026-12-08 09:20:00;Temp;1.5"], str(text))

print()
print("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: " + ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
