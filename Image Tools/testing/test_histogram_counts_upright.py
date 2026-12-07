"""Shot Finder histogram: the shot count on a bar is always one upright line.

Never turned on its side, never digit over digit (10.11.2026). A number too
wide for its bar sits above it and may run over the neighbouring bars, but two
numbers never overlap; every number stays inside the plot. Two cases: a crowd
of narrow bars, and the 05.10.2026 SBW4 day (bars ~20 px, 227 · 480 · 315 side
by side). Screenshots go to the folder given as the first argument (default:
the system temp folder). The window is shown off-screen and never takes focus.

Run:  python testing/test_histogram_counts_upright.py [out_dir]
"""
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtWidgets import QApplication          # noqa: E402

import sf_t                                          # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = []


def check(what, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {what}" + (f": {detail}" if detail else ""))
    if not ok:
        fails.append(what)


app = QApplication([])
app.setStyle("Fusion")
h = sf_t._ShotHistogram()
h.setAttribute(sf_t.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
h.setWindowFlags(sf_t.Qt.WindowType.Tool
                 | sf_t.Qt.WindowType.WindowDoesNotAcceptFocus)
h.resize(900, 320)
h.move(-3000, 0)
h.show()
app.processEvents()

import tempfile                                       # noqa: E402

out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir())


def run_case(name, values, width, n_bars, wide=900):
    h.resize(wide, 220)
    app.processEvents()
    h.show_values(values, width, "sbw4", "J", title=name,
                  shots=[(v, None, None) for v in values])
    for _ in range(5):
        app.processEvents()
    h._canvas.draw()
    arts = h._count_arts
    print(f"\n{name}: {len(arts)} of {n_bars} bars numbered")
    check(f"{name}: some counts drawn", len(arts) > 0)
    check(f"{name}: no count turned",
          all(round(a.get_rotation()) == 0 for a in arts))
    check(f"{name}: every count one line", all("\n" not in a.get_text() for a in arts))
    r = h._canvas.get_renderer()
    boxes = [a.get_window_extent(r) for a in arts]
    clash = [(arts[i].get_text(), arts[j].get_text())
             for i in range(len(boxes)) for j in range(i + 1, len(boxes))
             if boxes[i].overlaps(boxes[j])]
    check(f"{name}: no two counts overlap", not clash, str(clash[:5]))
    ax_box = h._ax.get_window_extent(r)
    out_of = [a.get_text() for a, bx in zip(arts, boxes)
              if bx.y1 > ax_box.y1 + 0.5 or bx.x0 < h._fig.bbox.x0]
    check(f"{name}: every count inside the plot", not out_of, str(out_of))
    png = out_dir / f"sf_histogram_{name.replace(' ', '_')}.png"
    h.grab().save(str(png))
    print(f"screenshot: {png}")
    return arts


rnd = random.Random(7)
values = []
for k in range(70):                         # 70 bars of 0.1: a few px each
    values += [10.0 + k * 0.1 + 0.05] * rnd.choice([3, 9, 45, 120, 260, 999])
run_case("crowd", values, 0.1, 70)

# The 05.10.2026 SBW4 day: bars of 0.1 J from 10 to 14 J.
day = {10.25: 1, 10.35: 33, 10.45: 227, 10.55: 480, 10.65: 315, 10.75: 56,
       10.85: 2, 11.25: 1, 11.35: 2, 12.65: 1, 12.85: 1, 13.25: 1, 13.35: 5,
       13.45: 6, 13.55: 8, 13.65: 6, 13.85: 11, 13.95: 23}
values = [v for v, n in day.items() for _ in range(n)]
arts = run_case("sbw4 day", values, 0.1, len(day), wide=960)
texts = {a.get_text() for a in arts}
check("sbw4 day: every bar numbered", texts >= {str(n) for n in day.values()},
      str(sorted(texts)))
h.close()

print("PASS" if not fails else f"FAIL: {fails}")
sys.exit(0 if not fails else 1)
