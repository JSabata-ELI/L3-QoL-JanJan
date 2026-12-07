"""The live graph's average line + lowest…highest band (_envelope_bands)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import monitor_tab as mt  # noqa: E402

SEC = 10**9


def _noisy(n=20_000, seed=3):
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=np.int64) * SEC + 1_800_000_000 * SEC
    v = 16.3 + rng.choice([-0.05, 0.05], size=n)
    return t, v


def test_short_series_comes_back_whole_without_band():
    t, v = _noisy(500)
    et, m, lo, hi = mt._envelope_bands(t, v, mt.GRAPH_BAND_COLUMNS)
    assert et is t and m is v and lo is v and hi is v
    assert not mt.GraphPanel._has_spread(lo, hi)


def test_one_sample_spike_reaches_the_band_edge():
    t, v = _noisy()
    v[12_345] = 95.0
    v[777] = 10.0
    _t, m, lo, hi = mt._envelope_bands(t, v, mt.GRAPH_BAND_COLUMNS)
    assert hi.max() == 95.0 and lo.min() == 10.0
    assert m.max() < 95.0, "the line is the average, not the spike"
    assert mt.GraphPanel._has_spread(lo, hi)


def test_mean_is_the_column_average():
    t = np.arange(10_000, dtype=np.int64) * SEC
    v = np.arange(10_000, dtype=np.float64)
    et, m, lo, hi = mt._envelope_bands(t, v, 101)
    assert m.size <= 101 + 1
    per = 100                                    # 10 000 readings / 100 columns
    assert m[0] == np.mean(v[:per])
    assert lo[0] == 0.0 and hi[0] == per - 1
    assert bool(np.all(lo <= m)) and bool(np.all(m <= hi))


def test_padding_does_not_bend_the_last_average():
    t = np.arange(1_003, dtype=np.int64) * SEC
    v = np.zeros(1_003)
    v[-1] = 100.0
    _t, m, _lo, _hi = mt._envelope_bands(t, v, 100)
    # The last column holds real readings only: zeros and the one 100.
    assert m[-2] < 100.0


def test_newest_reading_is_the_last_point_and_times_rise():
    t, v = _noisy()
    et, m, lo, hi = mt._envelope_bands(t, v, mt.GRAPH_BAND_COLUMNS)
    assert et[-1] == t[-1] and m[-1] == v[-1]
    assert bool(np.all(np.diff(et) >= 0))
    assert et.size == m.size == lo.size == hi.size
    assert et.size <= mt.GRAPH_BAND_COLUMNS + 1


def test_cursor_reads_the_step_under_the_mouse():
    arr = np.array([1.0, 2.0, 3.0])
    assert mt.GraphPanel._snap_index(arr, 1.9) == 0
    assert mt.GraphPanel._snap_index(arr, 2.0) == 1
    assert mt.GraphPanel._snap_index(arr, 0.5) == 0
    assert mt.GraphPanel._snap_index(arr, 9.0) == 2
    assert mt.GraphPanel._snap_at(arr, arr * 10, 1.9) == 20.0   # nearest
