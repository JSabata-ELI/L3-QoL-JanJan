"""Image Slider time bar (TickBar), 30.10.2026: tick marks in levels — a day
start longest, then hour, 15 min, 5 min, 1 min (a 6 h level fills in when the
hours are too dense) — each level only when its marks stand 9 px apart (was 5,
03.11.2026); weekends tinted light red; the start of a day a dashed line.

Since 03.11.2026 the discrete mode (a few hundred frames, one stub per frame) has
the same clock under its frame stubs: level marks below the baseline, weekend
tint, the dashed midnight line.

Since 09.11.2026 the marks are longer (day 14, hour 11, 15 min 7, 5 min 4 px):
the baseline moved up into the gap under the slider rows, the labels did not move.
Later the same day every level got darker and thicker (day 3 px; 6 h, hour and
15 min 2 px), lengths day 14, 6 h 13, hour 12, 15 min 9, 5 min 6, 1 min 4 px; and
the time labels take the finest step that fits the width (24 h over 1800 px: every
hour), no longer a fixed step per span.

Paints into an image, no window:

    python testing/test_tickbar_levels.py [out.png] [out_discrete.png]
"""
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from PySide6.QtGui import QColor, QImage, QPainter     # noqa: E402
from PySide6.QtWidgets import QApplication             # noqa: E402

_app = QApplication.instance() or QApplication([])
import is_t                                            # noqa: E402

FAILURES: "list[str]" = []
NS = 1_000_000_000


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def _ns(*a):
    return int(datetime(*a, tzinfo=is_t.TZ_PRAGUE).timestamp() * NS)


def _render(bar, width):
    bar.resize(width, bar.sizeHint().height())
    img = QImage(bar.size(), QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255))
    bar.render(img)
    return img


def _mark_len(bar, img, t):
    """Dark pixels straight under the baseline at the time t."""
    x = bar._x_from_ns(t)
    y = bar._BASELINE_Y + 2
    n = 0
    while y < img.height():
        c = QColor(img.pixel(x, y))
        if c.lightness() > 200:
            break
        n += 1
        y += 1
    return n


def test_three_days(out=None):
    print("── Fri 23.10. 12:00 → Mon 26.10. 12:00, 900 px ──")
    bar = is_t.TickBar()
    bar.set_axis(_ns(2026, 10, 23, 12), _ns(2026, 10, 26, 12))
    img = _render(bar, 900)
    if out:
        img.save(out)
    day = _mark_len(bar, img, _ns(2026, 10, 24))
    hour = _mark_len(bar, img, _ns(2026, 10, 24, 7))
    q = _mark_len(bar, img, _ns(2026, 10, 24, 7, 15))
    check("a day start has the longest mark", day >= 10, f"{day} px")
    check("an hour mark shorter than a day (12 px per hour: hours fit)",
          0 < hour < day, f"{hour} px")
    check("no 15 min marks (3 px apart)", q == 0, f"{q} px")
    sat = QColor(img.pixel(bar._x_from_ns(_ns(2026, 10, 24, 15)) + 2,
                           bar._BASELINE_Y + bar._TICK_ROOM + 2))
    fri = QColor(img.pixel(bar._x_from_ns(_ns(2026, 10, 23, 15)) + 2,
                           bar._BASELINE_Y + bar._TICK_ROOM + 2))
    check("Saturday tinted red", sat.red() > sat.blue() + 10, sat.name())
    check("Friday not", abs(fri.red() - fri.blue()) <= 10, fri.name())


def test_two_hours():
    print("── 2 h, 900 px: hour > 15 min > 5 min ──")
    bar = is_t.TickBar()
    bar.set_axis(_ns(2026, 10, 28, 9, 50), _ns(2026, 10, 28, 11, 50))
    img = _render(bar, 900)
    h = _mark_len(bar, img, _ns(2026, 10, 28, 11))
    q = _mark_len(bar, img, _ns(2026, 10, 28, 10, 45))
    f = _mark_len(bar, img, _ns(2026, 10, 28, 10, 55))
    check("hour > 15 min > 5 min > 0", h > q > f > 0, f"{h} / {q} / {f} px")
    check("the levels differ visibly (hour >= 10, steps >= 3 / 2 px)",
          h >= 10 and h - q >= 3 and q - f >= 2, f"{h} / {q} / {f} px")
    one = _mark_len(bar, img, _ns(2026, 10, 28, 10, 56))
    check("no 1 min marks (7.5 px apart, under 9)", one == 0, f"{one} px")


