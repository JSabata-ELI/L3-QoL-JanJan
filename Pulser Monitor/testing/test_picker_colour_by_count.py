"""The pulser picker grids (Statistics, Rates & trends) colour a cell by how often the
pulser went out, as the Pulser map does — a pulser that was dead for a while is not
painted red when it blinked little (operator, 9 Dec 2026)."""
import os
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "Agg")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.colors import LinearSegmentedColormap, to_hex

import main as m

names = [f"{c}{r}" for c in "ABCDE" for r in range(1, 9)]
dead = {"D2", "B6"}
stats = [SimpleNamespace(name=n, is_dead=n in dead) for n in names]
x = SimpleNamespace(stats=stats)
cam = "DA3"
counts = {(cam, n): 0 for n in names}
counts.update({(cam, "B3"): 1058, (cam, "D2"): 1, (cam, "B6"): 2, (cam, "C7"): 261})

fig = Figure(figsize=(3, 4))
gs = fig.add_gridspec(1, 1)
out = m._draw_pulser_picker(fig, gs[0, 0], [(cam, x)], counts, None, False)
ax, (_c, _x, cellmap) = next(iter(out.items()))
grad = LinearSegmentedColormap.from_list("status", m._STATUS_GRADIENT)
colour = {}
for p, idx in zip(ax.patches, cellmap.values()):
    colour[stats[idx].name] = to_hex(p.get_facecolor())

fails = 0


def check(label, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + label)
    fails += not ok


most = 1058
for n in ("D2", "B6", "B3", "C7", "A1"):
    k = counts[(cam, n)]
    want = to_hex(grad(k / most)) if k else m._STATUS_GRADIENT[0].lower()
    check(f"{n} ({k} blinks{', dead' if n in dead else ''}) -> {colour[n]} == {want}",
          colour[n] == want)
check("dead D2 is not red", colour["D2"] != to_hex(m.DANGER))

# Graph titles always name the array (operator, 9 Dec 2026).
lbl = m._cam_label(cam)
w1 = m._graph_who([(cam, x)], (cam, "A6"))
w2 = m._graph_who([(cam, x)], None)
check(f"picked pulser title names the array: {w1!r}", w1 == "PC3A6")
check(f"all-pulsers title names the array: {w2!r}", lbl in w2)
sys.exit(1 if fails else 0)
