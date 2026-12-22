"""The "Data connection" ALARM says why reading fails and whose side that is.

31.10.2026: two outages, and afterwards nothing could tell whether this PC had
lost the network or the archiver had stopped answering — the Log tab was gone
with the window. Now every failed read is classed (could not connect / no
answer in time / HTTP code), a fully failed poll asks the network who still
answers, the verdict rides along in the ALARM, and the Log is also a file.
Offline: the archiver and the network probe are stand-ins.
"""
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import monitor_tab as mt                                          # noqa: E402
from test_data_watchdog_episode import (                         # noqa: E402
    ALARM_POLLS, DOWN, POLL, _Rig,
)


# --- what kind of failure ------------------------------------------------------

def _http_error(code):
    resp = requests.Response()
    resp.status_code = code
    return requests.HTTPError(f"{code} Server Error", response=resp)


@pytest.mark.parametrize("exc, kind", [
    (requests.ConnectionError("refused"), "could not connect"),
    (requests.ConnectTimeout("connect timed out"), "could not connect"),
    (mt.api.ArchiveUnreachable("both down"), "could not connect"),
    (requests.ReadTimeout("read timed out"), "no answer in time"),
    (_http_error(500), "HTTP 500"),
    (ValueError("Expecting value"), "unreadable answer"),
    (KeyError("x"), "KeyError"),
])
def test_each_failure_has_a_kind(exc, kind):
    assert mt._error_kind(exc) == kind


# --- whose side -----------------------------------------------------------------

PROBE_ALL_DOWN = [("archiver", False), ("L3 proxy 1", False),
                  ("L3 proxy 2", False), ("domain server DC1", False)]
PROBE_ARCH_DOWN = [("archiver", False), ("L3 proxy 1", False),
                   ("L3 proxy 2", False), ("domain server DC1", True)]
PROBE_ARCH_UP = [("archiver", True), ("L3 proxy 1", True),
                 ("L3 proxy 2", True), ("domain server DC1", True)]


def test_nothing_answering_is_our_side():
    text = mt._describe_cause({"could not connect": 31}, PROBE_ALL_DOWN)
    assert "could not connect (31×)" in text
    assert "our side" in text


def test_archiver_alone_unreachable_is_its_side():
    text = mt._describe_cause({"could not connect": 31}, PROBE_ARCH_DOWN)
    assert "archiver side" in text
    assert "Not reachable: archiver, L3 proxy 1, L3 proxy 2." in text


def test_archiver_reachable_but_failing_is_its_side():
    text = mt._describe_cause({"no answer in time": 20, "HTTP 500": 11},
                              PROBE_ARCH_UP)
    assert text.startswith("Reads failed: no answer in time (20×), HTTP 500 (11×).")
    assert "archiver side" in text


def test_without_a_probe_only_the_kinds_are_said():
    assert mt._describe_cause({"HTTP 503": 2}, None) == \
        "Reads failed: HTTP 503 (2×)."


# --- the poll gathers it --------------------------------------------------------

def _settings():
    s = dict(mt.DEFAULT_SETTINGS)
    s["poll_max_workers"] = 4
    return s


class _Sig:
    def __init__(self):
        self.value = None

        class _D:
            def emit(_s, v):
                self.value = v
        self.done = _D()


def test_a_fully_failed_poll_counts_kinds_and_asks_the_network(monkeypatch):
    def archive(name, start, end, timeout):
        if name == "A":
            raise requests.ReadTimeout("slow")
        raise requests.ConnectionError("refused")

    asked = []
    monkeypatch.setattr(mt.api, "cpva_fetch_samples", archive)
    monkeypatch.setattr(mt, "_probe_network",
                        lambda: asked.append(1) or PROBE_ARCH_DOWN)
    sig = _Sig()
    mt._PollWorker(sig, ["A", "B", "C"], _settings()).run()
    res = sig.value
    assert res.kinds == {"no answer in time": 1, "could not connect": 2}
    assert res.probe == PROBE_ARCH_DOWN and asked == [1]
    assert set(res) == {"A", "B", "C"}, "still a plain {name: result} map"


def test_a_poll_with_any_reading_does_not_probe(monkeypatch):
    def archive(name, start, end, timeout):
        if name == "A":
            raise requests.ConnectionError("refused")
        return [{"time": end - 1, "value": 20.0}]

    monkeypatch.setattr(mt.api, "cpva_fetch_samples", archive)
    monkeypatch.setattr(mt, "_probe_network",
                        lambda: pytest.fail("must not probe"))
    sig = _Sig()
    mt._PollWorker(sig, ["A", "B"], _settings()).run()
    assert sig.value.probe is None


def test_the_probe_targets_name_archiver_proxies_and_domain(monkeypatch):
    monkeypatch.setenv("LOGONSERVER", r"\\ELIDC01")
    monkeypatch.setenv("COMPUTERNAME", "MYPC")
    labels = [t[0] for t in mt._probe_targets()]
    assert labels[0] == "archiver"
    assert "L3 proxy 1" in labels and "L3 proxy 2" in labels
    assert "domain server ELIDC01" in labels


# --- the ALARM carries it -------------------------------------------------------

def _failed(kinds, probe):
    res = mt._PollResult({"PV-A": DOWN, "PV-B": DOWN})
    res.kinds, res.probe = kinds, probe
    return res


def test_the_alarm_says_whose_side(monkeypatch):
    r = _Rig(monkeypatch)
    for _ in range(ALARM_POLLS):
        mt.MonitorWidget._check_data_watchdog(
            r.w, _failed({"could not connect": 2}, PROBE_ALL_DOWN))
        r.now += POLL
    assert r.levels() == [mt.AlertLevel.ALARM]
    assert r.sent[0][1].startswith("PVs are not being read since ")
    assert "our side" in r.sent[0][1]
    # Logged once for the outage, not on every poll of it.
    assert sum("WATCHDOG: no PV could be read" in ln for ln in r.logged) == 1


def test_the_ok_carries_no_cause(monkeypatch):
    r = _Rig(monkeypatch)
    for _ in range(ALARM_POLLS):
        mt.MonitorWidget._check_data_watchdog(
            r.w, _failed({"HTTP 500": 2}, PROBE_ARCH_UP))
        r.now += POLL
    r.poll(True, 31)
    assert r.levels() == [mt.AlertLevel.ALARM, mt.AlertLevel.OK]
    assert "archiver side" in r.sent[0][1]
    assert "side" not in r.sent[1][1]


# --- the Log is also a file -------------------------------------------------------

def test_log_lines_go_to_the_file_and_roll_over(monkeypatch, tmp_path):
    f = tmp_path / "diagnostic_log.txt"
    monkeypatch.setattr(mt, "LOG_FILE", f)
    monkeypatch.setattr(mt, "LOG_FILE_MAX_BYTES", 100)
    # Lines are written by a background thread; wait for each one.
    mt._write_log_file("[2026-10-31 17:39:07] first")
    assert mt._log_flush(5.0)
    assert f.read_text(encoding="utf-8") == "[2026-10-31 17:39:07] first\n"
    for i in range(10):
        mt._write_log_file(f"[2026-10-31 17:40:0{i}] line {i}")
        assert mt._log_flush(5.0)
    assert (tmp_path / "diagnostic_log.1.txt").exists()
    assert f.stat().st_size <= 200


def test_a_source_run_never_logs_into_the_source_folder():
    assert Path(__file__).resolve().parents[1] not in mt.LOG_FILE.parents
