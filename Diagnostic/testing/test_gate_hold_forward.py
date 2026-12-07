"""Dependency PVs are held forward; the fixes of the 18 Nov 2026 review.

HighPowerStatus, LowPowerStatus and PumpON are archived only when they change.
The poll's 60 s window then holds no reading of them: the averaged value is
None, while the archiver's sample from before the window sits in the graph
pairs. Until 18 Nov 2026 the average was used, so every conditional rule on
such a PV failed to match and the Global limits were in force nearly all the
time — with a 20-minute alerting hold every time the key changed.

Also here: the shot-rate windows the shared list now uses (the archive reports
3.333333 at full rate), a stale poll result that must not clear the in-flight
flag of the running pass, the limit-order check, and the column reduction
that no longer copies the whole history.

Run with:  python -m pytest testing/test_gate_hold_forward.py
"""

import os
import sys
import types
from collections import deque

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot_commands  # noqa: E402
import monitor_tab as mt  # noqa: E402
from alerting import AlertLevel  # noqa: E402

SEC = 1_000_000_000
MIN = 60 * SEC
NOW = 1_000_000 * SEC
PUMP = "L3-UTIL-CHL03-003:PumpON"
RATE = "L3-TIMING-TIMING:SysRate"

SLOW = {"label": "0,2 Hz", "conds": [[1.0, 1.0], [0.1, 0.3]],
        "warn_low": 11.4, "warn_high": 12.0,
        "alarm_low": 11.1, "alarm_high": 12.3}
FAST = {"label": "3,3 Hz", "conds": [[1.0, 1.0], [3.0, 3.5]],
        "warn_low": 8.6, "warn_high": 9.2,
        "alarm_low": 8.3, "alarm_high": 9.5}


def _pv():
    return mt.PVConfig(name="L3-UTIL-CHL03-003:Temp", display_name="DA3 Chiller",
                       enabled=True, units="DegC", gate_pvs=[PUMP, RATE],
                       profiles=[dict(SLOW), dict(FAST)],
                       warn_low=7.5, warn_high=25.0,
                       alarm_low=7.0, alarm_high=26.0)


def _win(pv=None):
    """Stand-in for MonitorWidget with the real methods under test bound."""
    win = types.SimpleNamespace(settings=dict(mt.DEFAULT_SETTINGS), logged=[],
                                _gate_values={}, runtime={},
                                pvs=[pv] if pv else [])
    win._log = win.logged.append
    for name in ("_note_gate", "_gate_value", "_match_profile",
                 "_reevaluate_pv", "_check_limits_change", "_poll_done"):
        setattr(win, name, types.MethodType(getattr(mt.MonitorWidget, name), win))
    win._limits_key = mt.MonitorWidget._limits_key
    win._limits_label = mt.MonitorWidget._limits_label
    return win


def _res(avg, times=(), values=()):
    """A poll result tuple as _PollWorker builds it."""
    return (avg, "", 0, "", 0, None,
            (np.asarray(times, dtype=np.int64), np.asarray(values, dtype=float)))


# ---------------------------------------------------------------------------
# Holding a change-only PV forward
# ---------------------------------------------------------------------------

def test_a_reading_from_before_the_window_is_the_value():
    """The real answer for PumpON over a 60 s window: no average, one sample
    from 25 minutes earlier in the pairs."""
    win = _win()
    win._note_gate(PUMP, _res(None, [NOW - 25 * MIN], [1.0]))
    assert win._gate_value(PUMP) == 1.0


def test_a_pass_with_nothing_keeps_the_last_value():
    win = _win()
    win._note_gate(PUMP, _res(None, [NOW - MIN], [1.0]))
    win._note_gate(PUMP, _res(None))          # empty answer
    win._note_gate(PUMP, None)                # failed / not asked
    assert win._gate_value(PUMP) == 1.0


def test_the_newest_reading_wins_over_the_average():
    """While the rate changes, the average of two rates matches neither rule."""
    win = _win()
    win._note_gate(RATE, _res(1.76, [NOW - 30 * SEC, NOW - SEC],
                              [0.2, 3.333333]))
    assert win._gate_value(RATE) == 3.333333


def test_a_held_value_beats_a_monitored_pvs_empty_average():
    win = _win()
    win.runtime[PUMP] = mt.PVRuntime(current_value=None, history=deque())
    win._note_gate(PUMP, _res(None, [NOW - 10 * MIN], [1.0]))
    assert win._gate_value(PUMP) == 1.0


# ---------------------------------------------------------------------------
# Which rule is in force
# ---------------------------------------------------------------------------

def _poll(win, pv, rt, pump, rate, at):
    win._note_gate(PUMP, pump)
    win._note_gate(RATE, rate)
    win._reevaluate_pv(pv, rt, at)


