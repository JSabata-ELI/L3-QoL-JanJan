"""Tests for the "rising fast above set point" early warning.

Built on DA3 Chiller (L3-UTIL-CHL03-003:Temp), 4 Nov 2026: it sat on its
11.6 °C set point, left it at ~12:25 and climbed ~0.27 °C/min to 25 °C by
~13:15. The limit alerts only spoke at 25 °C. The warning must speak within a
few minutes of the climb starting — and never for a slow drift, a fall, a set
point move or the evening shutdown (set point 15 °C first, then switch-off).

Covers the pure rule (alerting.fast_rise_check) and the part in monitor_tab.py:
how the set point is held forward from the poll, when the one alert and the one
"rise stopped" message fire. No window is shown (offscreen), nothing touches
the archiver or a notification channel: the widget methods run on a stand-in.
"""

import os
import random
import sys
import types
from collections import deque

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the program folder

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import monitor_tab as mt  # noqa: E402
from alerting import AlertLevel, fast_rise_check  # noqa: E402

SEC = 1_000_000_000
MIN = 60 * SEC
T12 = 1_000_000 * SEC          # stands for 12:00 on the day
POLL = 30 * SEC
SP_PV = "L3-UTIL-CHL03-003:TempSP"

_APP = QApplication.instance() or QApplication([])


def _at(minutes: float) -> int:
    """Clock time as minutes after 12:00."""
    return T12 + int(minutes * MIN)


def _series(fn, start_min, end_min, step_s=1.0, noise=0.1, seed=1):
    """(t, value) every step_s seconds, value = fn(minute) + noise, rounded to
    tenths like the chiller reports."""
    rnd = random.Random(seed)
    out = []
    t = _at(start_min)
    end = _at(end_min)
    step = int(step_s * SEC)
    while t <= end:
        m = (t - T12) / MIN
        out.append((t, round(fn(m) + rnd.uniform(-noise, noise), 1)))
        t += step
    return out


def _da3_4nov(m: float) -> float:
    """The 4 Nov failure: 11.6 until 12:25, then +0.27 °C/min up to 25.2."""
    if m < 25:
        return 11.6
    return min(25.2, 11.6 + 0.27 * (m - 25))


def _win(**overrides):
    settings = dict(mt.DEFAULT_SETTINGS)
    settings.update(overrides)
    win = types.SimpleNamespace(settings=settings, pvs=[], runtime={},
                               _monitoring=True, _setpoint_values={}, sent=[])
    for name in ("_check_fast_rise", "_note_setpoint"):
        setattr(win, name, types.MethodType(getattr(mt.MonitorWidget, name), win))
    win._send_rise_alert = types.MethodType(
        lambda self, pv, rt, level, sp, value, rise:
            self.sent.append((self._now, level, value)), win)
    return win


def _run(samples, sp=11.6, start_min=0, end_min=60, sp_at=None, **settings):
    """Feed `samples` to the check one poll at a time, as the program would.
    sp_at(minute) overrides the set point over time. Returns what was sent."""
    win = _win(**settings)
    pv = mt.PVConfig(name="L3-UTIL-CHL03-003:Temp", enabled=True,
                     setpoint_pv=SP_PV)
    rt = mt.PVRuntime()
    win.pvs, win.runtime = [pv], {pv.name: rt}
    hist = deque()
    i = 0
    t = _at(start_min)
    while t <= _at(end_min):
        while i < len(samples) and samples[i][0] <= t:
            hist.append(samples[i])
            i += 1
        rt.history = hist
        rt.current_value = hist[-1][1] if hist else None
        cur_sp = sp_at((t - T12) / MIN) if sp_at else sp
        if cur_sp is not None:
            win._setpoint_values[SP_PV] = cur_sp
        win._now = t
        win._check_fast_rise(t)
        t += POLL
    return win.sent


# ---------------------------------------------------------------------------
# The pure rule
# ---------------------------------------------------------------------------

