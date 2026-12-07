"""_BackfillWorker must never hold the archive it reads.

The old shape collected every chunk of every PV into Python lists and reduced
only at the end. For the twelve hours the graph now keeps, that is ~2 M
readings across 31 PVs — the shape that has taken this PC down before. The
rewrite reduces each answer in the thread that received it and lets it go.

That promise is checked here with a stand-in archiver whose answers are
counted and weak-referenced; no network.
"""
import gc
import sys
import threading
import weakref
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chart_history                                              # noqa: E402
import cpva_api as api                                            # noqa: E402
import monitor_tab as mt                                          # noqa: E402

SEC = 1_000_000_000
END = 1_758_600_000 * SEC
RATE_HZ = 1.9                      # the fastest PV measured 23 Sep 2026


class _Answer(list):
    """A plain list cannot be weak-referenced, and whether each answer is
    released is exactly what these tests are about."""


class _Sig:
    class _S:
        def __init__(self):
            self.value = None
            self.lines = []

        def emit(self, v):
            self.value = v
            self.lines.append(v)

    def __init__(self):
        self.done, self.log = self._S(), self._S()


class _Archive:
    """A stand-in CPVA that counts what it served and remembers each answer."""

    def __init__(self, dip_at=None, dip_channel=None, rate_hz=RATE_HZ):
        self.rate_hz = rate_hz
        self.requests = 0
        self.readings = 0
        self.answers = []
        self._dip_at = dip_at
        self._dip_channel = dip_channel
        self._lock = threading.Lock()

    def __call__(self, channel, start_ns, end_ns, timeout):
        n = max(1, int((end_ns - start_ns) / SEC * self.rate_hz))
        out = _Answer({"time": start_ns + i * SEC, "value": 20.0,
                       "metaData": {"units": "DegC"}} for i in range(n))
        if (self._dip_at is not None and channel == self._dip_channel
                and start_ns <= self._dip_at < end_ns):
            out[n // 2]["value"] = 10.0
        with self._lock:
            self.requests += 1
            self.readings += n
            self.answers.append(weakref.ref(out))
        return out


def _run(monkeypatch, names, start, end, archive, max_points=216_000,
         workers=8, ranges=None):
    monkeypatch.setattr(api, "cpva_fetch_samples", archive)
    sig = _Sig()
    mt._BackfillWorker(sig, names, start, end, 10.0,
                       ranges if ranges is not None
                       else {n: (None, 80.0) for n in names},
                       max_points=max_points, workers=workers).run()
    return sig


@pytest.fixture(scope="module")
def twelve_hours():
    """The real shape: 31 PVs, twelve hours, ~2.5 M readings.

    Module-scoped and patched by hand — this is the one expensive fixture in
    the file, and building it once per assertion cost a minute of the suite.
    """
    names = [f"FAKE-PV-{i:02d}" for i in range(31)]
    start = END - 12 * 3600 * SEC
    archive = _Archive(dip_at=start + 6 * 3600 * SEC, dip_channel=names[0])
    real = api.cpva_fetch_samples
    api.cpva_fetch_samples = archive
    try:
        sig = _Sig()
        mt._BackfillWorker(sig, names, start, END, 10.0,
                           {n: (None, 80.0) for n in names},
                           max_points=216_000, workers=8).run()
    finally:
        api.cpva_fetch_samples = real
    return names, archive, sig


def test_it_reads_the_whole_window(twelve_hours):
    names, archive, sig = twelve_hours
    assert set(sig.done.value) == set(names)
    assert archive.readings > 2_000_000, "the fixture must be the real size"


def test_no_answer_is_still_alive_afterwards(twelve_hours):
    _names, archive, _sig = twelve_hours
    gc.collect()
    alive = [r for r in archive.answers if r() is not None]
    assert alive == [], (
        f"{len(alive)} of {len(archive.answers)} archive answers were kept — "
        f"this is the accumulation the rewrite exists to remove")


def test_what_it_keeps_is_a_small_fraction_of_what_it_read(twelve_hours):
    _names, archive, sig = twelve_hours
    held = sum(t.nbytes + v.nbytes for t, v in sig.done.value.values())
    raw = archive.readings * 345          # measured bytes per reading of JSON
    assert held < raw / 10
    assert held < 64 * 1024 * 1024


def test_nothing_exceeds_the_per_pv_cap(twelve_hours):
    _names, _archive, sig = twelve_hours
    assert all(len(t) <= 216_000 for t, _ in sig.done.value.values())


def test_every_pv_comes_back_in_time_order(twelve_hours):
    _names, _archive, sig = twelve_hours
    for t, _v in sig.done.value.values():
        assert bool(np.all(np.diff(t) >= 0))


def test_a_one_reading_dip_survives_the_backfill(twelve_hours):
    names, _archive, sig = twelve_hours
    assert float(sig.done.value[names[0]][1].min()) == 10.0


def test_the_plan_is_announced(twelve_hours):
    _names, _archive, sig = twelve_hours
    assert any("requests" in ln for ln in sig.log.lines)


# --- the awkward asks -------------------------------------------------------

def test_an_oversized_ask_is_sampled_and_says_so(monkeypatch):
    # The full 31 PVs, because sampling only starts once the request count
    # passes the budget — but a slow stand-in PV, because what is checked here
    # is the wording and the release, not the volume. The volume case is
    # `twelve_hours` above.
    names = [f"FAKE-PV-{i:02d}" for i in range(31)]
    archive = _Archive(rate_hz=0.05)
    sig = _run(monkeypatch, names, END - 3 * 86400 * SEC, END, archive)
    said = " ".join(sig.log.lines)
    assert "spread across the whole range" in said
    assert "take a few minutes" in said, "the wait is the honest warning"
    gc.collect()
    assert [r for r in archive.answers if r() is not None] == []


def test_a_refused_plan_still_reports_back(monkeypatch):
    """PlotTooBig must not leave the caller's in-flight flag stuck True."""
    def refuse(*a, **k):
        raise chart_history.PlotTooBig("far too much")

    monkeypatch.setattr(chart_history, "plan_tasks", refuse)
    sig = _run(monkeypatch, ["FAKE-PV-00"], END - 86400 * SEC, END, _Archive())
    assert sig.done.value == {}, "a result must always be emitted"
    assert any("far too much" in ln for ln in sig.log.lines)


def test_a_memory_trip_keeps_what_was_read(monkeypatch):
    names = ["FAKE-PV-00"]
    start = END - 6 * 3600 * SEC

    class _TripAfter:
        """Trips once a couple of chunks have been absorbed."""
        def __init__(self):
            self.tripped = False
            self.reason = "pretend the machine is full"
            self._n = 0

        def __call__(self):
            self._n += 1
            if self._n > 3:
                self.tripped = True
            return self.tripped

    monkeypatch.setattr(chart_history, "_MemoryGuard",
                        lambda *a, **k: _TripAfter())
    sig = _run(monkeypatch, names, start, END, _Archive())
    t, v = sig.done.value.get(names[0], (mt._EMPTY_T, mt._EMPTY_V))
    assert t.size > 0, "a partial read is still worth drawing"
    assert bool(np.all(np.diff(t) >= 0))
    assert any("stopped" in ln for ln in sig.log.lines)


def test_an_unreadable_pv_does_not_cost_the_others(monkeypatch):
    names = ["GOOD", "BAD"]
    good = _Archive()

    def archive(channel, start_ns, end_ns, timeout):
        if channel == "BAD":
            raise RuntimeError("archiver said no")
        return good(channel, start_ns, end_ns, timeout)

    sig = _run(monkeypatch, names, END - 3600 * SEC, END, archive)
    assert "GOOD" in sig.done.value and len(sig.done.value["GOOD"][0])
    assert "BAD" not in sig.done.value
    assert any("could not be read" in ln for ln in sig.log.lines)


def test_out_of_range_readings_never_reach_the_history(monkeypatch):
    def archive(channel, start_ns, end_ns, timeout):
        n = 100
        out = _Answer({"time": start_ns + i * SEC, "value": 20.0}
                      for i in range(n))
        out[10]["value"] = 999.0
        return out

    sig = _run(monkeypatch, ["A"], END - 3600 * SEC, END, archive,
               ranges={"A": (None, 80.0)})
    _t, v = sig.done.value["A"]
    assert 999.0 not in set(v.tolist())


def test_an_empty_window_reports_back_cleanly(monkeypatch):
    sig = _run(monkeypatch, ["A"], END, END, _Archive())
    assert sig.done.value == {}


# --- older data for a far-back X range ---------------------------------------

def test_a_picked_range_is_read_in_full_not_sampled(monkeypatch):
    """Four days of 31 PVs is past the sampling budget, but a range the user
    set on the X axis is looked at for gaps — sampling would invent them."""
    names = [f"FAKE-PV-{i:02d}" for i in range(31)]
    archive = _Archive(rate_hz=0.01)
    monkeypatch.setattr(api, "cpva_fetch_samples", archive)
    sig = _Sig()
    sig.progress = _Sig._S()
    seen = []
    sig.progress.emit = lambda done, total: seen.append((done, total))
    mt._BackfillWorker(sig, names, END - 4 * 86400 * SEC, END, 10.0,
                       {n: (None, 80.0) for n in names},
                       max_points=mt.OLDER_MAX_POINTS, workers=8,
                       full=True, label="Older data").run()
    said = " ".join(sig.log.lines)
    assert "spread across the whole range" not in said
    assert said.startswith("Older data")
    assert archive.requests == 31 * 96, "every hour of every PV"
    assert seen and seen[-1] == (31 * 96, 31 * 96)
    assert len(seen) <= 102, "one progress signal per percent at most"


class _OlderWin:
    """What ensure_view_loaded and _on_older reach for on the window."""
    ensure_view_loaded = mt.MonitorWidget.ensure_view_loaded
    _held_from_ns = mt.MonitorWidget._held_from_ns
    _on_older = mt.MonitorWidget._on_older
    _on_older_partial = mt.MonitorWidget._on_older_partial
    _merge_older = staticmethod(mt.MonitorWidget._merge_older)

    def __init__(self, held_from_ns):
        hist = mt._SampleHistory(span_ns=12 * 3600 * SEC, cap=1000)
        hist.append_samples(np.array([held_from_ns, END], dtype=np.int64),
                            np.array([20.0, 20.0]))
        self.pvs = [type("P", (), {"name": "A"})()]
        self.runtime = {"A": type("R", (), {"history": hist})()}
        self._older, self._older_from_ns, self._older_to_ns = {}, 0, 0
        self._older_ver = 0
        self._older_preview = {}
        self._older_inflight = False
        self._older_started_ns = 0
        self._older_want_ns = 0
        self._older_sig = None
        self.reads, self.lines, self.redraws = [], [], []
        self._log = self.lines.append
        self.graph = type("G", (), {
            "set_loading_note": lambda s, t: None,
            "redraw": lambda s: self.redraws.append(1),
            # The preview updates the curves in place (a full redraw only when
            # the picture's shape changed — refresh_data decides).
            "refresh_data": lambda s: self.redraws.append(1)})()

    def _start_older_read(self, start, end):
        self.reads.append((start, end))
        self._older_inflight = True
        self._older_started_ns = api.now_ns()


def test_only_the_missing_stretch_is_read(monkeypatch):
    monkeypatch.setattr(api, "now_ns", lambda: END)
    monkeypatch.setattr(mt.QTimer, "singleShot", lambda ms, fn: fn())
    held = END - 12 * 3600 * SEC
    w = _OlderWin(held)
    w.ensure_view_loaded(END - 3600 * SEC)
    assert w.reads == [], "inside the kept history: nothing to read"
    lo = END - 4 * 86400 * SEC
    w.ensure_view_loaded(lo)
    assert w.reads == [(lo, held)]
    w.ensure_view_loaded(lo - 86400 * SEC)
    assert len(w.reads) == 1, "one read at a time"
    t = np.array([lo, held - SEC], dtype=np.int64)
    w._on_older({"A": (t, np.array([1.0, 2.0]))}, lo, held)
    # The range was moved back a day while reading: that day follows.
    assert w.reads[-1] == (lo - 86400 * SEC, lo)
    assert w._older_from_ns == lo and w._older_to_ns == held


def test_a_range_past_the_limit_is_cut_to_it(monkeypatch):
    monkeypatch.setattr(api, "now_ns", lambda: END)
    w = _OlderWin(END - 12 * 3600 * SEC)
    w.ensure_view_loaded(END - 400 * 86400 * SEC)
    assert w.reads[0][0] == END - int(mt.OLDER_MAX_DAYS * 86_400e9)


def test_a_read_that_brought_nothing_is_not_retried_by_itself(monkeypatch):
    monkeypatch.setattr(api, "now_ns", lambda: END)
    monkeypatch.setattr(mt.QTimer, "singleShot", lambda ms, fn: fn())
    held = END - 12 * 3600 * SEC
    w = _OlderWin(held)
    w.ensure_view_loaded(END - 86400 * SEC)
    w._on_older({}, END - 86400 * SEC, held)
    assert len(w.reads) == 1
    assert any("retry" in ln for ln in w.lines)
    w.ensure_view_loaded(END - 86400 * SEC)
    assert len(w.reads) == 2, "setting the range again does retry"


def test_the_graph_draws_older_data_in_front_of_the_history():
    held = END - 12 * 3600 * SEC
    w = _OlderWin(held)
    ot = np.arange(END - 4 * 86400 * SEC, held, 600 * SEC, dtype=np.int64)
    w._older = {"A": (ot, np.full(ot.size, 5.0))}
    w._older_ver = 1
    panel = type("P", (), {"_win": w, "_series_cache": {}})()
    pv = w.pvs[0]
    x, y = mt.GraphPanel._series(panel, pv)
    assert x[0] == pytest.approx(mt._ns_to_num(ot[:1])[0])
    assert bool(np.all(np.diff(x) >= 0))
    assert y[0] == 5.0 and y[-1] == 20.0
    assert x.size <= mt.MAX_GRAPH_POINTS + 2


# --- drawing older data while it is still being read --------------------------

def test_newest_first_reads_each_pv_from_the_end_back():
    names = ["A", "B"]
    tasks, _mode, _p = chart_history.plan_tasks(
        names, END - 5 * 3600 * SEC, END, {n: 3600 * SEC for n in names},
        detail=True, newest_first=True)
    for n in names:
        starts = [t.start_ns if hasattr(t, "start_ns") else t[1]
                  for t in tasks if (getattr(t, "channel", None) or t[0]) == n]
        assert starts == sorted(starts, reverse=True)
        assert len(starts) == 5


def test_a_long_read_sends_what_it_has_so_far(monkeypatch):
    names = ["A", "B"]
    archive = _Archive(rate_hz=0.05)
    monkeypatch.setattr(api, "cpva_fetch_samples", archive)
    sig = _Sig()
    snaps = []
    sig.partial = _Sig._S()
    sig.partial.emit = lambda s: snaps.append(s)
    clock = {"t": 0.0}

    def tick():
        clock["t"] += 1.0           # every look at the clock is a second later
        return clock["t"]

    monkeypatch.setattr(mt.time, "monotonic", tick)
    mt._BackfillWorker(sig, names, END - 24 * 3600 * SEC, END, 10.0,
                       {n: (None, 80.0) for n in names},
                       max_points=mt.OLDER_MAX_POINTS, workers=1,
                       full=True, label="Older data", preview_s=2.0).run()
    assert snaps, "the graph must hear about the read before it ends"
    sizes = [snap["A"][0].size for snap in snaps if "A" in snap]
    assert sizes == sorted(sizes), "each snapshot holds more than the last"
    for snap in snaps:
        for t, _v in snap.values():
            assert bool(np.all(np.diff(t) >= 0))
            assert t.size <= mt.OLDER_MAX_POINTS
    # Newest-first: the first snapshot already touches the end of the range.
    first = snaps[0]["A"][0]
    assert int(first[-1]) > END - 3600 * SEC
    final = sig.done.value["A"][0]
    assert final.size >= sizes[-1]


def test_no_snapshots_unless_asked(monkeypatch):
    archive = _Archive(rate_hz=0.05)
    monkeypatch.setattr(api, "cpva_fetch_samples", archive)
    sig = _Sig()
    snaps = []
    sig.partial = _Sig._S()
    sig.partial.emit = lambda s: snaps.append(s)
    mt._BackfillWorker(sig, ["A"], END - 6 * 3600 * SEC, END, 10.0,
                       {"A": (None, 80.0)}, max_points=1000, workers=1).run()
    assert snaps == []


def test_the_window_draws_the_snapshot_then_the_final_result():
    held = END - 12 * 3600 * SEC
    w = _OlderWin(held)
    old_t = np.array([END - 3 * 86400 * SEC], dtype=np.int64)
    w._older = {"A": (old_t, np.array([1.0]))}
    sig = object()
    w._older_sig, w._older_inflight = sig, True
    snap_t = np.array([held - 2 * SEC, held - SEC], dtype=np.int64)
    w._on_older_partial({"A": (snap_t, np.array([2.0, 3.0]))}, sig)
    t, v = w._older_preview["A"]
    assert t.tolist() == [int(old_t[0])] + snap_t.tolist()
    assert w._older["A"][0].size == 1, "a snapshot is never kept as covered"
    assert w.redraws

    # A snapshot from a read that was replaced is ignored.
    w._on_older_partial({"A": (snap_t, np.array([9.0, 9.0]))}, object())
    assert 9.0 not in w._older_preview["A"][1].tolist()

    fin_t = np.array([held - 3 * SEC, held - 2 * SEC, held - SEC],
                     dtype=np.int64)
    w._on_older({"A": (fin_t, np.array([4.0, 5.0, 6.0]))},
                END - 86400 * SEC, held)
    assert w._older_preview == {}
    assert w._older["A"][0].tolist() == [int(old_t[0])] + fin_t.tolist()

    # Once landed, a late snapshot changes nothing.
    w._on_older_partial({"A": (snap_t, np.array([9.0, 9.0]))}, sig)
    assert w._older_preview == {}


def test_a_failed_read_drops_its_snapshot():
    w = _OlderWin(END - 12 * 3600 * SEC)
    sig = object()
    w._older_sig, w._older_inflight = sig, True
    w._on_older_partial({"A": (np.array([END - 86400 * SEC], dtype=np.int64),
                               np.array([1.0]))}, sig)
    assert w._older_preview
    w._on_older({}, END - 86400 * SEC, END - 12 * 3600 * SEC)
    assert w._older_preview == {} and w._older == {}


def test_the_graph_draws_the_snapshot_while_reading():
    held = END - 12 * 3600 * SEC
    w = _OlderWin(held)
    ot = np.arange(END - 2 * 86400 * SEC, held, 600 * SEC, dtype=np.int64)
    w._older_preview = {"A": (ot, np.full(ot.size, 7.0))}
    w._older_ver = 1
    panel = type("P", (), {"_win": w, "_series_cache": {}})()
    _x, y = mt.GraphPanel._series(panel, w.pvs[0])
    assert y[0] == 7.0