def test_half_hour():
    print("── 30 min, 900 px: the 1 min level ──")
    bar = is_t.TickBar()
    bar.set_axis(_ns(2026, 10, 28, 9, 50), _ns(2026, 10, 28, 10, 20))
    img = _render(bar, 900)
    f = _mark_len(bar, img, _ns(2026, 10, 28, 10, 5))
    one = _mark_len(bar, img, _ns(2026, 10, 28, 10, 7))
    check("5 min > 1 min > 0 (30 px a minute)", f > one > 0, f"{f} / {one} px")


def test_label_density():
    print("── label step follows the width ──")
    cases = [((2026, 11, 9), (2026, 11, 10), 1800, 60, "24 h, 1800 px"),
             ((2026, 10, 28, 9, 50), (2026, 10, 28, 11, 50), 900, 10, "2 h, 900 px"),
             ((2026, 10, 23, 12), (2026, 10, 26, 12), 900, 360, "3 days, 900 px")]
    for a, b, width, want, name in cases:
        bar = is_t.TickBar()
        bar.set_axis(_ns(*a), _ns(*b))
        bar.resize(width, bar.sizeHint().height())
        got = bar._label_step_min(_ns(*b) - _ns(*a))
        check(f"{name}: a label every {want} min", got == want, f"{got} min")


def _run_below(img, x, y0):
    """Dark pixels straight down from y0."""
    n, y = 0, y0
    while y < img.height() and QColor(img.pixel(x, y)).lightness() <= 200:
        n += 1
        y += 1
    return n


def test_discrete(out=None):
    print("── discrete: 37 frames Fri 23.10. 20:00 → Sat 04:00, 900 px ──")
    bar = is_t.TickBar()
    a, b = _ns(2026, 10, 23, 20), _ns(2026, 10, 24, 4)
    bar.set_axis(a, b)
    bar.discrete_ticks = [a + i * 13 * 60 * NS for i in range(37)]
    img = _render(bar, 900)
    if out:
        img.save(out)
    by = 8
    hour = _run_below(img, bar._x_from_ns(_ns(2026, 10, 24, 1)), by + 1)
    q = _run_below(img, bar._x_from_ns(_ns(2026, 10, 24, 1, 15)), by + 1)
    check("a full hour hangs longer than 15 min", hour > q > 0, f"{hour} / {q} px")
    xm = bar._x_from_ns(_ns(2026, 10, 24))
    lh = bar.fontMetrics().height()
    col = [QColor(img.pixel(xm, y)) for y in range(by + 8 + lh + 1, img.height() - 1)]
    blue = sum(1 for c in col if c.blue() > c.red() + 40)
    check("midnight: a dashed blue line down past the labels", blue >= 2, f"{blue} px")
    sat = QColor(img.pixel(bar._x_from_ns(_ns(2026, 10, 24, 2, 30)) + 2, by + 3))
    fri = QColor(img.pixel(bar._x_from_ns(_ns(2026, 10, 23, 22, 30)) + 2, by + 3))
    check("Saturday tinted red", sat.red() > sat.blue() + 10, sat.name())
    check("Friday not", abs(fri.red() - fri.blue()) <= 10, fri.name())


def main() -> int:
    print("test_tickbar_levels")
    out = sys.argv[1] if len(sys.argv) > 1 else None
    out_d = sys.argv[2] if len(sys.argv) > 2 else None
    test_three_days(out)
    test_two_hours()
    test_half_hour()
    test_label_density()
    test_discrete(out_d)
    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) FAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
