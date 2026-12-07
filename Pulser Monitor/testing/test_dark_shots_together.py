"""Dark shots of all arrays together ("All arrays" row of "Arrays side by side"): a shot
dark on two arrays counts once, each camera's clock offset is taken off first, a blink
three frames long is three shots.

    python testing/test_dark_shots_together.py
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main as pm  # noqa: E402
import pm_ptm1  # noqa: E402

S = pm._NS_PER_S
STEP = int(0.3 * S)                       # 3.3 Hz


def _array(cam: str, blinks: list, n: int = 200):
    """Frames every 0.3 s on the shot clock, as the camera stamps them (+ its offset);
    `blinks` = [(first frame index, dark frames)]."""
    off = int(pm_ptm1.DEFAULT_OFFSET_S.get(cam, pm_ptm1.DEFAULT_OFFSET_OTHER_S) * S)
    t = [1000 * S + i * STEP + off for i in range(n)]
    evs = [NS(is_blink=True, start_ns=t[i], last_dark_ns=t[i + k - 1],
              recovery_ns=t[i + k]) for i, k in blinks]
    return cam, NS(times_ns=t, stats=[NS(events=evs)])


def test_counts():
    lo, hi = 0, 10 ** 13 * S
    da1 = _array("PD1M1", [(10, 1), (50, 3)])
    da2 = _array("PD2M1", [(10, 1), (80, 1)])      # shot 10 dark on DA1 and DA2
    assert pm._dark_shots(da1[1], lo, hi) == 4
    assert pm._dark_shots(da2[1], lo, hi) == 2
    # 4 + 2 − the shared shot 10 = 5, although DA2's camera runs 0.35 s later than DA1's.
    assert pm._dark_shots_together([da1, da2], lo, hi) == 5
    assert pm._dark_shots_together([da1], lo, hi) == 4
    assert pm._dark_shots_together([], lo, hi) == 0
    # Neighbouring shots on two arrays stay two shots.
    da3 = _array("PD3M1", [(11, 1)])
    assert pm._dark_shots_together([da1, da3], lo, hi) == 5


if __name__ == "__main__":
    test_counts()
    print("test_dark_shots_together: ok")
