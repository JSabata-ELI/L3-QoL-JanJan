"""Trip record (trips.py) and the per-PV 'Repeat message' interval.

No Qt, no network. Run:  python testing/test_trips.py
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import trips as tl  # noqa: E402
from alerting import (  # noqa: E402
    AlertEvaluator, AlertLevel, AlertState, EvalConfig, Thresholds,
    REPEAT_CHOICES, repeat_text,
)

SEC = 10**9
MIN = 60 * SEC
HOUR = 60 * MIN
T0 = 1_766_300_000 * SEC            # some December 2026 afternoon

# Helium bottle: Warning below 350 PSI, Alarm below 300.
HE = Thresholds(warn_low=350.0, alarm_low=300.0)


def lvl(v, thr=HE):
    from alerting import _raw_severity
    return int(_raw_severity(v, thr))


def feed(rec, values, start=T0, step=MIN, pv="He", thr=HE):
    t = start
    for v in values:
        rec.update(pv, lvl(v, thr), v, thr, t, name="Helium bottle",
                   group="Utilities", units="PSI")
        rec.tick(t)
        t += step
    return t


# --- the recorder -----------------------------------------------------------

def test_one_episode_is_one_trip():
    rec = tl.TripRecorder(debounce=2, keep_open_s=0)
    t = feed(rec, [400, 340, 339, 338, 360, 361, 362])
    assert not rec.open and len(rec.finished) == 1
    trip = rec.finished[0]
    assert trip.start_ns == T0 + 1 * MIN          # first reading outside
    assert trip.end_ns == T0 + 4 * MIN            # first reading back inside
    assert trip.level == tl.WARNING
    assert trip.worst == 338 and trip.limit == 350 and trip.side == "low"
    assert trip.duration_ns(t) == 3 * MIN


def test_a_single_stray_reading_is_no_trip():
    rec = tl.TripRecorder(debounce=2, keep_open_s=0)
    feed(rec, [400, 340, 400, 400, 340, 400])
    assert not rec.open and not rec.finished


def test_back_and_out_again_quickly_stays_one_trip():
    rec = tl.TripRecorder(debounce=2, merge_s=300, keep_open_s=600)
    # out 2 min, back 2 min (inside the 5 min merge), out again 2 min, back
    feed(rec, [340, 340, 360, 360, 340, 340, 360, 360] + [360] * 15)
    assert len(rec.finished) == 1
    assert rec.finished[0].start_ns == T0
    assert rec.finished[0].end_ns == T0 + 6 * MIN


def test_back_for_long_gives_two_trips():
    rec = tl.TripRecorder(debounce=2, merge_s=120, keep_open_s=60)
    feed(rec, [340, 340] + [360] * 10 + [340, 340] + [360] * 5)
    assert len(rec.finished) == 2


def test_alarm_level_worst_value_and_time_in_alarm():
    rec = tl.TripRecorder(debounce=1, keep_open_s=0)
    feed(rec, [340, 290, 280, 295, 340, 360])
    trip = rec.finished[0]
    assert trip.level == tl.ALARM
    assert trip.worst == 280 and trip.limit == 300
    assert trip.alarm_ns == 3 * MIN               # 290, 280, 295
    assert trip.vmin == 280 and trip.vmax == 340


def test_high_side_limit():
    thr = Thresholds(warn_high=24.0, alarm_high=25.0)
    rec = tl.TripRecorder(debounce=1, keep_open_s=0)
    feed(rec, [20, 24.5, 24.8, 24.2, 20], thr=thr)
    trip = rec.finished[0]
    assert trip.side == "high" and trip.worst == 24.8 and trip.limit == 24.0


def test_no_reading_changes_nothing():
    rec = tl.TripRecorder(debounce=2, keep_open_s=0)
    rec.update("He", None, None, HE, T0)
    rec.update("He", 1, None, HE, T0)
    assert not rec.open and not rec.finished


def test_messages_are_counted_including_the_recovery():
    rec = tl.TripRecorder(debounce=1, keep_open_s=900)
    feed(rec, [340, 340])
    rec.note_message("He")                        # first message
    rec.note_message("He")                        # hourly reminder
    feed(rec, [360], start=T0 + 2 * MIN)
    rec.note_message("He")                        # "Recovered", after the end
    rec.note_message("Other")                     # not a PV with a trip
    rec.tick(T0 + 2 * MIN + 901 * SEC)
    assert rec.finished[0].messages == 3


def test_stop_ends_an_ongoing_trip():
    rec = tl.TripRecorder(debounce=1)
    feed(rec, [340, 340])
    rec.stop("He", T0 + 5 * MIN, "alerting off for this PV")
    trip = rec.finished[0]
    assert trip.end_ns == T0 + 5 * MIN and trip.note.startswith("alerting off")


def test_restart_continues_or_closes_open_trips():
    rec = tl.TripRecorder(debounce=1)
    feed(rec, [340, 340])
    snap = rec.snapshot()
    # back soon: the trip goes on
    rec2 = tl.TripRecorder(debounce=1)
    rec2.restore(snap, T0 + 10 * MIN)
    assert "He" in rec2.open and not rec2.finished
    # back after hours: closed at the last reading seen
    rec3 = tl.TripRecorder(debounce=1)
    rec3.restore(snap, T0 + 5 * HOUR)
    assert not rec3.open
    assert rec3.finished[0].end_ns == T0 + MIN
    assert rec3.finished[0].note == "program was not running"


def test_store_round_trip_and_damaged_lines():
    with tempfile.TemporaryDirectory() as d:
        store = tl.TripStore(Path(d))
        rec = tl.TripRecorder(debounce=1, keep_open_s=0)
        feed(rec, [340, 290, 360])
        store.append(rec.finished)
        with open(store.done_path, "a", encoding="utf-8") as f:
            f.write('{"pv": "half-writ')            # a cut-off last line
        back = store.load_done()
        assert len(back) == 1 and back[0].worst == 290
        store.write_open([{"pv": "X", "start_ns": T0, "last_seen_ns": T0}])
        assert store.load_open()[0]["pv"] == "X"
        assert not list(Path(d).glob("*.tmp"))


# --- filters, statistics, CSV ---------------------------------------------

def _trip(pv, start, minutes, level=tl.WARNING, group="G", name=None):
    return tl.Trip(pv=pv, name=name or pv, group=group, start_ns=start,
                   end_ns=start + minutes * MIN, level=level, units="PSI",
                   worst=340.0, limit=350.0, side="low", messages=2)


def test_filters():
    trips = [_trip("He:Pressure", T0, 10, name="Helium bottle"),
             _trip("CHL:Temp", T0 + HOUR, 5, tl.ALARM, group="Chillers",
                   name="DA1 Chiller"),
             _trip("CHL2:Temp", T0 - 3 * 24 * HOUR, 5, name="DA2 Chiller")]
    now = T0 + 2 * HOUR
    day = [(now - 24 * HOUR, now)]
    assert len(tl.filter_trips(trips, now, windows=day)) == 2
    assert [t.pv for t in tl.filter_trips(trips, now, level=tl.ALARM)] == \
        ["CHL:Temp"]
    assert len(tl.filter_trips(trips, now, group="Chillers")) == 1
    assert len(tl.filter_trips(trips, now, text="chiller")) == 2
    assert len(tl.filter_trips(trips, now, text="da1 chil")) == 1
    assert len(tl.filter_trips(trips, now, text="helium")) == 1


def test_an_ongoing_trip_counts_in_every_window_it_touches():
    t = tl.Trip(pv="He", start_ns=T0 - 3 * 24 * HOUR)        # still going
    now = T0
    assert tl.filter_trips([t], now, windows=[(now - HOUR, now)])


def test_stats_by_pv_and_totals():
    trips = [_trip("A", T0, 10), _trip("A", T0 + HOUR, 30, tl.ALARM),
             _trip("B", T0, 5)]
    rows = tl.stats_by_pv(trips, T0 + 5 * HOUR)
    assert rows[0].pv == "A" and rows[0].trips == 2
    assert rows[0].alarms == 1 and rows[0].warnings == 1
    assert rows[0].longest_ns == 30 * MIN and rows[0].mean_ns == 20 * MIN
    assert rows[0].messages == 4
    tot = tl.totals(trips, T0)
    assert tot["trips"] == 3 and tot["pvs"] == 2 and tot["alarms"] == 1


def test_per_day_and_csv():
    trips = [_trip("A", T0, 10), _trip("A", T0 + 2 * 24 * HOUR, 30, tl.ALARM)]
    days = tl.per_day(trips)
    assert sum(w for w, _a in days.values()) == 1
    assert sum(a for _w, a in days.values()) == 1
    text = tl.to_csv(trips, T0)
    lines = text.strip().splitlines()
    assert lines[0].startswith("Start;End;Duration")
    assert len(lines) == 3 and ";340;" in lines[1] and "Alarm" in lines[2]
    assert ";30;" in lines[2]                  # minutes


def test_fmt_span():
    assert tl.fmt_span(30 * SEC) == "30 s"
    assert tl.fmt_span(45 * MIN) == "45 min"
    assert tl.fmt_span(5 * HOUR + 12 * MIN) == "5 h 12 min"
    assert tl.fmt_span(3 * 24 * HOUR + 4 * HOUR) == "3 d 4 h"


# --- per-PV repeat interval --------------------------------------------------

def _reminders(cooldown_minutes, hours=24, global_min=60.0):
    cfg = EvalConfig(debounce_count=1, renotify_cooldown_minutes=global_min,
                     settle_minutes=0, stable_seconds=0)
    ev = AlertEvaluator(cfg)
    st = AlertState()
    kinds = []
    t = T0
    for _ in range(int(hours * 60)):
        note = ev.evaluate(st, 340.0, HE, t,
                           cooldown_minutes=cooldown_minutes)
        if note is not None:
            kinds.append(note.kind)
        t += MIN
    return kinds


def test_default_repeats_with_the_global_interval():
    kinds = _reminders(None)
    assert kinds[0] == "transition" and kinds.count("reminder") == 23


def test_own_interval_once_a_day_and_never():
    assert _reminders(1440.0, hours=49).count("reminder") == 2
    assert _reminders(0.0).count("reminder") == 0
    assert _reminders(15.0, hours=1).count("reminder") == 3


def test_recovery_is_sent_whatever_the_interval():
    cfg = EvalConfig(debounce_count=1, renotify_cooldown_minutes=60,
                     settle_minutes=0, stable_seconds=0, recovery_notify=True)
    ev = AlertEvaluator(cfg)
    st = AlertState()
    ev.evaluate(st, 340.0, HE, T0, cooldown_minutes=0.0)
    note = ev.evaluate(st, 400.0, HE, T0 + MIN, cooldown_minutes=0.0)
    assert note is not None and note.level == AlertLevel.OK


def test_repeat_texts():
    assert repeat_text(60) == "every hour"
    assert repeat_text(1440) == "once a day"
    assert repeat_text(10080) == "once a week"
    assert repeat_text(0) == "never"
    assert repeat_text(120) == "every 2 h"
    assert repeat_text(2880) == "every 2 days"
    assert 0 in REPEAT_CHOICES and 1440 in REPEAT_CHOICES


def test_pvconfig_keeps_the_interval():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import monitor_tab as mt
    pv = mt.PVConfig(name="X:Y", repeat_minutes=1440.0)
    back = mt.PVConfig.from_dict(pv.to_dict())
    assert back.repeat_minutes == 1440.0
    assert mt.PVConfig.from_dict({"name": "X:Y"}).repeat_minutes is None
    assert mt.PVConfig.from_dict({"name": "X:Y",
                                  "repeat_minutes": "junk"}).repeat_minutes \
        is None
    assert mt.DEFAULT_SETTINGS["renotify_cooldown_minutes"] == 60


def test_monitor_wiring_records_saves_and_reloads():
    """The monitor's own methods on a stand-in window: a trip is recorded
    while alerting is NOT armed, written on finishing, and read back."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import types
    import monitor_tab as mt
    with tempfile.TemporaryDirectory() as d:
        old_dir = mt.api.APP_DIR
        mt.api.APP_DIR = Path(d)
        try:
            pv = mt.PVConfig(name="He:P", display_name="Helium", enabled=True,
                             warn_low=350.0, alarm_low=300.0, units="PSI")
            win = types.SimpleNamespace(settings=dict(mt.DEFAULT_SETTINGS),
                                        logged=[])
            win._log = lambda m: win.logged.append(m)
            for n in ("_trips_init", "_trips_save", "_trips_tick",
                      "_note_trip", "all_trips"):
                setattr(win, n, types.MethodType(getattr(mt.MonitorWidget, n),
                                                 win))
            win.TRIPS_OPEN_SAVE_NS = mt.MonitorWidget.TRIPS_OPEN_SAVE_NS
            win.log = object()                      # "the Log tab exists"
            win._trips_init()
            win.trip_rec.keep_open_s = 0
            rt = mt.PVRuntime()
            t = T0
            for v in (400, 340, 330, 360, 361):
                rt.current_value = v
                rt.live_level = AlertLevel(lvl(v))
                win._note_trip(pv, rt, pv.thresholds(), t)
                win._trips_tick(t)
                t += MIN
            assert mt._io_drain(5.0)
            assert len(win.trips_done) == 1
            assert any("Trip over: Helium" in m for m in win.logged)
            again = types.SimpleNamespace(settings=dict(mt.DEFAULT_SETTINGS))
            again._trips_init = types.MethodType(
                mt.MonitorWidget._trips_init, again)
            again._trips_save = types.MethodType(
                mt.MonitorWidget._trips_save, again)
            again.TRIPS_OPEN_SAVE_NS = mt.MonitorWidget.TRIPS_OPEN_SAVE_NS
            again._trips_init()
            assert mt._io_drain(5.0)
            assert [x.worst for x in again.trips_done] == [330]
            # alerting switched off for the PV ends an ongoing trip at once
            for v in (340, 340):
                rt.current_value = v
                rt.live_level = AlertLevel(lvl(v))
                win._note_trip(pv, rt, pv.thresholds(), t)
                t += MIN
            assert "He:P" in win.trip_rec.open
            pv.enabled = False
            win._note_trip(pv, rt, pv.thresholds(), t)
            win._trips_tick(t)
            assert win.trips_done[-1].note == "alerting off for this PV"
            assert mt._io_drain(5.0)
        finally:
            mt.api.APP_DIR = old_dir


# ---------------------------------------------------------------------------

def _run():
    fails = 0
    for name, fn in sorted((n, f) for n, f in globals().items()
                           if n.startswith("test_") and callable(f)):
        try:
            fn()
            print(f"PASS {name}")
        except Exception as e:      # noqa: BLE001
            fails += 1
            import traceback
            traceback.print_exc()
            print(f"FAIL {name}: {e!r}")
    print(f"\n{fails} failed" if fails else "\nall passed")
    return fails


if __name__ == "__main__":
    sys.exit(1 if _run() else 0)
