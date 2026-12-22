"""The "Data connection" alert treats outages close together as one episode:
one ALARM once data has been missing for 10 min, a reminder only every 12 h,
and one OK only after data has flowed without a gap for 15 min. For 2 h after
an OK a new outage is only logged. All of it, and the message texts, come
from system_alerts.json and change while the program runs. Pinned offline, no
window, with a fake clock.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import monitor_tab as mt                                          # noqa: E402
import system_alerts as sa                                        # noqa: E402

SEC = 1_000_000_000
POLL = 30 * SEC
T0 = 1_758_600_000 * SEC

UP = (20.0, "DegC", T0, "", 0, 20.0, (mt._EMPTY_T, mt._EMPTY_V))
DOWN = (None, "", 0, "connection refused", 0, None, (mt._EMPTY_T, mt._EMPTY_V))


class _Rig:
    def __init__(self, monkeypatch):
        self.now = T0
        monkeypatch.setattr(mt.api, "now_ns", lambda: self.now)
        # Never the real file beside the program: a fresh, missing one.
        self.file = Path(tempfile.mkdtemp(prefix="diag_sa_")) / "system_alerts.json"
        monkeypatch.setattr(sa, "FILE", self.file)
        monkeypatch.setitem(sa._cache, "mtime", "not read yet")
        # The program looks at the file at most every 30 s; these tests
        # change it between polls a fake clock apart, so look every time.
        monkeypatch.setattr(sa, "RECHECK_S", 0.0)
        self.sent = []
        w = SimpleNamespace(
            _monitoring=True,
            pvs=[SimpleNamespace(name="PV-A"), SimpleNamespace(name="PV-B")],
            settings=dict(mt.DEFAULT_SETTINGS),
            _watchdog_fail_streak=0, _watchdog_bad=False,
            _watchdog_since_ns=0, _watchdog_last_alarm_ns=0,
            _watchdog_ok_since_ns=0, _watchdog_fail_since_ns=0,
            _watchdog_last_ok_ns=0, _watchdog_quiet_logged=False,
            _sys_alerts_ready=True,
            _fmt_ts=mt.MonitorWidget._fmt_ts,
        )
        self.logged = []
        w._log = self.logged.append
        w._send_watchdog_alert = \
            lambda level, reason, prev=None: self.sent.append((level, reason))
        self.w = w

    def poll(self, up: bool, n: int = 1):
        for _ in range(n):
            res = UP if up else DOWN
            mt.MonitorWidget._check_data_watchdog(
                self.w, {"PV-A": res, "PV-B": res})
            self.now += POLL

    def levels(self):
        return [lvl for lvl, _ in self.sent]

    def write(self, data: dict):
        """Save system_alerts.json as a user would, with a new timestamp."""
        self.file.write_text(json.dumps(data), encoding="utf-8")
        st = self.file.stat()
        os.utime(self.file, (st.st_atime, st.st_mtime + len(self.sent) + 1))


ALARM_POLLS = 21          # first failed poll + 10 min of 30 s polls
POLLS_2H = int(2 * 3600 * SEC / POLL)


def test_flapping_gives_one_alarm_and_one_ok(monkeypatch):
    """24.10.2026: down, up 1 min, down 3 min, up 11 min, down... —
    six messages before, two now."""
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS)
    r.poll(True, 2)
    r.poll(False, 6)
    r.poll(True, 22)
    r.poll(False, 4)
    assert r.levels() == [mt.AlertLevel.ALARM], "still one episode, no OK yet"
    r.poll(True, 31)                      # 15 min and a bit, unbroken
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.OK]
    assert r.sent[0][1].startswith("PVs are not being read since ")
    assert r.sent[-1][1].startswith("PVs are read again (not read ")


def test_an_outage_shorter_than_10_minutes_says_nothing(monkeypatch):
    """31.10.2026 18:54: about two minutes without data sent ALARM + OK."""
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS - 1)        # 9.5 min
    r.poll(True, 40)
    assert r.sent == []


def test_an_outage_soon_after_an_ok_is_only_logged(monkeypatch):
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS)
    r.poll(True, 31)
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.OK]
    r.poll(True, 60)                      # 30 min of data
    r.poll(False, ALARM_POLLS + 10)       # second outage, inside the 2 h
    r.poll(True, 31)
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.OK]
    assert len(r.logged) == 1 and "not sent" in r.logged[0]


def test_an_outage_after_the_quiet_time_alarms(monkeypatch):
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS)
    r.poll(True, 31 + POLLS_2H)
    r.poll(False, ALARM_POLLS)
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.OK,
                          mt.AlertLevel.ALARM]


def test_a_quiet_outage_still_going_after_the_quiet_time_alarms(monkeypatch):
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS)
    r.poll(True, 31)
    r.poll(False, POLLS_2H + 2)
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.OK,
                          mt.AlertLevel.ALARM]


def test_a_long_outage_reminds_every_12_hours_not_sooner(monkeypatch):
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS)
    polls_12h = int(12 * 3600 * SEC / POLL)
    r.poll(False, polls_12h - 1)
    assert r.levels() == [mt.AlertLevel.ALARM], "no reminder before 12 h"
    r.poll(False, 1)
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.ALARM]
    assert "still not being read" in r.sent[-1][1]
    r.poll(False, polls_12h - 1)
    assert len(r.sent) == 2
    r.poll(False, 1)
    assert len(r.sent) == 3


def test_ok_waits_for_the_full_hold(monkeypatch):
    r = _Rig(monkeypatch)
    r.poll(False, ALARM_POLLS)
    r.poll(True, 29)                      # 14.5 min
    assert r.levels() == [mt.AlertLevel.ALARM]
    r.poll(True, 2)
    assert r.levels()[-1] == mt.AlertLevel.OK


def test_a_brief_message_is_the_title_and_one_line():
    """No PV / Value / State / Time lines on a message about the program
    itself — they said nothing ("PV: System", "Value: 0.0")."""
    import alerting
    p = alerting.AlertPayload(
        level=mt.AlertLevel.ALARM, prev_level=mt.AlertLevel.OK,
        pv_name="System", display_name="Data connection",
        value=0.0, units="", reason="PVs are not being read since 31.10. 17:39.",
        timestamp_str="2026-10-31 17:49:07", kind="transition", brief=True)
    assert p.markdown_body() == ("**[ALARM] Data connection**\n\n"
                                 "PVs are not being read since 31.10. 17:39.")
    assert p.text_body() == "PVs are not being read since 31.10. 17:39."


def test_an_edited_file_takes_effect_at_the_next_poll(monkeypatch):
    """Numbers and texts changed while the program runs — no restart."""
    r = _Rig(monkeypatch)
    r.write({"data_connection": {"alarm_after_minutes": 1.0,
                                 "alarm_text": "Archiver gone at {since}!"}})
    r.poll(False, 3)                      # 1 min
    assert r.levels() == [mt.AlertLevel.ALARM]
    assert r.sent[0][1].startswith("Archiver gone at ")
    assert any("loaded from" in line for line in r.logged)


def test_a_broken_text_sends_the_default_and_says_so(monkeypatch):
    r = _Rig(monkeypatch)
    r.write({"data_connection": {"alarm_text": "Down since {sinse}"}})
    r.poll(False, ALARM_POLLS)
    assert r.sent[0][1].startswith("PVs are not being read since ")
    assert any("does not fill in" in line for line in r.logged)


def test_a_broken_file_keeps_the_last_good_settings(monkeypatch):
    r = _Rig(monkeypatch)
    r.write({"data_connection": {"alarm_after_minutes": 1.0}})
    r.poll(True, 1)
    r.file.write_text("{ not json", encoding="utf-8")
    os.utime(r.file, (1, 2))
    r.poll(False, 3)
    assert r.levels() == [mt.AlertLevel.ALARM]
    assert any("could not be read" in line for line in r.logged)


def test_a_wrong_kind_of_value_keeps_the_default():
    merged = sa._merge(sa.DEFAULTS, {"data_connection": {
        "alarm_after_minutes": "ten", "fail_polls": 0, "send_ok": "no"}})
    dc = merged["data_connection"]
    assert dc["alarm_after_minutes"] == 10.0
    assert dc["fail_polls"] == 1
    assert dc["send_ok"] is True


def test_the_file_is_written_once_with_this_pcs_old_numbers(monkeypatch):
    r = _Rig(monkeypatch)
    r.w._sys_alerts_ready = False
    r.w.settings["data_watchdog_fail_polls"] = 20
    r.poll(True, 1)
    data = json.loads(r.file.read_text(encoding="utf-8"))
    assert data["data_connection"]["fail_polls"] == 20
    assert data["data_connection"]["alarm_text"] == \
        sa.DEFAULTS["data_connection"]["alarm_text"]
    assert data["show_details"] is False
