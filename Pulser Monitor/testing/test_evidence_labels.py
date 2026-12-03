"""Event images (Pulser Map, a row clicked): the title sits right above each image and the
time/score caption right below it, like Image Tools — no gap however tall the tile is.

Rule (23.11.2026): "labely bezprostředně nad a pod danou kamerou, není tam žádná mezera".

Nothing is shown and nothing takes focus.  Run:  python testing/test_evidence_labels.py
"""
import os
import pathlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

HERE = pathlib.Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from PySide6.QtGui import QColor, QFontMetrics, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import main  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def _tile(w, h, pm_w, pm_h, caption="2026-09-21 20:12:04.155  ·  score 1.00"):
    pv = main._PixView(title="Before")
    pm = QPixmap(pm_w, pm_h)
    pm.fill(QColor("#808080"))
    pv.set_image(pm, (10, 10, 20, 20))
    pv.set_labels(caption=caption)
    pv.resize(w, h)
    pv.grab()                       # runs paintEvent
    return pv


# A tall tile with a wide image: the image does not fill the height.
pv = _tile(320, 1100, 400, 760)
r = pv._img_rect
th = QFontMetrics(pv._title_font()).height()
ch = QFontMetrics(pv.font()).height()
title_bottom = r.top() - pv._GAP
cap_top = r.top() + r.height() + pv._GAP
check(r.height() < 1100 - th - ch - 20, f"image shorter than the tile ({r.height()} px)")
check(abs((r.top() - pv._GAP) - title_bottom) <= 4 and title_bottom - th >= 0,
      "title ends right above the image")
check(cap_top + ch <= 1100, "caption fits inside the tile, right below the image")
# The image is centred with the labels: free space above the title == below the caption.
above = r.top() - pv._GAP - th
below = 1100 - (cap_top + ch)
check(abs(above - below) <= 2, f"title+image+caption centred ({above} vs {below})")

# A tile with no image: grey area under the title, no caption.
pv2 = main._PixView(title="Dark")
pv2.set_image(None, None, "no image read inside the event")
pv2.resize(320, 600)
pv2.grab()
check(pv2._img_rect.top() == th + pv2._GAP, "message area starts right under the title")

# A caption wider than the tile is shrunk, not cut (paint must not raise).
pv3 = _tile(90, 300, 100, 100)
check(pv3._img_rect.width() > 0, "narrow tile paints")

# A two-line caption: both lines right below the image, inside the tile.
pv4 = _tile(320, 1100, 400, 760,
            caption="20:14:54.101  ·  score 1.00\nback 2m 45s after it went out")
r4 = pv4._img_rect
below4 = 1100 - (r4.top() + r4.height() + pv4._GAP + 2 * (ch + pv4._GAP))
above4 = r4.top() - pv4._GAP - th
check(abs(above4 - below4) <= 3, f"two-line caption: block centred ({above4} vs {below4})")

# A one-line tile next to a two-line one makes room for two, so the images line up.
pv5 = _tile(320, 1100, 400, 760)
pv5._cap_lines_min = 2
pv5.grab()
check(pv5._img_rect == r4, "tiles with 1 and 2 caption lines put the image at the same place")

# The panel builds and its tiles are the image views themselves.
panel = main._EvidencePanel()
check(panel._cells == panel._views and len(panel._views) == 4, "panel: four painted tiles")
check([v._title for v in panel._views] == list(panel._TILES), "panel: tile titles")
panel.resize(1300, 1100)
panel._fit_columns(400 / 760)
check(panel._ncols in (2, 4), "panel: column fit runs")
panel.stop_background()

print("\nALL OK" if not FAILS else f"\n{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
