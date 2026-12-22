"""Archiver data path: bounded splitting, download deadline, reduced Learn
read, probes in parallel, channel-list retries off the caller's thread.

No network: the request functions are replaced.

Run with:  python testing/test_archive_speedups.py
"""

import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import requests  # noqa: E402

import chart_history as ch  # noqa: E402
import cpva_api as api  # noqa: E402

HOUR = int(3600 * 1e9)


class _Patch:
    """Set module attributes for one test and put them back afterwards."""

    def __init__(self):
        self._undo = []

    def set(self, mod, name, value):
        self._undo.append((mod, name, getattr(mod, name)))
        setattr(mod, name, value)

    def undo(self):
        for mod, name, value in reversed(self._undo):
            setattr(mod, name, value)


# ── 1. splitter ──────────────────────────────────────────────────────────────

def test_timeout_splits_only_once():
    calls = []
    p = _Patch()

    def slow(channel, s, e, timeout):
        calls.append((s, e))
        raise requests.ReadTimeout("slow")

    p.set(api, "cpva_fetch_samples", slow)
    failed = []
    try:
        api.cpva_fetch_samples_piecewise(
            "PV", 0, HOUR, 1.0, on_piece=lambda *a: None,
            on_piece_error=lambda s, e, x: failed.append((s, e)))
    finally:
        p.undo()
    # the whole hour, then its two halves - and no deeper
    assert len(calls) == 3, calls
    assert len(failed) == 2, failed


def test_size_refusal_still_splits_deep():
    calls = []
    p = _Patch()

    def too_big(channel, s, e, timeout):
        calls.append((s, e))
        if e - s > HOUR // 8:
            raise api.ResponseTooLarge(10, 5)
        return [{"time": s, "value": 1.0}]

    p.set(api, "cpva_fetch_samples", too_big)
    pieces = []
    try:
        api.cpva_fetch_samples_piecewise(
            "PV", 0, HOUR, 1.0, on_piece=lambda s, e, x: pieces.append(s))
    finally:
        p.undo()
    assert len(pieces) == 8, pieces


def test_connection_error_after_timeout_split_stops():
    calls = []
    p = _Patch()

    def flaky(channel, s, e, timeout):
        calls.append((s, e))
        if len(calls) == 1:
            raise requests.ReadTimeout("slow")
        raise requests.ConnectionError("gone")

    p.set(api, "cpva_fetch_samples", flaky)
    try:
        api.cpva_fetch_samples_piecewise(
            "PV", 0, HOUR, 1.0, on_piece=lambda *a: None,
            on_piece_error=lambda *a: None)
    finally:
        p.undo()
    assert len(calls) == 3, calls


# ── 2. whole-download deadline ───────────────────────────────────────────────

class _TrickleResp:
    headers = {}

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        for _ in range(1000):
            time.sleep(0.01)
            yield b" "

    def close(self):
        pass


def test_trickling_answer_is_abandoned():
    p = _Patch()
    p.set(api._SESSION, "get", lambda *a, **k: _TrickleResp())
    p.set(api, "DOWNLOAD_DEADLINE_FACTOR", 0.1)
    t0 = time.monotonic()
    try:
        api._http_get_json("http://x", timeout=1.0)
    except requests.Timeout:
        pass
    else:
        raise AssertionError("no timeout")
    finally:
        p.undo()
    assert time.monotonic() - t0 < 2.0


# ── 5. reduced fetch for Learn ───────────────────────────────────────────────

def _fake_samples(channel, s, e, timeout):
    i = s // HOUR
    return [{"time": s, "value": float(i), "metaData": {"units": "degC"}},
            {"time": s + 1, "value": True},                 # bool: skipped
            {"time": s + 2, "value": float("nan")},         # not finite
            {"time": s + 3, "value": "text"},               # not a number
            {"time": s + 4, "value": [float(i) + 0.5]}]     # one-element list