def test_rule_fires_only_above_set_point_and_rising():
    ramp = _series(_da3_4nov, 20, 32, noise=0)
    firing, now_med, rise = fast_rise_check(ramp, _at(32), 11.6)
    assert firing and now_med >= 12.6 and rise >= 0.3
    # Same climb, but the set point is high enough that it is still below it.
    assert not fast_rise_check(ramp, _at(32), 12.5)[0]


def test_rule_ignores_a_fall():
    fall = _series(lambda m: 17.2 - 0.5 * m, 0, 10, noise=0)
    firing, _, rise = fast_rise_check(fall, _at(10), 5.0)
    assert not firing and rise < 0


def test_rule_without_readings_says_so():
    assert fast_rise_check([], _at(10), 11.6) == (False, None, None)
    recent_only = _series(lambda m: 14.0, 9.5, 10, noise=0)
    firing, now_med, rise = fast_rise_check(recent_only, _at(10), 11.6)
    assert not firing and now_med == 14.0 and rise is None


def test_rule_shrugs_off_a_single_spike():
    """The Utility Chiller jumps to 29.9 for one reading now and then."""
    flat = _series(lambda m: 20.0, 0, 10, noise=0)
    flat[-5] = (flat[-5][0], 29.9)
    assert not fast_rise_check(flat, _at(10), 20.0)[0]


# ---------------------------------------------------------------------------
# The check in the program
# ---------------------------------------------------------------------------

def test_4_nov_failure_is_announced_within_minutes():
    sent = _run(_series(_da3_4nov, -10, 60))
    warn = [s for s in sent if s[1] == AlertLevel.WARNING]
    assert len(warn) == 1
    when_min = (warn[0][0] - T12) / MIN
    assert 27 <= when_min <= 31, when_min     # climb began at 12:25
    assert warn[0][2] < 13.5                  # 25 °C was ~45 min away


def test_rise_stopped_is_said_once_after_the_climb_ends():
    sent = _run(_series(_da3_4nov, -10, 90), end_min=90)
    levels = [s[1] for s in sent]
    assert levels == [AlertLevel.WARNING, AlertLevel.OK]
    ok_min = (sent[1][0] - T12) / MIN
    # 25.2 reached at ~12:75; quiet for 5 min after the last 5-min rise.
    assert 80 <= ok_min <= 88, ok_min


def test_slow_drift_above_set_point_is_silent():
    """Left part of the 4 Nov graph: 15.6 -> 17.2 °C over 7 h."""
    drift = _series(lambda m: 15.6 + 0.0038 * m, 0, 120, step_s=2)
    assert _run(drift, sp=11.6, end_min=120) == []


def test_a_fast_fall_is_silent():
    """08:55 on 4 Nov: 17.2 -> 11.6 °C in a few minutes."""
    fall = _series(lambda m: max(11.6, 17.2 - 1.5 * m), 0, 30)
    assert _run(fall, sp=11.6, end_min=30) == []


def test_evening_shutdown_is_silent():
    """Set point 15 °C first, then the chiller is switched off and warms up
    fast past 16 °C."""
    warm = _series(lambda m: 13.0 + 0.3 * m, 0, 30)
    assert _run(warm, sp=15.0, end_min=30) == []


def test_set_point_raise_is_silent():
    """3.3 Hz -> 0.2 Hz: set point 9 -> 11.6, the value follows it up."""
    follow = _series(lambda m: min(11.6, 9.0 + 0.4 * max(0.0, m - 5)), 0, 30)
    assert _run(follow, sp_at=lambda m: 9.0 if m < 5 else 11.6,
                end_min=30) == []


def _da3_11dec(m: float) -> float:
    """The 11 Dec 2026 morning switch-on (archive, minutes after 12:00):
    18.5 overnight, pump on 12:15:22, undershoot to 13.8 at 12:18, back to
    15.0 by 12:19:20, hovering 14.8..15.0; set point 15 -> 11.7 at 12:23:11,
    down to 10.6 at 12:25:30, back up to 11.8, then 11.5..11.8 for good."""
    knots_m = [0, 15.5, 16.0, 17.0, 18.0, 19.3, 23.3, 24.0, 25.5, 26.5,
               27.0, 60]
    knots_v = [18.5, 18.5, 17.0, 15.2, 13.8, 15.0, 14.8, 12.8, 10.6, 11.8,
               11.4, 11.6]
    return float(np.interp(m, knots_m, knots_v))