def test_full_rate_puts_the_3_3_hz_rule_in_force_and_keeps_it():
    pv = _pv()
    win, rt = _win(pv), mt.PVRuntime(current_value=8.9, history=deque())
    win.runtime[pv.name] = rt
    for i in range(10):
        # Only the first pass carries PumpON (its one sample before the
        # window); every later one brings nothing for it.
        pump = _res(None, [NOW - 30 * MIN], [1.0]) if i == 0 else _res(None)
        _poll(win, pv, rt, pump, _res(3.333333, [NOW + i * MIN], [3.333333]),
              NOW + i * MIN)
        assert rt.active_profile is pv.profiles[1], f"pass {i}"
    assert not rt.grace_until_ns, "a steady machine never opens the hold"


def test_low_rate_matches_the_0_2_hz_window():
    pv = _pv()
    win, rt = _win(pv), mt.PVRuntime(current_value=11.6, history=deque())
    _poll(win, pv, rt, _res(None, [NOW - MIN], [1.0]),
          _res(0.20000000000000004, [NOW], [0.2]), NOW)
    assert rt.active_profile is pv.profiles[0]


def test_an_unknown_dependency_keeps_the_rule_and_opens_no_hold():
    pv = _pv()
    win, rt = _win(pv), mt.PVRuntime(current_value=8.9, history=deque())
    _poll(win, pv, rt, _res(None, [NOW - MIN], [1.0]),
          _res(3.333333, [NOW], [3.333333]), NOW)
    assert rt.active_profile is pv.profiles[1]
    win._gate_values.pop(RATE)            # e.g. the rate PV never read yet
    win._reevaluate_pv(pv, rt, NOW + MIN)
    assert rt.active_profile is pv.profiles[1]
    assert not rt.grace_until_ns


def test_pump_off_still_hands_back_the_global_limits():
    pv = _pv()
    win, rt = _win(pv), mt.PVRuntime(current_value=12.0, history=deque())
    _poll(win, pv, rt, _res(None, [NOW - MIN], [1.0]),
          _res(3.333333, [NOW], [3.333333]), NOW)
    _poll(win, pv, rt, _res(None, [NOW + MIN], [0.0]),
          _res(3.333333, [NOW + MIN], [3.333333]), NOW + MIN)
    assert rt.active_profile is None


# ---------------------------------------------------------------------------
# Poll bookkeeping
# ---------------------------------------------------------------------------

def test_a_stale_pass_does_not_clear_the_running_ones_flag():
    win = _win()
    win._poll_gen, win._poll_inflight = 5, True
    landed = []
    win._on_poll = landed.append
    win._poll_done({"x": 1}, 4)            # written off earlier
    assert win._poll_inflight and not landed
    win._poll_done({"x": 2}, 5)
    assert not win._poll_inflight and landed == [{"x": 2}]


# ---------------------------------------------------------------------------
# Limits out of order
# ---------------------------------------------------------------------------

def test_a_warning_above_its_alarm_is_refused():
    """Source pressure as it was on the share: warn 0.09, alarm 0.01."""
    why = bot_commands.check_limit_order(
        {"alarm_low": 0.0, "warn_low": 0.0, "warn_high": 0.09,
         "alarm_high": 0.01})
    assert "warn high" in why and "alarm high" in why
    assert bot_commands.check_limit_order(
        {"alarm_low": 0.0, "warn_low": 0.0, "warn_high": 0.009,
         "alarm_high": 0.01}) == ""


# ---------------------------------------------------------------------------
# Column reduction without the full copy
# ---------------------------------------------------------------------------

def _bands_reference(t_ns, values, max_cols):
    """_envelope_bands as it was before 18 Nov 2026 (padding copy)."""
    n = int(np.size(t_ns))
    if n <= max_cols:
        return t_ns, values, values, values
    ncol = max(1, int(max_cols) - 1)
    per = -(-n // ncol)
    ncol = -(-n // per)
    pad = per * ncol - n
    if pad:
        tt = np.concatenate((t_ns, np.full(pad, t_ns[-1], dtype=t_ns.dtype)))
        vv = np.concatenate((values, np.full(pad, values[-1])))
    else:
        tt, vv = t_ns, np.asarray(values, dtype=np.float64)
    T, V = tt.reshape(ncol, per), vv.reshape(ncol, per)
    lo, hi, sums = V.min(axis=1), V.max(axis=1), V.sum(axis=1)
    counts = np.full(ncol, float(per))
    if pad:
        sums[-1] -= pad * float(values[-1])
        counts[-1] -= pad
    mean = sums / counts
    out_t = T[:, 0].copy()
    if out_t[-1] != t_ns[-1]:
        last = float(values[-1])
        out_t = np.append(out_t, t_ns[-1])
        mean, lo, hi = (np.append(a, last) for a in (mean, lo, hi))
    return out_t, mean, lo, hi


def test_the_reduction_gives_the_same_columns_as_before():
    rng = np.random.default_rng(7)
    for n, cols in ((10_000, 500), (12_345, 500), (999, 100), (1_000, 101),
                    (50_001, 1500)):
        t = np.cumsum(rng.integers(1, 2 * SEC, n)).astype(np.int64)
        v = rng.normal(20.0, 0.5, n)
        got = mt._envelope_bands(t, v, cols)
        want = _bands_reference(t, v, cols)
        for g, w in zip(got, want):
            assert g.shape == w.shape
            assert np.allclose(g, w), (n, cols)
