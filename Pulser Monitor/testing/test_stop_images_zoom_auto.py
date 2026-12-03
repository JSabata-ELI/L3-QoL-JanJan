"""30 Nov 2026 (operator):
  * a click on a stop in Statistics → "Array stops" shows its images — above all a restart
    attempt: Reference / Before / Restart / After;
  * both "blinks over time" graphs zoom: right-drag in, right-click out;
  * "Colour max:" (and "Warm-up level") take "auto" back by typing or clearing the box.

Nothing is shown and nothing takes focus.  Run:  python testing/test_stop_images_zoom_auto.py
"""
import os
import pathlib
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

HERE = pathlib.Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
from PySide6.QtGui import QValidator  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import main  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


# ── 1. images of a stop ─────────────────────────────────────────────────────────────
S = main._NS_PER_S
T0 = 1_780_000_000 * S
N = 200
times = [T0 + i * S for i in range(N)]
state = np.ones((2, N), dtype=np.int8)       # pulser 0 = A1, pulser 1 = A2 (always lit)
score = np.ones((N, 2), dtype=np.float64)
state[0, 50:160] = main.STATE_OFF            # A1 dark from 50 s, lit again at 160 s
score[50:160, 0] = 0.3
score[105, 0] = 0.2                          # the darkest image of the restart
trip1 = main.ArrayTrip(start_ns=T0 + 55 * S, end_ns=T0 + 100 * S, kind=main.GAP_TRIP,
                       caused_by=[("A1", 5)])
trip2 = main.ArrayTrip(start_ns=T0 + 110 * S, end_ns=T0 + 150 * S, kind=main.GAP_RETRY,
                       retry_for="A1")
trip3 = main.ArrayTrip(start_ns=T0 + 180 * S, end_ns=T0 + 190 * S, kind=main.GAP_SHORT)
an = SimpleNamespace(times_ns=times, state_matrix=state, score_matrix=score,
                     stats=[SimpleNamespace(name="A1"), SimpleNamespace(name="A2")],
                     trips=[trip1, trip2, trip3])
samples = [SimpleNamespace(ts_ns=t, path=f"C:/nowhere/f{i:03d}.png")
           for i, t in enumerate(times)]
p = main._EvidencePanel()
p.set_context("TEST", [], an, samples, T0 + N * S)


def frame_of(tile):
    return None if tile[1] is None else (tile[1] - T0) // S


check(p._stop_pulser(trip2) == 0 and p._stop_pulser(trip1) == 0
      and p._stop_pulser(trip3) == -1, "pulser of each stop: retry_for / culprit / none")
origin, prev = p._stops_before(trip2)
check(origin is trip1 and prev is trip1, "restart attempt traced back to the stop A1 caused")

titles, tiles = p._frames_for_stop(0, trip2)
check(titles[2] == "Restart", f"restart attempt titles {titles}")
check(frame_of(tiles[1]) == 49, f"Before = last lit image before the first stop "
                                 f"({frame_of(tiles[1])})")
check(frame_of(tiles[2]) == 105, f"Restart = darkest image of the restart stretch "
                                 f"({frame_of(tiles[2])})")
check(frame_of(tiles[3]) == 160, f"After = first lit image after ({frame_of(tiles[3])})")
check("restart" in tiles[2][2] and "after full power came back" in tiles[2][2],
      "Restart caption says where it is")

titles, tiles = p._frames_for_stop(0, trip1)
check(titles[2] == "Dark", "trip titles")
check(frame_of(tiles[1]) == 49 and frame_of(tiles[2]) == 50 and frame_of(tiles[3]) == 160,
      f"trip: before/dark/after = {[frame_of(t) for t in tiles[1:]]}")

titles, tiles = p._frames_for_stop(-1, trip3)
check(titles[1] == "Before the stop", "short stop titles")
check([frame_of(t) for t in tiles[1:]] == [179, 185, 190],
      f"short stop: before/during/after = {[frame_of(t) for t in tiles[1:]]}")