def _sp_11dec(m: float) -> float:
    return 15.0 if m < 23.2 else 11.7


def test_11_dec_switch_on_is_silent():
    """Fired "RISING FAST — 14.8 is 3.1 above 11.7" at 12:23:47: the bounce
    after the undershoot (13.9 -> 14.8, measured while the set point was
    still 15) was compared with the new set point."""
    assert _run(_series(_da3_11dec, -10, 60, noise=0.05),
                sp_at=_sp_11dec, end_min=60) == []


def test_switch_on_with_low_set_point_already_is_silent():
    """Same morning, but the set point was left at 11.7 overnight: the value
    is still cooling down from 18.5, so the bounce is no lost cooling."""
    assert _run(_series(_da3_11dec, -10, 60, noise=0.05), sp=11.7,
                end_min=60) == []


def test_set_point_drop_holds_the_check_one_window():
    """A set point lowered under a steady value must not fire, even when the
    value happens to creep up a little right then."""
    creep = _series(lambda m: 14.0 + 0.1 * min(6.0, max(0.0, m - 10)),
                    0, 30, noise=0)
    assert _run(creep, sp_at=lambda m: 15.0 if m < 14 else 11.7,
                end_min=30) == []


def test_failure_right_after_set_point_change_is_still_announced():
    """The hold is one window, not a blind spot: a climb that goes on is
    announced once the set point has been steady for 6 min."""
    climb = _series(lambda m: 11.6 if m < 10 else 11.6 + 0.27 * (m - 10),
                    -10, 40)
    sent = _run(climb, sp_at=lambda m: 9.0 if m < 9 else 11.6, end_min=40)
    warn = [s for s in sent if s[1] == AlertLevel.WARNING]
    assert len(warn) == 1
    assert (warn[0][0] - T12) / MIN <= 20


def test_unknown_set_point_is_silent():
    assert _run(_series(_da3_4nov, -10, 60), sp=None) == []


def test_switched_off_in_settings_is_silent():
    assert _run(_series(_da3_4nov, -10, 60), rise_alert_enabled=False) == []


# ---------------------------------------------------------------------------
# Set point held forward
# ---------------------------------------------------------------------------

def _res(val, times=(), values=()):
    pairs = (np.asarray(times, dtype=np.int64),
             np.asarray(values, dtype=np.float64))
    return (val, "DegC", 0, "", 0, val, pairs)


def test_set_point_comes_from_the_sample_before_the_window():
    """A set point is archived on change only; the archiver adds the last
    sample from before the window, which reaches the pairs but not the
    averaged value."""
    win = _win()
    win._note_setpoint(SP_PV, _res(None, [T12 - 3600 * SEC], [11.6]))
    assert win._setpoint_values[SP_PV] == 11.6


def test_set_point_is_held_when_nothing_arrives():
    win = _win()
    win._setpoint_values[SP_PV] = 11.6
    win._note_setpoint(SP_PV, _res(None))
    win._note_setpoint(SP_PV, None)
    assert win._setpoint_values[SP_PV] == 11.6


def test_chillers_get_their_set_point_pv_once():
    old = mt.PVConfig.from_dict({"name": "L3-UTIL-CHL03-003:Temp"})
    assert old.setpoint_pv == SP_PV
    cleared = mt.PVConfig.from_dict({"name": "L3-UTIL-CHL03-003:Temp",
                                     "setpoint_pv": ""})
    assert cleared.setpoint_pv == ""
    other = mt.PVConfig.from_dict({"name": "L3-UTIL-PPS03-909:Pressure"})
    assert other.setpoint_pv == ""
    assert old.to_dict()["setpoint_pv"] == SP_PV