def test_reduced_fetch_values_and_units():
    p = _Patch()
    p.set(api, "cpva_fetch_samples", _fake_samples)
    try:
        arr, units = api.cpva_fetch_values_reduced("PV", 0, 5 * HOUR, 1.0)
    finally:
        p.undo()
    assert arr.dtype == np.float64
    assert list(arr) == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5], arr
    assert units == "degC"


def test_reduced_fetch_cancel_raises():
    p = _Patch()
    p.set(api, "cpva_fetch_samples", _fake_samples)
    n = {"asked": 0}

    def cancel():
        n["asked"] += 1
        return n["asked"] > 3

    try:
        api.cpva_fetch_values_reduced("PV", 0, 50 * HOUR, 1.0,
                                      cancel_fn=cancel, max_workers=1)
    except api.FetchCancelled as e:
        assert str(e) == "cancelled"
    else:
        raise AssertionError("not cancelled")
    finally:
        p.undo()


def test_reduced_fetch_errors_dict():
    p = _Patch()

    def half_bad(channel, s, e, timeout):
        if s // HOUR == 1:
            raise ValueError("bad hour")
        return _fake_samples(channel, s, e, timeout)

    p.set(api, "cpva_fetch_samples", half_bad)
    bad = {}
    try:
        arr, _u = api.cpva_fetch_values_reduced("PV", 0, 3 * HOUR, 1.0,
                                                errors=bad)
    finally:
        p.undo()
    assert "PV" in bad
    assert list(arr) == [0.0, 0.5, 2.0, 2.5], arr


def test_reduced_fetch_memory_guard_reason():
    class Guard:
        reason = "the PC had promised 95 % of its memory limit"

        def __call__(self):
            return True

    p = _Patch()
    p.set(api, "cpva_fetch_samples", _fake_samples)
    try:
        api.cpva_fetch_values_reduced("PV", 0, 2 * HOUR, 1.0,
                                      mem_guard=Guard())
    except api.FetchCancelled as e:
        assert "95 %" in str(e)
    else:
        raise AssertionError("guard ignored")
    finally:
        p.undo()


# ── 4. probes in parallel, order kept ────────────────────────────────────────

def test_probe_all_keeps_order_and_runs_together():
    p = _Patch()
    running = {"now": 0, "most": 0}
    lock = threading.Lock()

    def fake_probe(pv, s, e, *, timeout):
        with lock:
            running["now"] += 1
            running["most"] = max(running["most"], running["now"])
        time.sleep(0.05)
        with lock:
            running["now"] -= 1
        r = ch.RateProbe()
        r.rate_per_hour = float(pv[2:])
        r.n_answered = 1
        return r

    p.set(ch, "probe_rate", fake_probe)
    names = [f"PV{i}" for i in range(6)]
    try:
        got = ch._probe_all(names, 0, 100 * HOUR, 1.0)
    finally:
        p.undo()
    assert list(got) == names
    assert [got[n].rate_per_hour for n in names] == [float(i) for i in range(6)]
    assert running["most"] > 1


# ── 3. channel lists: only the first load waits ─────────────────────────────

def test_list_retry_does_not_block_caller():
    p = _Patch()
    p.set(api, "_first_load_done", True)
    p.set(api, "_retry_running", False)
    p.set(api, "_lists_tried_at", 0.0)
    p.set(api, "_cpva_names", None)
    p.set(api, "_proxy_names", {})
    gate = threading.Event()

    def slow_get(*a, **k):
        gate.wait(5)
        raise requests.ConnectionError("down")

    p.set(api, "_get_json_or_backup", slow_get)
    p.set(api, "_proxy_get_json", slow_get)
    try:
        t0 = time.monotonic()
        api._load_lists()
        assert time.monotonic() - t0 < 0.5
        assert api._retry_running
        # a second call while the retry runs starts nothing and returns at once
        t0 = time.monotonic()
        api._load_lists()
        assert time.monotonic() - t0 < 0.5
        gate.set()
        for _ in range(100):
            if not api._retry_running:
                break
            time.sleep(0.02)
        assert not api._retry_running
    finally:
        gate.set()
        p.undo()


def _run_all():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")


if __name__ == "__main__":
    _run_all()
    print("all archive speed-up tests passed")