# A restart too short to have an image read: the tile says so.
short_an = SimpleNamespace(**{**an.__dict__})
p2 = main._EvidencePanel()
smp2 = [s for s in samples if not (100 <= (s.ts_ns - T0) // S <= 110)]
p2.set_context("TEST", [], short_an, smp2, T0 + N * S)
_t, tiles = p2._frames_for_stop(0, trip2)
check(tiles[2][0] is None and "no image read during the restart" in tiles[2][2],
      f"restart with no image: {tiles[2][2]!r}")

p.show_stop(sorted(an.trips, key=lambda t: t.start_ns), 1)
check("restart attempt" in p._head.text(), f"header: {p._head.text()}")
check(p._views[2]._title == "Restart", "tile titles set for the stop")
p.stop_background()
p2.stop_background()

# ── 2. zoom ─────────────────────────────────────────────────────────────────────────
fig = Figure(figsize=(6, 3))
canvas = FigureCanvasQTAgg(fig)
ax = fig.add_subplot(111)
x = np.arange(10, dtype=float)
ax.bar(x, [1, 1, 1, 9, 1, 1, 2, 3, 1, 1], width=1.0, align="edge")
ax.set_xlim(0, 10)
ax.set_ylim(0, 12)
seen = []
z = main._XZoom(canvas, seen.append)
z.attach(ax, "k")


def ev(button, px, xd):
    return SimpleNamespace(button=button, x=px, xdata=xd, inaxes=ax)


z._on_press(ev(1, 100, 5.0))
check(z._press is None, "left button ignored")
z._on_press(ev(3, 100, 5.0))
z._on_motion(ev(3, 200, 8.0))
z._on_release(ev(3, 200, 8.0))
check(ax.get_xlim() == (5.0, 8.0), f"right-drag zooms ({ax.get_xlim()})")
# Headroom for the repetition-rate band along the top (2 Dec 2026).
check(abs(ax.get_ylim()[1] - 3 * main._BAND_HEADROOM) < 1e-9,
      f"y refitted to bars in view ({ax.get_ylim()})")
check(seen[-1] == (5.0, 8.0), "on_change told the limits")
z.zoom_to(6.0, 7.0)
z._on_press(ev(3, 150, 6.5))
z._on_release(ev(3, 151, 6.5))
check(ax.get_xlim() == (5.0, 8.0), "right-click steps back one level")
z._on_press(ev(3, 150, 6.5))
z._on_release(ev(3, 150, 6.5))
check(ax.get_xlim() == (0.0, 10.0) and ax.get_ylim() == (0.0, 12.0),
      "right-click again: the whole window, as drawn")
check(seen[-1] is None, "on_change told: whole window")
z.zoom_to(2.0, 4.0)
ax2 = fig.add_subplot(212)
ax2.bar(x, x, width=1.0, align="edge")
z.attach(ax2, "k")
check(ax2.get_xlim() == (2.0, 4.0), "same window redrawn: zoom kept")
z.attach(ax2, "other")
check(z.zoomed is None, "new window: zoom cleared")

# ── 3. "auto" by typing ─────────────────────────────────────────────────────────────
sp = main._AutoSpin()
sp.setRange(0.0, 9999.0)
sp.setDecimals(2)
sp.setValue(2.0)
check(sp.text() == sp.textFromValue(2.0), "2 shown")
sp.lineEdit().setText("")
sp.interpretText()
check(sp.value() == 0.0 and sp.text() == "auto", f"cleared → auto ({sp.text()!r})")
sp.setValue(2.0)
sp.lineEdit().setText("auto")
sp.interpretText()
check(sp.value() == 0.0, "typed 'auto' → auto")
st = sp.validate("au", 2)[0]
check(st != QValidator.State.Invalid, "'au' not rejected while typing")
sp.setValue(2.0)
sp.lineEdit().setText("AU")
sp.interpretText()
check(sp.value() == 0.0, "'AU' + Enter → auto")
sp.lineEdit().setText("3,5" if sp.locale().decimalPoint() == "," else "3.5")
sp.interpretText()
check(abs(sp.value() - 3.5) < 1e-9, f"a number still works ({sp.value()})")
check(sp.validate("x", 1)[0] == QValidator.State.Invalid, "letters rejected")

print("\nFAILED: %d" % len(FAILS) if FAILS else "\nall ok")
sys.exit(1 if FAILS else 0)
