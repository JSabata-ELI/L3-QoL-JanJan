"""
sf_t.py — Shot Finder

Hledá snímky v CPVA archivu podle hodnoty procesní proměnné (PV).
Data jsou načítána přímo z CPVA archiveru přes HTTP API (bez CSV souborů).
Pro každý vybraný den najde nejbližší záznam k zadané cílové hodnotě
a zobrazí odpovídající složku v Image Slideru.

Run standalone:   python sf.py
Embed in tabs:    via importlib in main.py
"""

import bisect
import csv
import ctypes
import json
import os
import re as _re
import sys as _sys
import shutil
import subprocess
import tempfile
import atexit
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, date, timezone
from pathlib import Path
from PySide6.QtGui import QIcon

try:
    from zoneinfo import ZoneInfo
    PRAGUE = ZoneInfo("Europe/Prague")
except ImportError:
    PRAGUE = None

from PySide6.QtCore import (Qt, QDate, QObject, Signal, QTimer, QEvent,
                            QThreadPool, QRunnable)
from PySide6.QtGui import QColor, QPixmap
from busy_bar import BusyBar
# The "Cameras only / results" question every send asks (loaded by path, so the
# folder may not be on sys.path yet).
try:
    import send_choice
except ImportError:
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import send_choice
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QTabWidget,
    QLabel, QPushButton, QComboBox, QDoubleSpinBox, QAbstractSpinBox, QLineEdit,
    QScrollArea, QFrame, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView,
    QMessageBox, QMainWindow, QStyledItemDelegate, QSizePolicy,
    QProgressBar, QPlainTextEdit, QRadioButton, QButtonGroup,
    QSpinBox, QCheckBox, QDialog, QDialogButtonBox, QGroupBox, QSlider,
    QFileDialog, QMenu, QInputDialog, QSplitter,
)

# ── TIME-AXIS MARKS (day lines, weekend tint, tick levels) ────────────────────
# Port of CSS Logger/time_axis_marks.py (03.11.2026). It lives here, not in its
# own module: the builder refuses a module name present in two program folders.
# The Image Finder reaches it through its lazy Shot Finder module.
#
# * paint_day_marks: a dashed line at the start of every day in view, weekends
#   (Saturday 00:00 – Monday 00:00) tinted light red.
# * paint_tick_levels: tick marks in levels, longest for a day start, then 6 h,
#   hour, 15 min, 5 min, 1 min — a level only where its marks stand at least
#   TIME_MARK_MIN_GAP_PX apart, a finer level never repeating a coarser place.
#   Matplotlib's own marks are made invisible (labels stay at the longest mark).
# ``tz`` says which clock the axis numbers mean: PRAGUE for aware times,
# timezone.utc for an axis drawn from naive local wall-clock times.

TIME_MARK_MIN_GAP_PX = 9.0
TIME_MARK_DAY_LINE = dict(color="#37474F", lw=1.2, ls=(0, (4, 3)), alpha=0.8)
TIME_MARK_WEEKEND_FILL = "#FFCDD2"
TIME_MARK_WEEKEND_ALPHA = 0.35
# (name, step in seconds, mark length in points, colour, line width)
# Every level dark enough to read (09.11.2026: the pale 15 / 5 / 1 min marks were
# next to invisible); the levels differ by length AND width.
TIME_MARK_LEVELS = [
    ("day",   86400, 11.0, "#000000", 2.4),
    ("6h",    21600,  9.0, "#192024", 1.8),
    ("hour",   3600,  8.0, "#263238", 1.6),
    ("15min",   900,  6.0, "#37474F", 1.3),
    ("5min",    300,  4.5, "#455A64", 1.1),
    ("1min",     60,  3.2, "#546E7A", 1.0),
]
_TM_ATTR = "_time_axis_marks"
_TM_MAX_DAYS = 1200


def _tm_remove(ax, kind):
    store = ax.__dict__.setdefault(_TM_ATTR, {})
    for art in store.pop(kind, []):
        try:
            art.remove()
        except Exception:
            pass
    return store


def _tm_days_in_view(lo, hi, tz):
    import matplotlib.dates as mdates
    d0 = mdates.num2date(lo, tz=tz).date()
    d1 = mdates.num2date(hi, tz=tz).date()
    if (d1 - d0).days > _TM_MAX_DAYS:
        return []
    out = []
    d = d0
    while d <= d1 + timedelta(days=1):
        out.append(d)
        d += timedelta(days=1)
    return out


def _tm_midnight_num(d, tz):
    import matplotlib.dates as mdates
    return mdates.date2num(datetime(d.year, d.month, d.day, tzinfo=tz))


def paint_day_marks(ax, tz):
    """Dashed day starts and weekend tint over the axis' current x range."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    store = _tm_remove(ax, "days")
    lo, hi = sorted(ax.get_xlim())
    if hi <= lo:
        return []
    arts = []
    trans = ax.get_xaxis_transform()
    days = _tm_days_in_view(lo, hi, tz)

    def _tint(x0, x1):
        rect = Rectangle((x0, 0), x1 - x0, 1, transform=trans,
                         facecolor=TIME_MARK_WEEKEND_FILL,
                         alpha=TIME_MARK_WEEKEND_ALPHA, edgecolor="none",
                         zorder=0.2, label="_weekend")
        ax.add_artist(rect)
        arts.append(rect)

    for d in days:
        x = _tm_midnight_num(d, tz)
        if lo < x < hi:
            ln = Line2D([x, x], [0, 1], transform=trans, zorder=1.5,
                        label="_day_start", **TIME_MARK_DAY_LINE)
            ax.add_artist(ln)
            arts.append(ln)
        if d.weekday() == 5:                       # Saturday 00:00 – Monday 00:00
            x0 = max(lo, x)
            x1 = min(hi, _tm_midnight_num(d + timedelta(days=2), tz))
            if x1 > x0:
                _tint(x0, x1)
    if days and days[0].weekday() == 6:
        # The window opens on a Sunday: its Saturday started before the view.
        x1 = min(hi, _tm_midnight_num(days[0] + timedelta(days=1), tz))
        if x1 > lo:
            _tint(lo, x1)
    store["days"] = arts
    return arts


def time_mark_visible_levels(lo, hi, px_width):
    """The levels whose marks stand at least TIME_MARK_MIN_GAP_PX apart, coarse
    first. The 6 h level only fills in when the hour marks are too dense."""
    span_s = (hi - lo) * 86400.0
    if span_s <= 0 or px_width <= 0:
        return []
    px_per_s = px_width / span_s
    names = [lv for lv in TIME_MARK_LEVELS if lv[1] * px_per_s >= TIME_MARK_MIN_GAP_PX]
    if any(lv[0] == "hour" for lv in names):
        names = [lv for lv in names if lv[0] != "6h"]
    return names


def time_mark_positions(lo, hi, tz, levels):
    """{level name: [axis numbers]} — each place only in its coarsest level."""
    import matplotlib.dates as mdates
    days = _tm_days_in_view(lo, hi, tz)
    taken = set()
    out = {}
    for name, step, *_ in levels:
        xs = []
        for d in days:
            base = datetime(d.year, d.month, d.day, tzinfo=tz)
            for k in range(86400 // step):
                # Wall-clock steps from midnight: marks stay on whole local
                # hours across a daylight-saving change.
                t = base + timedelta(seconds=k * step)
                if step < 86400 and t.astimezone(tz).date() != d:
                    continue
                x = mdates.date2num(t.astimezone(timezone.utc))
                if lo <= x <= hi:
                    key = round(x * 86400)
                    if key not in taken:
                        taken.add(key)
                        xs.append(x)
        out[name] = xs
    return out


def paint_tick_levels(ax, tz, px_width=None):
    """Level tick marks under the axis' current x range."""
    from matplotlib.lines import Line2D
    from matplotlib.markers import TICKDOWN
    store = _tm_remove(ax, "ticks")
    lo, hi = sorted(ax.get_xlim())
    if px_width is None:
        try:
            px_width = ax.get_window_extent().width
        except Exception:
            px_width = 800.0
    levels = time_mark_visible_levels(lo, hi, px_width)
    # A level needing more marks than pixels is a bug, not a picture.
    levels = [lv for lv in levels if (hi - lo) * 86400.0 / lv[1] <= px_width]
    pos = time_mark_positions(lo, hi, tz, levels)
    arts = []
    longest = 0.0
    for name, _step, length, color, lw in levels:
        xs = pos.get(name) or []
        if not xs:
            continue
        longest = max(longest, length)
        ln = Line2D(xs, [0.0] * len(xs), transform=ax.get_xaxis_transform(),
                    linestyle="none", marker=TICKDOWN, markersize=length,
                    markeredgewidth=lw, markeredgecolor=color, clip_on=False,
                    zorder=2.6, label="_tick_level")
        ax.add_artist(ln)
        arts.append(ln)
    try:
        ax.tick_params(axis="x", which="major", length=longest or 3.5,
                       color=(0, 0, 0, 0))
        ax.tick_params(axis="x", which="minor", length=0)
    except Exception:
        pass
    store["ticks"] = arts
    return arts


def paint_time_marks(ax, tz, px_width=None):
    paint_day_marks(ax, tz)
    paint_tick_levels(ax, tz, px_width)


def follow_time_marks(ax, tz):
    """Repaint the marks whenever the x range of ``ax`` changes."""
    if ax.__dict__.get("_time_axis_follow"):
        return
    busy = {"on": False}

    def _changed(a):
        if busy["on"]:
            return
        busy["on"] = True
        try:
            paint_time_marks(a, tz)
        finally:
            busy["on"] = False
    ax.callbacks.connect("xlim_changed", _changed)
    ax.__dict__["_time_axis_follow"] = True

# ── GRADIENTS (kopie z is_t.py) ───────────────────────────────────────────────
import numpy as _np_grad

def _make_lut_sf(stops):
    lut = _np_grad.zeros((256, 3), dtype=_np_grad.uint8)
    for i in range(256):
        t = i / 255.0
        for j in range(len(stops) - 1):
            t0, c0 = stops[j]; t1, c1 = stops[j + 1]
            if t0 <= t <= t1:
                f = (t - t0) / (t1 - t0)
                lut[i] = tuple(int(c0[k] + f * (c1[k] - c0[k])) for k in range(3))
                break
    return lut

def _make_binary_lut_sf():
    lut = _np_grad.zeros((256, 3), dtype=_np_grad.uint8)
    lut[128:] = 255
    return lut

def _make_stepped_lut_sf(stops):
    lut = _np_grad.zeros((256, 3), dtype=_np_grad.uint8)
    for i in range(256):
        t = i / 255.0
        color = stops[-1][1]
        for j in range(len(stops) - 1):
            if t < stops[j + 1][0]:
                color = stops[j][1]
                break
        lut[i] = color
    return lut

# NI Vision "Binary", measured off the real viewer — same table and rule as in is_t.py,
# where how it was measured is written down. 256 entries on the absolute scale (raw
# counts >> 4): entry 0 black, 255 white, 1..254 the 15-colour cycle — a new colour every
# 16 counts.
_NI_BINARY_CYCLE_SF = [
    (255,0,0), (0,255,0), (0,0,255), (255,255,0), (255,0,255), (0,255,255),
    (255,127,0), (255,0,127), (127,255,0), (127,0,255), (0,127,255), (0,255,127),
    (255,127,127), (127,255,127), (127,127,255),
]

def _make_ni_binary_lut_sf():
    """The NI Binary table as a 256-entry LUT over the ABSOLUTE 8-bit scale.

    This tab renders from 8-bit images (code = stored / 257, NI uses stored >> 8), so
    unlike the Image Slider a code can land one entry out."""
    i = _np_grad.arange(256)
    table = _np_grad.array([(0, 0, 0)] + _NI_BINARY_CYCLE_SF, dtype=_np_grad.uint8)
    lut = table[_np_grad.where(i == 0, 0, (i - 1) % 15 + 1)]
    lut[255] = (255, 255, 255)
    return lut

def _make_ni_false_colors_lut_sf():
    """NI Vision "False Colors", measured off the real viewer — same formula as
    is_t._make_ni_false_colors_lut, where how it was measured is written down.

    256 entries on the absolute scale: hue one full turn backwards (magenta → blue →
    green → yellow → red → pink), lightness a 12-entry triangle (the contour bands),
    fading to black below entry 50 and to white above 220; entry 0 grey, 252..254
    greys, 255 white. This tab renders from 8-bit images (code = stored / 257, NI
    uses stored >> 8), so a code can land one entry out."""
    np_ = _np_grad
    i = np_.arange(256, dtype=np_.float64)
    hue = (321.0 - 1.3967 * i) % 360.0
    light = 0.425 + 0.025 * (6.0 - np_.abs(i % 12.0 - 6.0))
    light -= 0.006 * np_.clip(50.0 - i, 0.0, None)
    light += (1.0 / 120.0) * np_.clip(i - 220.0, 0.0, None)
    light = np_.clip(light, 0.0, 1.0)
    chroma = 1.0 - np_.abs(2.0 * light - 1.0)
    hp = hue / 60.0
    x = chroma * (1.0 - np_.abs(hp % 2.0 - 1.0))
    z = np_.zeros_like(i)
    seg = hp.astype(np_.int64) % 6
    r = np_.choose(seg, [chroma, x, z, z, x, chroma])
    g = np_.choose(seg, [x, chroma, chroma, x, z, z])
    b = np_.choose(seg, [z, z, x, chroma, chroma, x])
    m = light - chroma / 2.0
    lut = np_.rint(np_.stack([r + m, g + m, b + m], 1) * 255.0).clip(0, 255).astype(np_.uint8)
    lut[0] = (58, 58, 58)
    for k in (252, 253, 254):
        lut[k] = (k, k, k)
    lut[255] = (255, 255, 255)
    return lut

# "Rainbow" (same definition as in is_t.py): the NI Vision palette — blue to red with
# a prominent green middle, 0 black and 255 white.
_RAINBOW_STOPS_SF = [
    (0.00, (0,0,0)), (0.04, (0,0,200)), (0.14, (0,40,255)), (0.26, (0,150,255)),
    (0.36, (0,230,180)), (0.46, (0,255,80)), (0.56, (90,255,0)), (0.66, (190,255,0)),
    (0.76, (255,220,0)), (0.86, (255,120,0)), (0.94, (255,0,0)), (1.00, (255,255,255)),
]

SF_GRADIENTS: dict = {
    "Grayscale":       None,
    "Gradient":        _make_lut_sf([(0,(0,0,0)),(0.15,(255,0,0)),(0.30,(255,200,0)),(0.45,(255,255,0)),(0.58,(0,255,0)),(0.68,(0,220,255)),(0.92,(255,255,255)),(1,(255,255,255))]),
    "Binary":          _make_ni_binary_lut_sf(),
    "False Colors":    _make_ni_false_colors_lut_sf(),
    "Rainbow":         _make_lut_sf(_RAINBOW_STOPS_SF),
    # Red / yellow lowered, pale yellow added, white kept at the top; see is_t.py.
    "Hot":             _make_lut_sf([(0,(0,0,0)),(0.27,(255,0,0)),(0.53,(255,255,0)),(0.78,(255,255,190)),(1,(255,255,255))]),
    "Black and White": _make_binary_lut_sf(),
    "Viridis":         _make_lut_sf([(0,(68,1,84)),(0.25,(59,82,139)),(0.5,(33,145,140)),(0.75,(94,201,98)),(1,(253,231,37))]),
    "Plasma":          _make_lut_sf([(0,(13,8,135)),(0.25,(126,3,168)),(0.5,(204,71,120)),(0.75,(248,149,64)),(1,(240,249,33))]),
    "Inferno":         _make_lut_sf([(0,(0,0,4)),(0.25,(87,16,110)),(0.5,(188,55,84)),(0.75,(249,142,9)),(1,(252,255,164))]),
    "Jet":             _make_lut_sf([(0,(0,0,128)),(0.125,(0,0,255)),(0.375,(0,255,255)),(0.625,(255,255,0)),(0.875,(255,0,0)),(1,(128,0,0))]),
    "Turbo":           _make_lut_sf([(0,(48,18,59)),(0.2,(70,131,193)),(0.4,(48,210,142)),(0.6,(194,228,59)),(0.8,(244,117,22)),(1,(122,4,3))]),
}

# Palettes mapped onto the frame's own p0.5..p99.5 window — empty since False Colors
# was measured as absolute; see is_t.ADAPTIVE_PALETTES.
ADAPTIVE_PALETTES_SF: frozenset = frozenset()
# Cyclic palettes are ABSOLUTE: NI's Binary bands are fixed and do not follow the frame,
# so no stretch may run first (see is_t.CYCLIC_PALETTES).
CYCLIC_PALETTES_SF = frozenset({"Binary"})


def _lut_pixels_sf(lut, arr, name: str):
    """RGB pixels for `arr` under `lut`.

    The adaptive palettes are spread over p0.5..p99.5; everything else, cyclic palettes
    included, is the raw absolute scale."""
    if name not in ADAPTIVE_PALETTES_SF:
        return lut[arr]
    s = arr if arr.size <= 250_000 else _np_grad.ravel(arr)[::(arr.size // 250_000) | 1]
    lo = float(_np_grad.percentile(s, 0.5))
    hi = float(_np_grad.percentile(s, 99.5))
    if hi <= lo:
        lo, hi = float(arr.min()), float(arr.max())
    if hi <= lo:
        return lut[arr]
    scaled = _np_grad.clip((arr.astype(_np_grad.float32) - lo) * (255.0 / (hi - lo)),
                           0, 255).astype(_np_grad.uint8)
    return lut[scaled]

#  The scroll bars. The plain ones are a pale grey sliver on a pale grey panel —
#  there is nothing to see and little to grab. This one, the same as Workshop's,
#  has a track that is visibly a track, a handle dark enough to read against it at
#  a glance, and no end arrows, which are two more tiny targets nobody uses.
_SCROLLBAR_QSS = (
    "QScrollBar:vertical { background: #d8dce2; width: 16px; margin: 0px;"
    " border: none; }"
    "QScrollBar::handle:vertical { background: #6c7580; min-height: 28px;"
    " border-radius: 4px; margin: 2px; }"
    "QScrollBar::handle:vertical:hover { background: #4a5566; }"
    "QScrollBar::handle:vertical:pressed { background: #2f3a49; }"
    "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px;"
    " background: none; border: none; }"
    "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical"
    " { background: none; }"
    "QScrollBar:horizontal { background: #d8dce2; height: 16px; margin: 0px;"
    " border: none; }"
    "QScrollBar::handle:horizontal { background: #6c7580; min-width: 28px;"
    " border-radius: 4px; margin: 2px; }"
    "QScrollBar::handle:horizontal:hover { background: #4a5566; }"
    "QScrollBar::handle:horizontal:pressed { background: #2f3a49; }"
    "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal"
    " { width: 0px; background: none; border: none; }"
    "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal"
    " { background: none; }"
)


_CHECKBOX_STYLE = """
QCheckBox { spacing: 6px; padding: 2px 4px; font-weight: 600; color: #111; }
QCheckBox::indicator { width: 18px; height: 18px; border: 2px solid #4a4a4a;
    border-radius: 3px; background: #fff; }
QCheckBox::indicator:hover { border: 2px solid #2d7dff; background: #f4f8ff; }
QCheckBox::indicator:checked { border: 2px solid #2d7dff; background: #2d7dff; }
"""

# The "send this on to another tab" buttons. Three of them share one row in a
# 280 px panel, so they are smaller than a normal button — and every colour is
# spelled out, both states: a button left to the style comes out pale on pale and
# a disabled one unreadable. The same block is in if_t.py and is_t.py; each tab
# also runs on its own, so it is copied rather than imported (the same reason
# _import_img_scale is).
_SEND_BTN_QSS = (
    "QPushButton { font-size: 10px; padding: 3px 3px; background: #eaeaea; "
    "color: #111111; border: 1px solid #b4b4b4; border-radius: 3px; }"
    "QPushButton:hover:!disabled { background: #d8e8ff; border: 1px solid #2d7dff; }"
    "QPushButton:pressed:!disabled { background: #c3dbff; }"
    "QPushButton:disabled { background: #ededed; color: #8d8d8d; "
    "border: 1px solid #d4d4d4; }")

# The pickers a search cannot do without (Time window, Cameras, Configure PVs)
# say whether they are answered: a faint red until something is picked, light
# green once it is. Dark text on both, every state spelled out. The same block is
# in if_t.py and is_t.py — copied, not imported, for the reason _SEND_BTN_QSS is.
_PICK_TODO_QSS = (
    "QPushButton { padding: 5px 8px; background: #f7e4e4; color: #111111; "
    "border: 1px solid #d49c9c; border-radius: 3px; }"
    "QPushButton:hover:!disabled { background: #fbeeee; border: 1px solid #c07070; }"
    "QPushButton:pressed:!disabled { background: #efd2d2; }"
    "QPushButton:disabled { background: #ededed; color: #8d8d8d; "
    "border: 1px solid #d4d4d4; }")
_PICK_DONE_QSS = (
    "QPushButton { padding: 5px 8px; background: #d6f1d6; color: #111111; "
    "border: 1px solid #6fb872; border-radius: 3px; }"
    "QPushButton:hover:!disabled { background: #e6f7e6; border: 1px solid #4c9e50; }"
    "QPushButton:pressed:!disabled { background: #c2e8c2; }"
    "QPushButton:disabled { background: #ededed; color: #8d8d8d; "
    "border: 1px solid #d4d4d4; }")


# The guided start (Time window → Configure PVs → Cameras opening by themselves
# the first time the tab is shown). Off unless main.py switches it on, so a test
# or a render that shows the tab is never stopped by a modal it did not ask for.
GUIDED_START = False


def _paint_pick_button(btn, done: bool) -> None:
    """Light green once the picker behind `btn` has an answer, faint red before."""
    qss = _PICK_DONE_QSS if done else _PICK_TODO_QSS
    if btn.styleSheet() != qss:
        btn.setStyleSheet(qss)

_PV_NAME_FONT_PX = 10          # keep in sync with _CHECKBOX_STYLE_SM's font-size
_CHECKBOX_STYLE_SM = _CHECKBOX_STYLE + f"QCheckBox {{ font-size: {_PV_NAME_FONT_PX}px; }}"
# The Shot Finder PV row's tick: a smaller box and less air around it, so the name,
# the mode box and the band boxes share one line in the 280 px panel.
_CHECKBOX_STYLE_PV = _CHECKBOX_STYLE_SM + (
    "QCheckBox { spacing: 3px; padding: 1px 1px; background: transparent; }"
    "QCheckBox::indicator { width: 13px; height: 13px; }")

# ── CONFIG ────────────────────────────────────────────────────────────────────
# One archive, one path. A Lab / Office switch used to sit on the panel, but both of
# its entries named the SAME share (only the slash style differed), the images are
# reached the same way from the lab and from the office, and the CSV fallback below is
# dormant — so the switch could only ever be set wrong, never usefully.
IMAGES_ROOT = Path(r"//users-L3.tier0.lcs.local/cpva-image-2026")


def _images_root_for_year(images_root: Path, year: int) -> Path:
    """Return the images root with its share pointing at the given year.

    Each year lives in its own share (cpva-image-<year>). The Lab/Office root
    only fixes the host + slash style, so swap just the year in the share name
    (Path.parent cannot be used: on a UNC path the share is part of the anchor).
    """
    swapped, n = _re.subn(r"cpva-image-\d{4}", f"cpva-image-{year}", str(images_root), count=1)
    return Path(swapped) if n else images_root / f"cpva-image-{year}"

# Salvation is NOT running (as of 2026-08-19), so no new daily CSV is written and
# this fallback yields nothing for recent days — energy comes from the CPVA archiver
# alone. Kept wired up on purpose: historical days still have their CSV, and the
# fallback costs nothing until the archiver answers a day with no samples.
# CSV fallback — same root / format as Image Finder
ENERGY_CSV_ROOT     = r"//hapls-share.cs.eli-beams.eu/scratch/Salvation/2026_alldata"
ENERGY_CSV_NAME_FMT = "dataof%Y%b_%d"   # e.g. dataof2026Mar_24
# Tolerance for closest-timestamp extra-column matching (seconds).
# PV channels (esp. Back_Ref / waveplate) are sampled sparsely, so a too-tight
# window made secondary/extra PVs show "—" even when valid data existed nearby.
EXTRA_COL_MATCH_TOL_S = 30.0
# Tolerance (ns) for matching a camera image filename timestamp to a shot.
# Widened from 10 s — per-day clock drift between archiver and camera filenames
# could exceed 10 s and blank the preview.
IMG_MATCH_TOL_NS = 30_000_000_000

# ── the results table's columns ───────────────────────────────────────────────
# Named, because "column 6" stood for the Folder cell in four separate places and
# there are eight of them now. `Image` says whether that row's frame has been
# looked for on the share and whether it was there: a Load data row leaves it
# blank, a Load images run fills it in one row at a time.
#
# It sits SECOND, right beside the date, and not next to the Folder cell where it
# belongs by subject: the Status column is as wide as its longest sentence and the
# Folder cell holds a whole UNC path, so anything behind them is off the right edge
# of the pane and reachable only by scrolling. A one-character answer nobody can see
# is not an answer.
(RES_COL_DATE, RES_COL_IMG, RES_COL_TIME, RES_COL_PV, RES_COL_VALUE,
 RES_COL_DIFF, RES_COL_STATUS, RES_COL_FOLDER) = range(8)
RES_HEADERS = ["Date", "Image", "Prague Time", "PV", "Value", "Δ from target",
               "Status", "Folder"]
# What the Image cell says. A tick is a picture that is really there — searched
# and not found is a cross, and a row nobody has looked for yet keeps the dash.
IMG_MARK_FOUND     = "✓"
IMG_MARK_MISSING   = "✕"
IMG_MARK_NOT_TRIED = "—"

# How many (day × camera) frame hunts run at once. Each one spends its time
# waiting on the share and the folder listings they need are shared through the
# DayScanCache, so eight of them cost about one folder read — the same number the
# Image Finder's day-and-region search runs with.
FRAME_UNIT_WORKERS = 8

# How far the camera scan goes into the picked Time window. The camera list is the
# union over the days it scans, newest first, and it stops once this many days have
# actually answered with folders -- see _load_cameras for why one day is not enough.
CAM_SCAN_MAX_DAYS       = 10
CAM_SCAN_DAYS_WITH_DATA = 2

_CAM_IMG_MARK_RE = _re.compile(r"[-_]+IMG(?=$|[-_])", _re.IGNORECASE)
_CAM_CONTAINER_RE = _re.compile(r"^C\d{2}[-_]", _re.IGNORECASE)

def _clean_cam_for_filename(cam: str) -> str:
    """Camera token as it should appear in a saved file name:
    'C03-040-PFM13NF-_-IMG' -> '040-PFM13NF'.

    The '-IMG' marker and the leading container code carry no information for the
    person looking at the file. Cameras without a 'Cxx-' prefix keep whatever
    they have."""
    s = _CAM_IMG_MARK_RE.sub("", cam).strip("-_")
    return _CAM_CONTAINER_RE.sub("", s, count=1).strip("-_")

# ── CPVA ARCHIVER API ─────────────────────────────────────────────────────────
def _import_cpva_client():
    """Load the shared CPVA client (sibling cpva_client.py). Reuses an
    already-loaded instance so every tool (and re-exec'd module copy) shares
    one connection pool and one day cache."""
    import importlib.util as _ilu
    mod = _sys.modules.get("cpva_client")
    if mod is not None:
        return mod
    p = Path(__file__).resolve().parent / "cpva_client.py"
    spec = _ilu.spec_from_file_location("cpva_client", p)
    mod = _ilu.module_from_spec(spec)
    _sys.modules["cpva_client"] = mod   # register BEFORE exec (re-entrancy safe)
    spec.loader.exec_module(mod)
    return mod


cpva = _import_cpva_client()


def _import_img_scale():
    """Load the shared intensity-scale helper (sibling img_scale.py) the same way
    as cpva_client: one instance per process, registered before exec."""
    import importlib.util as _ilu
    mod = _sys.modules.get("img_scale")
    if mod is not None:
        return mod
    p = Path(__file__).resolve().parent / "img_scale.py"
    spec = _ilu.spec_from_file_location("img_scale", p)
    mod = _ilu.module_from_spec(spec)
    _sys.modules["img_scale"] = mod     # register BEFORE exec (re-entrancy safe)
    spec.loader.exec_module(mod)
    return mod


img_scale = _import_img_scale()

CPVA_BASE_URL     = cpva.CPVA_BASE_URL
CPVA_HTTP_TIMEOUT = 15.0   # seconds per channel request
# A PV's hours are read from the archiver in pieces this long (see
# cpva_client._fetch_values_pieced): parsing one whole day of a per-shot PV holds
# Python's global lock, and the window could not be clicked meanwhile.
# None since 21.12.2026 — ONE request per PV per day again, as up to 07.12.: during
# a search the connection pool is busy, so the pieces ran one after another (7
# round trips in a row per PV per day at 2 h, still 3 at 6 h) and the search became
# far slower than it had been (user). A too-big answer is still split by the
# archiver read itself (cpva_client.fetch_samples_split). Set a length here to
# read in pieces again.
_FETCH_PIECE_NS: "int | None" = None

# Maps PV column name → CPVA archiver channel name.
CPVA_CHANNEL_MAP: dict[str, str] = cpva.CHANNEL_MAP

_SLIDER_MOD = None


def _get_slider_module():
    """Borrow helpers (GRADIENTS, _copy_metadata_into_png, …) from the Image
    Slider module WITHOUT re-executing 13k lines of is_t.py on every use —
    prefer the instance main.py already loaded, else load once and cache."""
    global _SLIDER_MOD
    mod = _sys.modules.get("image_slider")
    if mod is not None:
        return mod
    if _SLIDER_MOD is None:
        import importlib.util as _ilu
        p = Path(__file__).resolve().parent / "is_t.py"
        spec = _ilu.spec_from_file_location("is_t_helpers", p)
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SLIDER_MOD = mod
    return _SLIDER_MOD


_FINDER_MOD = None


def _get_finder_module():
    """Borrow the Image Finder's `_make_mpl_toolbar` — the one graph toolbar factory
    that also REPAINTS the icons, without which matplotlib draws them white on this
    app's palette. Same one-instance rule as _get_slider_module."""
    global _FINDER_MOD
    mod = _sys.modules.get("image_finder")
    if mod is not None:
        return mod
    if _FINDER_MOD is None:
        import importlib.util as _ilu
        p = Path(__file__).resolve().parent / "if_t.py"
        spec = _ilu.spec_from_file_location("if_t_helpers", p)
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _FINDER_MOD = mod
    return _FINDER_MOD


PV_COLUMNS: dict[str, str] = {
    "sbw4":      "SBW4 [J]",
    "ptm1":      "PTM1 [J]",
    "pcm2":      "PCM2 [J]",
    "pcm4":      "PCM4 [J]",
    "pap1":      "PAP1 [J]",
    "Back_Ref":  "Back Ref [J]",
    "waveplate": "Waveplate",
}

MJ_COLUMNS = {"Back_Ref", "pap1"}

# PV-search ranking lives in cpva_client so the Shot Finder and the Image Slider
# picker cannot drift apart (see cpva.rank_pv_match).
_CAM_CHANNEL_RE = cpva.CAM_CHANNEL_RE

SBW4_WARNING_THRESHOLD_J = 0.5

# NO column is converted here. SBW4 used to be multiplied by 0.749 (the L3 compressor
# transmission) everywhere this tab printed a value, which made it the only place where
# "SBW4" did not mean the channel's own reading. A picked PV reports what the archiver
# holds — nothing else. Anything derived from a PV belongs in the Slider's PV picker,
# which has named entries ("Compressed SBW4") and formulas for it.

# ── HELPERS ───────────────────────────────────────────────────────────────────

# The `MaxValue` tEXt reader that used to live here is gone: its only callers were the
# three render paths below, and they do not need it. It is the frame's PEAK in raw
# counts (not the sensor's range — it reads 4095 only because a saturated 12-bit frame's
# peak IS 4095), it identified the tag by POSITION (tEXt chunk 12, the Matlab
# `imgMeta.OtherText{12,2}` idiom), and it cost one extra open of a file on the share
# per rendered frame. `img_scale.read_max_value` is the name-based reader if the number
# is ever wanted again.


# ── Contrast / Brightness / Gamma rows ─────────────────────────────────────
# Built exactly like the Image Slider's block, down to the short names and the readout
# widths: the same three controls with the same rule (an Auto checkbox overrides its own
# row's slider) have to look the same in both tabs, or the operator learns them twice.
# The names are shortened to Con / Bri / Gam so a numeric readout of the value actually
# in use fits on the same row — acceptable only because the full name and the meaning
# are one hover away: the tooltip sits on the name label, the slider AND the readout.
_BC_NAME_W = 34          # room for "Con:" / "Bri:" / "Gam:" so the three sliders align
_BC_VALUE_W = 38         # room for "-127", "-255", "0.10" without the row jittering

_TT_CONTRAST = (
    "Contrast (-127 to +127) — multiplicative gain around the frame's own black level.\n"
    "0 = untouched; positive spreads the values apart, negative squeezes them together.")
_TT_BRIGHTNESS = (
    "Brightness (-255 to +255) — additive offset: the number is added to every pixel.\n"
    "0 = untouched; positive lifts the whole frame, negative darkens it.")
_TT_GAMMA = (
    f"Gamma ({img_scale.GAMMA_MIN:.2f}–{img_scale.GAMMA_MAX:.2f}) — the number shown is "
    "the exponent of the display curve.\n"
    "1.00 = linear absolute scale. Below 1 lifts the dark end (0.50 is the usable "
    "working point on these cameras); above 1 darkens.\n"
    "Comparability survives — the same pixel value always gives the same colour. "
    "What changes is that equal count differences stop looking equally big.")
_TT_ROTATION = (
    "Rotation (0–359°, clockwise) — turns only the picture; the frame around it stays.\n"
    "At angles other than 90/180/270 the corners are cut off and the uncovered parts\n"
    "are black — unless 'Whole' is ticked: then the turned picture is shrunk so\n"
    "all of it stays inside the frame.\n"
    "Each camera keeps its own angle (also after a restart); the controls show the\n"
    "camera of the result tab in front. Images saved 'as on screen' and images sent\n"
    "to the Workshop are turned the same way; original files never are.")
_TT_ACTS_ON = (
    "What ➤ Image Finder, ➤ Image Slider, ➤ Workshop and Save images work on.\n"
    "It is set by what you pick, there is nothing to choose here:\n"
    "• day window open and ranges picked in it → the shots of those ranges\n"
    "  (of every day that has ranges, not only the open one);\n"
    "• otherwise → the selected day rows, or all days when none is selected.\n"
    "Pick ranges in the day window (double-click a day row): drag with the left\n"
    "mouse button over the curve, or use From here / To here / Whole day / This shot.")
_TT_ROT_FIT = (
    "Whole: the turned picture is shrunk just enough that the whole camera\n"
    "picture stays inside the frame — no cut-off corners at 45°, no lost strips at 90°\n"
    "on a camera that is not square. The parts the picture leaves free are black.")


def _bc_value_label(text: str, tooltip: str) -> QLabel:
    """Read-only numeric readout for a Contrast/Brightness/Gamma row."""
    lbl = QLabel(text)
    lbl.setFixedWidth(_BC_VALUE_W)
    lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    lbl.setToolTip(tooltip)
    lbl.setStyleSheet(
        "QLabel { font-weight: 700; color: #111; }"
        "QLabel:disabled { color: #9a9a9a; }")
    return lbl


def _render_u8(arr, auto: bool, full_scale: float = None, gamma=None,
               contrast: int = 0, offset: int = 0, out: "dict | None" = None):
    """Decoded frame → uint8 for display. Every render path in this tab goes through
    here, so the Shot Finder cannot drift from the Finder or the Slider.

    Absolute unless Auto contrast is ticked — see img_scale.render_u8. `gamma` is in
    slider units and bends the absolute curve without costing comparability;
    `contrast` / `offset` are the manual pair applied on top. What this replaced was
    `MaxValue * arr / arr.max()` then `/4095`: right only for 12-bit cameras, near-black
    on the 6–11 bit diode cameras, and all-white when the tEXt chunk was missing."""
    if full_scale is None:
        full_scale = img_scale.FULL_SCALE_16
    return img_scale.render_u8(arr, auto, full_scale, gamma, contrast, offset, out)


def _full_scale_for_mode(mode: str, path=None, info: dict = None) -> float:
    """Absolute range of a decoded frame, from the PIL MODE — never from arr.max(): a
    genuinely dark 16-bit frame can hold nothing above 255 and would be brightened
    257× by a value-based guess.

    With `path` and the open image's `.info`, a 16-bit frame goes on its CAMERA's
    reference range instead of a flat 65535 — the archiver's stretch factor is a bracket
    of each frame's own peak, so a camera sitting on a power of two otherwise doubles and
    halves in brightness between frames (see img_scale)."""
    if mode not in ("I", "I;16"):
        return 255.0
    if path is None:
        return img_scale.FULL_SCALE_16
    return img_scale.full_scale_for_pil(path, info or {}, mode)


def _load_csv_for_day(day: date, cols: "list[str]",
                      csv_root: "str | None" = None) -> "tuple[list[dict], dict[str, list[dict]]]":
    """
    Load energy data from daily CSV file (same format as Image Finder).
    Returns ([], {}) if file not found or unreadable.
    """
    root = csv_root if csv_root is not None else ENERGY_CSV_ROOT
    ref_dt = datetime(day.year, day.month, day.day)
    fname  = ref_dt.strftime(ENERGY_CSV_NAME_FMT) + ".csv"
    csv_path = Path(root) / fname
    merged: list[dict] = []
    per_col: dict[str, list[dict]] = {}
    try:
        raw = csv_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return merged, per_col
    if not raw.strip():
        return merged, per_col
    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=[",", ";", "\t"])
        delim = dialect.delimiter
    except Exception:
        delim = ","
    reader = csv.DictReader(raw.splitlines(), delimiter=delim)
    if reader.fieldnames is None:
        return merged, per_col
    by_ts: dict[str, dict] = {}
    for r in reader:
        row_clean = {k.strip(): v for k, v in r.items() if k is not None}
        ts_str = row_clean.get("Timestamp", "").strip()
        if not ts_str:
            continue
        try:
            dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            try:
                dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
        # Compute UTC ns from Prague-local datetime
        if PRAGUE is not None:
            dt_aware = dt.replace(tzinfo=PRAGUE)
            t_ns = int(dt_aware.timestamp() * 1_000_000_000)
        else:
            t_ns = int((dt - datetime(1970, 1, 1)).total_seconds() * 1_000_000_000)
        row_dict: dict = {"_dt": dt, "_ns": t_ns}
        for col in cols:
            if col in row_clean:
                row_dict[col] = row_clean[col]
        by_ts[ts_str] = row_dict
    for row_dict in sorted(by_ts.values(), key=lambda r: r["_dt"]):
        merged.append(row_dict)
        for col in cols:
            if col in row_dict:
                per_col.setdefault(col, []).append(row_dict)
    return merged, per_col


def _ns_to_prague(t_ns: int) -> datetime:
    """UTC nanoseconds → lab (Prague) wall clock. The archive is UTC, everything the
    operator reads is Prague — see the shared timezone rule.

    Returned NAIVE, like the `_dt` field of every sample row: matplotlib plots a
    tz-aware datetime in ITS own timezone (UTC by default), which shifted the whole
    day's curve two hours to the left."""
    if PRAGUE is not None:
        return (datetime.fromtimestamp(t_ns / 1e9, tz=timezone.utc)
                .astimezone(PRAGUE).replace(tzinfo=None))
    return datetime.fromtimestamp(t_ns / 1e9, tz=timezone.utc).replace(tzinfo=None)


# ── formulas as search columns ────────────────────────────────────────────────
# A formula picked in the shared picker (e.g. "Compressed SBW4" = SBW4 × 0.749) is a
# column of this tab like any other: it gets a row, it can be filtered on and it is
# printed in the results. Its column key is its name. The PVs it is computed from are
# read here behind the scenes — they do NOT need a row of their own, which is the
# whole point: picking the recipe takes its source off the list on purpose.
def _col_formula(col: str) -> "dict | None":
    """The formula behind a column, or None for a column that is an archiver channel."""
    try:
        return _get_slider_module().pv_derived_def(col)
    except Exception:
        return None


def _col_unit_text(col: str) -> str:
    """The unit printed after an added column's value, as it reads on screen, or "".

    The same answer the Image Slider prints under its frames (pv_units_for: the unit
    typed in the shared picker, a formula's own unit, the archiver's, then the
    name-based guess), so one PV never reads "12.3 °C" there and a bare "12.3" here.
    A column that is a raw channel rather than a registry name is looked up as one.
    The presets and the waveplate are not asked: _format_value prints those itself."""
    try:
        sl = _get_slider_module()
        name = next((n for n, c in sl.PV_DISPLAY_TO_COL.items() if c == col), col)
        u = sl.pv_units_for(name)
        if u or sl.pv_derived_def(name) is not None:
            return u
        ch = CPVA_CHANNEL_MAP.get(col, col)
        return sl.unit_text(cpva.CHANNEL_UNITS.get(ch) or sl.pv_unit_guess(ch))
    except Exception:
        return ""


def _formula_leaves(name: str, _seen: "set | None" = None) -> "list[tuple[str, str]]":
    """(registry name, archiver channel) of every PV a formula is computed from,
    followed through chained formulas, in letter order and without repeats."""
    sl = _get_slider_module()
    d = sl.pv_derived_def(name)
    if d is None:
        ch = sl.pv_channel_for(name)
        return [(name, ch)] if ch else []
    seen = _seen if _seen is not None else set()
    if name in seen:                     # a formula that refers to itself
        return []
    seen.add(name)
    out: list = []
    binds = d.get("bindings") or {}
    for letter in sl.pv_expr_vars(d.get("expr") or ""):
        src = binds.get(letter)
        if not src:
            continue
        for leaf in _formula_leaves(src, seen):
            if leaf not in out:
                out.append(leaf)
    return out


def _col_read_channels(col: str) -> "list[str]":
    """The archiver channels a column needs read: its own channel, or for a formula
    the channels of everything it is computed from."""
    if _col_formula(col) is None:
        return [CPVA_CHANNEL_MAP.get(col, col)]
    return [ch for _n, ch in _formula_leaves(col)]


def _formula_signature(cols) -> tuple:
    """What the formulas among `cols` compute — part of a run's identity, so an edited
    expression is read again instead of reusing numbers worked out the old way."""
    out = []
    for c in cols:
        d = _col_formula(c)
        if d is not None:
            out.append((c, str(d.get("expr") or ""),
                        tuple(sorted((d.get("bindings") or {}).items()))))
    return tuple(out)


def _formula_rows_for_day(col: str, date_key: str, span_ns, log
                          ) -> "tuple[list[dict], dict]":
    """One day of a formula column, computed sample by sample.

    The time base is the first PV the formula reads; every other source is paired with
    its nearest sample within EXTRA_COL_MATCH_TOL_S, the same rule the extra columns of
    the results use. A moment some source has no sample for gives no value rather than
    a value made from another shot."""
    sl = _get_slider_module()
    leaves = _formula_leaves(col)
    meta = {"source": "none", "status": "empty"}
    if not leaves:
        log(f"  formula {col}: reads no archiver PV — nothing to compute")
        return [], meta
    samples: dict = {}
    for name, ch in leaves:
        res = cpva.get_day(ch, date_key, timeout=CPVA_HTTP_TIMEOUT, span_ns=span_ns,
                           piece_ns=_FETCH_PIECE_NS)
        if res.status == "error":
            log(f"  formula {col}: source {ch} FETCH FAILED — shown as ERR")
            meta["status"] = "error"
            return [], meta
        if res.status == "stale":
            meta["status"] = "stale"
        pts = []
        for t_ns, v in res.samples:
            try:
                pts.append((int(t_ns), float(v)))
            except (TypeError, ValueError):
                continue
        samples[name] = pts
    base_name = leaves[0][0]
    others = [(n, [t for t, _v in samples[n]], samples[n])
              for n, _ch in leaves[1:]]
    tol_ns = int(EXTRA_COL_MATCH_TOL_S * 1_000_000_000)
    rows: list = []
    for t_ns, v in samples[base_name]:
        raw = {base_name: v}
        for n, ts, pts in others:
            i = bisect.bisect_left(ts, t_ns)
            best = None
            for j in (i - 1, i):
                if 0 <= j < len(pts) and abs(ts[j] - t_ns) <= tol_ns:
                    if best is None or abs(ts[j] - t_ns) < abs(ts[best] - t_ns):
                        best = j
            raw[n] = pts[best][1] if best is not None else None
        val, _st = sl.pv_eval_derived([col], raw, {}).get(col, (None, "missing"))
        if val is not None:
            rows.append({"_dt": _ns_to_prague(t_ns), "_ns": t_ns, col: str(val)})
    if rows:
        meta["source"] = "api"
        if meta["status"] == "empty":
            meta["status"] = "ok"
    log(f"  formula {col}: {len(rows)} values from "
        + ", ".join(ch for _n, ch in leaves))
    return rows, meta


_EPOCH_NAIVE = datetime(1970, 1, 1)


def _ns_to_prague_naive(t_ns: int, memo: dict) -> datetime:
    """UTC nanoseconds → Prague-naive datetime (UTC-naive without a zone table).

    The zone offset is looked up once per UTC hour (`memo`, the caller's dict)
    and added — what `fromtimestamp(...).astimezone(PRAGUE)` gives, at a fraction
    of the cost, because Prague's offset changes only on a whole UTC hour."""
    t_ns = int(t_ns)
    h = t_ns // 3_600_000_000_000
    off = memo.get(h)
    if off is None:
        if PRAGUE is not None:
            off = datetime.fromtimestamp(h * 3600, tz=timezone.utc
                                         ).astimezone(PRAGUE).utcoffset()
        else:
            off = timedelta(0)
        memo[h] = off
    return _EPOCH_NAIVE + timedelta(microseconds=(t_ns + 500) // 1000) + off


def _load_api_for_day(day: date, cols: "list[str]",
                      log=None,
                      csv_root: "str | None" = None,
                      on_col_done=None,
                      span_ns: "tuple[int, int] | None" = None
                      ) -> "tuple[list[dict], dict[str, list[dict]], dict[str, dict]]":
    """
    Query the CPVA archiver for all requested PV columns over the full day —
    or, with `span_ns`, over the picked hours only. Nothing is shot before
    seven in the morning or after nine at night, so reading 00:00–24:00 for a
    07:00–21:00 search meant ten hours fetched and thrown away per channel per
    day (see cpva_client.get_day).
    Falls back to CSV only when the API answered successfully with no samples —
    an API fetch FAILURE must not be papered over with possibly-zero CSV values
    (that silent source mixing produced alternating real/0 values day to day).

    Returns (merged_rows, per_col_rows, col_meta) where:
      - merged_rows: list of row dicts merged by timestamp across all channels
      - per_col_rows: dict mapping col → sorted list of single-col row dicts
        (used for closest-timestamp extra-column matching)
      - col_meta: col → {"source": "api"|"csv"|"none", "status": "ok"|"stale"|"error"|"empty"}

    on_col_done(done, total) is called as each column lands — the progress bar's only
    way of moving while a single day is being read.

    Each row dict has:
      "_dt" : datetime (Prague-naive)
      "_ns" : int (UTC nanoseconds)
      "<col>": str value
    """
    def _log(msg):
        if log is not None:
            log(msg)

    # Per-column sample lists (API first, CSV fallback per column)
    per_col: dict[str, list[dict]] = {}
    col_meta: dict[str, dict] = {}

    def _fetch_one_col(col: str) -> "tuple[str, list[dict], dict]":
        if _col_formula(col) is not None:
            f_rows, f_meta = _formula_rows_for_day(
                col, day.strftime("%Y-%m-%d"), span_ns, _log)
            return col, f_rows, f_meta
        # Preset cols map to a friendly channel; arbitrary cols ARE the channel.
        channel = CPVA_CHANNEL_MAP.get(col, col)
        col_rows: list[dict] = []
        meta = {"source": "none", "status": "empty"}
        if channel:
            date_key = day.strftime("%Y-%m-%d")
            # Shared day cache: repeat searches over the same days are served
            # from memory; the ".value" channel-suffix retry happens inside.
            res = cpva.get_day(channel, date_key, timeout=CPVA_HTTP_TIMEOUT,
                               span_ns=span_ns, piece_ns=_FETCH_PIECE_NS)
            meta["status"] = res.status
            if res.status == "error":
                _log(f"  API {col} ({channel}) FETCH FAILED — shown as ERR "
                     f"(no CSV fallback: mixing sources hides the outage)")
                return col, [], meta
            if res.status == "stale":
                _log(f"  API {col} ({channel}): fetch failed, using "
                     f"{len(res.samples)} samples from {res.age_s:.0f}s ago")
            # Prague time per sample through an hour-keyed offset, not a time-zone
            # conversion per sample: up to 110 000 samples per column per day,
            # and the zone look-up was most of the cost of this loop, all of it
            # holding the global lock (14.12.2026). Same values: Prague's offset
            # only ever changes on a whole UTC hour.
            _off: dict = {}
            for t_ns, v in res.samples:
                col_rows.append({"_dt": _ns_to_prague_naive(t_ns, _off),
                                 "_ns": t_ns, col: str(v)})
            if col_rows:
                meta["source"] = "api"
                _log(f"  API {col} ({channel}): {len(col_rows)} samples")
        else:
            _log(f"  {col}: no CPVA channel mapping, trying CSV only")
        if not col_rows:
            _, csv_per = _load_csv_for_day(day, [col], csv_root=csv_root)
            col_rows = csv_per.get(col, [])
            if col_rows:
                meta["source"] = "csv"
                meta["status"] = "ok"
                _log(f"  CSV fallback {col}: {len(col_rows)} rows")
            else:
                _log(f"  CSV fallback {col}: no data")
        return col, col_rows, meta

    with ThreadPoolExecutor(max_workers=max(1, len(cols))) as _aex:
        _col_futs = {_aex.submit(_fetch_one_col, c): c for c in cols}
        _cols_done = 0
        for _fut in as_completed(_col_futs):
            try:
                _col, _col_rows, _meta = _fut.result()
                col_meta[_col] = _meta
                if _col_rows:
                    per_col[_col] = _col_rows
            except Exception as exc:
                _log(f"  col fetch ERROR: {type(exc).__name__}: {exc}")
            _cols_done += 1
            if on_col_done is not None:
                try:
                    on_col_done(_cols_done, len(_col_futs))
                except Exception:
                    pass

    for c in cols:
        col_meta.setdefault(c, {"source": "none", "status": "error"})

    # Merge all per-col rows into a single list keyed by _ns
    by_ts: dict[int, dict] = {}
    for col, col_rows in per_col.items():
        for r in col_rows:
            t_ns = r["_ns"]
            if t_ns not in by_ts:
                by_ts[t_ns] = {"_dt": r["_dt"], "_ns": t_ns}
            by_ts[t_ns][col] = r[col]

    merged = [by_ts[k] for k in sorted(by_ts)]
    counts = ", ".join(f"{c}={len(per_col.get(c, []))}" for c in cols)
    _log(f"  {day}: merged {len(merged)} rows; samples per col: {counts}")
    for c in cols:
        if not per_col.get(c):
            st = col_meta[c]["status"]
            _log(f"  ⚠ {day}: NO data for '{c}' "
                 f"({'fetch FAILED' if st == 'error' else 'API+CSV both empty'})")
    return merged, per_col, col_meta


def _find_closest_col_value(per_col: "dict[str, list[dict]]", col: str,
                             target_ns: int, tol_s: float = EXTRA_COL_MATCH_TOL_S,
                             log=None) -> str:
    """Compat wrapper around _lookup_col_value — formatted-ish raw value or "—"."""
    raw, state = _lookup_col_value(per_col, {}, col, target_ns, tol_s=tol_s,
                                   allow_network=False, log=log)
    return raw if state == "ok" else "—"


_STAMPS_MEMO: "OrderedDict[int, tuple[list, int, list]]" = OrderedDict()
_STAMPS_MEMO_LOCK = threading.Lock()
_STAMPS_MEMO_MAX = 64


def _col_stamps(rows: "list[dict]") -> "list[int]":
    """The `_ns` stamps of one column's rows, built once per list instead of on
    every look-up: the condition loop asks each column about every row of the
    day, and rebuilding the list each time made that quadratic (10.12.2026).
    The memo holds the list itself, so its id cannot be reused while cached;
    a list that grew since is rebuilt."""
    key = id(rows)
    with _STAMPS_MEMO_LOCK:
        got = _STAMPS_MEMO.get(key)
        if got is not None and got[0] is rows and got[1] == len(rows):
            _STAMPS_MEMO.move_to_end(key)
            return got[2]
    stamps = [r["_ns"] for r in rows]
    with _STAMPS_MEMO_LOCK:
        _STAMPS_MEMO[key] = (rows, len(rows), stamps)
        _STAMPS_MEMO.move_to_end(key)
        while len(_STAMPS_MEMO) > _STAMPS_MEMO_MAX:
            _STAMPS_MEMO.popitem(last=False)
    return stamps


def _lookup_col_value(per_col: "dict[str, list[dict]]", col_meta: "dict[str, dict]",
                      col: str, target_ns: int,
                      tol_s: float = EXTRA_COL_MATCH_TOL_S,
                      allow_network: bool = True,
                      log=None) -> "tuple[str, str]":
    """
    Resolve the value of `col` at target_ns. Returns (raw_value, state):
      state "ok"        — sample within tol_s (or slow-PV look-back hit); raw is valid
      state "error"     — the fetch for this column FAILED (display "ERR")
      state "not_found" — data loaded fine but no sample matches (display "n/a")

    Slow PVs (waveplate — archived on-change, so the last sample can be days
    old) fall back to the archiver's last-at-or-before lookup. Fast energy PVs
    never do: a value from a different shot minutes away would be wrong.
    allow_network=False (UI thread) still serves look-back cache hits.
    """
    meta = col_meta.get(col, {})
    rows = per_col.get(col)
    best = None
    best_diff = float("inf")
    if rows:
        ts_list = _col_stamps(rows)
        idx = bisect.bisect_left(ts_list, target_ns)
        for i in [idx - 1, idx]:
            if 0 <= i < len(rows):
                diff = abs(rows[i]["_ns"] - target_ns)
                if diff < best_diff:
                    best_diff = diff
                    best = rows[i]
        tol_ns = int(tol_s * 1_000_000_000)
        if best is not None and best_diff <= tol_ns:
            return best.get(col, ""), "ok"

    # No sample in window — slow PVs look back for the last known value. A formula
    # has no channel of its own to look back on.
    channel = CPVA_CHANNEL_MAP.get(col, col)
    if _col_formula(col) is None and cpva.is_step_channel(
            channel, int(target_ns), network_ok=allow_network):
        res = cpva.value_at_or_before(channel, int(target_ns),
                                      timeout=CPVA_HTTP_TIMEOUT,
                                      network_ok=allow_network)
        if res.value is not None:
            if log is not None:
                log(f"  '{col}': look-back hit (last change "
                    f"{(target_ns - (res.ts_ns or target_ns)) / 1e9 / 3600:.1f} h before)")
            return str(res.value), "ok"
        if res.status == "error":
            return "", "error"

    if not rows and meta.get("status") == "error":
        return "", "error"
    if log is not None:
        if best is not None:
            log(f"  closest '{col}': nearest sample {best_diff/1e9:.1f}s away "
                f"(> {tol_s:.0f}s window) → n/a")
        else:
            log(f"  closest '{col}': no samples loaded → n/a")
    return "", "not_found"


def _format_value_state(col: str, raw: str, state: str) -> str:
    """Tri-state display: real value (incl. genuine 0) / "ERR" / "n/a"."""
    if state == "error":
        return cpva.PV_TEXT_ERROR
    if state != "ok" or raw == "":
        return cpva.PV_TEXT_NOT_FOUND
    return _format_value(col, raw)


def _quantize_col(col: str, v: float) -> float:
    """Snap a column's value onto its channel value grid, if it has one.

    Only the waveplate does today (multiples of 1000). Applied BEFORE any
    arithmetic, not just before display: a mid-move readback of 350 437 otherwise
    produces a Δ of 437 against a target of 350 000, i.e. a difference between a
    real setting and a position that never existed.

    EVERY comparison in this tab goes through here — matching, the tolerance filter and
    the displayed Δ alike. When the filter alone skipped it, a day could be headed
    "✓ match, Δ 0" while the shot list behind it said "no shots within tolerance": the
    same reading counted as 350 000 in one place and as 350 437 in the other."""
    return _quantize_col_ex(col, v)[0]


def _quantize_col_ex(col: str, v: float) -> "tuple[float, bool]":
    """(snapped value, was it already on the grid). An off-grid reading is the motor
    caught mid-travel; it is still reported as the position it was heading to, but the
    flag lets the display mark it so it cannot be mistaken for a settled one."""
    return cpva.quantize(CPVA_CHANNEL_MAP.get(col, col), v)


def _diff_ui_value(col: str, diff_csv: float) -> float:
    """|value − target| in the units the row PRINTS. The tolerance is compared against
    this, so it has to follow _format_diff exactly — they used to be two copies of the
    same arithmetic and a column could be marked off-target while its own Δ cell said
    it was inside."""
    return diff_csv * 1000 if col in MJ_COLUMNS else diff_csv


def _format_diff(col: str, diff_csv: float) -> str:
    """Format a |value − target| difference (CSV units) in the column's UI units."""
    d = _diff_ui_value(col, diff_csv)
    if col in MJ_COLUMNS:
        return f"{d:.2f} mJ"
    if col == "waveplate":
        return f"{d:.0f}"
    if col in PV_COLUMNS:
        return f"{d:.4f} J"
    unit = _col_unit_text(col)
    return f"{d:.4g} {unit}" if unit else f"{d:.4g}"


def _find_best_match(rows: list[dict], col: str, target: float) -> dict | None:
    # NOTE: `target` is already in CSV units (callers pass target_csv, i.e. the mJ
    # conversion is applied upstream in _to_csv_units). Do NOT re-convert here.
    best = None
    best_diff = float("inf")
    for row in rows:
        raw = row.get(col, "")
        try:
            val = _quantize_col(col, float(raw))
        except (ValueError, TypeError):
            continue
        diff = abs(val - target)
        if diff < best_diff:
            best_diff = diff
            best = row
    return best


# ── PV filter bands ───────────────────────────────────────────────────────────
#
# Each ticked PV filters with one of these. The search only ever asks "is the value
# between lo and hi" (an open side is None); the reference point is what Δ is
# measured from and what "closest" means: the target, the middle of a range, or
# the one limit of above/below.
PV_FILTER_MODES = ("tol", "pct", "range", "above", "below")
PV_FILTER_MODE_LABELS = {
    "tol":   "± value",
    "pct":   "± %",
    "range": "Range",
    "above": "above",
    "below": "below",
}
# What the mode box shows, closed and open alike: the sign AND a word. A lone
# sign ("↔") was unreadable to anyone who had not built the box — when the row is
# too narrow, it goes onto two lines instead of dropping the word. "↔ from – to"
# put two look-alike symbols in front of the words, the thin ↔ barely readable at
# 11 px, and took ~40 px the row did not have (2.11.2026): now one word, with a
# DRAWN two-way arrow in front (_range_arrow_icon) — no font glyph had both a
# readable size and heads that stand out from the shaft.
PV_FILTER_MODE_SIGNS = {
    "tol":   "± value",
    "pct":   "± %",
    "range": "Range",
    "above": "≥ above",
    "below": "≤ below",
}
PV_FILTER_MODE_TIPS = {
    "tol":   "Target ± a value: matches target − value … target + value",
    "pct":   "Target ± a percentage of the target",
    "range": "From one value to another (both included)",
    "above": "This value or more",
    "below": "This value or less",
}


def _pv_filter_mode(cfg: dict) -> str:
    """The cfg's band mode; a cfg saved before the modes existed is target ± value."""
    m = cfg.get("mode", "tol")
    return m if m in PV_FILTER_MODES else "tol"


def _band_of(cfg: dict) -> "tuple[float | None, float | None, float]":
    """(lo, hi, ref) of a PV filter in the cfg's own (UI) units."""
    mode = _pv_filter_mode(cfg)
    t = float(cfg.get("target", 0.0))
    if mode == "pct":
        w = abs(t) * float(cfg.get("pct", 0.0)) / 100.0
        return t - w, t + w, t
    if mode == "range":
        a, b = float(cfg.get("lo", 0.0)), float(cfg.get("hi", 0.0))
        if a > b:
            a, b = b, a
        return a, b, (a + b) / 2.0
    if mode == "above":
        lo = float(cfg.get("lo", 0.0))
        return lo, None, lo
    if mode == "below":
        hi = float(cfg.get("hi", 0.0))
        return None, hi, hi
    tol = float(cfg.get("tol", 0.0))
    return t - tol, t + tol, t


def _in_band(v: float, lo, hi) -> bool:
    return (lo is None or v >= lo) and (hi is None or v <= hi)


def _band_text(cfg: dict, unit: str = "") -> str:
    """The band as the operator reads it: "20 ± 2 J", "20 J ± 5 %", "18 … 22 J",
    "≥ 20 J", "≤ 22 J"."""
    mode = _pv_filter_mode(cfg)
    u = f" {unit}" if unit else ""
    if mode == "pct":
        return f"{cfg.get('target', 0.0):g}{u} ± {cfg.get('pct', 0.0):g} %"
    if mode == "range":
        lo, hi, _ref = _band_of(cfg)
        return f"{lo:g} … {hi:g}{u}"
    if mode == "above":
        return f"≥ {cfg.get('lo', 0.0):g}{u}"
    if mode == "below":
        return f"≤ {cfg.get('hi', 0.0):g}{u}"
    return f"{cfg.get('target', 0.0):g} ± {cfg.get('tol', 0.0):g}{u}"


def _folder_hour_from_prague(prague_hour: int, ref_date: date) -> int:
    if PRAGUE is not None:
        dt_p = datetime(ref_date.year, ref_date.month, ref_date.day,
                        prague_hour, 0, 0, tzinfo=PRAGUE)
        offset_h = int(dt_p.utcoffset().total_seconds() / 3600)
        return (prague_hour - offset_h) % 24
    return (prague_hour - 1) % 24


def _day_image_folder(day: date, images_root: "Path | None" = None) -> Path | None:
    """The day's folder on the image share, or None when the day was never archived.

    Worth its own answer: "the whole day is missing" and "that HOUR is missing" look the
    same from _find_hour_folder, and telling an operator "no images for this day" about a
    day that has pictures from 08:00 to 18:00 is simply wrong."""
    root = images_root if images_root is not None else IMAGES_ROOT
    base = (_images_root_for_year(root, day.year)
            / str(day.year) / str(day.month) / str(day.day))
    try:
        return base if base.is_dir() else None
    except Exception:
        return None


def _find_hour_folder(day: date, hour_utc: int,
                      images_root: "Path | None" = None) -> Path | None:
    root = images_root if images_root is not None else IMAGES_ROOT
    base = _images_root_for_year(root, day.year) / str(day.year) / str(day.month) / str(day.day)
    for delta in [0, -1, 1, -2, 2]:
        h = (hour_utc + delta) % 24
        candidate = base / str(h)
        try:
            if candidate.exists() and candidate.is_dir():
                return candidate
        except Exception:
            pass
    return None


def _resolve_cam_folder(hour_folder: "Path | None", cam: str) -> Path | None:
    """Camera sub-folder inside an hour folder, matched case-insensitively."""
    if hour_folder is None or not cam:
        return None
    try:
        cf = hour_folder / cam
        if cf.exists() and cf.is_dir():
            return cf
        for sub in hour_folder.iterdir():
            if sub.is_dir() and sub.name.lower() == cam.lower():
                return sub
    except Exception:
        pass
    return None


# ── one listing per folder, shared by every camera and every moment ───────────
# How long after an hour has ended its folder still counts as "being written to".
# This PC's clock runs ahead of the facility and the archiver publishes about a
# second late, so the hour is not declared closed the instant it ends. An hour,
# not five minutes (14.12.2026): a closed hour's listing is kept for the whole
# session, so a frame filed into it late — copy lag, a clock running ahead — was
# invisible until a restart. Re-reading a recent hour every 20 s costs little.
_HOUR_CLOSED_GRACE_MIN = 60
# What an open folder's listing is worth before it has to be read again.
_OPEN_FOLDER_TTL_S = 20.0

# ── the background fill of the opened day's Frame time column ─────────────────
# How many rows one UI update carries, and how long a part-filled batch waits for
# the rest before it is shown anyway. Both exist so a two-thousand-row day costs ten
# repaints instead of two thousand, while the operator still sees it filling.
_DAY_PREFILL_BATCH = 200
_DAY_PREFILL_FLUSH_MS = 250.0
# A seatbelt, not a budget: the cost of the fill is the number of HOURS the shots
# span (one folder reading each), not the number of rows, so there is no reason to
# stop early. Beyond this many rows the table itself is the slow part, and the rest
# is left to be filled the old way — when the row is picked.
_DAY_PREFILL_MAX_ROWS = 20000


def _hour_is_closed(day: date, hour_utc: int) -> bool:
    """True when nothing more can ever be written into that hour's folder, so its
    listing can be remembered for good."""
    try:
        end = (datetime(day.year, day.month, day.day, int(hour_utc) % 24,
                        tzinfo=timezone.utc) + timedelta(hours=1))
    except Exception:
        return False
    now = datetime.now(timezone.utc)
    # An hour that has not ended yet is never closed, however far ahead: its empty
    # listing kept for the session would hide every frame later written into it
    # (14.12.2026). Every caller now names neighbouring hours by their real date,
    # so the old "more than half a day ahead = a midnight neighbour" case is gone.
    return now > end + timedelta(minutes=_HOUR_CLOSED_GRACE_MIN)


def _folder_missing_error(exc: BaseException) -> bool:
    """True when listing a folder failed because the folder is not there (a real
    answer: nothing archived), False when the share itself did not answer —
    network path not found, access denied, a timeout. The same rule as the Image
    Finder's `_listing_error`; only the first kind may be remembered."""
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        win = getattr(exc, "winerror", None)
        return win is None or win in (2, 3, 267)
    return False


class FramePaths(Sequence):
    """The frame paths of a folder listing, kept as the listing's own strings.

    Reads like a list of Path (index, slice, iterate, len, truth) but builds a
    Path only for the item asked for: a listing used to build one per file, which
    was most of its Python work and memory. `strs` is the raw string list, for
    callers that only compare or join names."""

    __slots__ = ("strs",)

    def __init__(self, strs: "list[str]"):
        self.strs = strs

    def __len__(self) -> int:
        return len(self.strs)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return FramePaths(self.strs[i])
        return Path(self.strs[i])

    def __iter__(self):
        for s in self.strs:
            yield Path(s)

    def __add__(self, other):
        if isinstance(other, FramePaths):
            return FramePaths(self.strs + other.strs)
        return list(self) + list(other)

    def __eq__(self, other):
        try:
            return list(self) == list(other)
        except TypeError:
            return NotImplemented

    __hash__ = None

    def __repr__(self) -> str:
        return f"FramePaths({len(self.strs)} frames)"


# ── asking the share for a few files by name, not listing the folder ─────────
# A camera folder holds up to ~120 000 frames an hour; listing it over the share
# took ~40 s (up to 90 s), and a search over 37 days spent 3400 s doing that just
# to find ONE frame near a moment (user, 22.12.2026). Every frame's name carries
# its timestamp, so the share is asked only for names holding the right digits:
# "*1794563918*" is every frame of one second. Measured on the image share: 5
# files in 0.06–0.14 s, the 10 s around a moment 15 files in 0.07 s, 100 s 439
# files in 0.1–0.4 s. The pattern is matched by the file server (SMB2 query
# with a search pattern), so only the matching names travel.
_NAME_BUCKETS_NS = (10 * 1_000_000_000, 100 * 1_000_000_000,
                    1000 * 1_000_000_000)


def _find_names(folder: "Path | str", pattern: str) -> "tuple[list, bool]":
    """([(name, size)], ok) of the files in `folder` matching `pattern` — one
    FindFirstFileEx/FindNextFile walk. ok False: the share did not answer (a
    folder or pattern with no match is a good, empty answer)."""
    full = str(folder).rstrip("\\/") + "\\" + pattern
    if _sys.platform != "win32":
        import fnmatch
        try:
            with os.scandir(folder) as it:
                return [(e.name, int(e.stat().st_size)) for e in it
                        if e.is_file() and fnmatch.fnmatch(e.name, pattern)], True
        except FileNotFoundError:
            return [], True
        except OSError:
            return [], False
    k32 = _find_api()
    data = _FIND_DATA()
    # FindExInfoBasic (1), FindExSearchNameMatch (0), FIND_FIRST_EX_LARGE_FETCH (2)
    h = k32.FindFirstFileExW(full, 1, ctypes.byref(data), 0, None, 2)
    if h is None or h == _INVALID_HANDLE:
        err = ctypes.get_last_error()
        # 2 file not found (no match), 3 path not found, 18 no more files
        return [], err in (2, 3, 18)
    out = []
    try:
        while True:
            if not data.dwFileAttributes & 0x10:          # not a directory
                out.append((data.cFileName,
                            (int(data.nFileSizeHigh) << 32) | int(data.nFileSizeLow)))
            if not k32.FindNextFileW(h, ctypes.byref(data)):
                break
    finally:
        k32.FindClose(h)
    return out, True


from ctypes import wintypes as _wt              # noqa: E402


class _FIND_DATA(ctypes.Structure):
    _fields_ = [("dwFileAttributes", _wt.DWORD),
                ("ftCreationTime", _wt.FILETIME),
                ("ftLastAccessTime", _wt.FILETIME),
                ("ftLastWriteTime", _wt.FILETIME),
                ("nFileSizeHigh", _wt.DWORD),
                ("nFileSizeLow", _wt.DWORD),
                ("dwReserved0", _wt.DWORD),
                ("dwReserved1", _wt.DWORD),
                ("cFileName", _wt.WCHAR * 260),
                ("cAlternateFileName", _wt.WCHAR * 14)]


_INVALID_HANDLE = ctypes.c_void_p(-1).value
_K32 = []


def _find_api():
    if not _K32:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.FindFirstFileExW.restype = ctypes.c_void_p
        k32.FindFirstFileExW.argtypes = [_wt.LPCWSTR, ctypes.c_int, ctypes.c_void_p,
                                         ctypes.c_int, ctypes.c_void_p, _wt.DWORD]
        k32.FindNextFileW.restype = _wt.BOOL
        k32.FindNextFileW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k32.FindClose.restype = _wt.BOOL
        k32.FindClose.argtypes = [ctypes.c_void_p]
        _K32.append(k32)
    return _K32[0]


def _folder_hour_span_ns(cam_folder: "Path | str") -> "tuple[int, int] | None":
    """(start, end) ns of the UTC hour a camera folder …/y/m/d/h/<cam> holds."""
    try:
        parts = Path(cam_folder).parts
        y, mo, d, h = (int(parts[-5]), int(parts[-4]), int(parts[-3]), int(parts[-2]))
        s = int(datetime(y, mo, d, h, tzinfo=timezone.utc).timestamp()) * 1_000_000_000
        return s, s + 3600 * 1_000_000_000
    except Exception:
        return None


def _ts_ns_target(ts_dt: "datetime | None", ts_ns_override: "int | None") -> "int | None":
    """The timestamp a frame is looked for at, in UTC nanoseconds. API rows carry the
    exact value; a picked moment arrives as a Prague-naive datetime."""
    if ts_ns_override is not None:
        return int(ts_ns_override)
    if ts_dt is None:
        return None
    if PRAGUE is not None:
        return int(ts_dt.replace(tzinfo=PRAGUE).timestamp() * 1_000_000_000)
    from datetime import timezone as _tz
    return int(ts_dt.replace(tzinfo=_tz(timedelta(hours=1)))
               .timestamp() * 1_000_000_000)


class DayScanCache:
    """One reading of a share folder, reused by every camera and every moment.

    Without it, resolving ONE moment for twenty cameras costs hundreds of network
    round trips: `_resolve_cam_folder` falls back to listing the whole hour folder
    and asking `is_dir()` about each of its ~90 camera folders SEPARATELY, and it
    does that per camera and per probed hour; `_find_image_for_ts` then walks the
    camera folder again for every one of them. Over SMB a folder read is about
    150 ms, and that is where the minute went.

    Here each folder is read ONCE:

    * an hour folder → a name-to-path map that answers every camera at once, built
      from the listing's own directory flags (no extra round trip per entry);
    * a camera folder → its frame timestamps, sorted, so the nearest frame is a
      binary search rather than another walk.

    A folder that can still be written to (the hour going on right now) is re-read
    after `_OPEN_FOLDER_TTL_S`; every closed hour is kept until the size cap evicts
    the least recently used entry. `listings` and `hits` count real folder reads and
    answers from memory, which is what the status line and the bench report.

    Safe to share between threads: the maps are guarded, and one folder is read by
    one worker while the others wait for its answer instead of repeating the read.
    """

    HOUR_MAX = 400
    # Raised from 1500 (14.12.2026): a listing now holds plain name strings, not a
    # Path object per frame, so one camera-hour costs a fraction of the memory and
    # a long search no longer evicts listings it will need again.
    CAM_MAX = 4000

    def __init__(self):
        self._guard = threading.Lock()
        self._hours: "dict[str, tuple[float, dict]]" = {}
        self._cams: "dict[str, tuple[float, tuple]]" = {}
        self._reading: "dict[str, threading.Lock]" = {}
        self.listings = 0
        self.hits = 0
        # Folder reads the SHARE failed (not "folder missing"). Such a read is
        # answered empty for now and NOT remembered, so the next ask reads again.
        self.read_errors = 0
        self.last_read_error = ""
        # Name-pattern answers (see _find_names): "P|folder|bucket" → sorted
        # [(stamp, path string)], and the sizes those answers carried.
        self._pat: "dict[str, tuple[float, list]]" = {}
        self._sizes: "dict[str, int]" = {}
        self.pattern_queries = 0

    # ── plumbing ─────────────────────────────────────────────────────────────
    def _read_lock(self, key: str) -> threading.Lock:
        """The lock that says "somebody is already reading this folder". Sixteen
        workers asking for the same hour at once must cost one folder read, not
        sixteen."""
        with self._guard:
            lk = self._reading.get(key)
            if lk is None:
                lk = self._reading[key] = threading.Lock()
            return lk

    def _get(self, store: dict, key: str):
        with self._guard:
            got = store.pop(key, None)
            if got is None:
                return None
            expires, value = got
            if expires and time.time() > expires:
                self._reading.pop(key, None)
                return None
            store[key] = got            # touched → back of the queue
            self.hits += 1
            return value

    def _put(self, store: dict, key: str, value, closed: bool, cap: int):
        with self._guard:
            store.pop(key, None)
            store[key] = (0.0 if closed else time.time() + _OPEN_FOLDER_TTL_S, value)
            while len(store) > cap:
                gone = next(iter(store))
                store.pop(gone, None)
                self._reading.pop(gone, None)

    def stats(self) -> "tuple[int, int]":
        with self._guard:
            return self.listings, self.hits

    def forget(self, open_only: bool = False):
        """Drop remembered listings. `open_only` keeps every CLOSED hour: nothing can
        ever be written into it again, so its listing stays right, and a new search
        over the same days then lists nothing it has listed before (12.2026)."""
        with self._guard:
            if not open_only:
                self._hours.clear()
                self._cams.clear()
                self._pat.clear()
                self._sizes.clear()
                self._reading.clear()
                return
            for store in (self._hours, self._cams, self._pat):
                for k in [k for k, (exp, _v) in store.items() if exp]:
                    store.pop(k, None)
                    self._reading.pop(k, None)

    # ── the two folder kinds ─────────────────────────────────────────────────
    def cam_folder(self, hour_folder: "Path | None", cam: str,
                   closed: bool) -> "Path | None":
        """That camera's folder inside the hour folder, from ONE listing of it."""
        if hour_folder is None or not cam:
            return None
        key = "H|" + str(hour_folder).lower()
        names = self._get(self._hours, key)
        if names is None:
            with self._read_lock(key):
                names = self._get(self._hours, key)     # another worker just did it
                if names is None:
                    names, ok = self._list_hour(hour_folder)
                    if ok:
                        self._put(self._hours, key, names, closed, self.HOUR_MAX)
        return names.get(cam.lower())

    def hour_cameras(self, hour_folder: "Path | None", closed: bool) -> "list[str]":
        """Every camera folder name of an hour folder (original spelling), from
        the same remembered listing `cam_folder` answers from — so the camera
        scan of a day and the search after it list each hour folder once."""
        if hour_folder is None:
            return []
        key = "H|" + str(hour_folder).lower()
        names = self._get(self._hours, key)
        if names is None:
            with self._read_lock(key):
                names = self._get(self._hours, key)
                if names is None:
                    names, ok = self._list_hour(hour_folder)
                    if ok:
                        self._put(self._hours, key, names, closed, self.HOUR_MAX)
        return [p.name for p in names.values()]

    def _note_read_error(self, folder, exc: BaseException) -> None:
        with self._guard:
            self.read_errors += 1
            self.last_read_error = f"{folder}: {type(exc).__name__}: {exc}"

    def _list_hour(self, hour_folder: Path) -> "tuple[dict, bool]":
        """(camera name → folder, whether the answer may be remembered). A folder
        that does not exist is a real answer (nothing archived); a share that did
        not answer is not — remembering it as empty hid that hour's frames for the
        whole session (14.12.2026)."""
        out: "dict[str, Path]" = {}
        ok = True
        _t0 = time.perf_counter()
        try:
            with os.scandir(hour_folder) as it:
                for e in it:
                    try:
                        if e.is_dir():
                            out[e.name.lower()] = Path(e.path)
                    except OSError:
                        continue
        except Exception as exc:
            if _folder_missing_error(exc):
                out = {}
            else:
                ok = False
                self._note_read_error(hour_folder, exc)
        cpva.search_clock_note("share: hour folder listings",
                               time.perf_counter() - _t0)
        with self._guard:
            self.listings += 1
        return out, ok

    def frames(self, cam_folder: "Path | None", closed: bool) -> "tuple[list, list]":
        """(timestamps, paths) of the camera folder's frames, sorted by timestamp."""
        got = self._listing(cam_folder, closed)
        return got[0], got[1]

    def frame_sizes(self, cam_folder: "Path | None", closed: bool) -> list:
        """File sizes (bytes) of the same frames, in the order of frames(); -1 where
        the listing could not say. Free: the size comes with the folder listing."""
        got = self._listing(cam_folder, closed)
        return got[2] if len(got) > 2 else [-1] * len(got[0])

    def _listing(self, cam_folder: "Path | None", closed: bool) -> tuple:
        if cam_folder is None:
            return [], [], []
        key = "C|" + str(cam_folder).lower()
        got = self._get(self._cams, key)
        if got is None:
            with self._read_lock(key):
                got = self._get(self._cams, key)
                if got is None:
                    got, ok = self._list_frames(cam_folder)
                    if ok:
                        self._put(self._cams, key, got, closed, self.CAM_MAX)
        return got

    def _list_frames(self, cam_folder: Path) -> "tuple[tuple, bool]":
        """((stamps, paths, sizes), whether it may be remembered) — see _list_hour.

        The paths are a `FramePaths`: the listing's own path strings, turned into a
        Path only for the frame somebody asks for. A Path object per file was most
        of the Python work of a listing (~120 000 files per hour of a 33 Hz camera,
        12 listings at once) and of its memory (14.12.2026)."""
        rows: "list[tuple[int, str, int]]" = []
        ok = True
        _t0 = time.perf_counter()
        try:
            with os.scandir(cam_folder) as it:
                for e in it:
                    if not e.is_file():
                        continue
                    ts_ns = _ts_from_stem(e.name)
                    if ts_ns is None:
                        continue
                    try:
                        # On Windows the listing already carries the size:
                        # no extra round trip to the share.
                        size = int(e.stat().st_size)
                    except OSError:
                        size = -1
                    rows.append((ts_ns, e.path, size))
        except Exception as exc:
            if _folder_missing_error(exc):
                rows = []
            else:
                ok = False
                self._note_read_error(cam_folder, exc)
        cpva.search_clock_note("share: camera folder listings",
                               time.perf_counter() - _t0)
        with self._guard:
            self.listings += 1
        rows.sort(key=lambda p: p[0])
        return ([p[0] for p in rows], FramePaths([p[1] for p in rows]),
                [p[2] for p in rows]), ok

    def known_size(self, path: "Path | None") -> "int | None":
        """The file size of `path` from its folder's remembered listing, or None
        when that folder has not been read (or the listing could not say). Never
        reads the share: a search checking each found frame with its own stat()
        paid one network round trip per row (10.12.2026)."""
        if path is None:
            return None
        with self._guard:
            sz = self._sizes.get(str(path).lower())
        if sz is not None:
            return sz if sz >= 0 else None
        key = "C|" + str(Path(path).parent).lower()
        with self._guard:
            got = self._cams.get(key)
        if got is None:
            return None
        expires, listing = got
        if expires and time.time() > expires:
            return None
        if len(listing) < 3:
            return None
        stamps, paths, sizes = listing[0], listing[1], listing[2]
        ts = _ts_from_stem(Path(path))
        if ts is None:
            return None
        i = bisect.bisect_left(stamps, ts)
        want = str(path).lower()
        strs = paths.strs if isinstance(paths, FramePaths) else None
        for j in range(i, len(stamps)):
            if stamps[j] != ts:
                break
            if (strs[j] if strs is not None else str(paths[j])).lower() == want:
                return sizes[j] if sizes[j] >= 0 else None
        return None

    def nearest_frame(self, cam_folder: "Path | None", ts_ns_target: "int | None",
                      tol_ns: "int | None", closed: bool) -> "Path | None":
        """The frame closest to `ts_ns_target`, or None when the nearest one is
        further away than the tolerance (`tol_ns` None: no limit). A binary
        search over the remembered listing — the same answer `_find_image_for_ts`
        walks the folder for."""
        if cam_folder is None or ts_ns_target is None:
            return None
        target = int(ts_ns_target)
        if not self._has_listing(cam_folder):
            # Not listed yet: ask the share only for the names round the moment
            # (22.12.2026) — 10 s, then 100 s, then 1000 s either side. Any frame
            # within the bucket width is inside the three buckets asked, so a hit
            # that close is THE nearest frame.
            found, fully = self._nearest_by_names(cam_folder, target, tol_ns, closed)
            if fully:
                return found
            # Nothing within 1000 s and no limit asked: the whole folder decides.
        stamps, paths = self.frames(cam_folder, closed)
        if not stamps:
            return None
        i = bisect.bisect_left(stamps, target)
        best, best_diff = None, None
        # BOTH neighbours of the insertion point: bisect alone names the frame AFTER
        # the moment, which is the wrong one half the time.
        for j in (i - 1, i):
            if 0 <= j < len(stamps):
                d = abs(stamps[j] - int(ts_ns_target))
                if best_diff is None or d < best_diff:
                    best, best_diff = paths[j], d
        if best is None or (tol_ns is not None and best_diff >= tol_ns):
            return None
        return best

    # ── by name pattern (22.12.2026) ─────────────────────────────────────────
    PAT_MAX = 50000

    def _has_listing(self, cam_folder) -> bool:
        """The whole folder is already listed and remembered: answer from it."""
        key = "C|" + str(cam_folder).lower()
        with self._guard:
            got = self._cams.get(key)
        if got is None:
            return False
        expires, _v = got
        return not (expires and time.time() > expires)

    def _bucket(self, cam_folder, width_ns: int, b: int,
                closed: bool) -> "list | None":
        """Sorted [(stamp, path string)] of the frames whose stamp // width_ns is
        `b`, by ONE name-pattern query; None when the share did not answer."""
        key = f"P|{str(cam_folder).lower()}|{width_ns}|{b}"
        got = self._get(self._pat, key)
        if got is not None:
            return got
        _t0 = time.perf_counter()
        names, ok = _find_names(cam_folder, f"*{b}*")
        cpva.search_clock_note("share: frame look-ups by name",
                               time.perf_counter() - _t0)
        if not ok:
            with self._guard:
                self.read_errors += 1
                self.last_read_error = f"{cam_folder}: name look-up failed"
            return None
        base = str(cam_folder).rstrip("\\/")
        rows = []
        sizes = {}
        for name, size in names:
            ts = _ts_from_stem(name)
            if ts is None or ts // width_ns != b:
                continue
            p = base + "\\" + name
            rows.append((ts, p))
            sizes[p.lower()] = int(size)
        rows.sort()
        with self._guard:
            self.pattern_queries += 1
            self._sizes.update(sizes)
            if len(self._sizes) > 4 * self.PAT_MAX:
                self._sizes.clear()
        self._put(self._pat, key, rows, closed, self.PAT_MAX)
        return rows

    def _nearest_by_names(self, cam_folder, target: int, tol_ns: "int | None",
                          closed: bool) -> "tuple[Path | None, bool]":
        """(nearest frame or None, whether that is the final answer). Not final
        only when no limit was asked and nothing lies within 1000 s, or the
        share did not answer — the caller then lists the whole folder."""
        span = _folder_hour_span_ns(cam_folder)
        slack = 5 * 60 * 1_000_000_000
        best, best_d = None, None
        for width in _NAME_BUCKETS_NS:
            b = target // width
            for bb in (b - 1, b, b + 1):
                if span is not None and ((bb + 1) * width <= span[0] - slack
                                         or bb * width >= span[1] + slack):
                    continue                 # outside this folder's hour
                rows = self._bucket(cam_folder, width, bb, closed)
                if rows is None:
                    return None, False
                for ts, p in rows:
                    d = abs(ts - target)
                    if best_d is None or d < best_d:
                        best, best_d = p, d
            if best is not None and best_d <= width:
                if tol_ns is not None and best_d >= tol_ns:
                    return None, True
                return Path(best), True
            if tol_ns is not None and width >= tol_ns:
                return (Path(best) if best is not None and best_d < tol_ns
                        else None), True
        return None, False

    def first_stamp_after(self, cam_folder, after_ns: int, closed: bool,
                          end_ns: "int | None" = None) -> "int | None":
        """The stamp of the folder's first frame at or after `after_ns` (before
        `end_ns`, default the folder's hour end), by name look-ups 100 s at a time
        — a camera recording at all has one in the first look-up or two."""
        if cam_folder is None:
            return None
        after_ns = int(after_ns)
        if self._has_listing(cam_folder):
            stamps, _p = self.frames(cam_folder, closed)
            i = bisect.bisect_left(stamps, after_ns)
            return int(stamps[i]) if i < len(stamps) else None
        slack = 5 * 60 * 1_000_000_000
        span = _folder_hour_span_ns(cam_folder)
        if end_ns is None:
            end_ns = (span[1] + slack if span
                      else after_ns + 3600 * 1_000_000_000)
        width = _NAME_BUCKETS_NS[1]
        # Never ask about the time before the folder's own hour: asked from the
        # day's midnight, the 07 h folder used to cost ~250 empty look-ups.
        start = max(after_ns, span[0] - slack) if span else after_ns
        b = start // width
        while b * width < end_ns:
            rows = self._bucket(cam_folder, width, b, closed)
            if rows is None:
                return None
            later = [ts for ts, _p in rows if ts >= after_ns]
            if later:
                return int(later[0])
            b += 1
        return None


def first_frame_of_day_ns(cam: str, day: date, scan_cache: "DayScanCache",
                          hour_dir_of) -> "int | None":
    """The stamp of `cam`'s first frame of the Prague day `day` — the camera's
    background picture (user, 22.12.2026: "the first image of the day is always
    just background"). Hour folders from the day's start on; the first one the
    camera has a folder in, its first frame. `hour_dir_of(h_utc)` → that UTC
    hour's folder (aware datetime)."""
    if not cam or scan_cache is None:
        return None
    tz = PRAGUE if PRAGUE is not None else timezone.utc
    d0 = datetime(day.year, day.month, day.day, tzinfo=tz)
    start_ns = int(d0.timestamp()) * 1_000_000_000
    end_ns = int((d0 + timedelta(days=1)).timestamp()) * 1_000_000_000
    h = d0.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    now = datetime.now(timezone.utc)
    while int(h.timestamp()) * 1_000_000_000 < end_ns and h <= now:
        closed = _hour_is_closed(h.date(), h.hour)
        try:
            folder = scan_cache.cam_folder(hour_dir_of(h), cam, closed)
        except Exception:
            folder = None
        if folder is not None:
            s = scan_cache.first_stamp_after(folder, start_ns, closed)
            if s is not None and s < end_ns:
                return s
        h += timedelta(hours=1)
    return None


_IMG_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


# Every 19-digit window, overlapping ones too (a lookahead), like a slide along
# the name — but in C: the folder listings run this on tens of thousands of
# names per camera, and the character-by-character loop held the GIL long
# enough to freeze the window during a search (user, 8.12.2026).
_STAMP_RE = _re.compile(r"(?=([0-9]{19}))")


def _ts_from_stem(name: "Path | str") -> "int | None":
    """The unix-nanosecond stamp inside an archive file name, or None when the file
    is not one of ours. The same 19-digit scan `_find_image_for_ts` does."""
    s = name if isinstance(name, str) else name.name
    s = s.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    dot = s.rfind(".")
    if dot <= 0 or s[dot:].lower() not in _IMG_EXT:
        return None
    for m in _STAMP_RE.finditer(s, 0, dot):
        ts_ns = int(m.group(1))
        # A 19-digit run outside the plausible range is not the stamp; keep
        # looking further along the name, exactly as _find_image_for_ts does.
        if 946684800_000_000_000 <= ts_ns <= 4102444800_000_000_000:
            return ts_ns
    return None


def _find_image_for_ts(cam_folder: Path, ts_dt: datetime,
                       ts_ns_override: "int | None" = None) -> Path | None:
    """Najde nejbližší obrázkový soubor k timestampu (max 5s tolerance).

    ts_ns_override: if provided, use it directly (API rows carry exact UTC ns).
    ts_dt: Prague-naive datetime used as fallback when ts_ns_override is None.
    """
    if not cam_folder.exists():
        return None

    if ts_ns_override is not None:
        ts_ns_target = ts_ns_override
    elif PRAGUE is not None:
        ts_aware = ts_dt.replace(tzinfo=PRAGUE)
        ts_ns_target = int(ts_aware.timestamp() * 1_000_000_000)
    else:
        from datetime import timezone as _tz
        ts_aware = ts_dt.replace(tzinfo=_tz(timedelta(hours=1)))
        ts_ns_target = int(ts_aware.timestamp() * 1_000_000_000)

    IMG_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
    best_file = None
    best_diff = float("inf")

    try:
        with os.scandir(cam_folder) as it:
            for e in it:
                if not e.is_file():
                    continue
                p = Path(e.name)
                if p.suffix.lower() not in IMG_EXT:
                    continue
                stem = p.stem
                for i in range(len(stem) - 18):
                    sub = stem[i:i + 19]
                    if sub.isdigit():
                        ts_ns = int(sub)
                        if 946684800_000_000_000 <= ts_ns <= 4102444800_000_000_000:
                            diff = abs(ts_ns - ts_ns_target)
                            if diff < best_diff:
                                best_diff = diff
                                best_file = cam_folder / e.name
                            break
    except Exception:
        pass

    if best_file is not None and best_diff < IMG_MATCH_TOL_NS:
        return best_file
    return None


_NO_ENTRY = object()


def frame_offset_ns(path: "Path | str | None", asked_ns: "int | None") -> "int | None":
    """Signed distance of a frame from the moment it was looked for at, in ns
    (positive: the frame is later). None when either is unknown."""
    if path is None or asked_ns is None:
        return None
    stamp = _ts_from_stem(path if isinstance(path, str) else Path(path))
    return None if stamp is None else int(stamp) - int(asked_ns)


def _find_image_in_day(day: date, cam: str, dt_obj: datetime, ts_ns: "int | None",
                       hour_cache: dict, images_root: "Path | None" = None,
                       day_dir: "Path | None" = None,
                       scan_cache: "DayScanCache | None" = None,
                       tol_ns: "int | None" = IMG_MATCH_TOL_NS,
                       reach_hours: int = 12,
                       ) -> "tuple[Path | None, Path | None]":
    """(matched image, camera folder it was looked for in) for ONE shot.

    `tol_ns` is how far the frame may be from the moment (Shot Finder: the 30 s
    match). None = no limit (Image Finder, user 14.12.2026: "the frame may be from
    another time, it only has to meet the conditions"): the nearest frame is
    returned however far away, looking up to `reach_hours` hours either side when
    the moment's own hour and its neighbours hold none. Needs `scan_cache`. The
    signed offset of the frame from the moment is `frame_offset_ns(path, ts)`.

    The single image resolver for this tab. A shot is looked for in the hour folder its
    Prague time falls in AND in the neighbouring hours, because the archive rolls a frame
    over the hour edge and because a camera is not necessarily recording every hour of
    the day (2026-08-17 held 92 cameras, only 27 of them in every hour). The 30 s window
    inside _find_image_for_ts is what actually decides the match — a neighbouring hour
    can only ever contribute a frame from just across the boundary.

    hour_cache maps hour → camera folder, so resolving many shots of one day does not
    re-probe the share. Call from a worker thread: os.scandir over SMB blocks ~150 ms.

    scan_cache is the shared `DayScanCache`. hour_cache spares THIS camera a second
    probe of an hour it has already seen; the scan cache spares EVERY camera and every
    later moment the folder read altogether — one listing of an hour folder answers all
    twenty cameras, and one listing of a camera folder answers every moment inside that
    hour. Without it, twenty cameras cost hundreds of round trips over the share."""
    if dt_obj is None or not cam:
        return None, None
    target_ns = _ts_ns_target(dt_obj, ts_ns)
    if target_ns is None:
        return None, None
    # The hour folders are UTC and sit in the folder of their UTC day, so the hour —
    # and, around midnight, the DAY — comes from the moment itself, not from the
    # Prague day the shot is listed under: Prague 00:30 is 23:30 (or 22:30) of the
    # day before, in the day-before's folder. (hour ± 1) % 24 inside the Prague day's
    # folder used to send the neighbour of a midnight hour to the wrong day, and
    # Prague 00:00–01:59 was never looked for at all.
    t_utc = datetime.fromtimestamp(target_ns // 1_000_000_000, tz=timezone.utc)
    hour0 = t_utc.replace(minute=0, second=0, microsecond=0)
    if day_dir is None:
        root = images_root if images_root is not None else IMAGES_ROOT
        share = _images_root_for_year(root, day.year)
    else:
        share = day_dir.parent.parent.parent

    def _dir_of(d: date) -> Path:
        if day_dir is not None and d == day:
            return day_dir
        swapped, n = _re.subn(r"cpva-image-\d{4}", f"cpva-image-{d.year}",
                              str(share), count=1)
        return (Path(swapped) if n else share) / str(d.year) / str(d.month) / str(d.day)

    unlimited = tol_ns is None and scan_cache is not None
    if tol_ns is None and scan_cache is None:
        tol_ns = IMG_MATCH_TOL_NS          # the folder walk only knows the 30 s rule

    def _folder(h_start: datetime) -> "tuple[Path | None, bool]":
        d, h = h_start.date(), h_start.hour
        closed = _hour_is_closed(d, h)
        key = (d, h)
        # "This camera has no folder in that hour" is remembered only for a CLOSED
        # hour: a camera that starts recording later in the current hour must not
        # stay invisible until the day is opened again (14.12.2026). A found
        # folder never goes away, so it is always kept.
        cached = hour_cache.get(key, _NO_ENTRY)
        if cached is not _NO_ENTRY and (cached is not None or closed):
            return cached, closed
        hour_dir = _dir_of(d) / str(h)
        if scan_cache is not None:
            cam_folder = scan_cache.cam_folder(hour_dir, cam, closed)
        else:
            cam_folder = _resolve_cam_folder(hour_dir, cam)
        if cam_folder is not None or closed:
            hour_cache[key] = cam_folder
        return cam_folder, closed

    def _nearest(cam_folder: Path, closed: bool) -> "Path | None":
        if scan_cache is not None:
            return scan_cache.nearest_frame(cam_folder, target_ns, tol_ns, closed)
        return _find_image_for_ts(cam_folder, dt_obj, ts_ns_override=target_ns)

    # The hour the shot falls in, and its two neighbours. An hour further out cannot
    # hold a match: IMG_MATCH_TOL_NS is 30 s, so a frame that close to a moment inside
    # hour H is in H or, right at an edge, in H±1 — never in H±2. A neighbour's frames
    # are read only when the moment is near enough to that edge for it to matter
    # (the tolerance plus a few minutes for a frame filed into the next hour late);
    # its camera folder is still resolved when nothing else was, so "the camera was
    # recording around then" stays answerable.
    #
    # A neighbour is also skipped when the shot's own hour already holds a frame at
    # least as close as that edge is: every frame of the neighbour lies beyond the
    # edge, so it cannot be nearer. A moment ON a frame (the usual case) therefore
    # costs the own hour's readings only, exactly as before the midnight fix.
    edge_ns = ((1 << 62) if unlimited
               else tol_ns + 5 * 60 * 1_000_000_000)
    start_ns = int(hour0.timestamp()) * 1_000_000_000
    hour_ns = 3600 * 1_000_000_000

    def _to_edge(delta: int) -> int:
        """How far the moment is from the nearest instant of hour `delta`."""
        if delta == 0:
            return 0
        if delta < 0:
            return target_ns - (start_ns + (delta + 1) * hour_ns)
        return start_ns + delta * hour_ns - target_ns

    # With no limit the search goes on outwards, hour by hour, while an hour
    # further out could still hold a nearer frame than the best one so far.
    deltas = [0, -1, 1]
    if unlimited:
        for k in range(2, max(2, int(reach_hours)) + 1):
            deltas += [-k, k]
    first_folder = None
    best, best_diff = None, None
    for delta in deltas:
        if abs(delta) >= 2 and best_diff is not None and _to_edge(delta) >= best_diff:
            continue
        near = _to_edge(delta) <= edge_ns and (
            delta == 0 or best_diff is None or best_diff > _to_edge(delta))
        if not near and first_folder is not None:
            continue
        cam_folder, closed = _folder(hour0 + timedelta(hours=delta))
        if cam_folder is None:
            continue
        if first_folder is None:
            first_folder = cam_folder
        if not near:
            continue
        img = _nearest(cam_folder, closed)
        if img is None:
            continue
        stamp = _ts_from_stem(Path(img.name))
        diff = abs(stamp - target_ns) if stamp is not None else IMG_MATCH_TOL_NS
        # The nearest frame of the three hours, not the first hour with a hit: a
        # moment a second before the hour edge has its frame across the edge.
        if best_diff is None or diff < best_diff:
            best, best_diff, best_folder = img, diff, cam_folder
    if best is not None:
        return best, best_folder
    return None, first_folder


def _image_problem(path: "Path | None", deep: bool = False,
                   size: "int | None" = None) -> "str | None":
    """None when `path` is a picture worth offering, else why it is not.

    A row that points at a file nobody can look at is the same disappointment as a row
    that points at nothing, so an empty file and an all-zero frame count as "no image"
    (the operator asked for this explicitly). Reads the file once, cheapest test first.

    `deep` is what costs the money: reading the whole frame off the share and
    decoding it, several megabytes a row. The search does NOT pay it — a frame
    that turns out to be blank is caught where it is decoded anyway, when it is
    previewed, and the row is marked then (see _on_row_blank). The same split the
    opened day's Frame time column already makes.

    `size`: the file size when the caller already knows it (from a folder
    listing) — then the share is not asked again."""
    if path is None:
        return f"no image within {IMG_MATCH_TOL_NS / 1e9:.0f} s of the shot"
    if size is not None:
        if size == 0:
            return "image file is empty"
    else:
        try:
            if path.stat().st_size == 0:
                return "image file is empty"
        except OSError as exc:
            return f"image file unreadable ({type(exc).__name__})"
    if not deep:
        return None
    try:
        from PIL import Image as _PilImg
        import numpy as _np
        with _PilImg.open(str(path)) as im:
            arr = _np.asarray(im)
    except Exception as exc:
        return f"image cannot be decoded ({type(exc).__name__})"
    if arr.size == 0 or not bool(arr.max() > 0):
        return "image is blank (all zero)"
    return None


class FrameSizeJudge:
    """Is there a beam on a frame? Told by the FILE SIZE (user, 16.11.2026).

    A frame with nothing on it compresses to the same size as the frames the
    camera writes while the laser is off; a beam makes the PNG bigger. Measured on
    L3-SCG1TDBFF-C308: empty frames 122.4–123.2 kB, a dim beam (5.11.) 123.9–
    124.3 kB, a bright one (4.11.) 134–142 kB against 125 kB empty. The sizes come
    free with the folder listing, so every frame of the day is judged, not five.

    Empty level = the day's smallest frames (0.2nd percentile — the camera writes
    with the laser off at least for a while every day, e.g. the first minutes).
    A frame is lit when it is at least `MARGIN_FRAC` bigger than that. A day
    whose frames all lie within the margin cannot be told apart (laser off all
    day, or on and steady all day): is_empty_size() then answers None."""

    MARGIN_FRAC = 0.008          # ~1 kB on a 123 kB frame
    MIN_FRAMES = 50

    def __init__(self, stamps: "list[int]", sizes: "list[int]", paths: "list"):
        # Built with numpy, NOT Python loops: one judge is made per (day, camera)
        # on the frame workers, over tens of thousands of frames, and eight
        # workers doing that in pure Python at once starved the window of the GIL
        # — the search froze the program for hundreds of ms at a time (user,
        # 8.12.2026). The listings arrive sorted hour by hour, so the sort is
        # usually skipped.
        ts = _np_grad.asarray(stamps, dtype=_np_grad.int64)
        sz = _np_grad.asarray(sizes, dtype=_np_grad.int64)
        self._order = None
        if ts.size > 1 and not bool((ts[1:] >= ts[:-1]).all()):
            self._order = _np_grad.argsort(ts, kind="stable")
            ts, sz = ts[self._order], sz[self._order]
        # Plain lists for the per-shot look-ups: bisect on a list is several
        # times faster than one numpy call per shot, and a band has thousands.
        self._ts, self._sz = ts.tolist(), sz.tolist()
        self._paths = paths
        self._by_path: "dict | None" = None      # built only if a name has no stamp
        good = sz[sz > 0]
        self.n = int(good.size)
        self.empty_size: "int | None" = None
        self.lit_from: "int | None" = None
        if self.n >= self.MIN_FRAMES:
            k = self.n // 500
            empty = int(_np_grad.partition(good, k)[k])
            lit_from = int(round(empty * (1.0 + self.MARGIN_FRAC)))
            self.empty_size = empty
            if int(good.max()) >= lit_from:
                self.lit_from = lit_from

    @property
    def can_tell(self) -> bool:
        return self.lit_from is not None

    def _nearest_idx(self, t_ns: int, tol_ns: int) -> "int | None":
        n = len(self._ts)
        if n == 0:
            return None
        i = bisect.bisect_left(self._ts, t_ns)
        best = None
        for j in (i - 1, i):
            if 0 <= j < n:
                d = abs(self._ts[j] - t_ns)
                if d < tol_ns and (best is None or d < best[0]):
                    best = (d, j)
        return None if best is None else best[1]

    def size_at(self, t_ns: "int | None") -> "int | None":
        """Size of the frame nearest the moment within the match tolerance."""
        if t_ns is None:
            return None
        j = self._nearest_idx(int(t_ns), IMG_MATCH_TOL_NS)
        if j is None or self._sz[j] <= 0:
            return None
        return self._sz[j]

    def is_empty_size(self, size: "int | None") -> "bool | None":
        if not self.can_tell or size is None or size <= 0:
            return None
        return size < self.lit_from

    def is_empty_path(self, path) -> "bool | None":
        """The frame's own stamp (its name) finds its size; a name without one
        falls back to a path map, built the first time it is needed."""
        stamp = _ts_from_stem(path if isinstance(path, str) else Path(path))
        if stamp is not None:
            j = self._nearest_idx(stamp, 1)
            if j is not None:
                return self.is_empty_size(self._sz[j])
        if self._by_path is None:
            sizes = self._sz
            order = (self._order.tolist() if self._order is not None
                     else range(len(sizes)))
            self._by_path = {str(self._paths[o]).lower(): s
                             for o, s in zip(order, sizes)}
        return self.is_empty_size(self._by_path.get(str(path).lower()))


def _day_size_judge(cam: str, day_dir: "Path | None",
                    span_ns: "tuple[int, int] | None",
                    scan_cache: "DayScanCache") -> "FrameSizeJudge | None":
    """The size judge of one camera over the day's searched hours — one listing
    per hour folder through the shared cache (the walk reads those anyway)."""
    if day_dir is None or not span_ns or scan_cache is None or not cam:
        return None
    share = day_dir.parent.parent.parent
    start_ns, end_ns = span_ns
    h = datetime.fromtimestamp(start_ns // 1_000_000_000, tz=timezone.utc).replace(
        minute=0, second=0, microsecond=0)
    end = datetime.fromtimestamp(end_ns // 1_000_000_000, tz=timezone.utc)
    hours: "list[tuple[Path, bool]]" = []
    # `<`, not `<=`: the window's end is exclusive, so an end exactly on the hour
    # (07–21) does not cost a listing of the hour after it.
    while h < end:
        d = h.date()
        swapped, n = _re.subn(r"cpva-image-\d{4}", f"cpva-image-{d.year}",
                              str(share), count=1)
        base = Path(swapped) if n else share
        hour_dir = base / str(d.year) / str(d.month) / str(d.day) / str(h.hour)
        hours.append((hour_dir, _hour_is_closed(d, h.hour)))
        h += timedelta(hours=1)

    def _one(hour_dir, closed):
        folder = scan_cache.cam_folder(hour_dir, cam, closed)
        if folder is None:
            return [], [], []
        st, pa = scan_cache.frames(folder, closed)
        return st, pa, scan_cache.frame_sizes(folder, closed)

    # The hours are listed side by side, not one after another: each listing is a
    # share round trip of its own (~45 s per camera per day in a row, 10.12.2026),
    # and the share serves many at once. Results are joined in hour order.
    if len(hours) > 1:
        parts = list(_SIZE_LIST_POOL.map(lambda hc: _one(*hc), hours))
    else:
        parts = [_one(*hc) for hc in hours]
    stamps, sizes, paths = [], [], []
    for st, pa, sz in parts:
        stamps += st
        # The plain strings: the judge only ever compares them, and a Path per
        # frame of the whole window is the cost the listing just stopped paying.
        paths += (pa.strs if isinstance(pa, FramePaths) else [str(p) for p in pa])
        sizes += sz
    if not stamps:
        return None
    return FrameSizeJudge(stamps, sizes, paths)


# Lists the hours of a size judge in parallel. Shared by every frame worker, so
# eight workers judging at once cannot open more than this many share listings.
_SIZE_LIST_POOL = ThreadPoolExecutor(max_workers=12, thread_name_prefix="sf-sizelist")
# Reads each (day, camera)'s TotalPower ahead of its frame walk (14.12.2026). Since
# 21.12.2026 that is one small thinned request (cpva_client.FrameJudge, cheap), so
# four at a time; the archiver connections are shared with the search's day reads.
_TP_PREFETCH_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="sf-tp")


LIT_FRAME_MAX_LOOKUPS = 500  # frame look-ups per (day, camera): a safety stop only
LIT_FRAME_MAX_DECODES = 12   # pixel checks per (day, camera): a frame read each
_HOUR_NS = 3600 * 1_000_000_000


def _ranked_candidates(base: dict, size_of=None) -> "list[dict]":
    """The day's shots worth a picture, best first: the matched shot, then the
    rest of the band by how close the searched value is to the target.

    The whole band, not the first twenty: a wide band (0 ± 2 J) reads only a few
    distinct values, so thousands of shots tie, and the twenty that used to be
    tried were the first twenty seconds after the window opened — a moment the
    camera was often not recording (user, 16.11.2026: 7 of 11 days "no image"
    with thousands of shots in range). Shots that tie are therefore spread over
    the day: the first shot of every hour, then the second of every hour, …

    With `size_of(row) → bytes | None` (the frame's file size, see
    FrameSizeJudge) tied shots go biggest frame first instead — the shot whose
    frame carries the most beam (user, 16.11.2026: "filter by the conditions,
    then find the frames with a beam by their size"); shots without a frame go
    last."""
    best = base.get("best_row") or {}
    col = base.get("col")
    target = base.get("target_csv", 0.0)
    out = [best] if best else []
    seen = {best.get("_ns")}

    def _dist(row):
        try:
            return abs(_quantize_col(col, float(row.get(col, ""))) - target)
        except Exception:
            return float("inf")
    levels: "dict[float, dict]" = {}
    for row in base.get("rows_in_tol") or []:
        ns = row.get("_ns")
        if ns in seen:
            continue
        seen.add(ns)
        hour = ns // _HOUR_NS if isinstance(ns, int) else None
        levels.setdefault(_dist(row), {}).setdefault(hour, []).append(row)
    for d in sorted(levels):
        if size_of is not None:
            level = [r for b in levels[d].values() for r in b]
            sized = [(size_of(r), r) for r in level]
            sized.sort(key=lambda p: -(p[0] or -1))
            out.extend(r for _s, r in sized)
            continue
        by_hour = [levels[d][h] for h in sorted(levels[d], key=lambda h: (h is None, h or 0))]
        depth = max(len(b) for b in by_hour)
        for k in range(depth):
            for b in by_hour:
                if k < len(b):
                    out.append(b[k])
    return out


def _pick_lit_frame(candidates, find_frame, tp_empty, px_empty,
                    max_decodes: int = LIT_FRAME_MAX_DECODES,
                    max_lookups: int = LIT_FRAME_MAX_LOOKUPS, sz_empty=None):
    """The first shot of `candidates` whose frame has something on it.

    Judged in this order: TotalPower (tp_empty), then the file size
    (sz_empty(path) → True/False/None, see FrameSizeJudge), then pixels.

    find_frame(row) → (path, folder, problem); tp_empty(row) → True/False/None
    from the camera's TotalPower; px_empty(path) → bool, the pixel test, used
    only when TotalPower cannot tell (and at most `max_decodes` times — each is
    a frame read off the share). A frame nobody could judge is NEVER taken:
    taking the first unjudged frame once the pixel budget was spent is what
    filled a whole run with black pictures (user, 16.11.2026, a camera with no
    TotalPower channel and five empty frames before it).

    The walk goes on until a usable frame turns up, skipping what cannot
    succeed: a moment already looked for without a frame,
    a frame already judged (a camera saving a frame a minute serves hundreds
    of shots from the same file — those do not count against `max_lookups`),
    and every shot of an hour in which the camera has no folder at all. The
    look-ups themselves are cheap (one listing per hour folder, then a binary
    search); `max_lookups` only stops a pathological day.

    Returns (row, path, folder, problem, n_empty). With no usable frame the row
    is the first candidate and `problem` says why: "image is empty (…)" when
    frames were found but every one was empty, else that no shot of the band
    had a frame (the first shot's own reason when it was the only one)."""
    first = None
    n_empty, decodes, empty_how = 0, 0, ""
    lookups = 0
    dead_hours: set = set()
    misses: "list[int]" = []
    capped = False
    judged: set = set()
    n_unjudged = 0
    for row in candidates:
        ns = row.get("_ns")
        if first is not None and isinstance(ns, int):
            if ns // _HOUR_NS in dead_hours:
                continue
            # Only the SAME moment again is skipped. "Within the tolerance of a
            # miss" was too broad: shot A missing (no frame within 30 s of A) says
            # nothing about a frame 25 s after shot B 20 s later (14.12.2026). The
            # look-up itself is a binary search in a remembered listing.
            i = bisect.bisect_left(misses, ns)
            if i < len(misses) and misses[i] == ns:
                continue
        if lookups >= max_lookups:
            capped = True
            break
        lookups += 1
        path, folder, problem = find_frame(row)
        if first is None:
            first = (row, folder, problem)
        if problem is not None or path is None:
            if isinstance(ns, int):
                if folder is None:
                    dead_hours.add(ns // _HOUR_NS)
                else:
                    bisect.insort(misses, ns)
            continue
        key = str(path).lower()
        if key in judged:
            lookups -= 1
            continue
        empty = tp_empty(row)
        how = "TotalPower at background"
        if empty is None and sz_empty is not None:
            empty = sz_empty(path)
            how = "file size at the empty level"
        if empty is None:
            if decodes >= max_decodes:
                # Cannot be judged any more — passed over, not offered blind.
                n_unjudged += 1
                continue
            decodes += 1
            try:
                empty = bool(px_empty(path))
            except Exception:
                empty = None
            how = "no beam on it"
        judged.add(key)
        if empty is None:
            n_unjudged += 1
            continue
        if empty:
            n_empty += 1
            empty_how = empty_how or how
            continue
        return row, path, folder, None, n_empty
    if first is None:
        return {}, None, None, "no shot to look for", 0
    row, folder, problem = first
    n_all = len(candidates)
    if n_empty:
        problem = f"image is empty ({empty_how})"
        if n_empty > 1:
            problem += f" · all {n_empty} frames checked were empty"
    elif n_unjudged:
        problem = "no image could be checked for a beam"
    elif capped:
        problem = f"no image for the {lookups} shots checked of {n_all} in range"
    elif n_all > 1:
        problem = f"no image for any of the {n_all} shots in range"
    return row, None, folder, problem or "no frame found", n_empty


def _shot_fields(base: dict, row: dict, per_col_lookup) -> dict:
    """best_row / actual / diff / display_vals of ANOTHER shot of the day's band —
    the same fields the search worked out for the best one, the same way."""
    col = base.get("col")
    target = base.get("target_csv", 0.0)
    try:
        actual = _quantize_col(col, float(row.get(col, "")))
    except Exception:
        actual = None
    vals: dict = {}
    ns = row.get("_ns")
    for cc in dict.fromkeys(list(base.get("search_cols") or [])
                            + list(base.get("extra_cols") or [])):
        raw = row.get(cc, "")
        if raw:
            vals[cc] = (raw, "ok")
        elif ns is not None:
            vals[cc] = per_col_lookup(cc, ns)
    return {"best_row": row, "actual": actual,
            "diff": abs(actual - target) if actual is not None else None,
            "display_vals": vals}


def _format_sig4(v: float, digits: int = 4) -> str:
    """Four significant digits as a plain decimal (user, 2.11.2026): 101.5, 95.84,
    4.752 — the same rule as is_t.format_sig and if_t._format_sig4."""
    import math
    if not math.isfinite(v):
        return f"{v}"
    if v == 0:
        return f"{0:.{digits - 1}f}"
    mag = int(math.floor(math.log10(abs(v))))
    dec = max(0, digits - 1 - mag)
    txt = f"{v:.{dec}f}"
    rv = abs(float(txt))
    if dec > 0 and rv > 0 and int(math.floor(math.log10(rv))) > mag:
        txt = f"{v:.{dec - 1}f}"      # 99.996 -> "100.0", not "100.00"
    return txt


def _format_value(col: str, raw: str) -> str:
    try:
        v = float(raw)
        if col == "waveplate":
            # Snap onto the 1000-count grid: the waveplate is only ever commanded to
            # whole multiples of 1000, so any other reading is the motor caught
            # mid-travel. "%.0f" alone still printed a position it was never set to.
            # A snapped-from-off-grid value is prefixed "~": it reads as the setting it
            # belongs to, and still admits the shot was taken while it was moving.
            v_q, exact = _quantize_col_ex(col, v)
            return f"{'' if exact else '~'}{v_q:.0f}"
        if col in MJ_COLUMNS:
            return f"{_format_sig4(v * 1000)} mJ"
        if col in PV_COLUMNS:          # known energy preset
            return f"{_format_sig4(v)} J"
        # Arbitrary channel: its own unit when one is known (typed, formula,
        # archiver or the channel name), nothing rather than a guess otherwise.
        unit = _col_unit_text(col)
        return f"{_format_sig4(v)} {unit}" if unit else _format_sig4(v)
    except (ValueError, TypeError):
        return raw or "—"


# ── SEARCH PROGRESS ───────────────────────────────────────────────────────────

class _ProgressTracker:
    """How far a search has got, in fractions of a (day × camera) step.

    A search does two very different things per day: it reads the archiver (one fetch
    per PV, which is where a slow day is spent), and it looks for a frame per camera.
    Counting only finished (day, camera) pairs made the common case — one day, one
    camera — a single step, so the bar stood at 0 for the whole wait and then jumped
    to full. Here the day's step is split: PV_SHARE of it is the archiver read, the
    rest is spread over that day's cameras. A finished day still adds up to exactly
    one camera-step per camera, so the bar can never drift away from the count printed
    next to it.

    The pre-warm fetches every day's PVs at once, and its callbacks arrive on pool
    threads — hence the lock and the per-day bookkeeping rather than one counter."""

    PV_SHARE = 0.35

    def __init__(self, days, n_cams: int, emit):
        self._n_cams = max(1, int(n_cams))
        self._emit = emit
        self._lock = threading.Lock()
        self._pv = {d: 0.0 for d in days}
        self._cams = {d: 0 for d in days}
        self._last = -1.0

    # ── what the worker reports ───────────────────────────────────────────
    def pv_step(self, day, frac: float) -> None:
        """A slice of one day's archiver read is in (frac of that day's PVs)."""
        with self._lock:
            if day in self._pv:
                self._pv[day] = min(1.0, self._pv[day] + max(0.0, frac))
        self._publish()

    def pv_done(self, day) -> None:
        """That day's PV data is read — whatever the warm-up managed beforehand."""
        with self._lock:
            if day in self._pv:
                self._pv[day] = 1.0
        self._publish()

    def cam_done(self, day, k: int = 1) -> None:
        with self._lock:
            if day in self._cams:
                self._cams[day] = min(self._n_cams, self._cams[day] + k)
        self._publish()

    def day_done(self, day) -> None:
        """Nothing more will happen for this day (no data, or the archiver refused)."""
        with self._lock:
            if day in self._pv:
                self._pv[day] = 1.0
                self._cams[day] = self._n_cams
        self._publish()

    # ── what the bar is told ──────────────────────────────────────────────
    def units(self) -> float:
        with self._lock:
            return sum(
                self._pv[d] * self.PV_SHARE * self._n_cams
                + self._cams[d] * (1.0 - self.PV_SHARE)
                for d in self._pv)

    def _publish(self) -> None:
        u = self.units()
        # Monotone by construction, but a rounding wobble on a shared float must never
        # send the bar backwards — that reads as work being undone.
        with self._lock:
            if u <= self._last:
                return
            self._last = u
        self._emit(u)


class _EtaClock:
    """How much longer, measured — never read off a table of costs.

    A search does two jobs at two completely different speeds: reading the
    archiver (one job per channel × day, many at once) and walking the image
    share for the frames (one step per day × camera, one at a time). Timing them
    together produced a number that halved and doubled as the search crossed from
    one to the other, so each is timed on its own wall clock and what is left is
    the sum of the two.

    Both rates are handed back at the end and given to the NEXT run as a seed, so
    only the very first search of a session has to wait before it can say
    anything. A seed is still a measurement — it is what this machine, this
    share and this archiver actually did last time.
    """

    # One finished job says nothing about the spread; two is the least that can.
    MIN_SAMPLES = 2

    def __init__(self, pv_total: int, frame_total: int, emit,
                 seed_pv: float = 0.0, seed_frame: float = 0.0):
        self._tot = {"pv": max(0, int(pv_total)), "fr": max(0, int(frame_total))}
        self._done = {"pv": 0, "fr": 0}
        self._t0 = {"pv": None, "fr": None}
        self._seed = {"pv": max(0.0, float(seed_pv)),
                      "fr": max(0.0, float(seed_frame))}
        self._emit = emit
        self._lock = threading.Lock()

    # ── what the worker reports ───────────────────────────────────────────
    def start(self, kind: str) -> None:
        """That phase has begun — the clock runs from here, not from its first
        finished job, or the first job would be free."""
        with self._lock:
            if self._t0[kind] is None:
                self._t0[kind] = time.monotonic()
        self.publish()

    def step(self, kind: str, n: int = 1) -> None:
        with self._lock:
            if self._t0[kind] is None:
                self._t0[kind] = time.monotonic()
            self._done[kind] = min(self._tot[kind], self._done[kind] + n)
        self.publish()

    # ── what it knows ─────────────────────────────────────────────────────
    def _rate(self, kind: str, now: float) -> "float | None":
        """Seconds per job, measured this run if it can be, else last run's."""
        done, t0 = self._done[kind], self._t0[kind]
        if t0 is not None and done >= self.MIN_SAMPLES:
            return (now - t0) / done
        return self._seed[kind] or None

    def rates(self) -> "tuple[float, float]":
        """(seconds per channel-day, seconds per frame step) — 0 when unmeasured.
        This is what the next run is seeded with."""
        now = time.monotonic()
        with self._lock:
            out = []
            for kind in ("pv", "fr"):
                done, t0 = self._done[kind], self._t0[kind]
                out.append((now - t0) / done
                           if (t0 is not None and done >= self.MIN_SAMPLES) else 0.0)
        return out[0], out[1]

    def seconds_left(self) -> float:
        """Total seconds still to go, or -1 when a phase that still has work
        cannot yet be spoken for. Half an answer would be worse than none: it
        would promise the search in the time of its faster half."""
        now = time.monotonic()
        total = 0.0
        with self._lock:
            for kind in ("pv", "fr"):
                left = self._tot[kind] - self._done[kind]
                if left <= 0:
                    continue
                rate = self._rate(kind, now)
                if rate is None:
                    return -1.0
                total += rate * left
        return total

    def publish(self) -> None:
        self._emit(self.seconds_left())


# ── SIGNALS ───────────────────────────────────────────────────────────────────

class _SearchSignals(QObject):
    result   = Signal(object)
    # {"stopped": bool, "eta_pv": s, "eta_frame": s, "seed_name": str,
    #  "disk_days": int} — what the run measured travels here; the worker never
    # writes the tab's own attributes.
    done     = Signal(object)
    log_msg  = Signal(str)
    # Fractions of a (day × camera) step, not whole steps: one day with one camera is
    # a single step, and a bar that stands at zero for the whole minute it takes reads
    # as a program that has stopped.
    progress = Signal(float)
    # What is being read right now — printed on the progress bar, so a long search
    # says where it is instead of showing a bar with no words on it.
    stage    = Signal(str)
    # Seconds still to go, or -1 when nothing can honestly be said yet. It is the
    # WORKER that decides, because only the worker knows which half of the job it is
    # in: the archiver read runs every day at once (fast), the frame lookup then walks
    # the share day by day (slow). One straight line drawn through both halves is what
    # used to produce a number nobody could rely on.
    eta      = Signal(float)


class _CamLoadSignals(QObject):
    finished = Signal(list)
    log_msg  = Signal(str)
    # (hour folders read, hour folders to read) — changing the day walks the share
    # before anything can be searched, and that wait needs to show too.
    progress = Signal(int, int)

class _PreviewSignals(QObject):
    show    = Signal(object, str, int)  # (QImage | None, energy_text, gen)
    log_msg = Signal(str)
    # (day, camera) of a results row whose frame turned out to be all zero. The
    # search does not decode frames any more — this is where a blank one is found,
    # because the preview has to decode it anyway, and the row is corrected then.
    blank   = Signal(object, object)
    # (row of the shot list, image path or "", why there is none) — the Frame time
    # column of the opened day is filled in from worker threads. The last number is
    # the day list's fill generation the answer was asked under: an answer for a day
    # that has been closed or replaced since is dropped, not written into another
    # day's row of the same index.
    day_img = Signal(int, str, str, int)
    # A SLICE of that column, resolved in the background: ([(row, path or "", why)],
    # generation). One signal per row would be thousands of queued slot calls and
    # thousands of repaint requests for a single day — every setData fires
    # dataChanged. A batch of two hundred makes that ten.
    day_img_batch = Signal(list, int)
    # (generation, rows resolved, folder readings spent) — the end of a fill: the
    # title suffix goes away and the log says what it cost.
    day_fill_done = Signal(int, int, int)

class _NoScrollComboBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


_RANGE_ICON_W, _RANGE_ICON_H = 14, 9


def _range_arrow_icon():
    """The Range mode's two-way arrow, drawn rather than typed: a thin shaft with
    a filled head at each end, the heads several times the shaft's thickness.
    The font glyphs were either hairline (↔, unreadable at 11 px) or one solid
    bar whose heads did not stand out from it (⬌)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap, QPolygonF
    ss = 4                                    # drawn at 4x, shown sharp at any DPI
    w, h = _RANGE_ICON_W, _RANGE_ICON_H
    pm = QPixmap(w * ss, h * ss)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(ss, ss)
    ink = QColor("#16202c")
    cy = h / 2.0
    head = 4.6                                # head length; head height = h - 1
    p.setPen(QPen(ink, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(head - 0.5, cy), QPointF(w - head + 0.5, cy))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)
    p.drawPolygon(QPolygonF([QPointF(0.0, cy), QPointF(head, 0.5),
                             QPointF(head, h - 0.5)]))
    p.drawPolygon(QPolygonF([QPointF(w, cy), QPointF(w - head, 0.5),
                             QPointF(w - head, h - 0.5)]))
    p.end()
    pm.setDevicePixelRatio(ss)
    return QIcon(pm)


class _SignComboBox(_NoScrollComboBox):
    """A combo box that shows a short text when closed (the item's UserRole + 1,
    e.g. "≥ above"), and the full item text in its open list. An item may carry
    a drawn icon (Range's two-way arrow), shown before the text both ways.

    Sized to the CURRENT short text plus the arrow, so "≥ above" is not padded
    out to the widest mode; the open list is as wide as its longest item, so no
    word there is cut."""

    SIGN_ROLE = Qt.ItemDataRole.UserRole + 1

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from PySide6.QtCore import QSize
        self.setIconSize(QSize(_RANGE_ICON_W, _RANGE_ICON_H))
        self.currentIndexChanged.connect(lambda _i: self.updateGeometry())

    def _icon_w(self) -> int:
        """Room the current item's icon takes beside its text (0 without one)."""
        return 0 if self.itemIcon(self.currentIndex()).isNull() \
            else self.iconSize().width() + 4

    def _sign(self) -> str:
        s = self.currentData(self.SIGN_ROLE)
        return str(s) if s is not None else self.currentText()

    def paintEvent(self, event):
        from PySide6.QtWidgets import QStyle, QStyleOptionComboBox, QStylePainter
        p = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.currentText = self._sign()
        p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        p.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)

    def _fit_hint(self):
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QStyle, QStyleOptionComboBox
        self.ensurePolished()
        fm = self.fontMetrics()
        text_w = max(fm.horizontalAdvance(self._sign()), 8) + self._icon_w()
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        base = super().sizeHint()
        # Frame, padding and arrow: what the style leaves around the text field
        # of a box of any width (same probe as _TrimSpinBox).
        from PySide6.QtCore import QRect
        opt.rect = QRect(0, 0, 200, base.height())
        edit = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt,
            QStyle.SubControl.SC_ComboBoxEditField, self)
        return QSize(text_w + 4 + 200 - edit.width(), base.height())

    def sizeHint(self):
        return self._fit_hint()

    def minimumSizeHint(self):
        return self._fit_hint()

    def showPopup(self):
        fm = self.view().fontMetrics()
        need = max([fm.horizontalAdvance(self.itemText(i))
                    + (0 if self.itemIcon(i).isNull()
                       else self.iconSize().width() + 4)
                    for i in range(self.count())] or [0]) + 24
        self.view().setMinimumWidth(max(need, self.width()))
        super().showPopup()


class _PvCondTable(QTableWidget):
    """The Shot Finder's conditions: one row per picked PV.

        [✓] │ PV name (full) │ [⬌ range▾] │ [-200] – [12345] J │ ✕

    The tick, then the name, then the condition, its values and the ✕ (the
    user's order, 10.11.2026; before, the name came last so a long name could
    not push the controls out of view). Every column is as wide as its widest
    cell, and the room left over goes to the PV name, so the name is never cut
    or elided and the ✕ sits at the right edge — a table wider than the panel
    scrolls sideways instead (03.11.2026: a Range condition with a long channel
    name used to break onto a second line). The table is exactly as tall as its
    rows: it never scrolls up and down itself, the panel does.

    The wheel: a vertical notch over the table is passed on to the panel behind
    it (a table with nothing to scroll must not swallow the panel's scrolling);
    a sideways notch scrolls the table. The boxes in it take the wheel only once
    clicked and while the pointer is over them (`_CellSpinBox`, `_CellSignCombo`).
    """

    COL_TICK, COL_NAME, COL_MODE, COL_VALUES, COL_REMOVE = range(5)
    _CELL_PAD = 6           # air either side of a cell's widget or text

    def __init__(self, parent=None):
        super().__init__(0, 5, parent)
        self.setHorizontalHeaderLabels(["", "PV", "Condition", "Values", ""])
        tips = ("Ticked: the search filters on this PV.\n"
                "Unticked: its value is only shown in the results and on the images.",
                "Right-click a row: rename, copy channel name, remove.",
                "How the search filters on the PV", "The band the value must be in",
                "Remove the PV")
        for c, tip in enumerate(tips):
            it = self.horizontalHeaderItem(c)
            if it is not None:
                it.setToolTip(tip)
        hh = self.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        hh.setStretchLastSection(False)
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setMinimumSectionSize(10)
        vh = self.verticalHeader()
        vh.setVisible(False)
        vh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setAlternatingRowColors(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(_TABLE_QSS + _PV_COND_TABLE_QSS)
        self._fitting = False

    # ── size ─────────────────────────────────────────────────────────────────
    def minimumSizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(60, self.height())

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(120, self.height())

    def _cell_need(self, r: int, c: int) -> int:
        w = self.cellWidget(r, c)
        if w is not None:
            # Polished first: the stylesheet's box sizes count only from then on,
            # and a tick box measured before it came out a pixel too narrow.
            w.ensurePolished()
            # The grid line is taken off the cell's room for its widget.
            return w.sizeHint().width() + (1 if self.showGrid() else 0)
        it = self.item(r, c)
        if it is None or not it.text():
            return 0
        return self.fontMetrics().horizontalAdvance(it.text()) + 2 * self._CELL_PAD + 2

    def fit(self):
        """Column widths, then the height. Run after any change that can widen a
        cell: a typed value, a new mode, a tick, a resize of the panel."""
        if self._fitting:
            return
        self._fitting = True
        try:
            hh = self.horizontalHeader()
            widths = []
            for c in range(self.columnCount()):
                need = hh.sectionSizeFromContents(c).width()
                if c in (self.COL_TICK, self.COL_REMOVE):
                    need = 0           # an empty heading claims no room
                for r in range(self.rowCount()):
                    need = max(need, self._cell_need(r, c))
                widths.append(need)
            room = self.width() - 2 * self.frameWidth()
            spare = room - sum(widths)
            if spare > 0:
                widths[self.COL_NAME] += spare      # no dead strip at the right
            for c, wd in enumerate(widths):
                if hh.sectionSize(c) != wd:
                    hh.resizeSection(c, wd)
            row_h = 22
            for r in range(self.rowCount()):
                for c in range(self.columnCount()):
                    w = self.cellWidget(r, c)
                    if w is not None:
                        row_h = max(row_h, w.sizeHint().height()
                                    + (1 if self.showGrid() else 0))
            vh = self.verticalHeader()
            for r in range(self.rowCount()):
                if vh.sectionSize(r) != row_h:
                    vh.resizeSection(r, row_h)
            h = hh.sizeHint().height() + row_h * self.rowCount() + 2 * self.frameWidth()
            if sum(widths) > room:
                h += self.horizontalScrollBar().sizeHint().height()
            if self.height() != h:
                self.setFixedHeight(h)
        finally:
            self._fitting = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.fit()

    def showEvent(self, event):
        super().showEvent(event)
        # The cells' final fonts and box sizes are known once the table is shown
        # inside its panel; measured before, the tick box came out a pixel short.
        QTimer.singleShot(0, self.fit)

    # ── wheel ────────────────────────────────────────────────────────────────
    def wheelEvent(self, event):
        d = event.angleDelta()
        sideways = abs(d.x()) > abs(d.y()) or bool(
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if sideways and self.horizontalScrollBar().maximum() > 0:
            if abs(d.x()) > abs(d.y()):
                super().wheelEvent(event)
            else:
                sb = self.horizontalScrollBar()
                sb.setValue(sb.value() - int(d.y() / 120 * sb.singleStep() * 3))
                event.accept()
            return
        # Handed on to the panel behind the table, explicitly: Qt does not pass a
        # wheel event it did not get from the system up to the parents, and the
        # wheel guard (install_wheel_guard) sends an unclicked box's notch to the
        # nearest scroll area — which is this table.
        from PySide6.QtWidgets import QAbstractScrollArea
        pane = self.parentWidget()
        while pane is not None and not isinstance(pane, QAbstractScrollArea):
            pane = pane.parentWidget()
        if pane is not None:
            QApplication.sendEvent(pane.viewport(), event)
            event.accept()
        else:
            event.ignore()


_PV_COND_TABLE_QSS = (
    "QTableWidget { font-size: 11px; }"
    # No item padding: Qt takes it off the cell widgets' room as well, and the
    # tick box came out cut in half.
    "QTableWidget::item { background: #ffffff; color: #16202c; }"
    # The holders inside the cells are see-through, so every cell is the table's
    # own white and no row comes out in the app's panel grey.
    "#pvCell { background: transparent; }")


def _wheel_arm_focus_in(box, event):
    """Shared by the table's boxes: a click or Tab arms the wheel."""
    if event.reason() in (Qt.FocusReason.MouseFocusReason,
                          Qt.FocusReason.TabFocusReason,
                          Qt.FocusReason.BacktabFocusReason,
                          Qt.FocusReason.ShortcutFocusReason):
        box._wheel_armed = True


def _wheel_disarm_focus_out(box, event):
    """Another window or the box's own list taking the focus for a moment keeps it."""
    if event.reason() not in (Qt.FocusReason.ActiveWindowFocusReason,
                              Qt.FocusReason.PopupFocusReason):
        box._wheel_armed = False


def _wheel_allowed(box) -> bool:
    return bool(getattr(box, "_wheel_armed", False)) and box.hasFocus() \
        and box.underMouse()


class _TrimSpinBox(QDoubleSpinBox):
    """A number box narrow enough that it must not waste room on trailing zeros.

    The left panel is ~275 px wide, so the target/tolerance boxes are 50-56 px.
    With three fixed decimals a tolerance of 2000 was PAINTED as "2000." and read
    like a 2 — and a ±2000 J band matched every shot of every day while the user
    believed the search was ±2 J. Trailing zeros carry no information, so they are
    the part that gets dropped; the digits that decide the search are always shown.

    The wheel is ignored for the same reason _NoScrollComboBox exists: a scroll
    over the panel must never silently retune the search.

    "0.8" and "0,8" both mean 0.8: whichever of the two the locale does not use
    as its decimal point is turned into the one it does, as it is typed. Left to
    Qt, the other mark is a thousands separator ("0,8" read as 8) or refused.

    Width follows the text, not the range: Qt sizes a spin box for its widest
    possible value (±1e9 here), which left most of the box empty for a 10 or a 15.
    The box is as wide as the value it holds (two digits at the least), and grows
    as soon as a longer one is typed — a value is never cut. It has no up/down
    arrows: they took ~16 px of every box, and a band value is typed, not stepped
    (2.11.2026, boxes were still twice as wide as "20")."""

    # The shortest text the box is sized for: two digits.
    _FIT_SAMPLE = "88"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.textChanged.connect(lambda _t: self.updateGeometry())

    def _fit_hint(self):
        from PySide6.QtCore import QRect, QSize
        from PySide6.QtWidgets import QStyle, QStyleOptionSpinBox
        self.ensurePolished()
        fm = self.fontMetrics()
        # + 2 for the cursor (as Qt's own sizeHint) + 4 for the line edit's own
        # side margins + 1 for the rounding of a fractional text width (a
        # twelve-character value came out one pixel short, 03.11.2026).
        text_w = max(fm.horizontalAdvance(self._FIT_SAMPLE),
                     fm.horizontalAdvance(self.text())) + 7
        base = super().sizeHint()
        # The frame and the up/down buttons are what the style takes from a box of
        # any width beside the text field. sizeFromContents is not used: under an
        # application stylesheet it adds a generous default padding on top.
        opt = QStyleOptionSpinBox()
        self.initStyleOption(opt)
        opt.rect = QRect(0, 0, 200, base.height())
        edit = self.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox, opt,
            QStyle.SubControl.SC_SpinBoxEditField, self)
        return QSize(text_w + 200 - edit.width(), base.height())

    def sizeHint(self):
        return self._fit_hint()

    def minimumSizeHint(self):
        return self._fit_hint()

    def _decimal_text(self, text):
        dp = str(self.locale().decimalPoint()) or "."
        other = "," if dp == "." else "."
        return text.replace(other, dp)

    def validate(self, text, pos):
        return super().validate(self._decimal_text(text), pos)

    def valueFromText(self, text):
        return super().valueFromText(self._decimal_text(text))

    def textFromValue(self, value):
        s = super().textFromValue(value)
        dp = str(self.locale().decimalPoint())
        if dp and dp in s:
            s = s.rstrip("0").rstrip(dp)
        return s or "0"

    def wheelEvent(self, event):
        event.ignore()


class _CellSpinBox(_TrimSpinBox):
    """A band box in the conditions table: the wheel steps it only after it was
    clicked (or tabbed into) and while the pointer is over it. Moving the pointer
    away keeps it selected; clicking elsewhere ends it. Otherwise the notch goes
    on to the panel behind the table."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._wheel_armed = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)   # never focus by wheel

    def focusInEvent(self, event):
        _wheel_arm_focus_in(self, event)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        _wheel_disarm_focus_out(self, event)
        super().focusOutEvent(event)

    def wheelEvent(self, event):
        if _wheel_allowed(self):
            QDoubleSpinBox.wheelEvent(self, event)
        else:
            event.ignore()


class _CellSignCombo(_SignComboBox):
    """The condition box in the conditions table, with the same wheel rule as
    `_CellSpinBox`."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._wheel_armed = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def mousePressEvent(self, event):
        self._wheel_armed = True
        super().mousePressEvent(event)

    def focusInEvent(self, event):
        _wheel_arm_focus_in(self, event)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        _wheel_disarm_focus_out(self, event)
        super().focusOutEvent(event)

    def wheelEvent(self, event):
        if _wheel_allowed(self):
            QComboBox.wheelEvent(self, event)
        else:
            event.ignore()


# ── UI HELPERS ────────────────────────────────────────────────────────────────

# House table look — the same values the Workshop's tables use (wk_t._TABLE_QSS).
# Spelled out here rather than imported: wk_t is loaded AFTER this tab, and a table
# left unstyled takes its alternate row colour from the app palette, which paints
# every second row dark red-brown.
_TABLE_QSS = (
    "QTableWidget { background: #ffffff; alternate-background-color: #f5f7fa;"
    " color: #16202c; gridline-color: #dfe4ea; font-size: 11px;"
    " selection-background-color: #cfe0f7; selection-color: #10243c; }"
    "QHeaderView::section { background: #eef1f5; color: #16202c; font-weight: 600;"
    " border: 0px; border-right: 1px solid #dfe4ea;"
    " border-bottom: 1px solid #cfd6de; padding: 4px 6px; }"
    "QTableCornerButton::section { background: #eef1f5; border: 0px; }"
    # The heading's empty stretch beyond the last column (there is one once a
    # column has been dragged narrower) is painted by the header itself.
    "QHeaderView { background: #eef1f5; }"
)

# A right-click menu with its colours stated: left to the app palette it can come
# out dark on dark under Windows dark mode.
_MENU_QSS = (
    "QMenu { background: #ffffff; color: #16202c; border: 1px solid #b9c3cf; }"
    "QMenu::item { padding: 4px 18px; }"
    "QMenu::item:selected { background: #cfe0f7; color: #10243c; }"
    "QMenu::item:disabled { color: #9aa3ad; }"
    "QMenu::separator { height: 1px; background: #dfe4ea; margin: 3px 6px; }"
)

# The Stop button beside the search's progress bar — the BusyBar's own Stop look
# (busy_bar.py), so every Stop in the program is the same dark-red-on-pale button.
_STOP_BTN_QSS = (
    "QPushButton { background: #fdecea; color: #8d1c12; border: 1px solid #d9a39d;"
    " border-radius: 3px; padding: 1px 8px; font-size: 11px; }"
    "QPushButton:hover { background: #f9d9d5; }"
    "QPushButton:disabled { background: #f6f0f0; color: #bb9a97; }"
)

# Small light buttons of a strip (Compare panel, Log tools): dark ink on light.
_SMALL_BTN_QSS = (
    "QPushButton { background: #f4f6f9; color: #16202c; border: 1px solid #b9c3cf;"
    " border-radius: 3px; padding: 2px 8px; font-size: 11px; }"
    "QPushButton:hover { background: #e4ebf4; }"
    "QPushButton:disabled { background: #ededed; color: #8d949c; }"
)


class _ResultsTable(QTableWidget):
    """A Shot Finder table whose columns fit their text — until the operator
    drags one.

    By default every column is as wide as its contents, and the last one (Folder,
    Frame time) also takes whatever width is left, or its own text's width when
    that is more — then the table scrolls sideways instead of cutting a share
    path. A column the operator drags keeps the width it was given, even when it
    cuts its text (the cut text is elided in the middle); a double-click on its
    edge in the heading gives it back to the automatic fit.

    `measure_last=False` sizes the last column from the leftover width only: the
    shot list's Frame time column is filled in row by row in the background, and
    measuring it after every row is the cost its old Stretch mode existed to avoid."""

    def __init__(self, rows: int, cols: int, parent=None, *,
                 measure_last: bool = True):
        super().__init__(rows, cols, parent)
        self._measure_last = measure_last
        self._user_sized: "set[int]" = set()
        self._auto_resizing = False
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(0)
        self._fit_timer.timeout.connect(self._fit_columns)
        m = self.model()
        m.rowsInserted.connect(self._fit_timer.start)
        m.rowsRemoved.connect(self._fit_timer.start)
        if measure_last:
            # Without measure_last only the last column's text ever changes after
            # the fill, and that column is not measured — re-measuring the others
            # over every row on each background write would be pure cost.
            m.dataChanged.connect(self._fit_timer.start)
        # Other columns, other meaning: a width dragged for column 3 of the last
        # search says nothing about column 3 of the next one.
        m.columnsInserted.connect(self._forget_user_widths)
        m.columnsRemoved.connect(self._forget_user_widths)
        hh = self.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.sectionResized.connect(self._on_section_resized)
        hh.sectionHandleDoubleClicked.connect(self._on_handle_double_clicked)
        # Right-click: Copy / Save as CSV, plus whatever the owning tab adds
        # (`menu_hook(menu, row)` — the Shot Finder puts its Compare entries there).
        self.menu_hook = None
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

    # ── export: the rows as text ─────────────────────────────────────────────
    def _header_texts(self) -> "list[str]":
        out = []
        for c in range(self.columnCount()):
            it = self.horizontalHeaderItem(c)
            out.append(it.text() if it is not None else str(c + 1))
        return out

    def _cell_text(self, r: int, c: int) -> str:
        it = self.item(r, c)
        # Stacked PV cells hold real line breaks; on one exported line they are
        # joined, or a spreadsheet would read each line as a row of its own.
        return "" if it is None else it.text().replace("\r", "").replace("\n", "; ")

    def selected_row_indexes(self) -> "list[int]":
        return sorted(set(i.row() for i in self.selectedIndexes()))

    def export_rows(self, rows: "list[int] | None" = None) -> "list[list[str]]":
        """[header, row, row, ...] of the visible columns — every row when `rows`
        is None."""
        cols = [c for c in range(self.columnCount()) if not self.isColumnHidden(c)]
        head = self._header_texts()
        out = [[head[c] for c in cols]]
        for r in (range(self.rowCount()) if rows is None else rows):
            if 0 <= r < self.rowCount():
                out.append([self._cell_text(r, c) for c in cols])
        return out

    def rows_as_tsv(self, rows: "list[int] | None" = None) -> str:
        return "\n".join("\t".join(cells) for cells in self.export_rows(rows))

    def copy_rows(self) -> str:
        """The selected rows (every row when none is) to the clipboard, tab-separated
        with the header first — pastes straight into a spreadsheet."""
        sel = self.selected_row_indexes()
        text = self.rows_as_tsv(sel or None)
        try:
            QApplication.clipboard().setText(text)
        except Exception:
            pass
        return text

    def save_csv(self, path) -> int:
        """Every row to a CSV file (UTF-8 with BOM, so Excel reads the Δ). Returns
        the number of data rows written."""
        data = self.export_rows(None)
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            csv.writer(fh).writerows(data)
        return len(data) - 1

    def _ask_save_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save as CSV", str(Path.home() / "shot_finder_results.csv"),
            "CSV files (*.csv);;All files (*)")
        if not path:
            return
        try:
            self.save_csv(path)
        except Exception as exc:
            QMessageBox.warning(self, "Save as CSV",
                                f"Could not write the file:\n{type(exc).__name__}: {exc}")

    def keyPressEvent(self, e) -> None:
        from PySide6.QtGui import QKeySequence
        if e.matches(QKeySequence.StandardKey.Copy):
            self.copy_rows()
            e.accept()
            return
        super().keyPressEvent(e)

    def build_context_menu(self, row: int) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(_MENU_QSS)
        a_copy = menu.addAction("Copy")
        a_copy.setToolTip("The selected rows (all rows when none is selected), "
                          "tab-separated with the header — Ctrl+C does the same")
        a_copy.triggered.connect(self.copy_rows)
        a_csv = menu.addAction("Save as CSV")
        a_csv.setEnabled(self.rowCount() > 0)
        a_csv.triggered.connect(self._ask_save_csv)
        if callable(self.menu_hook):
            try:
                self.menu_hook(menu, row)
            except Exception:
                pass
        return menu

    def contextMenuEvent(self, e) -> None:
        idx = self.indexAt(e.pos())
        row = idx.row() if idx.isValid() else -1
        if row >= 0 and row not in self.selected_row_indexes():
            self.selectRow(row)
        self.build_context_menu(row).exec(e.globalPos())

    def _forget_user_widths(self, *_a) -> None:
        self._user_sized.clear()
        self.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive)
        self._fit_timer.start()

    def _on_section_resized(self, idx: int, _old: int, _new: int) -> None:
        if self._auto_resizing:
            return
        # Only the operator's drag gets here: every width this class sets itself
        # is set with _auto_resizing raised.
        self._user_sized.add(idx)
        if idx != self.columnCount() - 1:
            self._fit_timer.start()          # the last column takes up the slack

    def _on_handle_double_clicked(self, idx: int) -> None:
        self._user_sized.discard(idx)
        self._fit_timer.start()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        try:
            self._fit_columns()
        except Exception:
            pass

    def _set_width(self, col: int, w: int) -> None:
        if self.columnWidth(col) == w:
            return
        self._auto_resizing = True
        try:
            self.horizontalHeader().resizeSection(col, w)
        finally:
            self._auto_resizing = False

    def _fit_columns(self) -> None:
        last = self.columnCount() - 1
        if last < 0:
            return
        hh = self.horizontalHeader()
        for c in range(last):
            if c not in self._user_sized and not self.isColumnHidden(c):
                self._set_width(c, max(self.sizeHintForColumn(c),
                                       hh.sectionSizeHint(c)))
        if last in self._user_sized:
            return
        others = sum(self.columnWidth(c) for c in range(last)
                     if not self.isColumnHidden(c))
        free = self.viewport().width() - others
        need = hh.sectionSizeHint(last)
        if self._measure_last:
            need = max(need, self.sizeHintForColumn(last))
        self._set_width(last, max(need, free))

# ── rendered frames kept in memory ───────────────────────────────────────────
#
# Stepping through the shots of a day with the slider under the day's curve has to
# be instant, and a frame costs 130–160 ms to read off the share. So every frame
# that has been rendered once is kept, and the neighbours of the picked one are
# read before they are asked for (_queue_preview_prefetch).
#
# Capped by BYTES, not by a number of frames: a rendered frame here is 0.2 MB for a
# small camera and over 10 MB for a big one in colour, so a count that is safe for
# the big ones throws the small ones away for nothing — and a count that is generous
# for the small ones is how commit ran away before.
_PREVIEW_CACHE_MB = 192


class _PreviewCache:
    """Least-recently-used store of rendered frames, capped by total bytes.

    A value is whatever the renderer produced for one frame — the picture plus the
    scale note and the Auto values that belong to it — so a frame taken from here
    says exactly what it said when it was read."""

    def __init__(self, budget_mb: int = _PREVIEW_CACHE_MB):
        self._budget = int(budget_mb) * 1024 * 1024
        self._d: OrderedDict = OrderedDict()
        self._bytes = 0
        # Six loader threads fill this and the GUI thread reads it, so the whole of
        # every operation is held: the eviction below is several steps long and half
        # of it would leave the byte count lying about what is in here.
        self._lock = threading.Lock()

    @staticmethod
    def _size_of(val) -> int:
        img = val[0] if isinstance(val, tuple) else val
        try:
            return max(1, int(img.sizeInBytes()))
        except Exception:
            return 1

    def get(self, key):
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return self._d[key]
            return None

    def put(self, key, val):
        with self._lock:
            old = self._d.pop(key, None)
            if old is not None:
                self._bytes -= self._size_of(old)
            self._d[key] = val
            self._bytes += self._size_of(val)
            while self._bytes > self._budget and len(self._d) > 1:
                _k, dropped = self._d.popitem(last=False)
                self._bytes -= self._size_of(dropped)

    def clear(self):
        with self._lock:
            self._d.clear()
            self._bytes = 0


class _PreviewTask(QRunnable):
    """One frame's worth of reading and rendering, on the loader pool.

    The generation is checked HERE, when the task finally starts, and not when it
    was queued: a drag of the slider flies past shots nobody will ever look at, and
    the share must not be read for a single one of them."""

    def __init__(self, owner, fn, gen: int):
        super().__init__()
        self._owner = owner
        self._fn = fn
        self._gen = gen

    def run(self):
        try:
            if self._gen != self._owner._preview_gen:
                return
            self._fn()
        except RuntimeError:
            pass          # the tab was destroyed while this was queued


def _hsep() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setFrameShadow(QFrame.Shadow.Sunken)
    f.setStyleSheet("color: #ccc; margin: 2px 0;")
    return f


def _group_label(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(
        "font-size: 10px; color: #777; font-weight: 700; "
        "letter-spacing: 1px; padding-top: 2px;"
    )
    return lbl


# Panel group boxes: the Image Slider's own CollapsibleSection, so a group here has
# the same coloured header, the same click-to-fold behaviour and the same pale wash
# of the header colour behind its controls as the groups in the Slider and Workshop.
_SECTION_ACCENTS = {
    "time":    "#2f6fd0",   # blue
    "pv":      "#1a9e9e",   # teal
    "cameras": "#2e9e5b",   # green
    "search":  "#c0392b",   # red
    "display": "#7a4fc0",   # purple
    "log":     "#5a5f8f",   # slate
}


def _section_cls():
    return _get_slider_module().CollapsibleSection


# ── RESULT DATA ───────────────────────────────────────────────────────────────

class _DayResult:
    # status of one day in the results table:
    #   "ok"       — a shot AND a usable picture were found
    #   "no_data"  — the archiver gave nothing to search (outage, or no samples)
    #   "no_image" — a shot was found but no picture goes with it
    #   "data"     — Load data: the numbers are in, the pictures were NOT asked for.
    #                Nothing failed, so it is never drawn like a failure; pressing
    #                Load images fills these same days in without reading the
    #                archiver again.
    #   "skipped"  — Load images: nothing on this day fell inside the tolerance, so
    #                no frame was looked for. Nothing failed here either — there was
    #                simply no shot worth a picture, and walking the share for the
    #                closest shot instead is the slowest thing this tab can do.
    # Every searched day produces one of these, so a day can never quietly vanish from
    # the table; only "ok" days can be previewed, saved or sent to the Slider.
    def __init__(self, day: date, best_row: "dict | None", col: str,
                 actual, diff, target_csv: float, hour_folder,
                 rows_in_tol: "list | None" = None,
                 per_col: "dict | None" = None,
                 search_cols: "list | None" = None,
                 extra_cols: "list | None" = None,
                 criteria_csv: "list | None" = None,
                 cam: "str | None" = None,
                 col_meta: "dict | None" = None,
                 img_path=None,
                 status: str = "ok",
                 reason: str = ""):
        self.day          = day
        self.best_row     = best_row if best_row is not None else {}
        self.status       = status
        self.reason       = reason
        self.col          = col
        self.actual       = actual
        self.diff         = diff
        self.target_csv   = target_csv
        self.hour_folder  = hour_folder
        self.rows_in_tol  = rows_in_tol or []
        self.per_col      = per_col or {}
        # Search-time state, persisted so later UI (double-click dialog, save,
        # open-in-slider) reflects what was actually searched — not whatever
        # the left panel happens to show now.
        self.search_cols  = search_cols or [col]
        self.extra_cols   = extra_cols or []
        self.criteria_csv = criteria_csv or []
        self.cam          = cam
        self.col_meta     = col_meta or {}
        self.img_path     = img_path   # matched image file (resolved in worker)
        # Prefer exact UTC ns from API rows; fall back to Prague-naive datetime
        if self.best_row.get("_ns") is not None:
            self.ts_ns = int(self.best_row["_ns"])
        else:
            dt_obj: datetime = self.best_row.get("_dt")
            if dt_obj is not None and PRAGUE is not None:
                ts_aware = dt_obj.replace(tzinfo=PRAGUE)
                self.ts_ns = int(ts_aware.timestamp() * 1_000_000_000)
            else:
                self.ts_ns = None


class _PreviewWidget(QWidget):
    """Zobrazuje obrázek vycentrovaný bez černých pásů."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pm: QPixmap | None = None
        # What stands here when there is no picture. It is not always a failure —
        # after Load data there is deliberately none — so the widget is told what
        # to say instead of guessing.
        self._placeholder = "No preview"
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), QColor(26, 26, 26))
        self.setPalette(p)

    def set_pixmap(self, pm):
        self._pm = pm
        self.update()

    def set_placeholder(self, text: str):
        """What to write when there is no picture. Empty = the standard line."""
        self._placeholder = text or "No preview"
        if self._pm is None or self._pm.isNull():
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(243, 243, 243))
        if self._pm is None or self._pm.isNull():
            # Dark ink on the light ground: the old pale grey on #f3f3f3 was barely
            # there, and this line is the only thing in the pane to read.
            p.setPen(QColor(85, 85, 85))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)
            p.end()
            return
        scaled = self._pm.scaled(
            self.width(), self.height(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        p.drawPixmap(x, y, scaled)
        p.end()


# ── ➤ WORKSHOP FROM THE DAY ROWS: WHICH DAYS, WHICH SHOTS ────────────────────
# Asked for on 02.11.2026: a day row used to send only its one matched image, with
# no way to get the rest of that day's shots across. The window says every choice
# with its count, the way the Image Finder's Save window does.

# The Image Finder's Save-window ring (if_t._RADIO_STYLE), with both states the same
# 24 px outer box, so the label does not jump sideways when the ring is picked.
# ── captions, compare, disk cache, background send / save ────────────────────

def _energy_text_for(dr, row: dict, row_ns, short_of) -> str:
    """Multi-PV caption of one shot: the searched PVs, then the 'also show' ones.

    Plain data only (`short_of(col)` gives a PV's short name), so a worker thread can
    build it — the value look-up never touches the network (allow_network=False)."""
    search_cols = list(dr.search_cols)
    extra_cols = [c for c in dr.extra_cols if c not in search_cols]
    parts = []
    for sc in search_cols + extra_cols:
        raw, state = row.get(sc, ""), "ok"
        if not raw and row_ns is not None:
            raw, state = _lookup_col_value(dr.per_col, dr.col_meta, sc, row_ns,
                                           tol_s=EXTRA_COL_MATCH_TOL_S,
                                           allow_network=False)
        parts.append(f"{short_of(sc)}: {_format_value_state(sc, raw, state)}")
    return "  |  ".join(parts)


def _pin_value(pin: dict, col: str) -> "tuple[str, str]":
    """(raw, state) of `col` at a pinned shot — the row itself first, then the
    nearest sample of that day (memory only, never the network)."""
    dr, row = pin["dr"], pin["row"]
    raw = row.get(col, "")
    if raw:
        return raw, "ok"
    ns = row.get("_ns")
    if ns is None:
        return "", "not_found"
    return _lookup_col_value(dr.per_col, dr.col_meta, col, int(ns),
                             tol_s=EXTRA_COL_MATCH_TOL_S, allow_network=False)


def _pin_number(col: str, raw: str, state: str) -> "float | None":
    if state != "ok" or raw in ("", None):
        return None
    try:
        return _quantize_col(col, float(raw))
    except (TypeError, ValueError):
        return None


def _format_signed_diff(col: str, d_csv: float) -> str:
    """A signed difference in the column's own units: +0.5600 J, −1.20 mJ."""
    sign = "+" if d_csv > 0 else ("−" if d_csv < 0 else "±")
    return sign + _format_diff(col, abs(d_csv))


def _pin_title(pin: dict) -> str:
    """Two-line column heading of a pinned shot: when, and which camera."""
    dt = _shot_dt(pin["row"])
    when = dt.strftime("%Y-%m-%d %H:%M:%S") if dt is not None else str(pin["dr"].day)
    cam = pin.get("cam")
    return when + ("\n" + _clean_cam_for_filename(cam) if cam else "")


def _compare_cols(pins: list) -> "list[str]":
    """Every PV any pinned shot was searched or shown with, first pin's order first."""
    out: "list[str]" = []
    for p in pins:
        dr = p["dr"]
        for c in list(dr.search_cols) + list(dr.extra_cols):
            if c and c not in out:
                out.append(c)
    return out


def compare_table(pins: list, short_of=None) -> "tuple[list, list, dict]":
    """The Compare panel's content, as plain data.

    Returns (headers, rows, deltas):
      headers — "PV", then per pinned shot its title; every shot after the first is
                followed by a "Δ to 1" column;
      rows    — [PV name, value 1, value 2, Δ 2, value 3, Δ 3, ...] per PV;
      deltas  — {col: [None, Δ2, Δ3, ...]} in the column's archive units (None where
                either value is missing) — what the Δ cells are printed from."""
    short_of = short_of or (lambda c: c)
    cols = _compare_cols(pins)
    headers = ["PV"]
    for i, p in enumerate(pins):
        headers.append(_pin_title(p))
        if i > 0:
            headers.append(f"Δ {i + 1} − 1")
    rows: list = []
    deltas: dict = {}
    for col in cols:
        vals = [_pin_value(p, col) for p in pins]
        nums = [_pin_number(col, raw, st) for raw, st in vals]
        line = [short_of(col)]
        dl: list = []
        for i, (raw, st) in enumerate(vals):
            line.append(_format_value_state(col, raw, st))
            if i == 0:
                dl.append(None)
                continue
            if nums[0] is None or nums[i] is None:
                dl.append(None)
                line.append("—")
            else:
                d = nums[i] - nums[0]
                dl.append(d)
                line.append(_format_signed_diff(col, d))
        rows.append(line)
        deltas[col] = dl
    return headers, rows, deltas


# Archiver results on disk. A search over past days reads the same numbers every
# time it is repeated — after a restart as well — so the payload of a run whose
# window lies entirely in the past is kept per run key. Today is never kept: its
# samples are still arriving.
def _sf_state_dir() -> Path:
    """Where this tab keeps its state file and its archiver cache.

    APPDATA/ELI_ImageTools normally. SF_STATE_DIR overrides it, and an offscreen
    run (the test harnesses — the program itself never runs offscreen) gets a
    folder of its own under TEMP, so a test that picks cameras or runs a search
    can never rewrite the operator's remembered cameras, window or cache."""
    env = os.environ.get("SF_STATE_DIR")
    if env:
        return Path(env)
    if _OFFSCREEN_RUN:
        global _OFFSCREEN_STATE_DIR
        if _OFFSCREEN_STATE_DIR is None:
            _OFFSCREEN_STATE_DIR = tempfile.mkdtemp(prefix="sf_offscreen_state_")
            # Made by this process, removed by it at exit — nothing else is.
            atexit.register(shutil.rmtree, _OFFSCREEN_STATE_DIR, True)
        return Path(_OFFSCREEN_STATE_DIR)
    return Path(os.environ.get("APPDATA", Path.home())) / "ELI_ImageTools"


_OFFSCREEN_RUN = os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen"
_OFFSCREEN_STATE_DIR = None
_PV_DISK_CACHE_DIR = _sf_state_dir() / "shotfinder_pv_cache"
# The disk cache is off in an offscreen run unless a state folder was named: the
# search tests count archiver reads, and a day answered from an earlier test's file
# would read as a read that never happened. The cache's own tests switch it on.
_PV_DISK_CACHE_ON = (not _OFFSCREEN_RUN) or bool(os.environ.get("SF_STATE_DIR"))
_PV_DISK_CACHE_MB = 256
_PV_DISK_CACHE_VERSION = 1
# The window must have ended this long ago (plus the extra-column margin the
# archiver is read with) before its numbers count as final.
_PV_DISK_PAST_GRACE_NS = 10 * 60 * 1_000_000_000
_PV_DISK_SUFFIX = ".sfpv"


def _run_key_in_past(run_key, now_ns: "int | None" = None) -> bool:
    """Does every day-window of this run key end in the past (with margin)?"""
    try:
        ends = [int(e) for (_o, _s, e) in run_key[0]]
    except Exception:
        return False
    if not ends:
        return False
    if now_ns is None:
        now_ns = time.time_ns()
    margin = int(EXTRA_COL_MATCH_TOL_S * 2 * 1_000_000_000) + _PV_DISK_PAST_GRACE_NS
    return max(ends) + margin < now_ns


class PvDiskCache:
    """Shot Finder archiver payloads on disk, one file per run key.

    Only files this class wrote (`*.sfpv` in its own folder) are ever read, evicted
    or cleared. Eviction is oldest first by last use (a hit refreshes the time), down
    to the size cap; the newest file is always kept."""

    def __init__(self, folder: "Path | None" = None, cap_mb: float = _PV_DISK_CACHE_MB,
                 enabled: "bool | None" = None):
        self.folder = Path(folder) if folder is not None else _PV_DISK_CACHE_DIR
        self.cap_bytes = int(cap_mb * 1024 * 1024)
        # A folder named on purpose is always on; the default one follows
        # _PV_DISK_CACHE_ON (off in an offscreen test run).
        self.enabled = (enabled if enabled is not None
                        else (folder is not None or _PV_DISK_CACHE_ON))
        self._lock = threading.Lock()

    @staticmethod
    def _key_text(run_key) -> str:
        return repr((_PV_DISK_CACHE_VERSION, run_key))

    def path_for(self, run_key) -> Path:
        import hashlib
        h = hashlib.sha1(self._key_text(run_key).encode("utf-8")).hexdigest()
        return self.folder / (h + _PV_DISK_SUFFIX)

    def has(self, run_key) -> bool:
        if not self.enabled:
            return False
        try:
            return self.path_for(run_key).is_file()
        except Exception:
            return False

    def load(self, run_key) -> "dict | None":
        import pickle
        if not self.enabled:
            return None
        p = self.path_for(run_key)
        try:
            with open(p, "rb") as fh:
                data = pickle.load(fh)
        except Exception:
            return None
        if not isinstance(data, dict) or data.get("key") != self._key_text(run_key):
            return None
        try:
            os.utime(p, None)              # last use — what eviction goes by
        except Exception:
            pass
        payload = data.get("payload")
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def final_days(payload: dict) -> dict:
        """The days worth keeping: every PV of the day answered (ok or empty). A day
        with an archiver error or stale samples would freeze that failure."""
        out = {}
        for day, pl in (payload or {}).items():
            meta = (pl or {}).get("col_meta") or {}
            if all((m or {}).get("status") in ("ok", "empty") for m in meta.values()):
                out[day] = pl
        return out

    def save(self, run_key, payload: dict) -> bool:
        import pickle
        if not self.enabled:
            return False
        keep = self.final_days(payload)
        if not keep:
            return False
        p = self.path_for(run_key)
        tmp = p.with_suffix(p.suffix + ".tmp")
        with self._lock:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                with open(tmp, "wb") as fh:
                    pickle.dump({"key": self._key_text(run_key), "payload": keep},
                                fh, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, p)
            except Exception:
                try:
                    if tmp.exists():
                        tmp.unlink()
                except Exception:
                    pass
                return False
            self._evict_locked(keep_path=p)
        return True

    def _files(self) -> "list[tuple[float, int, Path]]":
        out = []
        try:
            for e in os.scandir(self.folder):
                if e.is_file() and e.name.endswith(_PV_DISK_SUFFIX):
                    st = e.stat()
                    out.append((st.st_mtime, st.st_size, Path(e.path)))
        except Exception:
            pass
        out.sort(key=lambda t: t[0])
        return out

    def size_bytes(self) -> int:
        return sum(s for _m, s, _p in self._files())

    def _evict_locked(self, keep_path: "Path | None" = None) -> int:
        files = self._files()
        total = sum(s for _m, s, _p in files)
        gone = 0
        for _m, size, path in files:
            if total <= self.cap_bytes:
                break
            if keep_path is not None and path == keep_path:
                continue
            try:
                path.unlink()
                total -= size
                gone += 1
            except Exception:
                pass
        return gone

    def evict(self) -> int:
        with self._lock:
            return self._evict_locked()

    def clear(self) -> int:
        """Remove every cache file this class wrote; returns how many."""
        n = 0
        with self._lock:
            for _m, _s, path in self._files():
                try:
                    path.unlink()
                    n += 1
                except Exception:
                    pass
        return n


def _render_annotated_png(img: Path, dst: Path, energy_text: str, bc: tuple,
                          grad_name: str) -> str:
    """One saved image: the frame on the screen's scale and palette, with the PV
    caption in a white bar under it. Plain data in, a file out — runs on a worker.

    Returns "rendered", or "copied" when the frame could not be decoded and the
    original file was copied instead. Raises on a failed write."""
    from PIL import Image as _PilImg, ImageDraw as _PilDraw, ImageFont as _PilFont
    import numpy as _np
    try:
        _pil_raw = _PilImg.open(str(img))
        if _pil_raw.mode in ("I", "I;16"):
            _arr_f = _np.array(_pil_raw, dtype=_np.float32)
        else:
            _arr_f = _np.array(_pil_raw.convert("L"), dtype=_np.float32)
        _s_auto, _s_gam, _s_con, _s_off = bc
        arr = _render_u8(_arr_f, _s_auto,
                         _full_scale_for_mode(_pil_raw.mode, img, _pil_raw.info),
                         _s_gam, _s_con, _s_off)
    except Exception:
        shutil.copy2(img, dst)
        return "copied"
    try:
        _is_mod = _sys.modules.get("image_slider")
        if _is_mod and hasattr(_is_mod, "GRADIENTS"):
            lut = _is_mod.GRADIENTS.get(grad_name)
        else:
            lut = SF_GRADIENTS.get(grad_name)
    except Exception:
        lut = SF_GRADIENTS.get(grad_name, None)
    if lut is not None:
        pil_img = _PilImg.fromarray(_lut_pixels_sf(lut, arr, grad_name), mode="RGB")
    else:
        pil_img = _PilImg.fromarray(arr).convert("RGB")

    # The caption bar — as many lines as the text needs at the largest font that fits.
    _tmp_draw = _PilDraw.Draw(_PilImg.new("RGB", (1, 1)))
    parts = energy_text.split("  |  ")
    chosen = None
    lines = [energy_text]
    for fsize in range(20, 7, -1):
        font = None
        for fname in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf",
                      "C:/Windows/Fonts/calibri.ttf", "DejaVuSans.ttf"):
            try:
                font = _PilFont.truetype(fname, fsize)
                break
            except Exception:
                continue
        if font is None:
            font = _PilFont.load_default()
        try:
            bb = _tmp_draw.textbbox((0, 0), energy_text, font=font)
            if (bb[2] - bb[0]) <= pil_img.width - 20:
                chosen, lines = font, [energy_text]
                break
        except Exception:
            pass
        fitted = False
        for n_lines in range(2, len(parts) + 1):
            chunk = max(1, len(parts) // n_lines)
            cand = ["  |  ".join(parts[i:i + chunk]) for i in range(0, len(parts), chunk)]
            try:
                max_w = max(_tmp_draw.textbbox((0, 0), ln, font=font)[2]
                            - _tmp_draw.textbbox((0, 0), ln, font=font)[0] for ln in cand)
            except Exception:
                max_w = pil_img.width
            if max_w <= pil_img.width - 20:
                chosen, lines, fitted = font, cand, True
                break
        if fitted:
            break
    if chosen is None:
        try:
            chosen = _PilFont.truetype("C:/Windows/Fonts/arial.ttf", 8)
        except Exception:
            chosen = _PilFont.load_default()
    try:
        bb = _tmp_draw.textbbox((0, 0), "Ag", font=chosen)
        line_h = bb[3] - bb[1]
    except Exception:
        line_h = 14
    pad = 8
    bar_h = max(30, line_h * len(lines) + pad * (len(lines) + 1))
    bar = _PilImg.new("RGB", (pil_img.width, bar_h), (255, 255, 255))
    draw = _PilDraw.Draw(bar)
    y = (bar_h - (line_h * len(lines) + pad * (len(lines) - 1))) // 2
    for ln in lines:
        try:
            bb = draw.textbbox((0, 0), ln, font=chosen)
            tw = bb[2] - bb[0]
        except Exception:
            tw = 0
        draw.text((max(8, (pil_img.width - tw) // 2), y), ln, fill=(0, 0, 0), font=chosen)
        y += line_h + pad
    combined = _PilImg.new("RGB", (pil_img.width, pil_img.height + bar_h))
    combined.paste(pil_img, (0, 0))
    combined.paste(bar, (0, pil_img.height))
    combined.save(dst)
    try:
        _get_slider_module()._copy_metadata_into_png(img, dst, save_txt=False)
    except Exception:
        pass
    return "rendered"


def _save_file_name(dr, cam_fallback, short_of=None) -> str:
    """camera_YYYY-MM-DD_HH-MM-SS-mmm_PV_value.png — the name Save images gives."""
    val_str = (_format_value(dr.col, dr.best_row.get(dr.col, ""))
               .replace(" ", "").replace("/", "-"))
    short = PV_COLUMNS.get(dr.col, dr.col).split(" [")[0]
    cam_label = _clean_cam_for_filename(dr.cam or cam_fallback or "")
    ns = dr.best_row.get("_ns")
    if ns is not None and PRAGUE is not None:
        dt_pr = datetime.fromtimestamp(ns // 1_000_000_000, tz=PRAGUE)
        stamp = dt_pr.strftime("%Y-%m-%d_%H-%M-%S-") + f"{(ns % 1_000_000_000) // 1_000_000:03d}"
    else:
        dt_obj = dr.best_row.get("_dt")
        stamp = (dt_obj.strftime("%Y-%m-%d_%H-%M-%S-000") if dt_obj is not None
                 else str(dr.day))
    return f"{cam_label}_{stamp}_{short}_{val_str}.png"


def _slider_copy_job(plan: list, temp_path: Path, hour_caches: dict, find_fn,
                     short_of, state: dict, progress, cancelled) -> dict:
    """Open in Slider, the slow half, on a worker: the frame of every planned shot
    looked up on the share, then copied into the send's own temp folder with its
    caption. Fills `state` as it goes, so a Stop keeps every image already copied.

    plan: (day result, camera, shot row, known) — known is what the open day's shot
    list already answered: a path, "" for "no frame", None for "not asked".
    find_fn(dr, cam, dt, ns, hour_cache) -> Path | None looks one frame up (the tab's
    _find_image_for_shot: a share walk through its folder cache, no widget)."""
    state.setdefault("copied", 0)
    state.setdefault("missing", 0)
    state.setdefault("energy_map", {})
    state.setdefault("logs", [])
    state.setdefault("cam", None)
    n = len(plan)
    total = 2 * max(1, n)
    found: list = [None] * n
    done = [0]
    lock = threading.Lock()

    def _one(k):
        if cancelled():
            return
        dr, cam, row, known = plan[k]
        img = None
        try:
            if known:
                img = Path(known)
            elif known is None:
                if row is dr.best_row and dr.img_path is not None:
                    img = Path(dr.img_path)
                else:
                    dt_obj = _shot_dt(row)
                    if dt_obj is not None and cam:
                        img = find_fn(dr, cam, dt_obj, row.get("_ns"),
                                      hour_caches.setdefault((dr.day, cam), {}))
        except Exception as exc:
            state["logs"].append(f"{dr.day}: frame look-up failed — {exc}")
            img = None
        found[k] = img
        with lock:
            done[0] += 1
            progress(done[0], total, f"finding {done[0]} / {n}")

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(_one, range(n)))
    seen: set = set()
    for k, (dr, cam, row, _kn) in enumerate(plan):
        if cancelled():
            break
        src = found[k]
        if src is None:
            state["missing"] += 1
            continue
        if str(src) in seen:
            continue                      # two shots resolved to the same frame
        seen.add(str(src))
        try:
            dst = temp_path / src.name
            if dst.exists():
                dst = temp_path / f"{src.stem}_{state['copied']}{src.suffix}"
            shutil.copy2(src, dst)
            state["energy_map"][dst.name] = _energy_text_for(
                dr, row, row.get("_ns"), short_of)
            state["copied"] += 1
            if state["cam"] is None and (dr.cam or cam):
                state["cam"] = dr.cam or cam
        except Exception as exc:
            state["logs"].append(f"Copy error {src.name}: {exc}")
        progress(n + k + 1, total, f"copying {k + 1} / {n}")
    return state


def _save_images_job(plan: list, out_path: Path, bc: tuple, grad_name: str,
                     find_fn, state: dict, progress, cancelled) -> dict:
    """Save images, on a worker: each planned day's frame rendered as on screen with
    its caption. `state` holds what is written so far, so a Stop keeps it.

    plan item: dict(dr, day, cam, img, dt, ns, day_dir, name, energy); find_fn as in
    _slider_copy_job, for a day whose frame the search did not resolve."""
    state.setdefault("written", [])
    state.setdefault("copied", 0)
    state.setdefault("errors", 0)
    state.setdefault("logs", [])
    n = len(plan)
    for k, it in enumerate(plan):
        if cancelled():
            break
        day = it["day"]
        img = it.get("img")
        try:
            if img is None:
                if it.get("day_dir") is None or not it.get("cam"):
                    state["logs"].append(f"{day}: no hour folder or camera, skipping")
                    state["errors"] += 1
                    continue
                img = find_fn(it["dr"], it["cam"], it["dt"], it.get("ns"), {})
            if img is None:
                state["logs"].append(f"{day}: no image near {it['dt']:%H:%M:%S}")
                state["errors"] += 1
                continue
            dst = Path(out_path) / it["name"]
            _render_annotated_png(Path(img), dst, it["energy"], bc, grad_name)
            state["written"].append(dst)
            state["copied"] += 1
            state["logs"].append(f"{day}: saved {dst.name}")
        except Exception as exc:
            state["logs"].append(f"{day}: copy error {exc}")
            state["errors"] += 1
        finally:
            progress(k + 1, n, f"{k + 1} / {n}")
    return state


_RADIO_STYLE = """
QRadioButton { spacing: 6px; padding: 3px 4px; font-weight: 600; color: #111; }
QRadioButton::indicator { width: 20px; height: 20px; border: 2px solid #4a4a4a;
    border-radius: 12px; background: #ffffff; }
QRadioButton::indicator:hover { border: 2px solid #2d7dff; background: #f4f8ff; }
QRadioButton::indicator:checked { width: 14px; height: 14px;
    border: 5px solid #2d7dff; background: #ffffff; border-radius: 12px; }
QRadioButton:disabled { color: #8a8a8a; }
QRadioButton::indicator:disabled { border: 2px solid #c0c0c0; background: #e9e9e9; }
"""

# Send / Cancel: dark ink on light grey, every state spelled out.
_DIALOG_BTN_QSS = (
    "QPushButton { padding: 4px 16px; background: #e8e8e8; color: #111111; "
    "border: 1px solid #9a9a9a; border-radius: 3px; }"
    "QPushButton:hover:!disabled { background: #d8e8ff; border: 1px solid #2d7dff; }"
    "QPushButton:pressed:!disabled { background: #c3dbff; }"
    "QPushButton:default { border: 2px solid #2d7dff; }"
    "QPushButton:disabled { background: #ededed; color: #8d8d8d; "
    "border: 1px solid #d4d4d4; }")


def _shot_dt(row: dict):
    """The Prague time of a shot row — read off its ns when the row carries none."""
    dt = row.get("_dt")
    if dt is None and row.get("_ns") is not None:
        try:
            dt = datetime.fromtimestamp(int(row["_ns"]) / 1e9, PRAGUE)
        except Exception:
            dt = None
    return dt


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _row_ns(row: dict) -> "int | None":
    """Epoch ns of a shot row (its own `_ns`, else its Prague time)."""
    try:
        return _ts_ns_target(row.get("_dt"), row.get("_ns"))
    except Exception:
        return None


def _thin_rows(rows: list, take, col: str, target: float) -> list:
    """Which of `rows` (one range, time order) are taken:
    ("all", _) every one · ("best", _) the one closest to the target ·
    ("spread", n) n spread evenly — the shot nearest the middle of each of n equal
    parts · ("every", n) every nth, starting with the first."""
    if not rows:
        return []
    kind, n = (tuple(take) + (0,))[:2] if take else ("all", 0)
    if kind == "best":
        def _d(r):
            try:
                return abs(_quantize_col(col, float(r.get(col, ""))) - float(target))
            except (TypeError, ValueError):
                return float("inf")
        return [min(rows, key=_d)]
    if kind == "spread":
        n = max(1, int(n or 1))
        if n >= len(rows):
            return list(rows)
        L = len(rows)
        picked = sorted({min(L - 1, int((k + 0.5) * L / n)) for k in range(n)})
        return [rows[i] for i in picked]
    if kind == "every":
        return list(rows[::max(1, int(n or 1))])
    return list(rows)


class _WorkshopDaysWindow(QDialog):
    """➤ Workshop acting on the day rows: which days, and the best shot of each
    or every shot that met the conditions. Each choice carries its count."""

    def __init__(self, selected: list, every: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Send to Workshop")
        # Both colours stated: the PC runs Windows dark mode, and a dialog left to
        # the theme comes up dark with #111 text on it.
        self.setStyleSheet("QDialog { background:#f3f3f3; color:#111111; }"
                           "QLabel { background:transparent; color:#111111; }")
        self._sets = {"sel": list(selected), "all": list(every)}
        lay = QVBoxLayout(self)
        lay.setSpacing(4)

        def section(text):
            lbl = QLabel(text.upper())
            lbl.setStyleSheet("font-size:10px;color:#444;font-weight:700;"
                              "letter-spacing:1px;margin-top:6px;")
            lay.addWidget(lbl)

        section("Days")
        self._day_grp = QButtonGroup(self)
        self._day_btns = {}
        for key in ("sel", "all"):
            b = QRadioButton()
            b.setStyleSheet(_RADIO_STYLE)
            self._day_grp.addButton(b)
            self._day_btns[key] = b
            lay.addWidget(b)
        self._day_btns["sel"].setEnabled(bool(selected))
        self._day_btns["sel" if selected else "all"].setChecked(True)

        section("Images")
        self._what_grp = QButtonGroup(self)
        self._what_btns = {}
        for key in ("best", "every"):
            b = QRadioButton()
            b.setStyleSheet(_RADIO_STYLE)
            self._what_grp.addButton(b)
            self._what_btns[key] = b
            lay.addWidget(b)
        self._what_btns["best"].setChecked(True)

        self._sum_lbl = QLabel("")
        self._sum_lbl.setStyleSheet("color:#111111;font-weight:700;margin-top:8px;")
        lay.addWidget(self._sum_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self._btn_send = QPushButton("Send")
        self._btn_send.setDefault(True)
        self._btn_send.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        for b in (self._btn_send, cancel):
            b.setStyleSheet(_DIALOG_BTN_QSS)
        btns.addWidget(self._btn_send)
        btns.addWidget(cancel)
        lay.addLayout(btns)

        for b in list(self._day_btns.values()) + list(self._what_btns.values()):
            b.toggled.connect(self._sync)
        self._sync()

    @staticmethod
    def _best_n(days) -> int:
        return sum(1 for dr in days if dr.status == "ok" and dr.img_path is not None)

    @staticmethod
    def _every_n(days) -> int:
        return sum(len(dr.rows_in_tol) for dr in days)

    def result_options(self) -> dict:
        days = next((k for k, b in self._day_btns.items() if b.isChecked()), "all")
        what = next((k for k, b in self._what_btns.items() if b.isChecked()), "best")
        return {"days": days, "what": what}

    def _sync(self, *_):
        o = self.result_options()
        sel, every = self._sets["sel"], self._sets["all"]
        self._day_btns["sel"].setText(
            f"Selected day rows\n{_plural(len(sel), 'day')}")
        self._day_btns["all"].setText(
            f"Every day in this tab\n{_plural(len(every), 'day')}")
        days = self._sets[o["days"]]
        n_best, n_every = self._best_n(days), self._every_n(days)
        self._what_btns["best"].setText(
            f"Best shot of each day\n{_plural(n_best, 'image')} — the matched shot, "
            f"one per day")
        self._what_btns["every"].setText(
            f"Every shot in range\n{_plural(n_every, 'shot')} — all shots of those "
            f"days that met the conditions")
        self._what_btns["best"].setEnabled(n_best > 0)
        self._what_btns["every"].setEnabled(n_every > 0)
        other = "every" if o["what"] == "best" else "best"
        if (not self._what_btns[o["what"]].isEnabled()
                and self._what_btns[other].isEnabled()):
            self._what_btns[other].setChecked(True)     # toggled runs this again
            return
        n = n_best if o["what"] == "best" else n_every
        self._sum_lbl.setText(f"{_plural(n, 'image')} to the Workshop")
        self._btn_send.setEnabled(n > 0)


# ── SAVE WINDOW ───────────────────────────────────────────────────────────────
# 💾 Save images opens this (22.12.2026, user: "Save with choices like the Image
# Finder — but a day can hold 1360 images"). Which images (each range's share, or
# the day rows' best / every shot), the original files or drawn as on screen, how
# they are split into files and the format — with a preview of each file drawn by
# the very composer that writes it: the Image Finder's _save_compose / _save_write
# / _gif_compose, handed a snapshot whose `render` draws a shot the way this tab's
# preview does (palette, Con / Bri / Gam, the camera's rotation).

_SHOT_SAVE_WARN = 500          # images: past this the window says what it costs
_SHOT_SHEET_WARN = 200         # images on one sheet: past this the window says so
_SHOT_GIF_MAX = 150            # images in one GIF (every frame is held in memory)
_SHOT_GIF_W = 640              # widest a GIF's picture is drawn
_SHOT_GIF_PREVIEW_MAX = 60     # images the preview plays of a longer GIF
_SHOT_SECS_PER_IMAGE = 0.2     # one frame read off the share and drawn, roughly


def _shot_lut(grad_name: str):
    """The colour table of a palette name (the Slider's own, when it is loaded)."""
    try:
        mod = _sys.modules.get("image_slider")
        if mod is not None and hasattr(mod, "GRADIENTS"):
            return mod.GRADIENTS.get(grad_name)
    except Exception:
        pass
    return SF_GRADIENTS.get(grad_name)


def _shot_frame_qimage(img_path, grad_name: str, bc: tuple, rotate=None,
                       max_w: int = 0):
    """One frame drawn as the preview draws it — palette and Con / Bri / Gam (`bc`
    as _bc_args gives it), then `rotate(img)` — at most `max_w` px wide (0 = its
    own width). Worker-safe: plain data in, a QImage owning its pixels out."""
    from PIL import Image as _PilImg
    import numpy as _np
    from PySide6.QtGui import QImage
    with _PilImg.open(str(img_path)) as pil:
        if pil.mode in ("I", "I;16"):
            arr_f = _np.array(pil, dtype=_np.float32)
        else:
            arr_f = _np.array(pil.convert("L"), dtype=_np.float32)
        info, mode = dict(pil.info), pil.mode
    auto, gam, con, off = bc
    arr = _np.ascontiguousarray(_render_u8(
        arr_f, auto, _full_scale_for_mode(mode, Path(img_path), info), gam, con, off))
    h, w = arr.shape[0], arr.shape[1]
    lut = _shot_lut(grad_name)
    if lut is not None:
        rgb = _np.ascontiguousarray(_lut_pixels_sf(lut, arr, grad_name))
        img = QImage(rgb.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888).copy()
    else:
        img = QImage(arr.tobytes(), w, h, w, QImage.Format.Format_Grayscale8).copy()
    if rotate is not None:
        img = rotate(img)
    if max_w and img.width() > max_w:
        img = img.scaledToWidth(int(max_w), Qt.TransformationMode.SmoothTransformation)
    return img


class _ShotSaveSignals(QObject):
    ready = Signal(int, object, str)     # (generation, QImage | [QImage] | None, note)
    copied = Signal(int, object)         # (generation, QImage | None)
    step = Signal(int, str)              # (generation, "Drawing the preview… 10 / 80")


class _ShotSaveWindow(QDialog):
    """💾 Save images of the Shot Finder — see the block comment above.

    planner(opts, count_only) gives the frames (or only their number) for an
    Images choice; snap_for(cap, tick, stop) the composer's snapshot, its frames
    drawn at most `cap` px wide. `fm` is the Image Finder module, `last` the
    choices of the last Save (memo())."""

    _PREV_W, _PREV_H = 560, 420

    def __init__(self, shot: bool, planner, snap_for, n_ranges: int,
                 n_sel_days: int, n_all_days: int, fm, last: dict, parent=None):
        super().__init__(parent)
        from PySide6.QtGui import QFontMetrics
        self.setWindowTitle("Save images")
        # Every colour stated: the PC runs Windows dark mode, and a dialog left to
        # the theme comes up dark with dark text on it.
        self.setStyleSheet(
            "QDialog { background:#f3f3f3; color:#111111; }"
            "QLabel { background:transparent; color:#111111; }"
            "QSpinBox { background:#ffffff; color:#111111; border:1px solid #8a8a8a;"
            " border-radius:2px; padding:1px 3px; }"
            "QSpinBox:disabled { background:#eeeeee; color:#8a8a8a; }"
            "QPushButton { background:#e8e8e8; color:#111111;"
            " border:1px solid #9a9a9a; border-radius:3px; padding:4px 12px; }"
            "QPushButton:hover { background:#ffffff; }"
            "QPushButton:default { border:1px solid #1565C0; }"
            "QPushButton:disabled { color:#9a9a9a; }")
        self._shot, self._planner, self._snap_for, self._fm = shot, planner, snap_for, fm
        self._n_ranges, self._n_sel, self._n_all = n_ranges, n_sel_days, n_all_days
        self._frames: list = []
        self._groups: list = []
        self._gen = 0
        self._idx = 0
        self._syncing = False
        self._gif_imgs: list = []
        self._gif_pos = 0
        self._sig = _ShotSaveSignals()
        self._sig.ready.connect(self._on_preview)
        self._sig.copied.connect(self._on_copied)
        self._sig.step.connect(self._on_step)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sf-save-prev")
        self._gif_timer = QTimer(self)
        self._gif_timer.timeout.connect(self._gif_tick)
        last = dict(last or {})

        outer = QHBoxLayout(self)
        left_w = QWidget()
        left_w.setFixedWidth(370)
        left = QVBoxLayout(left_w)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        outer.addWidget(left_w, 0)

        self._head = QLabel("")
        self._head.setWordWrap(True)
        self._head.setStyleSheet("color:#111111;font-weight:700;")
        left.addWidget(self._head)

        def section(text):
            lbl = QLabel(text.upper())
            lbl.setStyleSheet("font-size:10px;color:#444;font-weight:700;"
                              "letter-spacing:1px;margin-top:8px;")
            left.addWidget(lbl)
            return lbl

        def radio(grp, text=""):
            b = QRadioButton(text)
            b.setStyleSheet(_RADIO_STYLE)
            grp.addButton(b)
            return b

        def n_box(value, lo, hi, suffix=""):
            # As wide as its longest number, no spin arrows (number boxes fit
            # their content).
            sb = QSpinBox()
            sb.setRange(lo, hi)
            sb.setSuffix(suffix)
            sb.setValue(max(lo, min(hi, int(value))))
            sb.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            sb.setAlignment(Qt.AlignmentFlag.AlignRight)
            sb.setFixedWidth(QFontMetrics(sb.font()).horizontalAdvance(
                str(hi) + suffix) + 14)
            return sb

        # ── which images ──
        self._take_btns: dict = {}
        self._take_lbls: dict = {}
        self._day_btns: dict = {}
        self._what_btns: dict = {}
        if shot:
            section("Images of each range")
            self._take_grp = QButtonGroup(self)
            for key in ("table", "all", "best"):
                b = radio(self._take_grp)
                self._take_btns[key] = b
                left.addWidget(b)
            self._n_spread = n_box(last.get("n_spread", 10), 2, 9999)
            self._n_spread.setToolTip("How many images of each range, spread evenly "
                                      "over it.")
            self._n_every = n_box(last.get("n_every", 10), 2, 9999)
            self._n_every.setToolTip("Every how-many-th shot of each range is taken, "
                                     "starting with its first.")
            for key, text, box in (("spread", "Spread:", self._n_spread),
                                   ("every", "One in every", self._n_every)):
                row = QHBoxLayout()
                row.setSpacing(4)
                b = radio(self._take_grp, text)
                self._take_btns[key] = b
                lbl = QLabel("")
                lbl.setStyleSheet("color:#111111;font-weight:600;")
                self._take_lbls[key] = lbl
                row.addWidget(b)
                row.addWidget(box)
                row.addWidget(lbl)
                row.addStretch(1)
                left.addLayout(row)
            self._take_btns.get(last.get("take_kind"), self._take_btns["table"]
                                ).setChecked(True)
        else:
            section("Days")
            self._day_grp = QButtonGroup(self)
            for key in ("sel", "all"):
                b = radio(self._day_grp)
                self._day_btns[key] = b
                left.addWidget(b)
            self._day_btns["sel"].setEnabled(n_sel_days > 0)
            self._day_btns["sel" if n_sel_days else "all"].setChecked(True)
            section("Images")
            self._what_grp = QButtonGroup(self)
            for key in ("best", "every"):
                b = radio(self._what_grp)
                self._what_btns[key] = b
                left.addWidget(b)
            self._what_btns["every" if last.get("what") == "every" else "best"
                            ].setChecked(True)

        # ── original or drawn ──
        section("Save as")
        self._as_grp = QButtonGroup(self)
        self._as_btns = {
            "screen": radio(self._as_grp, "As on screen\npalette, Con / Bri / Gam, "
                                          "rotation, PV caption"),
            "orig": radio(self._as_grp, "Original files\nuntouched copies of the "
                                        "camera's files"),
        }
        for b in self._as_btns.values():
            left.addWidget(b)
        self._as_btns["orig" if last.get("as") == "orig" else "screen"].setChecked(True)

        # ── split into files ──
        self._split_lbl = section("Split")
        self._split_grp = QButtonGroup(self)
        self._split_btns = {k: radio(self._split_grp) for k in ("each", "group", "all")}
        for b in self._split_btns.values():
            left.addWidget(b)
        self._split_btns.get(last.get("split"), self._split_btns["group"]
                             ).setChecked(True)
        # Parts that do not apply are hidden, not greyed: a disabled CHECKED
        # button draws as a grey square in the app look.
        self._wrap_w = QWidget()
        wrap_row = QHBoxLayout(self._wrap_w)
        wrap_row.setContentsMargins(0, 2, 0, 0)
        self._wrap_lbl = QLabel("Images per row:")
        wrap_row.addWidget(self._wrap_lbl)
        self._wrap_box = fm._WrapCountBox(max(0, int(last.get("per_row") or 0)))
        wrap_row.addWidget(self._wrap_box)
        wrap_row.addStretch(1)
        left.addWidget(self._wrap_w)

        # ── format ──
        self._fmt_lbl = section("Format")
        self._fmt_grp = QButtonGroup(self)
        self._fmt_btns: dict = {}
        self._fmt_w = QWidget()
        fmt_row = QHBoxLayout(self._fmt_w)
        fmt_row.setContentsMargins(0, 0, 0, 0)
        for key, label in (("png", "PNG"), ("jpeg", "JPEG"), ("pdf", "PDF"),
                           ("gif", "GIF")):
            b = radio(self._fmt_grp, label)
            # Room for the CHECKED indicator, wider than the unchecked one.
            b.setMinimumWidth(QFontMetrics(b.font()).horizontalAdvance(label) + 48)
            self._fmt_btns[key] = b
            fmt_row.addWidget(b)
        fmt_row.addStretch(1)
        left.addWidget(self._fmt_w)
        self._fmt_btns.get(last.get("format"), self._fmt_btns["png"]).setChecked(True)

        self._pdf_box = QWidget()
        pdf_lay = QVBoxLayout(self._pdf_box)
        pdf_lay.setContentsMargins(16, 0, 0, 0)
        self._pdf_grp = QButtonGroup(self)
        self._pdf_one = radio(self._pdf_grp, "One PDF, a page each")
        self._pdf_many = radio(self._pdf_grp, "A separate PDF each")
        pdf_lay.addWidget(self._pdf_one)
        pdf_lay.addWidget(self._pdf_many)
        (self._pdf_many if last.get("pdf_one") is False else self._pdf_one
         ).setChecked(True)
        left.addWidget(self._pdf_box)

        self._gif_box = QWidget()
        gif_lay = QHBoxLayout(self._gif_box)
        gif_lay.setContentsMargins(16, 0, 0, 0)
        gif_lay.setSpacing(4)
        gif_lay.addWidget(QLabel("Frame time:"))
        self._gif_ms = n_box(last.get("gif_ms", 400), 20, 5000, " ms")
        self._gif_ms.setToolTip("How long each image stays in the GIF.")
        gif_lay.addWidget(self._gif_ms)
        gif_lay.addSpacing(10)
        self._cb_loop = QCheckBox("Loop")
        self._cb_loop.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_loop.setChecked(bool(last.get("gif_loop", True)))
        self._cb_loop.setToolTip("Play the GIF over and over; off = once.")
        gif_lay.addWidget(self._cb_loop)
        gif_lay.addStretch(1)
        left.addWidget(self._gif_box)

        self._also_lbl = section("Also")
        self._cb_pv = QCheckBox("PV values under each image")
        self._cb_pv.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_pv.setChecked(bool(last.get("pv", True)))
        self._cb_pv.setToolTip("The white box with the shot's PV values — the "
                               "caption the preview shows.")
        left.addWidget(self._cb_pv)

        self._warn = QLabel("")
        self._warn.setWordWrap(True)
        self._warn.setStyleSheet("color:#6b3600; background:#fff3e0;"
                                 " border:1px solid #e0b070; border-radius:3px;"
                                 " padding:3px 6px; margin-top:8px;")
        left.addWidget(self._warn)
        left.addStretch(1)

        # ── preview ──
        right = QVBoxLayout()
        outer.addLayout(right, 1)
        right.addWidget(QLabel("<b>Preview</b>"))
        self._prev = QLabel()
        self._prev.setFixedSize(self._PREV_W, self._PREV_H)
        self._prev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._prev.setWordWrap(True)
        self._prev.setStyleSheet("background:#ffffff; color:#111111;"
                                 " border:1px solid #9a9a9a;")
        right.addWidget(self._prev)
        self._prev_note = QLabel("")
        self._prev_note.setStyleSheet("color:#444444;")
        right.addWidget(self._prev_note)
        nav = QHBoxLayout()
        self._btn_prev = QPushButton("◀")
        self._btn_next = QPushButton("▶")
        for b in (self._btn_prev, self._btn_next):
            b.setFixedSize(44, 28)
            b.setStyleSheet("QPushButton { font-size:16px; font-weight:700;"
                            " color:#111111; background:#e8e8e8;"
                            " border:1px solid #9a9a9a; border-radius:3px; padding:0; }"
                            "QPushButton:hover { background:#ffffff; }"
                            "QPushButton:disabled { color:#9a9a9a; }")
        self._btn_prev.clicked.connect(lambda: self._step(-1))
        self._btn_next.clicked.connect(lambda: self._step(+1))
        self._nav_lbl = QLabel("")
        self._nav_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav.addWidget(self._btn_prev)
        nav.addWidget(self._nav_lbl, 1)
        nav.addWidget(self._btn_next)
        right.addLayout(nav)

        btns = QHBoxLayout()
        self._btn_copy = QPushButton("Copy to clipboard")
        self._btn_copy.setToolTip("The file the preview shows, as one image (at most "
                                  f"{fm._CLIPBOARD_MAX} px on its long side).")
        self._btn_copy.clicked.connect(self._copy)
        self._copy_lbl = QLabel("")
        self._copy_lbl.setStyleSheet("color:#1b5e20;")
        btns.addWidget(self._btn_copy)
        btns.addWidget(self._copy_lbl, 1)
        self._btn_save = QPushButton("Save")
        self._btn_save.setDefault(True)
        self._btn_save.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        btns.addWidget(self._btn_save)
        btns.addWidget(cancel)
        right.addLayout(btns)
        right.addStretch(1)     # the preview stays at the top, whatever the left holds

        for grp in [self._as_grp, self._split_grp, self._fmt_grp, self._pdf_grp]:
            for b in grp.buttons():
                b.toggled.connect(self._on_option)
        for grp_btns in (self._take_btns, self._day_btns, self._what_btns):
            for b in grp_btns.values():
                b.toggled.connect(self._on_option)
        if shot:
            self._n_spread.valueChanged.connect(self._on_option)
            self._n_every.valueChanged.connect(self._on_option)
        self._wrap_box.changed.connect(self._on_option)
        self._cb_pv.toggled.connect(self._on_option)
        self._gif_ms.valueChanged.connect(self._on_gif_ms)
        self._on_option()

    # ── answers ──
    @staticmethod
    def _picked(btns: dict, default: str) -> str:
        return next((k for k, b in btns.items() if b.isChecked()), default)

    def _take_for(self, kind: str):
        """The (kind, n) a range's Images choice stands for; None = each range's own."""
        if kind == "all":
            return ("all", 0)
        if kind == "best":
            return ("best", 1)
        if kind == "spread":
            return ("spread", int(self._n_spread.value()))
        if kind == "every":
            return ("every", int(self._n_every.value()))
        return None

    def options(self) -> dict:
        o = {"as": self._picked(self._as_btns, "screen"),
             "split": self._picked(self._split_btns, "group"),
             "format": self._picked(self._fmt_btns, "png"),
             "pdf_one": self._pdf_one.isChecked(),
             "pv": self._cb_pv.isChecked(),
             "per_row": self._wrap_box.value(),
             "gif_ms": int(self._gif_ms.value()),
             "gif_loop": self._cb_loop.isChecked()}
        if self._shot:
            kind = self._picked(self._take_btns, "table")
            o["take"] = self._take_for(kind)
        else:
            o["days"] = self._picked(self._day_btns, "all")
            o["what"] = self._picked(self._what_btns, "best")
        return o

    def memo(self) -> dict:
        """What the next Save window starts on (the tab remembers it)."""
        o = self.options()
        m = {k: o[k] for k in ("as", "split", "format", "pdf_one", "pv", "per_row",
                               "gif_ms", "gif_loop")}
        if self._shot:
            m["take_kind"] = self._picked(self._take_btns, "table")
            m["n_spread"] = int(self._n_spread.value())
            m["n_every"] = int(self._n_every.value())
        else:
            m["what"] = o["what"]
        return m

    def frames(self) -> list:
        return list(self._frames)

    def groups(self) -> list:
        return list(self._groups)

    def all_name(self) -> str:
        days = sorted({f["day"] for f in self._frames if f.get("day")}, key=str)
        if not days or not hasattr(days[0], "strftime"):
            return "shots"
        name = "shots_" + days[0].strftime("%Y-%m-%d")
        if len(days) > 1:
            name += "_to_" + days[-1].strftime("%Y-%m-%d")
        return name

    # ── keeping it in step ──
    def _on_option(self, *_):
        if self._syncing:
            return
        self._syncing = True
        try:
            o = self.options()
            self._sync_counts(o)
            self._frames = self._planner(o, False)
            screen = o["as"] == "screen"
            gif = o["format"] == "gif"
            # A GIF is a run of images: one image to a file makes none.
            self._split_btns["each"].setEnabled(screen and not gif)
            if gif and o["split"] == "each":
                self._split_btns["group"].setChecked(True)
                o = self.options()
            # Original copies have no split, format or caption: those parts go
            # away; a GIF has no grid and no PV box.
            for w in (list(self._split_btns.values())
                      + [self._split_lbl, self._fmt_lbl, self._fmt_w]):
                w.setVisible(screen)
            sheet = screen and not gif
            self._wrap_w.setVisible(sheet)
            self._wrap_w.setEnabled(o["split"] != "each")
            self._also_lbl.setVisible(sheet)
            self._cb_pv.setVisible(sheet)
            self._groups = self._make_groups(self._frames, o)
            self._pdf_box.setVisible(screen and o["format"] == "pdf"
                                     and len(self._groups) > 1)
            self._gif_box.setVisible(screen and gif)
            self._idx = min(self._idx, max(0, len(self._groups) - 1))
            self._sync_split_texts(o)
            self._sync_head(o)
            self._sync_warning(o)
        finally:
            self._syncing = False
        self._render_preview()

    def _sync_counts(self, o: dict) -> None:
        """Every Images choice carries the number it gives, so the counts are
        there before one is picked."""
        p = self._planner
        if self._shot:
            n = {k: p({"take": self._take_for(k)}, True) for k in self._take_btns}
            self._take_btns["table"].setText(
                f"As in the ranges table\n{_plural(n['table'], 'image')} — each "
                f"range's Images column")
            self._take_btns["all"].setText(
                f"Every shot\n{_plural(n['all'], 'image')}")
            self._take_btns["best"].setText(
                f"Best shot of each range\n{_plural(n['best'], 'image')} — the one "
                f"closest to the target")
            self._take_lbls["spread"].setText(
                f"per range, evenly · {_plural(n['spread'], 'image')}")
            self._take_lbls["every"].setText(
                f"shots · {_plural(n['every'], 'image')}")
            return
        self._day_btns["sel"].setText(
            f"Selected day rows\n{_plural(self._n_sel, 'day')}")
        self._day_btns["all"].setText(
            f"Every day in this tab\n{_plural(self._n_all, 'day')}")
        days = o.get("days", "all")
        nb = p({"days": days, "what": "best"}, True)
        ne = p({"days": days, "what": "every"}, True)
        self._what_btns["best"].setText(
            f"Best shot of each day\n{_plural(nb, 'image')} — the matched shot")
        self._what_btns["every"].setText(
            f"Every shot in range\n{_plural(ne, 'image')} — all shots that met the "
            f"conditions")

    def _make_groups(self, frames: list, o: dict) -> list:
        """The frames split into files, and how wide a frame is drawn in each —
        a sheet of many images keeps to the composer's longest side."""
        fm = self._fm
        split = o["split"] if o["as"] == "screen" else "each"
        if not frames:
            return []
        if split == "each":
            groups = fm._save_groups(frames, "each")
        elif split == "all":
            groups = [{"title": fm._save_span_title(frames), "name": self.all_name(),
                       "frames": list(frames)}]
        else:
            by: dict = {}
            order: list = []
            for f in frames:
                k = f["_grp"]
                if k not in by:
                    by[k] = []
                    order.append(k)
                by[k].append(f)
            groups = [{"title": f"{by[k][0]['_grp_title']}   ·   "
                                f"{_plural(len(by[k]), 'image')}",
                       "name": by[k][0]["_grp_name"], "frames": by[k]}
                      for k in order]
        for g in groups:
            if o["format"] == "gif":
                w = _SHOT_GIF_W
            else:
                cells = fm._save_grid(g["frames"], "rows", o["per_row"])
                ncol = max((c for _r, c, _f in cells), default=0) + 1
                w = min(fm._SAVE_CELL_MAX,
                        max(80, (fm._SAVE_SHEET_MAX - (ncol + 1) * 8) // ncol))
            for f in g["frames"]:
                f["_max_w"] = w
        return groups

    def _sync_split_texts(self, o: dict) -> None:
        fm = self._fm
        fmt = o["format"]
        n_each = len(self._frames)
        n_grp = len({f["_grp"] for f in self._frames})

        def unit(n):
            return fm._save_unit(fmt, n, fmt == "pdf" and o["pdf_one"] and n > 1)

        per = "range" if self._shot else "day"
        self._split_btns["each"].setText(f"One image in each file\n{unit(n_each)}")
        self._split_btns["group"].setText(f"One file per {per}\n{unit(n_grp)}")
        self._split_btns["all"].setText(
            f"Everything in one file\n{unit(1 if n_each else 0)}")
        self._wrap_lbl.setText("Images per row:")

    def _sync_head(self, o: dict) -> None:
        n = len(self._frames)
        days = len({str(f.get("day")) for f in self._frames})
        cams = sorted({str(f.get("cam") or "") for f in self._frames} - {""})
        cam = (f" · camera {cams[0]}" if len(cams) == 1
               else f" · {len(cams)} cameras" if cams else "")
        if self._shot:
            self._head.setText(f"{_plural(n, 'image')} of "
                               f"{_plural(self._n_ranges, 'range')} "
                               f"({_plural(days, 'day')}){cam}")
        else:
            self._head.setText(f"{_plural(n, 'image')} of "
                               f"{_plural(days, 'day')}{cam}")

    def _sync_warning(self, o: dict) -> None:
        n = len(self._frames)
        msgs: list = []
        block = n == 0
        if n == 0:
            msgs.append("Nothing to save with this choice.")
        if n > _SHOT_SAVE_WARN:
            mins = max(1, int(round(n * _SHOT_SECS_PER_IMAGE / 60.0)))
            msgs.append(f"{n} images: each one is read off the share — about "
                        f"{mins} min. Stop on the bar under the buttons keeps what "
                        f"is already written.")
        screen = o["as"] == "screen"
        per = "range" if self._shot else "day"
        if screen and self._groups:
            biggest = max(self._groups, key=lambda g: len(g["frames"]))
            nb = len(biggest["frames"])
            if o["format"] == "gif":
                if nb > _SHOT_GIF_MAX:
                    block = True
                    msgs.append(f"A GIF takes at most {_SHOT_GIF_MAX} images — "
                                f"{biggest['name']} has {nb}. Take fewer images of "
                                f"each {per} (Spread) or one GIF per {per}.")
                short = sum(1 for g in self._groups if len(g["frames"]) < 2)
                if short:
                    msgs.append(f"A GIF needs two images or more — "
                                f"{_plural(short, per)} with only one "
                                f"{'is' if short == 1 else 'are'} left out.")
            elif o["split"] != "each" and nb > _SHOT_SHEET_WARN:
                msgs.append(f"{nb} images on one sheet — each one small. One file "
                            f"per {per}, or fewer images, keeps them readable.")
        self._warn.setText("\n".join(msgs))
        self._warn.setVisible(bool(msgs))
        self._btn_save.setEnabled(not block)

    def _step(self, d: int):
        if not self._groups:
            return
        self._idx = (self._idx + d) % len(self._groups)
        self._render_preview()

    def _what_line(self, o: dict) -> str:
        n = len(self._groups)
        if o["as"] == "orig" or not n:
            return ""
        g = self._groups[self._idx]
        ext = {"pdf": ".pdf", "png": ".png", "jpeg": ".jpg", "gif": ".gif"}[o["format"]]
        if o["format"] == "pdf" and o["pdf_one"] and n > 1:
            return f"Page {self._idx + 1} of {n} in one PDF"
        unit = {"pdf": "PDF", "png": "PNG", "jpeg": "JPEG", "gif": "GIF"}[o["format"]]
        return f"{unit} {self._idx + 1} of {n}:  {g['name']}{ext}"

    # ── the preview ──
    def _render_preview(self):
        self._gen += 1
        gen = self._gen
        self._gif_timer.stop()
        self._gif_imgs = []
        o = self.options()
        many = len(self._groups) > 1 and o["as"] == "screen"
        self._btn_prev.setEnabled(many)
        self._btn_next.setEnabled(many)
        self._nav_lbl.setText(self._what_line(o))
        self._copy_lbl.setText("")
        self._prev_note.setText("")
        gif = o["format"] == "gif"
        self._btn_copy.setEnabled(o["as"] == "screen" and not gif
                                  and bool(self._groups))
        self._prev.setPixmap(QPixmap())
        if o["as"] == "orig":
            self._prev.setText(f"Original files are copied as they are:\n"
                               f"{_plural(len(self._frames), 'file')} into the "
                               f"folder you pick,\nnever turned or recoloured.")
            return
        if not self._groups:
            self._prev.setText("Nothing to save.")
            return
        group = self._groups[self._idx]
        frames = group["frames"]
        if gif and len(frames) > _SHOT_GIF_PREVIEW_MAX:
            self._prev_note.setText(f"The preview plays the first "
                                    f"{_SHOT_GIF_PREVIEW_MAX} of {len(frames)} images.")
            frames = frames[:_SHOT_GIF_PREVIEW_MAX]
        n = max(1, len(frames))
        self._prev.setText("Drawing the preview…")
        import math
        cell = 480 if gif else max(120, min(420, int(self._PREV_W * 1.6
                                                     / math.sqrt(n))))
        sig, fm = self._sig, self._fm
        stop = lambda: gen != self._gen     # noqa: E731
        done = [0]

        def tick():
            done[0] += 1
            if n > 4 and done[0] % 5 == 0:
                try:
                    sig.step.emit(gen, f"Drawing the preview…  {done[0]} / {n}")
                except RuntimeError:
                    pass

        snap = self._snap_for(cell, tick, stop)
        pv = o["pv"]
        grid = {"layout": "rows", "per_row": o["per_row"]}

        def work():
            out = None
            try:
                if gif:
                    arrs = fm._gif_compose(frames, snap, stop=stop)
                    out = [fm._gif_qimage(a) for a in arrs] or None
                else:
                    out = fm._save_compose(group, snap, pv, cell_max=cell,
                                           stop=stop, grid=grid)
            except Exception:
                out = None
            try:
                sig.ready.emit(gen, out, "")
            except RuntimeError:
                pass

        self._pool.submit(work)

    def _on_step(self, gen: int, text: str):
        if gen == self._gen:
            self._prev.setText(text)

    def _show_img(self, img):
        pm = QPixmap.fromImage(img).scaled(
            self._PREV_W - 4, self._PREV_H - 4, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        self._prev.setPixmap(pm)

    def _on_preview(self, gen: int, out, _note: str):
        if gen != self._gen:
            return
        if not out:
            self._prev.setText("None of these images could be read.")
            return
        if isinstance(out, list):
            self._gif_imgs = out
            self._gif_pos = 0
            self._show_img(out[0])
            if len(out) > 1:
                self._gif_timer.start(max(20, int(self._gif_ms.value())))
            return
        if out.isNull():
            self._prev.setText("None of these images could be read.")
            return
        self._show_img(out)

    def _gif_tick(self):
        if not self._gif_imgs:
            self._gif_timer.stop()
            return
        self._gif_pos += 1
        if self._gif_pos >= len(self._gif_imgs):
            if not self._cb_loop.isChecked():
                self._gif_timer.stop()
                return
            self._gif_pos = 0
        self._show_img(self._gif_imgs[self._gif_pos])

    def _on_gif_ms(self, v: int):
        if self._gif_timer.isActive():
            self._gif_timer.setInterval(max(20, int(v)))

    def _copy(self):
        if not self._groups:
            return
        import math
        fm = self._fm
        group = self._groups[self._idx]
        o = self.options()
        n_side = max(1, int(math.ceil(math.sqrt(len(group["frames"])))))
        cell = max(200, min(fm._SAVE_CELL_MAX, fm._CLIPBOARD_MAX // n_side))
        self._btn_copy.setEnabled(False)
        self._copy_lbl.setText("Copying…")
        gen = self._gen
        sig = self._sig
        snap = self._snap_for(cell, None, None)
        grid = {"layout": "rows", "per_row": o["per_row"]}

        def work():
            img = None
            try:
                img = fm._save_compose(group, snap, o["pv"], cell_max=cell,
                                       sheet_max=fm._CLIPBOARD_MAX, grid=grid)
            except Exception:
                img = None
            try:
                sig.copied.emit(gen, img)
            except RuntimeError:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _on_copied(self, _gen: int, img):
        self._btn_copy.setEnabled(True)
        if img is None or img.isNull():
            self._copy_lbl.setText("Nothing to copy.")
            return
        QApplication.clipboard().setImage(img)
        self._copy_lbl.setText(f"Copied ({img.width()} × {img.height()} px)")

    def done(self, r):
        self._gen += 1          # a preview still drawing is dropped
        self._gif_timer.stop()
        try:
            self._pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        super().done(r)


# ── SHOT HISTOGRAM ────────────────────────────────────────────────────────────
# How many of the found shots came at which value of the searched PV, under the
# picture. The bars use the picked bin width; the list beside them always counts
# per whole unit (10 J = 9.5 … 10.5 J), whatever the bars show.

SHOT_HIST_BINS = (0.05, 0.1, 0.2, 0.5, 1.0)


def _hist_counts(values, width: float):
    """Bars of `width`, their edges on whole multiples of it (10.0, 10.2, ...).
    Returns (left edges, counts); empty lists for no values."""
    import math
    if not values or width <= 0:
        return [], []
    # A hair of slack so 10.2 / 0.2 = 50.999999 still lands in bin 51.
    idx = [math.floor(v / width + 1e-9) for v in values]
    first, last = min(idx), max(idx)
    counts = [0] * (last - first + 1)
    for i in idx:
        counts[i - first] += 1
    return [round((first + k) * width, 9) for k in range(len(counts))], counts


def _whole_unit_counts(values):
    """Shots per whole unit, N counting N − 0.5 ≤ v < N + 0.5. Every unit between
    the lowest and highest one found is listed, an empty one as 0."""
    import math
    if not values:
        return []
    keys = [math.floor(v + 0.5) for v in values]
    counts: "dict[int, int]" = {}
    for k in keys:
        counts[k] = counts.get(k, 0) + 1
    return [(n, counts.get(n, 0)) for n in range(min(keys), max(keys) + 1)]


class _ShotHistogram(QWidget):
    """The per-unit list on the left, the bars on the right. matplotlib is imported on
    the first draw, not at startup — the same reason as the day graph.

    The bars answer the mouse: the one under the pointer is lit and its range and
    count are written in the corner, and a click hands that bar's shots on
    (`bin_clicked`) for the list window."""

    _INK = "#16202c"
    _BAR = "#2f5f9e"
    _BAND = "#c0521f"
    _HOT = "#e07b22"

    # (lo, hi, [(value, day result, shot row), ...]) of the clicked bar
    bin_clicked = Signal(float, float, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._plot_host = QWidget()
        self._plot_lay = QVBoxLayout(self._plot_host)
        self._plot_lay.setContentsMargins(0, 0, 0, 0)
        self._placeholder = QLabel("No shots to show")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setStyleSheet(
            "color: #555; background: #ffffff; font-size: 11px;")
        self._plot_lay.addWidget(self._placeholder)

        self._list = QTableWidget(0, 2)
        self._list.setHorizontalHeaderLabels(["Value", "Shots"])
        # The scroll bar spelled out too: left to the palette it comes out dark.
        self._list.setStyleSheet(
            _TABLE_QSS
            + "QScrollBar:vertical { background: #eef1f5; width: 12px; margin: 0; }"
            "QScrollBar::handle:vertical { background: #b8c0ca; min-height: 20px;"
            " border-radius: 4px; margin: 2px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
            " { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical"
            " { background: none; }")
        self._list.verticalHeader().setDefaultSectionSize(20)
        self._list.setAlternatingRowColors(True)
        self._list.verticalHeader().setVisible(False)
        self._list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        hh = self._list.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._list.setFixedWidth(150)
        self._list.setToolTip("Shots per whole unit: 10 counts 9.5 … 10.5 "
                              "(the lower edge belongs to it, the upper one not)")
        lay.addWidget(self._list)
        lay.addWidget(self._plot_host, 1)

        self._fig = None
        self._ax = None
        self._canvas = None
        self._log = False          # shot axis in decades (set_log)
        self._last_args = None     # what show_values drew, for a redraw on set_log
        self._forget_bars()

    # On the log axis the bars stand on half a shot: a one-shot bar keeps a
    # visible stub under the 1 line, an empty one stays empty.
    _LOG_FLOOR = 0.5

    def set_log(self, on: bool):
        """Shot axis in decades (1, 10, 100, ...) or plain. Redraws what is shown."""
        on = bool(on)
        if on == self._log:
            return
        self._log = on
        if self._last_args is not None:
            args, kw = self._last_args
            self.show_values(*args, **kw)

    def _y_base(self) -> float:
        return self._LOG_FLOOR if self._log else 0.0

    def _forget_bars(self):
        """What the bars on screen hold — nothing, until show_values draws some."""
        self._bins: "list[list]" = []
        self._lefts: "list[float]" = []
        self._width = 0.0
        self._unit = ""
        self._patches = []
        self._hot = -1
        self._hot_text = None      # the readout artist while a bar is lit
        self._count_by_bar = {}    # bar index -> its count number (see _paint_bar_counts)
        # The hover overlay (see _make_hot_overlay) goes with the bars: the
        # ax.clear() that follows removes its artists.
        cover = getattr(self, "_hot_cover", None)
        if cover is not None:
            try:
                cover.remove()
            except Exception:
                pass
        self._hot_rect = self._hot_cover = self._hot_label = None
        self._bg = None
        self._title = ""
        if getattr(self, "_canvas", None) is not None:
            self._canvas.unsetCursor()

    def _ensure_canvas(self) -> bool:
        if self._canvas is not None:
            return True
        try:
            import matplotlib
            matplotlib.use("QtAgg", force=False)
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
            from matplotlib.figure import Figure
        except Exception as exc:
            self._placeholder.setText(f"Graph unavailable: {exc}")
            return False
        fig = Figure(figsize=(3, 1.8), dpi=96)
        fig.patch.set_facecolor("#ffffff")
        try:
            fig.set_layout_engine("tight", pad=0.4)
        except Exception:
            pass
        self._fig = fig
        self._ax = fig.add_subplot(111)
        self._canvas = FigureCanvasQTAgg(fig)
        self._canvas.setMinimumWidth(160)
        self._canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._canvas.mpl_connect("axes_leave_event", lambda _e: self._set_hot(-1))
        self._canvas.mpl_connect("figure_leave_event", lambda _e: self._set_hot(-1))
        self._canvas.mpl_connect("button_press_event", self._on_press)
        self._canvas.mpl_connect("resize_event", self._on_resize)
        self._canvas.mpl_connect("draw_event", self._on_draw)
        self._placeholder.setVisible(False)
        self._plot_lay.addWidget(self._canvas, 1)
        return True

    # ── the bars answer the mouse ─────────────────────────────────────────
    def _bar_at(self, event) -> int:
        """Index of the non-empty bar under the pointer, -1 for none. Read from x
        alone: anywhere in a bar's column counts, so a one-shot bar is as easy to
        hit as a tall one."""
        import math
        if (not self._bins or event is None or event.inaxes is not self._ax
                or event.xdata is None or self._width <= 0):
            return -1
        i = math.floor((event.xdata - self._lefts[0]) / self._width + 1e-9)
        if 0 <= i < len(self._bins) and self._bins[i]:
            return i
        return -1

    def _bar_range(self, i: int):
        lo = self._lefts[i]
        return lo, round(lo + self._width, 9)

    def _make_hot_overlay(self):
        """The lit bar and the readout as separate animated artists: a full
        draw leaves them out, and a hover repaints only them over the saved
        picture of the graph (blitting). Redrawing the whole figure on every bar
        the pointer crossed — layout pass included — is what made it stutter."""
        from matplotlib.patches import Rectangle
        from matplotlib.transforms import blended_transform_factory
        ax, fig = self._ax, self._fig
        self._hot_rect = Rectangle((0, 0), 0, 0, facecolor=self._HOT,
                                   edgecolor=self._INK, linewidth=0.8,
                                   animated=True, visible=False)
        # add_artist, not add_patch: a patch would stretch the x range to its
        # (0, 0) start.
        ax.add_artist(self._hot_rect)
        # White band over the title line: the readout borrows it, nothing in
        # the plot is covered.
        self._hot_cover = Rectangle(
            (0, 0), 1, 0, transform=blended_transform_factory(ax.transAxes,
                                                              fig.transFigure),
            facecolor="#ffffff", edgecolor="none", clip_on=False,
            animated=True, visible=False)
        fig.add_artist(self._hot_cover)
        self._hot_label = ax.text(0.5, 1.0, "", transform=ax.title.get_transform(),
                                  ha="center", va="baseline", fontsize=8,
                                  color=self._INK, fontweight="bold",
                                  animated=True, visible=False)

    def _on_draw(self, _event):
        """After every full draw: keep the picture for the hover to paint on."""
        self._bg = None
        if self._fig is None or self._hot_rect is None:
            return
        try:
            self._bg = self._canvas.copy_from_bbox(self._fig.bbox)
        except Exception:
            return
        self._paint_hot()

    def _paint_hot(self):
        """Draw the overlay onto the canvas (the background must be in place)."""
        if self._hot_rect is None or not self._hot_rect.get_visible():
            return
        y1 = self._ax.get_position().y1
        self._hot_cover.set_y(y1)
        self._hot_cover.set_height(1.0 - y1)
        self._hot_label.set_position(self._ax.title.get_position())
        for art in (self._hot_rect, self._hot_cover, self._hot_label):
            self._fig.draw_artist(art)
        # The lit bar is painted over its own number: write it again on top.
        count = getattr(self, "_count_by_bar", {}).get(self._hot)
        if count is not None:
            self._fig.draw_artist(count)

    def _set_hot(self, i: int):
        """Light bar `i` (-1 = none) and write its range and count in the corner."""
        if i == self._hot or self._canvas is None or self._hot_rect is None:
            return
        self._hot = i
        lit = 0 <= i < len(self._patches)
        if lit:
            lo, hi = self._bar_range(i)
            n = len(self._bins[i])
            base = self._y_base()
            self._hot_rect.set_bounds(lo, base, hi - lo, n - base)
            self._hot_label.set_text(
                f"{lo:g} … {hi:g}{self._unit}: {n} shot"
                + ("" if n == 1 else "s") + "  (click for the list)")
            self._hot_text = self._hot_label
            self._canvas.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self._hot_text = None
            self._canvas.unsetCursor()
        for art in (self._hot_rect, self._hot_cover, self._hot_label):
            art.set_visible(lit)
        if self._bg is None:
            self._canvas.draw_idle()
            return
        self._canvas.restore_region(self._bg)
        self._paint_hot()
        self._canvas.blit(self._fig.bbox)

    def _on_motion(self, event):
        self._set_hot(self._bar_at(event))

    def _on_press(self, event):
        if getattr(event, "button", None) != 1:
            return
        i = self._bar_at(event)
        if i < 0:
            return
        lo, hi = self._bar_range(i)
        self.bin_clicked.emit(float(lo), float(hi), list(self._bins[i]))

    # Tick marks under the value axis in levels, as on the Image Slider and CSS
    # Logger time axes: (step in units, mark length in points, line width).
    # A level is drawn only while its marks stay this many pixels apart.
    _UNIT_TICK_LEVELS = ((1.0, 7.0, 1.0), (0.5, 4.5, 0.8), (0.25, 2.5, 0.6))
    _UNIT_TICK_MIN_PX = 4.0
    # Every whole unit gets its number while the numbers fit side by side.
    _UNIT_LABEL_MIN_PX = 22.0

    def _paint_unit_ticks(self):
        """Whole, half and quarter unit marks on the value axis. Called after
        every draw of the bars and on every resize (the pixels per unit change)."""
        import math
        from matplotlib.lines import Line2D
        from matplotlib.markers import TICKDOWN
        from matplotlib.ticker import MultipleLocator, AutoLocator
        ax = self._ax
        for art in getattr(self, "_unit_tick_arts", []):
            try:
                art.remove()
            except Exception:
                pass
        self._unit_tick_arts = []
        if ax is None or not self._bins:
            return
        lo, hi = sorted(ax.get_xlim())
        span = hi - lo
        try:
            px = ax.get_window_extent().width
        except Exception:
            px = 0.0
        if px < 50:
            # Before the first layout the axes report a stub width: estimate
            # from the canvas (the y labels take roughly 60 px).
            px = max(50.0, self._canvas.width() - 60.0)
        if span <= 0:
            return
        px_per_unit = px / span
        if px_per_unit >= self._UNIT_LABEL_MIN_PX:
            ax.xaxis.set_major_locator(MultipleLocator(1.0))
        else:
            ax.xaxis.set_major_locator(AutoLocator())
        longest = 0.0
        for step, length, lw in self._UNIT_TICK_LEVELS:
            if px_per_unit * step < self._UNIT_TICK_MIN_PX:
                continue
            k0, k1 = math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9)
            # A mark already drawn by a longer level is not drawn again.
            xs = [k * step for k in range(k0, k1 + 1)
                  if not any(abs(k * step / s - round(k * step / s)) < 1e-9
                             for s, _l, _w in self._UNIT_TICK_LEVELS if s > step)]
            if not xs:
                continue
            longest = max(longest, length)
            ln = Line2D(xs, [0.0] * len(xs), transform=ax.get_xaxis_transform(),
                        linestyle="none", marker=TICKDOWN, markersize=length,
                        markeredgewidth=lw, markeredgecolor=self._INK,
                        clip_on=False, zorder=2.6)
            ax.add_artist(ln)
            self._unit_tick_arts.append(ln)
        if longest:
            # matplotlib's own marks hidden but as long as the longest level, so
            # the numbers keep clear of the drawn ones.
            ax.tick_params(axis="x", which="major", length=longest,
                           color=(0, 0, 0, 0))
        else:
            ax.tick_params(axis="x", which="major", length=3.5, color=self._INK)

    # The shot count written on every bar, always in one line, never on its side
    # and never digit over digit (10.11.2026): inside the bar's top while it
    # fits there, else above the bar. A number above its bar may run over the
    # neighbouring bars (a white rim keeps it legible on them) but never over
    # another number: one that would is lifted until it is clear. A number
    # lifted more than _COUNT_MAX_LIFT lines (only in a crowd of hair-thin
    # bars) is left out rather than piled into a tower.
    _COUNT_FONT_PT = 8.0
    _COUNT_PAD_PX = 2.0
    _COUNT_GAP_PX = 2.0
    _COUNT_MAX_LIFT = 3

    def _paint_bar_counts(self):
        """Shot count on each non-empty bar. Called with the unit marks: where
        a number fits depends on the pixels a bar gets."""
        ax = self._ax
        for art in getattr(self, "_count_arts", []):
            try:
                art.remove()
            except Exception:
                pass
        self._count_arts = []
        self._count_by_bar = {}
        if ax is None or not self._bins:
            return
        counts = [len(b) for b in self._bins]
        top = max(counts)
        if top <= 0 or self._width <= 0:
            return
        try:
            # The tight layout runs only at the draw: run it now, or the axes
            # are measured at their default, narrower size.
            self._fig.get_layout_engine().execute(self._fig)
        except Exception:
            pass
        try:
            box = ax.get_window_extent()
            w_px, h_px = box.width, box.height
        except Exception:
            w_px = h_px = 0.0
        if w_px < 50 or h_px < 30:
            # Before the first layout: estimate from the canvas, as the marks do.
            w_px = max(50.0, self._canvas.width() - 60.0)
            h_px = max(30.0, self._canvas.height() - 60.0)
        import math
        from matplotlib import patheffects
        dpi = self._fig.dpi if self._fig is not None else 96.0
        line_px = self._COUNT_FONT_PT * dpi / 72.0      # height of the number
        digit_px = 0.68 * line_px                         # width of one bold digit
        pad = self._COUNT_PAD_PX
        gap = self._COUNT_GAP_PX
        lo, hi = sorted(ax.get_xlim())
        px_per_x = w_px / max(hi - lo, 1e-12)
        bar_px = px_per_x * self._width
        b = self._LOG_FLOOR

        def y_top(share):
            if self._log:
                return b * (max(top, 1) / b) ** share
            return top * share

        def bar_h_px(n, ytop):
            if self._log:
                return h_px * math.log(n / b) / math.log(ytop / b)
            return n * h_px / ytop

        def layout(ytop):
            """Each number's place: (bar, text, inside?, bottom px, box)."""
            placed = []          # (x0, x1, y0, y1) of every number laid out
            out = []
            cands = []
            for i, n in enumerate(counts):
                if n <= 0:
                    continue
                text = str(n)
                tw = len(text) * digit_px
                cx = (self._lefts[i] + self._width / 2.0 - lo) * px_per_x
                bh = bar_h_px(n, ytop)
                inside = (bar_px >= tw + 2 * pad and bh >= line_px + 2 * pad)
                cands.append((i, n, text, tw, cx, bh, inside))
            # Numbers inside their bars first (they cannot move), then the ones
            # above, tallest bar first: a short bar's number gives way.
            cands.sort(key=lambda c: (not c[6], -c[5]))
            for i, n, text, tw, cx, bh, inside in cands:
                x0, x1 = cx - tw / 2.0 - gap / 2.0, cx + tw / 2.0 + gap / 2.0
                if inside:
                    y0 = bh - pad - line_px
                else:
                    y0 = bh + pad
                    natural = y0
                    moved = True
                    while moved:
                        moved = False
                        for p in placed:
                            if (x0 < p[1] and p[0] < x1
                                    and y0 < p[3] + gap and p[2] < y0 + line_px + gap):
                                y0 = p[3] + gap
                                moved = True
                    if y0 - natural > self._COUNT_MAX_LIFT * (line_px + gap):
                        continue
                box = (x0, x1, y0, y0 + line_px)
                placed.append(box)
                out.append((i, n, text, inside, y0 - bh))
            need = max((p[3] for p in placed), default=0.0)
            return out, need

        # Head room: the axis grows until the highest number fits under its top.
        share = 1.0 + (line_px + 2 * pad) / max(h_px, 1.0)
        for _ in range(12):
            ytop = y_top(share)
            out, need = layout(ytop)
            if need <= h_px - pad:
                break
            share *= 1.0 + (need - (h_px - pad)) / max(h_px, 1.0) + 0.01
        ax.set_ylim(b if self._log else 0, ytop)
        rim = [patheffects.withStroke(linewidth=2.5, foreground="#ffffff")]
        for i, n, text, inside, off in out:
            x = self._lefts[i] + self._width / 2.0
            if inside:
                art = ax.annotate(text, (x, n), xytext=(0, -pad),
                                  textcoords="offset pixels", ha="center",
                                  va="top", fontsize=self._COUNT_FONT_PT,
                                  fontweight="bold", color="#ffffff",
                                  zorder=3)
            else:
                art = ax.annotate(text, (x, n), xytext=(0, off),
                                  textcoords="offset pixels", ha="center",
                                  va="bottom", fontsize=self._COUNT_FONT_PT,
                                  fontweight="bold", color=self._INK,
                                  path_effects=rim, zorder=3.5)
            self._count_arts.append(art)
            self._count_by_bar[i] = art

    def _on_resize(self, _event):
        if self._bins:
            self._paint_unit_ticks()
            self._paint_bar_counts()

    def clear(self, text: str = "No shots to show"):
        self._list.setRowCount(0)
        self._forget_bars()
        if self._canvas is None:
            self._placeholder.setText(text)
            return
        ax = self._ax
        ax.clear()
        ax.set_axis_off()
        ax.text(0.5, 0.5, text, transform=ax.transAxes, ha="center",
                va="center", fontsize=9, color="#555")
        self._canvas.draw_idle()

    def show_values(self, values, width: float, name: str, unit: str,
                    lo=None, hi=None, title: str = "", shots=None):
        """Draw `values` (already in the units the table prints) in bars of
        `width`, with the searched band's limits dashed; fill the per-unit list.
        `shots`, parallel to `values`, is what a click on a bar hands on."""
        import math
        self._last_args = ((values, width, name, unit, lo, hi, title),
                           {"shots": shots})
        if not values:
            self.clear("No shots in range")
            return
        if not self._ensure_canvas():
            return
        u = f" {unit}" if unit and unit != "—" else ""
        lefts, counts = _hist_counts(values, width)
        self._forget_bars()
        self._lefts, self._width, self._unit = lefts, float(width), u
        self._title = title
        self._bins = [[] for _ in counts]
        if shots is not None and lefts:
            first = math.floor(lefts[0] / width + 1e-9)
            for sh in shots:
                k = math.floor(sh[0] / width + 1e-9) - first
                if 0 <= k < len(self._bins):
                    self._bins[k].append(sh)
        ax = self._ax
        ax.clear()
        ax.set_axis_on()
        ax.set_facecolor("#ffffff")
        base = self._y_base()
        if self._log:
            ax.set_yscale("log")
        # An empty bar is drawn as nothing (height 0 from the base).
        bars = ax.bar(lefts, [max(c - base, 0) if c else 0 for c in counts],
                      bottom=base, width=width, align="edge", color=self._BAR,
                      edgecolor="#ffffff",
                      linewidth=0.4 if len(counts) < 120 else 0)
        self._patches = list(bars.patches)
        for lim in (lo, hi):
            if lim is not None:
                ax.axvline(lim, color=self._BAND, lw=0.9, ls="--")
        ax.set_xlabel(name + (f" [{unit}]" if u else ""), fontsize=8,
                      color=self._INK)
        ax.set_ylabel("shots", fontsize=8, color=self._INK)
        ax.tick_params(labelsize=7, colors=self._INK)
        for sp in ax.spines.values():
            sp.set_color("#8a94a0")
        ax.grid(True, axis="y", color="#e4e8ee", lw=0.6)
        ax.set_axisbelow(True)
        # Shots come whole: no 2.5 on the count axis.
        from matplotlib.ticker import (MaxNLocator, LogLocator, FuncFormatter,
                                       NullFormatter)
        if self._log:
            # Decades written out (1, 10, 100, 1000), not as powers of ten.
            ax.yaxis.set_major_locator(LogLocator(base=10))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v:g}"))
            ax.yaxis.set_minor_formatter(NullFormatter())
        else:
            ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_title(title, fontsize=8, color=self._INK)
        self._unit_tick_arts = []
        self._paint_unit_ticks()
        self._count_arts = []      # ax.clear() above took the old ones
        self._paint_bar_counts()
        self._make_hot_overlay()
        self._canvas.draw_idle()

        rows = _whole_unit_counts(values)
        self._list.setRowCount(len(rows) + 1)
        bold = self._list.font()
        bold.setBold(True)
        for i, (n, c) in enumerate(rows):
            it_v = QTableWidgetItem(f"{n}{u}")
            it_v.setToolTip(f"{n - 0.5:g} … {n + 0.5:g}{u}")
            it_c = QTableWidgetItem(str(c))
            for it in (it_v, it_c):
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list.setItem(i, 0, it_v)
            self._list.setItem(i, 1, it_c)
        it_v = QTableWidgetItem("Total")
        it_c = QTableWidgetItem(str(len(values)))
        for it in (it_v, it_c):
            it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it.setFont(bold)
        self._list.setItem(len(rows), 0, it_v)
        self._list.setItem(len(rows), 1, it_c)

# ── MAIN WIDGET ───────────────────────────────────────────────────────────────

class ShotFinderWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)

        self._slider_ref = None
        self._finder_ref = None   # ImageFinderWidget instance (if_t.py)
        self._tab_widget = None

        self._search_running = False
        # Results live per camera tab — see _rebuild_result_tabs. `_day_results` and
        # `_table` are read-only views onto whichever tab is in front.
        self._cam_order: "list[str | None]" = [None]
        self._cam_tables: "dict[str | None, QTableWidget]" = {}
        self._cam_results: "dict[str | None, list[_DayResult]]" = {}

        # The day expanded under the results table (see _build_day_panel). Everything
        # it needs is captured when the day is opened, so a later change of the left
        # panel or of the camera list cannot re-aim it.
        self._day_dr = None
        self._day_rows: "list[dict]" = []
        self._day_cam: "str | None" = None
        self._day_hour_cache: dict = {}
        self._day_window_placed = False   # sized/centred on its first open only
        self._day_img_col = -1          # index of the Frame time column, -1 = not built
        self._day_reveal_row = -1       # row whose click is waiting for its path
        # The background fill of the Frame time column: which run is the live one, and
        # how many of its rows have landed (both read and written on the main thread).
        self._day_fill_gen = 0
        self._day_fill_rows = 0
        # ONE folder-listing cache for the whole tab, built here and kept across days:
        # a closed hour never changes, and one reading of an hour folder answers every
        # camera — which is what makes bringing another camera's tab to the front on
        # the same day nearly free. Emptied when a new search starts
        # (_rebuild_result_tabs), which is also where its rows are thrown away.
        self._scan_cache = DayScanCache()
        self._day_canvas = None         # matplotlib canvas (built on first open)
        self._day_toolbar = None
        self._day_ax = None
        self._day_marker = None         # the vertical line on the picked shot
        self._day_plot_ns: "list[int]" = []   # shot timestamps, for click-to-pick

        # The slider under the day's curve: which shot it is on, whether its handle
        # is being dragged right now, and which way it is travelling (so the frames
        # AHEAD of it are the ones read in advance).
        self._day_slider = None
        self._day_slider_busy = False   # guards the slider ↔ table round trip
        self._day_scrubbing = False
        self._day_step_dir = 1
        self._day_last_idx = -1
        # Every frame rendered once is kept (see _PreviewCache), and the loader pool
        # replaces the thread-per-click: a fast drag used to start one thread per
        # shot it flew past.
        self._preview_cache = _PreviewCache()
        # Decoded frames, independent of the display settings — see _decoded_frame.
        self._decoded_lock = threading.Lock()
        self._decoded_store: OrderedDict = OrderedDict()
        self._preview_pool = QThreadPool(self)
        self._preview_pool.setMaxThreadCount(6)

        # The day and the shot to come back to when another camera's tab is brought
        # to the front. Without them, switching camera dropped both.
        self._focus_day = None
        self._focus_shot_ns = None
        self._focus_panel_open = False
        self._restoring_focus = False

        self._all_cameras: list[tuple[str, str]] = []
        self._selected_cameras: list[tuple[str, str]] = []
        self._active_cam: str | None = None

        self._images_root: Path = IMAGES_ROOT
        self._energy_csv_root: str = ENERGY_CSV_ROOT
        # The picked PVs, the names given to them and their scale factors are
        # restored HERE, before _build_ui — which must therefore not clear them.
        self._pv_cfg: list[dict] = []
        self._pv_rows: list[dict] = []
        # Everything the shared picker has ticked, by ITS name for the PV, and the
        # part of it whose eye is shut. A shut eye means "keep it picked, but give it
        # no row here" — the rows in _pv_cfg are the open-eyed ones.
        self._pv_registered: list[str] = []
        self._pv_hidden: set[str] = set()
        self._load_pv_state()

        # The picked time window — the Image Slider's own picker fills these in.
        # `_tw_windows` is ONE (start_ns, end_ns) per picked day, the END EXCLUSIVE
        # (see is_t.seg_bounds_ns); a day set need not be contiguous.
        _now = datetime.now(PRAGUE) if PRAGUE else datetime.now()
        self._tw_windows: "list[tuple[int, int]]" = []
        self._tw_segments = None            # so the dialog reopens on the last pick
        self._tw_day = _now.date()
        # The shift, not the calendar day: nothing is shot at four in the morning, and
        # a window that starts at 00:00 makes every search read hours that hold nothing.
        self._tw_times = (7, 0, 21, 0)      # h_from, m_from, h_to, m_to
        self._set_time_window_from_times()
        # The window above is a default, not a pick: the Time window button stays
        # unanswered (faint red) until its dialog has been OK'd once.
        self._tw_picked = False
        # The guided start: the first time the tab is shown, Time window opens by
        # itself, then Configure PVs (only with no PV listed at all), then Cameras —
        # each only while still unanswered. Cancel in any of them, or the last one
        # answered, ends it for good.
        self._guide_chain = GUIDED_START
        self._guide_started = False
        # A camera picker asked for while the camera scan is still reading; opened
        # when it is done. True, or the action to run once cameras are picked.
        self._cam_picker_wanted = None

        # What Load data left behind, so Load images does not read the archiver
        # again. `_pv_run_key` says what the payload was read FOR (days, hours,
        # PVs, bands) — the cameras are deliberately not part of it, because the
        # numbers are the same whichever camera the picture comes from. Replaced
        # whole on every run, never added to: it holds one run's samples and that
        # is already the biggest thing this tab keeps in memory.
        self._pv_run_key = None
        self._pv_payload: "dict[date, dict]" = {}
        self._pending_run_key = None        # the key of the run now in flight
        self._run_wants_images = True
        # Seconds per channel-day, per frame step and per day of matching, as the
        # LAST run of that kind measured them (see _EtaClock). They are what lets
        # the next run give a time from its first second; 0 = nothing measured yet
        # this session.
        self._eta_seed_pv = 0.0
        self._eta_seed_frame = 0.0        # Load images: one frame of one camera
        self._eta_seed_daywork = 0.0      # Load data: one day matched and emitted

        # The send folder the Slider is showing now, and EVERY send folder this tab
        # made (SF_slider_*) — all of them are removed at exit, and nothing that is
        # not on this list ever is.
        self._temp_dir: str | None = None
        self._temp_dirs: "list[str]" = []
        # Stop for Load data / Load images: set by the Stop button beside the bar,
        # read by the search worker between days and before each frame hunt.
        self._search_stop = threading.Event()
        # Archiver results of past windows, kept on disk per run key.
        self._pv_disk = PvDiskCache()
        # Shots pinned for the Compare panel: {"dr", "row", "cam"} each, in pin order.
        self._pins: "list[dict]" = []
        self._preview_pixmap_orig = None
        self._preview_gen = 0
        self._preview_sig = _PreviewSignals()
        self._current_preview_path: "Path | None" = None
        self._preview_sig.show.connect(self._on_preview_ready)
        self._preview_sig.log_msg.connect(self._log)
        self._preview_sig.blank.connect(self._on_row_blank)
        self._preview_sig.day_img.connect(self._on_day_img_resolved)
        self._preview_sig.day_img_batch.connect(self._on_day_img_batch)
        self._preview_sig.day_fill_done.connect(self._on_day_fill_done)
        atexit.register(self._cleanup_temp)
        self._last_save_dir: "Path | None" = None
        # The stretches of shots picked in the day window (22.12.2026) — see the
        # "RANGES" block. One list over every day: a range picked on one day stays
        # while another day is looked at, and all of them are what Save / Send act
        # on while the day window is open. Time stretches, not rows: the shot list
        # is PV-derived and the same in every camera tab, so a range means the same
        # shots whichever camera is in front.
        self._ranges: "list[dict]" = []
        self._range_seq = 0
        self._range_undo: list = []
        self._range_mark_a = None        # "From here" waiting for its "To here" (ns)
        self._range_mark_b = None
        self._day_range_artists: list = []
        # Rotation per camera, remembered between runs: {camera: [degrees, whole]}.
        self._rot_by_cam: "dict[str, list]" = {}
        self._preview_last = None        # (picture, caption, gen) before rotation
        self._restoring_choices = False
        self._restore_window_choices()

        self._build_ui()
        self._restore_widget_choices()

    def hideEvent(self, event):
        super().hideEvent(event)
        # Target / tolerance live in the spin boxes until something asks for them.
        self._sync_pv_cfg_from_rows()
        self._save_pv_state()

    def _cleanup_temp(self):
        """At exit: every send folder this tab made, and only those."""
        for d in list(getattr(self, "_temp_dirs", []) or []):
            try:
                shutil.rmtree(d, ignore_errors=True)
            except Exception:
                pass
        self._temp_dirs = []
        self._temp_dir = None

    def _toggle_left_panel(self):
        """The strip beside the left panel: hide it for more room, or bring it back.
        Remembered between runs in this tab's own file ("left_panel_hidden")."""
        self._left_panel_hidden = not getattr(self, "_left_panel_hidden", False)
        self._left_scroll.setVisible(not self._left_panel_hidden)
        self._panel_strip.set_panel_shown(not self._left_panel_hidden)
        self._ui_state["left_panel_hidden"] = self._left_panel_hidden
        self._write_ui_state_file({"left_panel_hidden": self._left_panel_hidden})

    # ── remembered choices (save folder, time window, rotation per camera) ────
    def _remember_choice(self, key: str, value) -> None:
        if getattr(self, "_restoring_choices", False):
            return
        self._ui_state[key] = value
        self._write_ui_state_file({key: value})

    def _set_last_save_dir(self, p: "Path | None") -> None:
        self._last_save_dir = Path(p) if p else None
        self._remember_choice("last_save_dir",
                              str(self._last_save_dir) if self._last_save_dir else "")

    def _save_time_window_choice(self) -> None:
        segs = None
        if self._tw_segments:
            try:
                from daypicker import seg_fields
                segs = []
                for s in self._tw_segments:
                    d, hf, mf, ht, mt = seg_fields(s)
                    segs.append([d.isoformat(), int(hf), int(mf), int(ht), int(mt)])
            except Exception:
                segs = None
        self._remember_choice("time_window", {
            "day": self._tw_day.isoformat(),
            "times": [int(x) for x in self._tw_times],
            "segments": segs,
            "picked": bool(self._tw_picked)})

    def _restore_window_choices(self) -> None:
        """Before the panel is built: the save folder and the time window."""
        st = getattr(self, "_ui_state", {}) or {}
        self._restoring_choices = True
        try:
            sd = st.get("last_save_dir")
            if isinstance(sd, str) and sd.strip():
                self._last_save_dir = Path(sd)
            tw = st.get("time_window")
            if isinstance(tw, dict) and tw.get("picked"):
                try:
                    times = tuple(int(x) for x in tw.get("times") or ())
                    if len(times) != 4:
                        raise ValueError("times")
                    segs = tw.get("segments")
                    if isinstance(segs, list) and segs:
                        from daypicker import PickSeg, seg_bounds_ns
                        segs = [PickSeg(date.fromisoformat(s[0]), int(s[1]), int(s[2]),
                                        int(s[3]), int(s[4])) for s in segs]
                        self._tw_times = times
                        self._tw_day = segs[0].date
                        self._tw_segments = segs
                        self._tw_windows = [seg_bounds_ns(s) for s in segs]
                    else:
                        self._tw_times = times
                        self._tw_day = date.fromisoformat(str(tw.get("day")))
                        self._tw_segments = None
                        self._set_time_window_from_times()
                    self._tw_picked = True
                except Exception:
                    pass             # an unreadable entry leaves the default window
        finally:
            self._restoring_choices = False

    def _restore_widget_choices(self) -> None:
        """After the panel is built: the rotation of each camera. The cameras of the
        last session are NOT brought back (user, 22.12.2026): every start begins
        with no camera picked, and a saved set is a preset. An old "cameras" or
        "act_on" key in the state file is simply ignored — Act on is no longer a
        choice (see _sync_acts_on)."""
        st = getattr(self, "_ui_state", {}) or {}
        self._restoring_choices = True
        try:
            rot = st.get("rot_by_cam")
            if isinstance(rot, dict):
                for cam, v in rot.items():
                    try:
                        self._rot_by_cam[str(cam)] = [int(v[0]) % 360, bool(v[1])]
                    except Exception:
                        continue
            self._load_rotation_controls()
            if self._tw_picked:
                self._update_date_info()
                self._sync_pick_buttons()
        except Exception:
            pass
        finally:
            self._restoring_choices = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # _PreviewWidget se překresluje sám přes paintEvent — nic navíc nepotřebujeme

    def _on_preview_ready(self, out_img, energy_text: str, gen: int):
        """Main-thread slot — receives processed QImage from background thread,
        converts to QPixmap and paints energy overlay here (QPixmap requires main thread)."""
        if gen != self._preview_gen:
            return
        # Kept unturned, so moving the Rot controls turns it again without a read.
        self._preview_last = (out_img, energy_text, gen)
        if out_img is None:
            self._preview_pixmap_orig = None
            self._preview_widget.set_pixmap(None)
            self._scale_note_lbl.setText("")
            return
        self._scale_note_lbl.setText(getattr(self, "_scale_note", ""))
        # Park the greyed-out sliders on what the Auto passes actually applied to this
        # frame — a value you cannot name is a value you cannot reproduce.
        self._park_auto_bc(getattr(self, "_bc_applied", None))
        from PySide6.QtGui import QPixmap, QPainter, QFont, QColor, QFontMetrics
        from PySide6.QtCore import QRect
        # Turned BEFORE the caption is added: the PV line under the picture stays
        # upright, as it does in the Image Slider. The frame keeps its size; the
        # corners are cut (or, with Whole, the picture is shrunk to fit).
        deg, fit = self._rotation_now()
        if deg:
            try:
                out_img = _get_slider_module().rotate_qimage(out_img, deg, fit)
            except Exception as exc:
                self._log(f"Rotation failed: {type(exc).__name__}: {exc}")
        pm = QPixmap.fromImage(out_img)
        if energy_text:
            available_w = pm.width() - 20
            font = QFont()
            display_text = energy_text
            fitted = False
            for fsize in range(22, 8, -1):
                font.setPixelSize(fsize)
                fm = QFontMetrics(font)
                if fm.horizontalAdvance(energy_text) <= available_w:
                    fitted = True
                    break
            if not fitted:
                parts_split = energy_text.split("  |  ")
                mid = len(parts_split) // 2
                display_text = "  |  ".join(parts_split[:mid]) + "\n" + "  |  ".join(parts_split[mid:])
                for fsize in range(18, 8, -1):
                    font.setPixelSize(fsize)
                    fm = QFontMetrics(font)
                    max_line = max(fm.horizontalAdvance(l) for l in display_text.split("\n"))
                    if max_line <= available_w:
                        break
            fm = QFontMetrics(font)
            line_count = display_text.count("\n") + 1
            bar_h = max(38, fm.height() * line_count + 16)
            combined = QPixmap(pm.width(), pm.height() + bar_h)
            combined.fill(QColor(255, 255, 255))
            painter = QPainter(combined)
            painter.drawPixmap(0, 0, pm)
            bar_rect = QRect(0, pm.height(), pm.width(), bar_h)
            painter.fillRect(bar_rect, QColor(255, 255, 255))
            painter.setFont(font)
            painter.setPen(QColor(0, 0, 0))
            painter.drawText(bar_rect, Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter, display_text)
            painter.end()
            pm = combined
        self._preview_pixmap_orig = pm
        self._rescale_preview()

    # ── LOGGING ───────────────────────────────────────────────────────────────

    def _set_busy(self, busy: bool):
        for btn in [self._btn_search, self._btn_load_images,
                    self._btn_open_slider, self._btn_open_finder,
                    self._btn_save_results,
                    self._gradient_cb, self._btn_time_window,
                    self._btn_clear_results]:
            btn.setEnabled(not busy)
    
    def _log(self, msg: str):
        if hasattr(self, "_log_box"):
            self._log_box.appendPlainText(str(msg))
            sb = self._log_box.verticalScrollBar()
            sb.setValue(sb.maximum())

    # ── UI BUILD ──────────────────────────────────────────────────────────────

    def _build_ui(self):
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(6)

        # ════ LEFT PANEL ═════════════════════════════════════════════════════
        left_scroll = QScrollArea()
        left_scroll.setFixedWidth(280)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_scroll.setStyleSheet(
            "QScrollArea{background:transparent;}" + _SCROLLBAR_QSS)

        lw = QWidget()
        lw.setMinimumWidth(260)
        ll = QVBoxLayout(lw)
        ll.setContentsMargins(0, 0, 4, 0)
        ll.setSpacing(4)
        # The panel layout the groups themselves sit in. `ll` below is re-pointed at
        # each group's body in turn, so everything after a group banner lands inside
        # that group.
        panel_lay = ll

        # ── Collapsible groups ───────────────────────────────────────────────
        # Same groups, same colours and the same remembered open/closed state as the
        # Image Slider, Workshop and Image Finder panels. Which groups are open is
        # kept in this tab's own state file next to the PV list.
        self._sections: dict = {}

        def _add_section(key, title, default_expanded=True, uppercase=True):
            cls = _section_cls()
            sec = cls(title, key,
                      bool(self._ui_state.get(f"sec_{key}", default_expanded)),
                      accent=_SECTION_ACCENTS.get(key, "#4a78c0"),
                      uppercase=uppercase)
            sec.toggled.connect(self._on_section_toggled)
            self._sections[key] = sec
            panel_lay.addWidget(sec)
            return sec

        _exp_row = QHBoxLayout()
        _exp_row.setSpacing(4)
        _btn_exp = QPushButton("Expand all")
        _btn_exp.setStyleSheet("QPushButton { font-size: 10px; padding: 2px 4px; }")
        _btn_exp.clicked.connect(lambda: self._set_all_sections(True))
        _btn_col = QPushButton("Collapse all")
        _btn_col.setStyleSheet("QPushButton { font-size: 10px; padding: 2px 4px; }")
        _btn_col.clicked.connect(lambda: self._set_all_sections(False))
        _exp_row.addWidget(_btn_exp)
        _exp_row.addWidget(_btn_col)
        panel_lay.addLayout(_exp_row)

        s_time = _add_section("time",    "Source",               True)
        s_pv   = _add_section("pv",      "PVs",                  True,
                              uppercase=False)
        # No Cameras group: the picked cameras are the result tabs and the Cameras
        # button (its tooltip lists them); the group only repeated them (22.12.2026).
        # Same key as before ("search"), so the remembered open/closed state of this
        # section survives the rename.
        s_srch = _add_section("search",  "Save & Send",          True)
        s_disp = _add_section("display", "Image / Display",      False)
        s_log  = _add_section("log",     "Log",                  False)

        # ══════════════════ Group: SOURCE ════════════════════════════════════
        # What the search runs over: WHEN, and WHICH cameras. Two buttons, the way
        # the Image Slider has it. The Lab / Office picker that used to sit here is
        # gone — see IMAGES_ROOT.
        ll = s_time.body_layout
        # Side by side, the way the Image Slider's Source group asks the same pair of
        # questions: WHEN, and WHICH cameras.
        src_row = QHBoxLayout()
        src_row.setSpacing(4)
        self._btn_time_window = QPushButton("📅  Time window")
        self._btn_time_window.setToolTip(
            "Pick the days and the time window to search — the Image Slider's own "
            "picker,\nso a day looks and clicks the same in every tab.")
        self._btn_time_window.clicked.connect(self._open_time_window)
        src_row.addWidget(self._btn_time_window, 1)

        self._btn_cameras = QPushButton("📷  Cameras")
        self._btn_cameras.setToolTip(
            "Choose which cameras to search — the same picker (and the same saved "
            "presets) as the Image Slider.\n"
            "The list is the cameras found in the picked time window.")
        self._btn_cameras.clicked.connect(self._open_camera_picker)
        src_row.addWidget(self._btn_cameras, 1)
        ll.addLayout(src_row)

        self._date_info_lbl = QLabel("")
        self._date_info_lbl.setStyleSheet("font-size: 10px; color: #555;")
        self._date_info_lbl.setWordWrap(True)
        ll.addWidget(self._date_info_lbl)

        # ── Load data · Load images ───────────────────────────────────────
        # The action belongs with what it acts on: the days, the hours and the
        # cameras are all right above it.
        #
        # Two buttons, because the job has two halves with very different prices.
        # Reading the PVs is the archiver alone; finding the picture of every day
        # on every camera walks the image share, and THAT is where the minutes go.
        # Somebody who only wants to know how many shots hit the band should not
        # have to pay for the pictures — and once the numbers are in, Load images
        # fills them in without asking the archiver a second time.
        # How a picture is judged to hold a beam, not just noise (user, 21.12.2026:
        # "TotalPower must not be left out — or at least a check box").
        self._cb_tp_check = QCheckBox("Check the beam with TotalPower")
        self._cb_tp_check.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_tp_check.setToolTip(
            "TotalPower is a PV of the camera in the archiver: it follows how much "
            "the camera sees in its image.\nWith a beam it is high; without one it "
            "sits at its background level.\n\n"
            "On: an image counts as having a beam when the camera's TotalPower at "
            "that moment is above its background;\n"
            "a camera whose TotalPower cannot tell is judged by the file size, "
            "then by the pixels.\n"
            "Off: the file size and the pixels only — the archiver is not asked, "
            "faster, but weaker on noisy cameras.")
        self._cb_tp_check.setChecked(
            bool((getattr(self, "_ui_state", {}) or {}).get("tp_check", True)))
        self._cb_tp_check.toggled.connect(
            lambda on: self._remember_choice("tp_check", bool(on)))
        ll.addWidget(self._cb_tp_check)

        load_row = QHBoxLayout()
        load_row.setSpacing(4)

        self._btn_search = QPushButton("📊  Load data")
        self._btn_search.setFixedHeight(32)
        self._btn_search.setStyleSheet(
            "QPushButton { background: #eef2f8; color: #16202c; font-weight: 700; "
            "border: 1px solid #9db4d4; border-radius: 4px; font-size: 13px; }"
            "QPushButton:hover { background: #dde7f5; }"
            "QPushButton:disabled { background: #e4e4e4; color: #999; "
            "border-color: #cccccc; }")
        self._btn_search.setToolTip(
            "The numbers only: how many shots fall inside the band, and when.\n"
            "No pictures are looked for, so this is much faster over many days.")
        self._btn_search.clicked.connect(lambda _c=False: self._start_search(False))
        load_row.addWidget(self._btn_search, 1)

        self._btn_load_images = QPushButton("🖼  Load images")
        self._btn_load_images.setFixedHeight(32)
        self._btn_load_images.setStyleSheet(
            "QPushButton { background: #2d7dff; color: #fff; font-weight: 700; "
            "border-radius: 4px; font-size: 13px; }"
            "QPushButton:hover { background: #1a6aee; }"
            "QPushButton:disabled { background: #aaa; }")
        self._btn_load_images.setToolTip(
            "The numbers AND the picture of every day, for every selected camera.\n"
            "With the data already loaded it only looks for the pictures — the "
            "archiver is not read again.")
        self._btn_load_images.clicked.connect(lambda _c=False: self._start_search(True))
        load_row.addWidget(self._btn_load_images, 1)
        ll.addLayout(load_row)

        # How far along, and roughly how much is left — a search over many days and
        # cameras is minutes long.
        self._prog = QProgressBar()
        self._prog.setVisible(False)
        self._prog.setTextVisible(True)
        self._prog.setFormat("")
        self._prog.setRange(0, 0)
        self._prog.setStyleSheet(
            "QProgressBar { border: 1px solid #c3cbd6; border-radius: 3px; "
            "background: #ffffff; color: #16202c; font-size: 10px; "
            "text-align: center; }"
            "QProgressBar::chunk { background: #9fc4f5; }")
        # Stop sits on the bar's own row and only while a search owns the bar: what
        # has already arrived stays in the table, like the Workshop bar's Stop.
        prog_row = QHBoxLayout()
        prog_row.setSpacing(4)
        prog_row.addWidget(self._prog, 1)
        self._btn_search_stop = QPushButton("Stop")
        self._btn_search_stop.setStyleSheet(_STOP_BTN_QSS)
        self._btn_search_stop.setToolTip(
            "Stop this Load data / Load images — the rows already in the table stay")
        self._btn_search_stop.setVisible(False)
        self._btn_search_stop.clicked.connect(self._on_search_stop)
        prog_row.addWidget(self._btn_search_stop)
        ll.addLayout(prog_row)

        # WHAT is being read right now, on its own wrapping line: the panel is 275 px
        # wide and a progress bar cannot wrap its own text, so "reading PV data ·
        # 2026-09-02 · 2/3 PV(s)" written on the bar came out cut at both ends.
        self._prog_lbl = QLabel("")
        self._prog_lbl.setVisible(False)
        self._prog_lbl.setWordWrap(True)
        self._prog_lbl.setStyleSheet("font-size: 10px; color: #555;")
        ll.addWidget(self._prog_lbl)

        # The status line for something that went wrong outside a search — a
        # settings file that could not be written. Hidden while all is well.
        self._warn_lbl = QLabel("")
        self._warn_lbl.setVisible(False)
        self._warn_lbl.setWordWrap(True)
        self._warn_lbl.setStyleSheet(
            "QLabel { font-size: 10px; color: #8d1c12; background: #fdecea;"
            " border: 1px solid #e3b5b0; border-radius: 3px; padding: 2px 4px; }")
        ll.addWidget(self._warn_lbl)
        _pending = getattr(self, "_state_warn_pending", None)
        if _pending:
            self._state_warned = True
            self._warn_lbl.setText("⚠ Settings could not be saved — see the Log.")
            self._warn_lbl.setToolTip(_pending)
            self._warn_lbl.setVisible(True)

        # ── PV list state ─────────────────────────────────────────────────
        # ONE ordered list of picked PVs. Each entry carries its own "filter"
        # flag: checked = the search filters on it (target ± tolerance),
        # unchecked = its value is only displayed on the results/images.
        # _pv_cfg [{col, target, tol, filter}] and _pv_hidden are set up (and
        # restored from the saved state) in __init__ — clearing them here would
        # throw the operator's PV list away on every restart.
        self._pv_rows: list[dict] = []            # widgets, parallel to _pv_cfg

        # ══════════════════ Group: PVs ══════════════════════════════════════
        # WHICH PVs is one question and it is asked in one place: the Image Slider's
        # own picker, opened by this button. The search box that used to sit here had
        # its own copy of the channel list and its own names for the PVs it added, so
        # a PV added in one tab was unknown in the other. Now both read the shared
        # registry (is_t.pv_registry_save) — this panel keeps only what is ITS OWN:
        # which PVs the search filters on, and the band each one is judged against.
        ll = s_pv.body_layout
        self._btn_pv_cfg = QPushButton("⚙  Configure PVs")
        self._btn_pv_cfg.setToolTip(
            "Choose which PVs to search and show — the Image Slider's own picker,\n"
            "so a PV added or renamed in one tab is the same PV in the other.\n"
            "A PV with its eye open gets a row below; tick that row to search by it\n"
            "(± value, ± %, range, above or below), leave it unticked to only\n"
            "show its value.")
        self._btn_pv_cfg.clicked.connect(self._open_pv_config)
        ll.addWidget(self._btn_pv_cfg)

        # One table row per picked PV (the conditions table, _PvCondTable). Hidden
        # while there is no PV: an empty table is only a heading.
        self._pv_table_sf = _PvCondTable()
        self._pv_table_sf.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._pv_table_sf.customContextMenuRequested.connect(self._on_pv_table_menu)
        self._pv_table_sf.setVisible(False)
        ll.addWidget(self._pv_table_sf)

        # ══════════════════ Group: SAVE & SEND ══════════════════════════════
        ll = s_srch.body_layout

        # What the buttons below act on — no longer a choice, a statement. It was a
        # combo that stayed greyed out (and so without a tooltip) until a day was
        # opened, which nobody could make sense of (user, 22.12.2026). Now: picked
        # ranges in the day window win while that window is open; otherwise the
        # selected days, or all of them. The line says which, with the counts.
        self._acts_on_lbl = QLabel("")
        self._acts_on_lbl.setWordWrap(True)
        self._acts_on_lbl.setStyleSheet(
            "QLabel { color: #16202c; background: #eef1f5; border: 1px solid #c9d0d8; "
            "border-radius: 4px; padding: 3px 6px; }")
        self._acts_on_lbl.setToolTip(_TT_ACTS_ON)
        ll.addWidget(self._acts_on_lbl)

        # Where the found shots go next — one row, so "send this on" is one place
        # to look. The three stay in place and grey out instead of disappearing: a
        # row whose buttons come and go moves the ones beside them under the
        # pointer.
        send_row = QHBoxLayout(); send_row.setSpacing(3)
        self._btn_open_finder = QPushButton("➤ Image Finder")
        self._btn_open_finder.setEnabled(False)
        self._btn_open_finder.setStyleSheet(_SEND_BTN_QSS)
        self._btn_open_finder.clicked.connect(self._on_send_to_finder)
        send_row.addWidget(self._btn_open_finder, 1)

        self._btn_open_slider = QPushButton("➤ Image Slider")
        self._btn_open_slider.setEnabled(False)
        self._btn_open_slider.setStyleSheet(_SEND_BTN_QSS)
        self._btn_open_slider.clicked.connect(self._on_send_to_slider)
        send_row.addWidget(self._btn_open_slider, 1)

        self._btn_send_workshop = QPushButton("➤ Workshop")
        self._btn_send_workshop.setEnabled(False)
        self._btn_send_workshop.setStyleSheet(_SEND_BTN_QSS)
        self._btn_send_workshop.clicked.connect(self._send_to_workshop)
        send_row.addWidget(self._btn_send_workshop, 1)
        ll.addLayout(send_row)
        # Progress of a send to the Workshop: looking the frames up, then reading
        # them. The window keeps answering meanwhile; Stop keeps what has arrived.
        self._wk_bar = BusyBar(self)
        ll.addWidget(self._wk_bar)
        from busy_bar import JobRunner
        self._wk_find = JobRunner(self, self._wk_bar)
        self._wk_find_busy = False

        self._btn_save_results = QPushButton("💾  Save images")
        self._btn_save_results.setEnabled(False)
        self._btn_save_results.setToolTip(
            "Save what the line above says — opens a window with the choices: how many\n"
            "images of each range or day, original files or as on screen, one sheet\n"
            "(grid) or one file each, PNG / JPEG / PDF / GIF, with a preview.")
        self._btn_save_results.clicked.connect(self._on_save_images)
        ll.addWidget(self._btn_save_results)

        # ══════════════════ Group: IMAGE / DISPLAY ══════════════════════════
        ll = s_disp.body_layout

        grad_row = QHBoxLayout()
        grad_row.addWidget(QLabel("Gradient:"))
        self._gradient_cb = _NoScrollComboBox()
        GRADIENT_NAMES = [
            "Grayscale", "Gradient", "Binary", "False Colors", "Rainbow", "Hot",
            "Black and White", "Viridis", "Plasma", "Inferno", "Jet", "Turbo"
        ]
        for name in GRADIENT_NAMES:
            self._gradient_cb.addItem(name)
        self._gradient_cb.setCurrentText("Gradient")
        self._gradient_cb.setStyleSheet(
            "QComboBox { padding: 3px 6px; background: #fff; "
            "border: 1px solid #ccc; border-radius: 4px; }")
        self._gradient_cb.currentIndexChanged.connect(self._on_gradient_changed)
        grad_row.addWidget(self._gradient_cb, 1)
        ll.addLayout(grad_row)

        # Contrast / Brightness / Gamma — the Image Slider's three-row block, control
        # for control. Moving a slider re-renders the previewed frame, which is a read
        # off the share, so the three of them share one debounce instead of firing on
        # every pixel of a drag.
        self._bc_debounce = QTimer(self)
        self._bc_debounce.setSingleShot(True)
        self._bc_debounce.setInterval(120)
        self._bc_debounce.timeout.connect(self._reshow_preview)

        # CONTRAST. Its Auto box is the percentile auto-stretch this tab used to show as
        # a separate "Auto stretch" checkbox — the same operation, now sitting on the row
        # it overrides, the way the Slider has always had it. Absolute scale stays the
        # default (see img_scale): one palette colour = one intensity, so frames and
        # cameras are comparable. Auto buys legibility on the dim cameras and pays with
        # that comparability, which is why it is a visible switch and off by default.
        row_con = QHBoxLayout()
        self._lbl_contrast_name = QLabel("Con:")
        self._lbl_contrast_name.setMinimumWidth(_BC_NAME_W)
        self._lbl_contrast_name.setToolTip(_TT_CONTRAST)
        row_con.addWidget(self._lbl_contrast_name)
        self._contrast_slider = QSlider(Qt.Orientation.Horizontal)
        self._contrast_slider.setRange(img_scale.CONTRAST_MIN, img_scale.CONTRAST_MAX)
        self._contrast_slider.setValue(0)
        self._contrast_slider.setToolTip(_TT_CONTRAST)
        self._contrast_slider.valueChanged.connect(self._on_contrast_slider_changed)
        # The manual value to come back to when Auto is switched off — the greyed-out
        # slider is overwritten while Auto is on (see _park_auto_bc).
        self._contrast_manual = 0
        row_con.addWidget(self._contrast_slider, 1)
        self._lbl_contrast_val = _bc_value_label("0", _TT_CONTRAST)
        row_con.addWidget(self._lbl_contrast_val)
        self._btn_contrast_reset = QPushButton("↺")
        self._btn_contrast_reset.setFixedWidth(26)
        self._btn_contrast_reset.setToolTip("Reset contrast")
        self._btn_contrast_reset.clicked.connect(self._reset_contrast_slider)
        row_con.addWidget(self._btn_contrast_reset)
        self._cb_auto_stretch = QCheckBox("Auto")
        self._cb_auto_stretch.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_auto_stretch.setToolTip(
            "Auto contrast — stretch each frame over its own p0.5–p99.5 window. "
            "Overrides the Contrast slider.\n"
            "OFF: absolute scale — pixel value / camera full scale. Brightness is "
            "comparable between frames and between cameras.\n"
            "ON: a dim frame becomes readable, but colours no longer mean the same "
            "intensity from frame to frame.\n"
            "Binary and False Colors are copies of the NI viewer's palettes: leave "
            "this OFF to see them as NI shows them.")
        self._cb_auto_stretch.toggled.connect(self._on_auto_stretch_toggled)
        row_con.addWidget(self._cb_auto_stretch)
        ll.addLayout(row_con)

        # BRIGHTNESS — an additive offset, never a gain (that is what Contrast is).
        # Its Auto box is the auto LEVEL: the same p0.5–p99.5 window as Auto contrast,
        # placed on the data. No additive rule can do that job — a shift cannot spread a
        # narrow range — which is why Auto brightness and Auto contrast are one pass and
        # ticking both does not level the frame twice.
        row_bri = QHBoxLayout()
        self._lbl_bright_name = QLabel("Bri:")
        self._lbl_bright_name.setMinimumWidth(_BC_NAME_W)
        self._lbl_bright_name.setToolTip(_TT_BRIGHTNESS)
        row_bri.addWidget(self._lbl_bright_name)
        self._bright_slider = QSlider(Qt.Orientation.Horizontal)
        self._bright_slider.setRange(img_scale.BRIGHTNESS_MIN, img_scale.BRIGHTNESS_MAX)
        self._bright_slider.setValue(0)
        self._bright_slider.setToolTip(_TT_BRIGHTNESS)
        self._bright_slider.valueChanged.connect(self._on_bright_slider_changed)
        self._bright_manual = 0
        row_bri.addWidget(self._bright_slider, 1)
        self._lbl_bright_val = _bc_value_label("0", _TT_BRIGHTNESS)
        row_bri.addWidget(self._lbl_bright_val)
        self._btn_bright_reset = QPushButton("↺")
        self._btn_bright_reset.setFixedWidth(26)
        self._btn_bright_reset.setToolTip("Reset brightness")
        self._btn_bright_reset.clicked.connect(self._reset_bright_slider)
        row_bri.addWidget(self._btn_bright_reset)
        self._cb_bright_auto = QCheckBox("Auto")
        self._cb_bright_auto.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_bright_auto.setToolTip(
            "Auto brightness — auto level: the frame's p0.5–p99.5 window mapped onto "
            "the full range. Overrides the Brightness slider.\n"
            "Per-frame, so it gives up comparability the same way Auto contrast does.")
        self._cb_bright_auto.toggled.connect(self._on_bright_auto_toggled)
        row_bri.addWidget(self._cb_bright_auto)
        ll.addLayout(row_bri)

        # GAMMA — the third member of the pattern, and the only one that does NOT cost
        # comparability: the curve depends on the pixel value alone, so one colour still
        # means one intensity (see img_scale). It is the answer to "the absolute scale is
        # right but the frame is dark" that Auto contrast answers by giving that up.
        row_gam = QHBoxLayout()
        self._lbl_gamma = QLabel("Gam:")
        self._lbl_gamma.setMinimumWidth(_BC_NAME_W)
        self._lbl_gamma.setToolTip(_TT_GAMMA)
        row_gam.addWidget(self._lbl_gamma)
        self._gamma_slider = QSlider(Qt.Orientation.Horizontal)
        self._gamma_slider.setRange(img_scale.GAMMA_SLIDER_MIN, img_scale.GAMMA_SLIDER_MAX)
        self._gamma_slider.setValue(img_scale.GAMMA_SLIDER_NEUTRAL)
        self._gamma_slider.setToolTip(_TT_GAMMA)
        self._gamma_slider.valueChanged.connect(self._on_gamma_slider_changed)
        self._gamma_manual = img_scale.GAMMA_SLIDER_NEUTRAL
        row_gam.addWidget(self._gamma_slider, 1)
        self._lbl_gamma_val = _bc_value_label("1.00", _TT_GAMMA)
        row_gam.addWidget(self._lbl_gamma_val)
        self._btn_gamma_reset = QPushButton("↺")
        self._btn_gamma_reset.setFixedWidth(26)
        self._btn_gamma_reset.setToolTip("Reset gamma to 1.00 (linear)")
        self._btn_gamma_reset.clicked.connect(self._reset_gamma_slider)
        row_gam.addWidget(self._btn_gamma_reset)
        self._cb_gamma_auto = QCheckBox("Auto")
        self._cb_gamma_auto.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_gamma_auto.setToolTip(
            "Auto gamma — the curve that lands THIS frame's median at "
            f"{int(img_scale.AUTO_GAMMA_TARGET * 100)} % of the range.\n"
            "Per-frame, so it overrides the slider and gives up comparability, same as "
            "Auto contrast.")
        self._cb_gamma_auto.toggled.connect(self._on_gamma_auto_toggled)
        row_gam.addWidget(self._cb_gamma_auto)
        ll.addLayout(row_gam)
        # All three rows exist now, so put them in the state their checkboxes call for.
        self._sync_bc_enabled()

        # ROTATION — the Image Slider's row: turns only the picture inside its frame.
        # One angle per CAMERA (a camera mounted on its side stays turned whichever
        # day is shown); the controls show the camera of the result tab in front, and
        # the angles are remembered across restarts (22.12.2026).
        row_rot = QHBoxLayout()
        self._lbl_rotation = QLabel("Rot:")
        self._lbl_rotation.setMinimumWidth(_BC_NAME_W)
        self._lbl_rotation.setToolTip(_TT_ROTATION)
        row_rot.addWidget(self._lbl_rotation)
        self._rotation_slider = QSlider(Qt.Orientation.Horizontal)
        self._rotation_slider.setRange(0, 359)
        self._rotation_slider.setValue(0)
        self._rotation_slider.setToolTip(_TT_ROTATION)
        self._rotation_slider.valueChanged.connect(self._on_rotation_slider_changed)
        row_rot.addWidget(self._rotation_slider, 1)
        self._rotation_sb = QSpinBox()
        self._rotation_sb.setRange(0, 359)
        self._rotation_sb.setSuffix("°")
        self._rotation_sb.setWrapping(True)
        self._rotation_sb.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._rotation_sb.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._rotation_sb.setToolTip(_TT_ROTATION)
        # Same width as the value readouts above, so the numbers form one column.
        self._rotation_sb.setFixedWidth(max(
            _BC_VALUE_W, self._rotation_sb.fontMetrics().horizontalAdvance("359°") + 14))
        self._rotation_sb.valueChanged.connect(self._on_rotation_box_changed)
        row_rot.addWidget(self._rotation_sb)
        self._btn_rotation_reset = QPushButton("↺")
        self._btn_rotation_reset.setFixedWidth(26)
        self._btn_rotation_reset.setToolTip("Reset rotation to 0°")
        self._btn_rotation_reset.clicked.connect(lambda: self._set_rotation_preset(0))
        row_rot.addWidget(self._btn_rotation_reset)
        # "Whole" sits in the Auto column, as in the Image Slider.
        self._cb_rot_fit = QCheckBox("Whole")
        self._cb_rot_fit.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_rot_fit.setToolTip(_TT_ROT_FIT)
        _col_w = max(cb.sizeHint().width() for cb in
                     (self._cb_auto_stretch, self._cb_bright_auto,
                      self._cb_gamma_auto, self._cb_rot_fit))
        for cb in (self._cb_auto_stretch, self._cb_bright_auto,
                   self._cb_gamma_auto, self._cb_rot_fit):
            cb.setMinimumWidth(_col_w)
        self._cb_rot_fit.toggled.connect(lambda _on: self._on_rotation_changed())
        row_rot.addWidget(self._cb_rot_fit)
        ll.addLayout(row_rot)
        # The quarter turns, under the slider (on the Rot row they cut the slider short).
        row_rot_presets = QHBoxLayout()
        row_rot_presets.addSpacing(_BC_NAME_W + row_rot_presets.spacing())
        self._rot_preset_btns = []
        for _deg in (90, 180, 270):
            _b = QPushButton(f"{_deg}°")
            _b.setFixedWidth(_b.fontMetrics().horizontalAdvance("270°") + 30)
            _b.setToolTip(f"Rotate the picture to {_deg}° (clockwise)")
            _b.setStyleSheet("QPushButton { color: #111; }")
            _b.clicked.connect(lambda _c=False, d=_deg: self._set_rotation_preset(d))
            row_rot_presets.addWidget(_b)
            self._rot_preset_btns.append(_b)
        row_rot_presets.addStretch()
        ll.addLayout(row_rot_presets)

        # What the displayed intensities MEAN — peak in raw counts, how much of the
        # camera's full scale that is, the sensor depth, and which mapping produced the
        # picture. A dark frame is then readable as "3 % of full scale" instead of as a
        # broken render.
        self._scale_note_lbl = QLabel("")
        self._scale_note_lbl.setStyleSheet(
            "font-size: 10px; color: #666; padding: 1px 0; background: transparent;")
        self._scale_note_lbl.setWordWrap(True)
        ll.addWidget(self._scale_note_lbl)

        # ══════════════════ Group: LOG ══════════════════════════════════════
        ll = s_log.body_layout
        self._log_box = QPlainTextEdit()
        self._log_box.setReadOnly(True)
        self._log_box.setMaximumHeight(140)
        self._log_box.setStyleSheet("font-family:Consolas,monospace;font-size:10px;")
        self._log_box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        ll.addWidget(self._log_box)
        # Archiver results of past windows are kept on disk (PvDiskCache); this is
        # the way to throw them away. Also in the results table's right-click menu.
        cache_row = QHBoxLayout()
        cache_row.setSpacing(4)
        self._btn_clear_cache = QPushButton("Clear archiver cache")
        self._btn_clear_cache.setStyleSheet(_SMALL_BTN_QSS)
        self._btn_clear_cache.setToolTip(
            "Remove the archiver results kept on disk for past time windows.\n"
            "The next search of such a window reads the archiver again.")
        self._btn_clear_cache.clicked.connect(self._clear_pv_disk_cache)
        cache_row.addWidget(self._btn_clear_cache)
        cache_row.addStretch(1)
        ll.addLayout(cache_row)

        panel_lay.addStretch(1)
        left_scroll.setWidget(lw)

        # ════ RIGHT PANEL ═════════════════════════════════════════════════════
        rw = QWidget()
        rl = QVBoxLayout(rw)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)

        hdr_row = QHBoxLayout()
        self._result_lbl = QLabel("Results")
        self._result_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        hdr_row.addWidget(self._result_lbl)
        hdr_row.addStretch(1)
        self._btn_clear_results = QPushButton("🗑  Clear table")
        self._btn_clear_results.setStyleSheet("font-size: 11px; padding: 2px 8px;")
        self._btn_clear_results.setToolTip(
            "Empty the results table and drop its camera tabs.\n"
            "Time window, PV list and camera selection are kept.")
        self._btn_clear_results.clicked.connect(self._clear_results)
        hdr_row.addWidget(self._btn_clear_results)
        rl.addLayout(hdr_row)

        # One results tab per searched camera, each holding that camera's day rows.
        # With a single camera the tab bar is hidden, so the common case looks exactly
        # like the plain table it replaced.
        self._results_tabs = QTabWidget()
        self._results_tabs.setDocumentMode(True)
        self._results_tabs.currentChanged.connect(self._on_result_tab_changed)

        # The day rows have the whole area to themselves; the shots of ONE opened day
        # live in a window of their own (_build_day_window), which can be moved aside,
        # made big or left open next to the results. The picked shot is still drawn in
        # the preview on the right — the window carries the list and the day's curve,
        # nothing else.
        rl.addWidget(self._results_tabs, 1)
        rl.addWidget(self._build_compare_panel())
        self._day_panel = self._build_day_panel()
        self._day_window = self._build_day_window(self._day_panel)
        self._rebuild_result_tabs([None])

        # The strip that hides / shows the left panel, flush against its right edge —
        # the Image Slider's strip, but remembered in THIS tab's own state file
        # (shotfinder_ui_state.json, "left_panel_hidden"), never shared with the
        # Slider's (user, 22.12.2026).
        self._left_scroll = left_scroll
        self._panel_strip = _get_slider_module()._PanelToggleStrip()
        self._panel_strip.clicked.connect(self._toggle_left_panel)
        left_wrap = QWidget()
        lw_lay = QHBoxLayout(left_wrap)
        lw_lay.setContentsMargins(0, 0, 0, 0)
        lw_lay.setSpacing(0)
        lw_lay.addWidget(left_scroll)
        lw_lay.addWidget(self._panel_strip)
        self._left_wrap = left_wrap
        self._left_panel_hidden = bool(
            (getattr(self, "_ui_state", {}) or {}).get("left_panel_hidden", False))
        left_scroll.setVisible(not self._left_panel_hidden)
        self._panel_strip.set_panel_shown(not self._left_panel_hidden)

        root_layout.addWidget(left_wrap)
        root_layout.addWidget(rw, 1)

        # Preview panel: the picture, and under it (when ticked) how many of the
        # found shots came at which value of the searched PV.
        pv_col = QWidget()
        pv_lay = QVBoxLayout(pv_col)
        pv_lay.setContentsMargins(0, 0, 0, 0)
        pv_lay.setSpacing(4)
        self._preview_widget = _PreviewWidget()
        self._preview_widget.setMinimumHeight(200)
        pv_lay.addWidget(self._preview_widget, 1)

        # Its own light strip: on the window ground (black under Windows dark mode)
        # the dark checkbox text would vanish.
        hist_strip = QWidget()
        hist_strip.setObjectName("histStrip")
        hist_strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        hist_strip.setStyleSheet(
            "QWidget#histStrip { background: #f3f3f3; border-radius: 3px; }")
        hist_bar = QHBoxLayout(hist_strip)
        hist_bar.setContentsMargins(4, 2, 4, 2)
        hist_bar.setSpacing(6)
        st = getattr(self, "_ui_state", {}) or {}
        self._cb_hist = QCheckBox("Shot histogram")
        self._cb_hist.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_hist.setToolTip(
            "Under the picture: how many of the found shots of the picked day(s)\n"
            "came at which value of the searched PV, and a count per whole unit.")
        self._cb_hist.setChecked(bool(st.get("hist_on", False)))
        hist_bar.addWidget(self._cb_hist)
        self._hist_bin_lbl = QLabel("bar width")
        self._hist_bin_lbl.setStyleSheet(
            "QLabel { font-size: 11px; color: #16202c; background: transparent; }"
            "QLabel:disabled { color: #8d8d8d; }")
        hist_bar.addWidget(self._hist_bin_lbl)
        self._hist_bin_cb = _NoScrollComboBox()
        for b in SHOT_HIST_BINS:
            self._hist_bin_cb.addItem(f"{b:g}", b)
        self._hist_bin_cb.setStyleSheet(self._PV_MODE_QSS)
        self._hist_bin_cb.setToolTip("Width of one bar, in the unit of the PV")
        try:
            saved_bin = float(st.get("hist_bin", 0.2))
        except (TypeError, ValueError):
            saved_bin = 0.2
        self._hist_bin_cb.setCurrentIndex(
            next((i for i, b in enumerate(SHOT_HIST_BINS)
                  if abs(b - saved_bin) < 1e-9), 0))
        hist_bar.addWidget(self._hist_bin_cb)
        self._cb_hist_log = QCheckBox("Log scale")
        self._cb_hist_log.setStyleSheet(_CHECKBOX_STYLE)
        self._cb_hist_log.setToolTip(
            "Shot axis in decades (1, 10, 100, 1000): a bar of 1 shot stays\n"
            "visible beside one of 2000. An empty bar shows nothing.")
        self._cb_hist_log.setChecked(bool(st.get("hist_log", False)))
        hist_bar.addWidget(self._cb_hist_log)
        hist_bar.addStretch(1)
        pv_lay.addWidget(hist_strip)

        self._shot_hist = _ShotHistogram()
        self._shot_hist.setFixedHeight(210)
        self._shot_hist.set_log(self._cb_hist_log.isChecked())
        self._shot_hist.bin_clicked.connect(self._open_bin_shots)
        self._bin_window = None          # the list of one bar's shots, built on first use
        self._bin_shots: "list[tuple]" = []
        pv_lay.addWidget(self._shot_hist)
        self._cb_hist.toggled.connect(self._on_hist_toggled)
        self._hist_bin_cb.currentIndexChanged.connect(self._on_hist_bin_changed)
        self._cb_hist_log.toggled.connect(self._on_hist_log_toggled)
        self._apply_hist_visibility()
        root_layout.addWidget(pv_col, 1)

        # Init — SBW4 is what a FIRST run starts with; a list restored from the saved
        # state wins over it. This line used to assign unconditionally, which quietly
        # threw the restored list away at the end of the build. Unticked: no PV
        # condition is on until the operator ticks one.
        if not self._pv_cfg:
            self._pv_cfg = [{"col": "sbw4", "target": 10.0, "tol": 0.0,
                             "filter": False}]
        # ...and the picker has to come up with the same PVs ticked, or a first run
        # would open it on an empty list while a row was on the panel.
        if not self._pv_registered:
            self._pv_registered = [self._name_for_col(c["col"])
                                   for c in self._pv_cfg]
        self._rebuild_pv_rows()
        self._update_date_info()
        QTimer.singleShot(300, self._load_cameras)
        # Warm the shared channel listing (~9700 names) so the picker opens ready
        # instead of downloading while the operator looks at an empty list. Cached
        # process-wide by cpva.fetch_channels_cached, so the Slider's picker and this
        # one download it once between them.
        QTimer.singleShot(400, self._warm_channel_list)

    def _build_compare_panel(self) -> QWidget:
        """Under the results: the shots pinned for comparison, one column each, the
        PVs down the side and the difference of every later shot to the first one.
        Hidden while nothing is pinned (right-click a day row → Pin for compare)."""
        box = QWidget()
        box.setObjectName("cmpBox")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        box.setStyleSheet("QWidget#cmpBox { background: #f3f5f8; border: 1px solid "
                          "#d5dae1; border-radius: 3px; }")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(6)
        self._cmp_title = QLabel("Compare")
        self._cmp_title.setStyleSheet("QLabel { font-weight: 700; font-size: 12px; "
                                      "color: #16202c; background: transparent; }")
        head.addWidget(self._cmp_title)
        self._btn_cmp_send = QPushButton("➤ Send pinned to Slider")
        self._btn_cmp_send.setStyleSheet(_SMALL_BTN_QSS)
        self._btn_cmp_send.setToolTip("Every pinned shot to the Image Slider, as one set")
        self._btn_cmp_send.clicked.connect(self._send_pins_to_slider)
        head.addWidget(self._btn_cmp_send)
        self._btn_cmp_clear = QPushButton("Unpin all")
        self._btn_cmp_clear.setStyleSheet(_SMALL_BTN_QSS)
        self._btn_cmp_clear.clicked.connect(self._unpin_all)
        head.addWidget(self._btn_cmp_clear)
        head.addStretch(1)
        lay.addLayout(head)
        self._cmp_table = _ResultsTable(0, 1)
        self._cmp_table.setStyleSheet(_TABLE_QSS)
        self._cmp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._cmp_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._cmp_table.verticalHeader().setVisible(False)
        self._cmp_table.setWordWrap(False)
        self._cmp_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._cmp_table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self._cmp_table, 0, Qt.AlignmentFlag.AlignLeft)
        self._cmp_box = box
        box.setVisible(False)
        return box

    # ── RESULT TABS (one per searched camera) ─────────────────────────────────
    #
    # A search runs over every camera in "Selected cameras", and each gets its own tab
    # holding a row per searched day. The rest of the tab works on whichever one is in
    # front: `_table` and `_day_results` resolve to the visible tab, so preview, save,
    # send-to-Slider and the shot dialog need no notion of tabs at all — and the row
    # index → result index alignment they rely on stays inside one camera.

    # ── OPENED DAY (shots of one day, in a window of its own) ─────────────────

    def _build_day_panel(self) -> QWidget:
        """The shot list of ONE opened day, plus that day's PV curve beside it.

        It fills a window of its own (_build_day_window). The picture of the picked shot
        goes to the preview on the right of the main window — the same place a day row
        uses — so the window carries the list and the curve and nothing else."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(3)

        # No header line and no ✕ here — the window's own title bar says which day and
        # camera this is, and closes it. No Open/Save buttons either: they exist once,
        # in the panel's Save & Send group, where the Acts on line says whether they
        # mean the days or the ranges picked here.
        self._day_table = _ResultsTable(0, 1, measure_last=False)
        self._day_table.setWordWrap(False)
        self._day_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._day_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._day_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._day_table.setAlternatingRowColors(True)
        self._day_table.setStyleSheet(_TABLE_QSS)
        self._day_table.verticalHeader().setVisible(False)
        self._day_table.selectionModel().selectionChanged.connect(self._show_day_shot)
        # A single click only picks the shot (preview + the line on the curve); the
        # folder is opened by a DOUBLE click, anywhere on the row.
        self._day_table.doubleClicked.connect(self._on_day_row_double_clicked)

        # The shot list is narrow (its columns fit their contents), so the rest of the
        # width goes to the day's PV curve — where in the day this shot sits.
        self._day_split = QSplitter(Qt.Orientation.Horizontal)
        self._day_split.setChildrenCollapsible(False)
        self._day_split.addWidget(self._day_table)
        self._day_graph_host = QWidget()
        self._day_graph_lay = QVBoxLayout(self._day_graph_host)
        self._day_graph_lay.setContentsMargins(0, 0, 0, 0)
        self._day_graph_lay.setSpacing(2)
        self._day_graph_placeholder = QLabel("")
        self._day_graph_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._day_graph_placeholder.setStyleSheet("color: #777; font-size: 11px;")
        self._day_graph_lay.addWidget(self._day_graph_placeholder)

        # The shot walker, under the curve: one step of the handle is one shot of the
        # list. It only moves the selection in the table — the picture, the caption
        # and the line on the curve are then drawn by the one funnel every other way
        # of picking a shot goes through (_show_day_shot).
        #
        # Built here and not in _ensure_day_graph so it exists before matplotlib is
        # imported; the canvas and its toolbar are INSERTED above it.
        self._day_slider = QSlider(Qt.Orientation.Horizontal)
        self._day_slider.setRange(0, 0)
        self._day_slider.setEnabled(False)
        self._day_slider.setSingleStep(1)
        self._day_slider.setPageStep(5)
        # Navigation, not a setting: the wheel walks the shots without having to click
        # the track first (see install_wheel_guard).
        self._day_slider.setProperty("wheelAlways", True)
        self._day_slider.setToolTip("Walk the shots of this day")
        self._day_slider.valueChanged.connect(self._on_day_slider_changed)
        self._day_slider.sliderPressed.connect(self._on_day_slider_pressed)
        self._day_slider.sliderReleased.connect(self._on_day_slider_released)
        self._day_graph_lay.addWidget(self._day_slider)

        # RANGES — what Send / Save act on while this window is open (22.12.2026).
        # A range is a stretch of time of one day; they pile up over several days
        # and are listed in the ranges table under the list and the curve. Dragging
        # with the left button over the curve makes one; these four make one the
        # quick way from the shot on screen.
        pick_row = QHBoxLayout()
        pick_row.setSpacing(4)
        for text, tip, fn in (
                ("From here", "The shot on screen starts a new range — then pick the "
                              "last shot and press To here", self._range_from_here),
                ("To here", "The shot on screen ends the range started with From here "
                            "(without From here: from the first shot of the day)",
                 self._range_to_here),
                ("Whole day", "One range over every shot of this day",
                 self._range_whole_day),
                ("This shot", "A range of just the shot on screen",
                 self._range_this_shot)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setStyleSheet(_SMALL_BTN_QSS)
            b.clicked.connect(fn)
            pick_row.addWidget(b)
        # What the From here mark is waiting for, or how to drag one on the curve.
        self._day_pick_lbl = QLabel("")
        self._day_pick_lbl.setStyleSheet(
            "QLabel { color: #10243c; background: transparent; font-size: 11px; }")
        pick_row.addWidget(self._day_pick_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        pick_row.addStretch(1)
        self._day_graph_lay.addLayout(pick_row)
        self._day_table.menu_hook = self._day_menu_hook

        # Reading ahead starts a moment after the handle stops moving, so a drag is
        # not competing with itself for the share.
        self._day_prefetch_timer = QTimer(self)
        self._day_prefetch_timer.setSingleShot(True)
        self._day_prefetch_timer.timeout.connect(self._run_preview_prefetch)
        # The time labels are spaced by the width the curve actually has, so the
        # spacing is picked again once a resize has settled.
        self._day_xaxis_timer = QTimer(self)
        self._day_xaxis_timer.setSingleShot(True)
        self._day_xaxis_timer.timeout.connect(self._retick_day_xaxis)

        self._day_split.addWidget(self._day_graph_host)
        self._day_split.setStretchFactor(0, 2)
        self._day_split.setStretchFactor(1, 3)
        # Sized for real on the first open (_show_day_panel) — a size hint alone
        # leaves the table narrower than its own columns and hides the last cell
        # behind a scrollbar.
        self._day_hsplit_sized = False
        # The list and the curve on top, the picked ranges under them.
        self._day_vsplit = QSplitter(Qt.Orientation.Vertical)
        self._day_vsplit.setChildrenCollapsible(False)
        self._day_vsplit.addWidget(self._day_split)
        self._day_vsplit.addWidget(self._build_ranges_box())
        self._day_vsplit.setStretchFactor(0, 3)
        self._day_vsplit.setStretchFactor(1, 1)
        lay.addWidget(self._day_vsplit, 1)
        return w

    # ── the ranges table, under the shot list and the curve ───────────────────
    _RG_COLS = ("#", "Day", "From", "To", "Length", "Shots", "Images", "Taken",
                "Mean", "Min", "Max", "")
    _RG_C_NO, _RG_C_DAY, _RG_C_FROM, _RG_C_TO, _RG_C_LEN, _RG_C_SHOTS, \
        _RG_C_IMG, _RG_C_TAKEN, _RG_C_MEAN, _RG_C_MIN, _RG_C_MAX, _RG_C_DEL = range(12)

    def _build_ranges_box(self) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(4)
        t = QLabel("Ranges")
        t.setStyleSheet("QLabel { color: #16202c; font-weight: 700; "
                        "background: transparent; }")
        head.addWidget(t)
        self._ranges_sum_lbl = QLabel("")
        self._ranges_sum_lbl.setStyleSheet(
            "QLabel { color: #10243c; background: #eef1f5; border: 1px solid #d5dae1;"
            " border-radius: 3px; padding: 2px 6px; font-size: 11px; }")
        head.addWidget(self._ranges_sum_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self._btn_range_undo = QPushButton("Undo")
        self._btn_range_undo.setToolTip("Take back the last change of the ranges "
                                        "(Ctrl+Z)")
        self._btn_range_undo.clicked.connect(self._range_undo_last)
        self._btn_range_renum = QPushButton("Renumber")
        self._btn_range_renum.setToolTip(
            "Number the ranges 1, 2, 3… again in time order, closing the gaps left "
            "by removed ones. Otherwise a number stays with its range.")
        self._btn_range_renum.clicked.connect(self._range_renumber)
        self._btn_range_clear = QPushButton("Clear all")
        self._btn_range_clear.setToolTip("Remove every range, of every day (Undo "
                                         "brings them back)")
        self._btn_range_clear.clicked.connect(self._range_clear_all)
        for b in (self._btn_range_undo, self._btn_range_renum, self._btn_range_clear):
            b.setStyleSheet(_SMALL_BTN_QSS)
            head.addWidget(b)
        v.addLayout(head)

        tbl = QTableWidget(0, len(self._RG_COLS))
        tbl.setHorizontalHeaderLabels(list(self._RG_COLS))
        tbl.setStyleSheet(_TABLE_QSS)
        tbl.setAlternatingRowColors(True)
        tbl.verticalHeader().setVisible(False)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setWordWrap(False)
        hh = tbl.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(False)
        tips = {
            self._RG_C_NO: "The range's number — it stays with the range (Renumber "
                           "closes the gaps)",
            self._RG_C_SHOTS: "Shots in range (meeting the search's conditions) "
                              "inside this stretch of time",
            self._RG_C_IMG: "Which of those shots are taken: All, Best (the one "
                            "closest to the target), N spread evenly over the range, "
                            "or every Nth",
            self._RG_C_TAKEN: "How many images this range gives with that choice",
            self._RG_C_MEAN: "The searched PV over the shots of the range",
            self._RG_C_DEL: "Remove this range",
        }
        for c, tip in tips.items():
            it = tbl.horizontalHeaderItem(c)
            if it is not None:
                it.setToolTip(tip)
        tbl.cellClicked.connect(self._on_range_cell_clicked)
        tbl.cellDoubleClicked.connect(self._on_range_double_clicked)
        tbl.itemSelectionChanged.connect(self._draw_range_bands)
        tbl.setMinimumHeight(90)
        self._ranges_table = tbl
        v.addWidget(tbl, 1)
        # Ctrl+Z anywhere in the day window takes the last range change back.
        from PySide6.QtGui import QShortcut, QKeySequence
        sc = QShortcut(QKeySequence.StandardKey.Undo, box)
        sc.setContext(Qt.ShortcutContext.WindowShortcut)
        sc.activated.connect(self._range_undo_last)
        self._range_undo_sc = sc
        return box

    def _build_day_window(self, panel: QWidget) -> QDialog:
        """The window the shot list lives in.

        A window and not a strip under the results: the list of one day is read side by
        side with the table it came from, and a window can be moved onto the second
        screen, made big, or left open while another day is picked. It is NOT modal —
        the results table, the tabs and the preview all stay usable behind it — and
        closing it only closes the list, never the tab."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Shots of the day")
        dlg.setWindowFlag(Qt.WindowType.Window, True)
        dlg.setModal(False)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(panel)
        # Esc and the title bar's ✕ both end here, so the Acts on line goes back to
        # the days (the ranges are kept, they only act while the window is open).
        # _on_day_window_closed, not _hide_day_panel: a list the OPERATOR closed must
        # also stop being wanted, or the next camera tab brings it straight back.
        dlg.rejected.connect(self._on_day_window_closed)
        dlg.finished.connect(lambda *_a: self._on_day_window_closed())
        self._day_window_placed = False
        return dlg

    def _day_open(self) -> bool:
        """Is the shot list on screen? The window's visibility is the only truth —
        a child of a hidden window is not "hidden" as far as Qt is concerned."""
        if getattr(self, "_day_switching", False):
            return False      # held on screen across a camera-tab switch, but closed
        win = getattr(self, "_day_window", None)
        return bool(win is not None and win.isVisible())

    def _on_day_window_closed(self, *_a):
        """The operator closed the shot list — with ✕ or with Esc.

        Closing it is an answer, not an accident: the list must stay closed until it
        is asked for again. Only _hide_day_panel used to run here, and it takes the
        window off the screen without touching `_focus_panel_open` — the flag that
        says "the operator was looking at a shot list". So the flag stayed raised on
        a window that was no longer there, and the next camera tab (which carries the
        day and the shot over, `_on_result_tab_changed`) obediently opened it again.

        Only a close BY HAND comes through here: `_hide_day_panel` blocks the
        window's signals while it hides it, so the program closing the list on its
        own (another day picked, another search) never clears the wish by accident."""
        self._focus_panel_open = False
        self._focus_shot_ns = None
        self._hide_day_panel()

    def _hide_day_panel(self, *_a):
        """Close the shot list and forget the day it belonged to."""
        # FIRST, before the rows go: a background fill still running belongs to the day
        # being closed, and a batch of its answers must not land in whatever comes next.
        # Every way out of the list — a new search, another day, another camera's tab,
        # Esc, the ✕ — comes through here, so this one line covers all of them.
        self._day_fill_gen += 1
        self._day_fill_rows = 0
        self._day_reveal_row = -1      # a reveal asked of the closed day is void
        # The frames kept in memory belong to the day being closed — up to 192 MB of
        # them — and reading ahead in a list that is about to be emptied is waste.
        self._day_prefetch_timer.stop()
        self._preview_gen += 1
        self._preview_cache.clear()
        self._day_scrubbing = False
        self._day_last_idx = -1
        if self._day_slider is not None:
            self._day_slider_busy = True
            self._day_slider.setRange(0, 0)
            self._day_slider.setEnabled(False)
            self._day_slider_busy = False
        win = getattr(self, "_day_window", None)
        # During a camera-tab switch the window stays up: it is about to be refilled
        # for the other camera, and hiding it first made the whole window blink.
        if (win is not None and win.isVisible()
                and not getattr(self, "_day_switching", False)):
            win.blockSignals(True)            # its own finished() lands back here
            win.hide()
            win.blockSignals(False)
        self._day_table.setRowCount(0)        # fires a selection change that _day_open
        self._day_dr = None                   # (now false) makes _show_day_shot ignore
        self._day_rows = []
        self._day_cam = None
        self._day_hour_cache = {}
        self._day_img_col = -1
        self._range_mark_a = None
        self._clear_day_graph()
        self._sync_acts_on()

    def _show_day_panel(self, dr):
        # A window held up across a camera-tab switch is now really open again.
        self._day_switching = False
        self._day_dr = dr
        self._day_rows = list(dr.rows_in_tol)
        # Camera of the SEARCH, not of the live list — the rows were found with it.
        self._day_cam = dr.cam or self._active_cam
        self._day_hour_cache = {}
        # A From here mark belongs to the day it was set on (ranges stay — they
        # are listed for every day).
        if dr is not getattr(self, "_day_marks_dr", None):
            self._day_marks_dr = dr
            self._range_mark_a = None
        # Before the rows are built, so a batch from the day being replaced cannot be
        # written into the items that are about to be created.
        self._day_fill_gen += 1
        self._day_fill_rows = 0
        self._set_day_title(dr)
        self._fill_day_table(dr)
        self._draw_day_graph(dr)
        # Sized and centred on the main window the first time only; after that the
        # operator's own move and resize are kept for the session.
        if not self._day_window_placed:
            self._place_day_window()
            self._day_window_placed = True
        # After show(): the scope selector reads _day_open() to decide whether the
        # "selected shot" scope is reachable at all.
        # Raised only when it comes up: a window already on screen being refilled
        # (another day, another camera, a search row arriving) stays where it is in
        # the stack instead of jumping in front of everything.
        was_up = self._day_window.isVisible()
        self._day_window.show()
        if not was_up:
            self._day_window.raise_()
        # The ranges of this day tint their shots and are drawn on the curve; the
        # Acts on line now speaks of the ranges (when there are any).
        self._ranges_changed()
        if not self._restoring_focus:
            self._focus_day = dr.day
            self._focus_panel_open = True
        # The list gets exactly what its columns need and the curve gets all the
        # rest — a share of the width left the list with an empty strip beside its
        # numbers and took that room from the curve. The operator's own drag wins
        # afterwards.
        if not self._day_hsplit_sized:
            w_px = max(self._day_split.width(), self._day_window.width() - 12, 480)
            tbl_w = min(self._day_table_width_needed(), w_px - 240)
            self._day_split.setSizes([tbl_w, w_px - tbl_w])
            self._day_hsplit_sized = True
        # The slider walks this day's shots: one step, one shot.
        n = self._day_table.rowCount()
        self._day_slider_busy = True
        self._day_slider.setRange(0, max(0, n - 1))
        self._day_slider.setValue(0)
        self._day_slider.setEnabled(n > 1)
        self._day_slider_busy = False
        self._day_last_idx = -1
        self._day_step_dir = 1
        if n:
            self._day_table.selectRow(0)
        # Name every shot's frame without waiting to be asked, in the background.
        # Deferred by one turn of the event loop for two reasons: the window's first
        # paint is not held up by it, and _restore_focus_to_row (which runs after this
        # method returns) has by then moved the selection, so the fill starts at the
        # row the operator is actually looking at.
        #
        # Not after Load data: naming the frames walks the image share, which is the
        # very thing that button does not do. The column stays out of the way until
        # Load images has been pressed.
        if dr.status == "data":
            if self._day_img_col >= 0:
                self._day_table.setColumnHidden(self._day_img_col, True)
            return
        if self._day_img_col >= 0:
            self._day_table.setColumnHidden(self._day_img_col, False)
        QTimer.singleShot(0, lambda _dr=dr, _g=self._day_fill_gen:
                          self._start_day_prefill(_dr, _g))

    def _set_day_title(self, dr, filled: int = -1):
        """The window's title says which day and which camera is being listed — the
        question "whose shots am I looking at" is answered by the frame itself. While
        the frames are being named in the background, it also counts them, so a few
        quiet seconds cannot be mistaken for a program that has stopped."""
        n = len(self._day_rows)
        txt = (f"{dr.day} — {n} shot(s) in range"
               + (f"   ({self._day_cam})" if self._day_cam else ""))
        if 0 <= filled < n:
            txt += f"   ·   frames {filled}/{n}"
        self._day_window.setWindowTitle(txt)

    # ── naming every shot's frame, in the background ──────────────────────────
    #
    # The Frame time column used to be empty until a row was clicked, because every
    # row meant its own reading of a folder on the share (~150 ms): a day with two
    # thousand shots would have been five minutes of them. Through the tab's shared
    # DayScanCache the cost is one reading per HOUR the shots span — twenty-odd
    # readings for a whole day — and every row after the first in its hour is answered
    # from memory. So the whole column can be filled at once, on one thread, behind a
    # window that is already usable.

    def _start_day_prefill(self, dr, gen: int):
        """Resolve the frame of every listed shot and fill the column as they land."""
        if gen != self._day_fill_gen or self._day_dr is None:
            return                       # the list was closed inside the same turn
        rows = list(self._day_rows)      # by value: the worker must not read widget state
        cam = self._day_cam
        if not rows or not cam:
            return
        if len(rows) > _DAY_PREFILL_MAX_ROWS:
            self._log(f"{len(rows)} shots — naming the frames of the first "
                      f"{_DAY_PREFILL_MAX_ROWS}; the rest are named when picked.")
            rows = rows[:_DAY_PREFILL_MAX_ROWS]

        # Start where the operator is looking and wrap round to the top: coming back to
        # a camera tab can land the selection near the bottom of a long list, and
        # filling the top first would fill the part nobody is reading.
        sel = self._day_table.currentRow()
        start = sel if 0 <= sel < len(rows) else 0
        order = list(range(start, len(rows))) + list(range(0, start))
        # Rows already answered for (the picked shot, a double-click) are skipped.
        todo = [i for i in order if self._day_cell_known(i) is None]
        if not todo:
            return

        # The rows already named count towards the title from the start, so the counter
        # says how much of the column is filled and not how much this pass has done.
        self._day_fill_rows = len(rows) - len(todo)

        sig = self._preview_sig
        # The hour map is shared with the preview thread on purpose, and so is the
        # folder cache: DayScanCache reads each folder once and makes the loser of a
        # race wait for that reading instead of repeating it.
        cache = self._day_hour_cache
        scan = self._scan_cache
        miss = f"no frame within {IMG_MATCH_TOL_NS/1e9:.0f}s of this shot"
        listings0 = scan.stats()[0]

        def _fill():
            try:
                _fill_rows()
            except RuntimeError:
                # The tab was destroyed while this thread was reading the share (the
                # program is closing). There is nothing left to fill.
                pass

        def _fill_rows():
            batch: "list[tuple[int, str, str]]" = []
            t_flush = time.monotonic()
            done = 0
            for row_idx in todo:
                if gen != self._day_fill_gen:
                    return                        # another day, or the list was closed
                shot = rows[row_idx]
                dt_obj = shot.get("_dt")
                if dt_obj is None:
                    continue
                try:
                    img = self._find_image_for_shot(dr, cam, dt_obj, shot.get("_ns"),
                                                    cache, scan_cache=scan)
                except Exception:
                    img = None
                # NOT _image_problem: that opens and decodes the frame, and doing it
                # for two thousand shots over the share is minutes and megabytes. A
                # frame that turns out to be broken is caught when it is previewed.
                batch.append((row_idx, str(img) if img else "", "" if img else miss))
                done += 1
                if (len(batch) >= _DAY_PREFILL_BATCH
                        or (time.monotonic() - t_flush) * 1000.0 >= _DAY_PREFILL_FLUSH_MS):
                    if gen != self._day_fill_gen:
                        return
                    sig.day_img_batch.emit(batch, gen)
                    batch = []            # rebound, never cleared: the list just sent
                    t_flush = time.monotonic()   # is still held by the queued signal
            if batch and gen == self._day_fill_gen:
                sig.day_img_batch.emit(batch, gen)
            if gen == self._day_fill_gen:
                sig.day_fill_done.emit(gen, done, scan.stats()[0] - listings0)

        threading.Thread(target=_fill, daemon=True).start()

    def _on_day_img_batch(self, items: list, gen: int):
        """Worker → main thread: a slice of the Frame time column."""
        # The generation FIRST: _hide_day_panel bumps it before it empties the table,
        # and emptying the table fires a selection change of its own.
        if gen != self._day_fill_gen or self._day_dr is None:
            return
        tbl = self._day_table
        tbl.setUpdatesEnabled(False)
        try:
            for row_idx, img_str, problem in items:
                self._day_set_image_cell(row_idx, img_str or None, problem)
            self._day_fill_rows += len(items)
        finally:
            tbl.setUpdatesEnabled(True)
        if self._day_dr is not None:
            self._set_day_title(self._day_dr, self._day_fill_rows)
        # Newly named neighbours can now be read in advance — until a shot's frame has
        # a name there is nothing to read, so the first seconds of an opened day would
        # otherwise stay slow to walk through.
        self._queue_preview_prefetch()

    def _on_day_fill_done(self, gen: int, rows: int, listings: int):
        if gen != self._day_fill_gen:
            return
        if self._day_dr is not None:
            self._set_day_title(self._day_dr)      # the counter goes away
        self._log(f"Frame times filled in: {rows} shot(s), "
                  f"{listings} folder reading(s).")

    # What the two halves of the window need, in pixels. The curve's number is a
    # minimum: below it the y label, the y numbers and upright time labels stop
    # fitting. The list's number is measured from its own columns.
    _DAY_GRAPH_MIN_W = 560
    _DAY_MIN_H = 480
    _DAY_MAX_H = 780
    _DAY_RANGES_H = 160      # the ranges table under the list and the curve

    def _day_table_width_needed(self) -> int:
        """Exactly as wide as the shot list's columns, and not a pixel more.

        The Frame time column is stretched, so its own width says how much room it
        was GIVEN, not how much it needs — sizeHintForColumn is asked instead."""
        tbl = self._day_table
        cols = tbl.columnCount()
        if not cols:
            return 320
        need = 0
        for c in range(cols):
            hint = tbl.sizeHintForColumn(c)
            head = tbl.horizontalHeader().sectionSizeHint(c)
            need += max(hint, head)
        sb = tbl.verticalScrollBar()
        need += (sb.sizeHint().width() if sb is not None else 16)
        need += 2 * tbl.frameWidth() + 4
        return max(260, min(need, 720))

    def _place_day_window(self):
        """First open: only as big as the list and the curve need.

        Sized AFTER the table is filled, so its columns can be measured. It is also
        put against the LEFT edge of the main window and not in the middle: the
        picture of the picked shot is drawn in the preview on the right, and the
        slider under the curve is of no use with the preview hidden behind."""
        win = self._day_window
        tbl_w = self._day_table_width_needed()
        rows = max(self._day_table.rowCount(), 1)
        row_h = max(self._day_table.verticalHeader().defaultSectionSize(), 18)
        head_h = self._day_table.horizontalHeader().sizeHint().height()
        h_need = (head_h + rows * row_h + 2 * self._day_table.frameWidth() + 24
                  + self._DAY_RANGES_H)
        h_px = max(self._DAY_MIN_H, min(h_need, self._DAY_MAX_H))
        w_px = tbl_w + self._DAY_GRAPH_MIN_W + 18      # + splitter handle + margins

        top = self.window()
        geo = top.geometry() if top is not None else None
        scr = win.screen() or QApplication.primaryScreen()
        if scr is not None:
            avail = scr.availableGeometry()
            h_px = min(h_px, int(avail.height() * 0.85))
            w_px = min(w_px, int(avail.width() * 0.92))
        if geo is None or geo.width() < 200:
            win.resize(w_px, h_px)
            return
        w_px = min(w_px, int(geo.width() * 0.92))
        h_px = min(h_px, int(geo.height() * 0.92))
        win.resize(w_px, h_px)
        win.move(geo.x() + 12, geo.y() + max(0, (geo.height() - h_px) // 2))
        try:
            self._day_vsplit.setSizes([max(200, h_px - self._DAY_RANGES_H),
                                       self._DAY_RANGES_H])
        except Exception:
            pass

    def _fill_day_table(self, dr):
        """Columns come from the SEARCH-TIME state stored on dr — the left panel may
        have changed since this search ran and must not affect old rows."""
        criteria = dr.criteria_csv or [{"col": dr.col, "target_csv": dr.target_csv}]
        extra_cols = [c for c in dr.extra_cols
                      if c not in {cr["col"] for cr in criteria}]

        headers = ["Prague Time"]
        # Column headers carry the short label only; the archiver channel goes in
        # the header tooltip so "SBW4" can be told apart from a HAPLS- twin.
        header_tips = [""]
        for cr in criteria:
            short = self._col_short(cr["col"])
            headers += [short, f"Δ {short}"]
            chan = self._col_channel(cr["col"])
            header_tips += [chan, chan]
        for c in extra_cols:
            headers.append(self._col_short(c))
            header_tips.append(self._col_channel(c))
        # Last column: the frame belonging to this shot, named by ITS OWN time — the
        # camera's name is in the window title, and the file name it came from was so
        # long that the column took half the window. The two times side by side also
        # say how far the picture is from the PV sample.
        # It is filled in in the background as the window opens (_start_day_prefill),
        # and one at a time for whatever that has not reached yet.
        headers.append("Frame time")
        header_tips.append("The archived frame's own time — double-click the row to "
                           "open its folder with the frame selected")
        self._day_img_col = len(headers) - 1

        tbl = self._day_table
        tbl.setRowCount(0)
        tbl.setColumnCount(len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        for h_idx, tip in enumerate(header_tips):
            hi = tbl.horizontalHeaderItem(h_idx)
            if hi is not None and tip:
                hi.setToolTip(tip)
        hh = tbl.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Columns fit their contents and the frame time takes whatever width is
        # left; a column the operator drags keeps its width (_ResultsTable, built
        # with measure_last=False: the frame time is the column the background
        # fill writes to, and it is never re-measured over every row).

        def _row_col_value(row, cc, row_ns):
            raw = row.get(cc, "")
            if raw:
                return raw, "ok"
            return _lookup_col_value(dr.per_col, dr.col_meta, cc, row_ns,
                                     tol_s=EXTRA_COL_MATCH_TOL_S,
                                     allow_network=False)

        for row in self._day_rows:
            dt_obj = row.get("_dt")
            row_ns = row.get("_ns", 0)
            ts_str = dt_obj.strftime("%H:%M:%S.%f")[:-3] if dt_obj else "?"
            r2 = tbl.rowCount()
            tbl.insertRow(r2)
            tbl.setItem(r2, 0, QTableWidgetItem(ts_str))
            c_idx = 1
            for cr in criteria:
                cc = cr["col"]
                raw_cc, state_cc = _row_col_value(row, cc, row_ns)
                tbl.setItem(r2, c_idx, QTableWidgetItem(
                    _format_value_state(cc, raw_cc, state_cc)))
                try:
                    diff_str = _format_diff(
                        cc, abs(_quantize_col(cc, float(raw_cc)) - cr["target_csv"]))
                except (ValueError, TypeError):
                    diff_str = (cpva.PV_TEXT_ERROR if state_cc == "error"
                                else cpva.PV_TEXT_NOT_FOUND)
                tbl.setItem(r2, c_idx + 1, QTableWidgetItem(diff_str))
                c_idx += 2
            for ec in extra_cols:
                raw_ec, state_ec = _row_col_value(row, ec, row_ns)
                tbl.setItem(r2, c_idx, QTableWidgetItem(
                    _format_value_state(ec, raw_ec, state_ec)))
                c_idx += 1
            img_item = QTableWidgetItem("")
            img_item.setForeground(QColor("#2d7dff"))
            img_item.setToolTip("Double-click this row to open the folder with the "
                                "frame selected")
            tbl.setItem(r2, self._day_img_col, img_item)

    # ── the day's PV curve, next to the shot list ─────────────────────────────
    #
    # Answers "where in the day is this shot?" — the searched PV over the whole day,
    # the target ± tolerance band, a dot on every shot in range and a line on the one
    # picked. Everything it draws was captured at search time (dr.per_col), so no day
    # is read from the archiver again.

    def _ensure_day_graph(self) -> bool:
        """Build the canvas on the FIRST day opened, not at startup — importing
        matplotlib costs seconds on a cold cache. True when a canvas exists."""
        if self._day_canvas is not None:
            return True
        try:
            import matplotlib
            matplotlib.use("QtAgg", force=False)
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
            from matplotlib.backends.backend_qtagg import (
                NavigationToolbar2QT as _NavTb)
            from matplotlib.figure import Figure
        except Exception as exc:
            self._day_graph_placeholder.setText(f"Graph unavailable: {exc}")
            return False

        fig = Figure(figsize=(4, 2.2), dpi=96)
        fig.patch.set_facecolor("#ffffff")
        # A LIVE layout engine, not a tight_layout() per redraw: the margins have to
        # be worked out at the size the canvas has WHEN IT IS DRAWN. Computed once on
        # the 384×211 px default they were reserved as fractions — the room for the
        # labels then grew with the window and left the curve in a white frame.
        try:
            fig.set_layout_engine("tight", pad=0.4)
        except Exception:
            pass                    # older matplotlib — the fallback is in _draw
        self._day_fig = fig
        self._day_ax = fig.add_subplot(111)
        self._day_canvas = FigureCanvasQTAgg(fig)
        self._day_canvas.setMinimumWidth(220)
        # How many hours apart the time labels stand depends on how wide the curve
        # is, so a resize has to pick the spacing again (_retick_day_xaxis).
        _canvas_resize = self._day_canvas.resizeEvent

        def _on_canvas_resize(ev, _orig=_canvas_resize):
            _orig(ev)
            self._day_xaxis_timer.start(150)

        self._day_canvas.resizeEvent = _on_canvas_resize
        # Through the shared helper: a plain NavigationToolbar comes out with white
        # icons on a white bar under this app's palette.
        self._day_toolbar = _get_finder_module()._make_mpl_toolbar(
            _NavTb, self._day_canvas, self._day_graph_host)
        self._day_canvas.mpl_connect("button_press_event", self._on_day_graph_click)
        # Right button = look closer, as in CSS Logger: a drag zooms the time axis
        # into that stretch, a click without moving steps back out.
        self._day_canvas.mpl_connect("button_release_event",
                                     self._on_day_graph_release)
        self._day_press_x = None
        self._day_xlim_stack = []
        self._day_zoom_span = None
        self._day_graph_placeholder.setVisible(False)
        # INSERTED, not appended: the shot slider is already the last row of this
        # column and has to stay under the curve.
        self._day_graph_lay.insertWidget(0, self._day_toolbar)
        self._day_graph_lay.insertWidget(1, self._day_canvas, 1)
        return True

    def _clear_day_graph(self):
        self._day_marker = None
        self._day_range_artists = []
        self._day_plot_ns = []
        if self._day_ax is not None:
            self._day_ax.clear()
            if self._day_canvas is not None:
                self._day_canvas.draw_idle()

    def _draw_day_graph(self, dr):
        """One line per searched PV over the whole day, in the units the table
        prints. A second unit gets its own right-hand axis."""
        if not self._ensure_day_graph():
            return
        ax = self._day_ax
        ax.clear()
        # A new day starts unzoomed (the zoom band is put back at the end).
        self._day_xlim_stack = []
        if self._day_toolbar is not None:
            try:
                self._day_toolbar.update()      # empties Back / Forward
            except Exception:
                pass
        for extra in getattr(self, "_day_ax_extra", []):
            try:
                extra.remove()
            except Exception:
                pass
        self._day_ax_extra = []
        self._day_marker = None

        criteria = dr.criteria_csv or [{"col": dr.col, "target_csv": dr.target_csv,
                                        "tol_ui": 0.0}]
        # Shot timestamps, for click-to-pick and for the dots.
        self._day_plot_ns = [int(r["_ns"]) for r in self._day_rows
                             if r.get("_ns") is not None]

        colors = ["#1f6fc0", "#c0521f", "#2e8b57", "#8b2e8b", "#8b8b2e"]
        units_seen: "dict[str, object]" = {}
        drawn = 0
        missing = []
        for k, crit in enumerate(criteria):
            cc = crit["col"]
            samples = dr.per_col.get(cc) or []
            unit = self._col_unit(cc)
            # One axis per unit: two energies share the left axis, a waveplate count
            # gets its own on the right.
            if unit in units_seen:
                axis = units_seen[unit]
            elif not units_seen:
                axis = ax
                units_seen[unit] = ax
            else:
                axis = ax.twinx()
                units_seen[unit] = axis
                self._day_ax_extra.append(axis)

            colr = colors[k % len(colors)]
            xs, ys = [], []
            for s in samples:
                try:
                    v = _quantize_col(cc, float(s.get(cc, "")))
                except (TypeError, ValueError):
                    continue
                xs.append(_ns_to_prague(int(s["_ns"])))
                # Plot in the units the table prints, or the curve and the cells
                # would disagree by a factor of 1000 on an mJ column.
                ys.append(_diff_ui_value(cc, v))
            short = self._col_short(cc)
            if not xs:
                missing.append(short)
                continue
            drawn += 1
            # Held until the next sample, never sloped towards it — the archive says
            # the value STAYED where it was until something new was written, which is
            # also how the same curve is drawn in CS Studio and in the PV Search
            # window (if_t._redraw). A slope between two samples an hour apart draws a
            # value that was never measured.
            axis.plot(xs, ys, "-", lw=0.8, color=colr, label=short,
                      drawstyle="steps-post")
            axis.set_ylabel(f"{short}" + (f" [{unit}]" if unit and unit != "—" else ""),
                            fontsize=8, color=colr)
            axis.tick_params(axis="y", labelsize=7, colors=colr)

            # The searched band, in the same units: dashed line at the target (or
            # at the one limit of above/below), shaded band; an open side runs to
            # the edge of the plot.
            tgt = _diff_ui_value(cc, crit.get("target_csv", 0.0))
            lo_ui, hi_ui = crit.get("lo_ui"), crit.get("hi_ui")
            if "lo_ui" not in crit:          # a result from before the modes
                tol = float(crit.get("tol_ui", 0.0) or 0.0)
                lo_ui, hi_ui = tgt - tol, tgt + tol
            axis.axhline(tgt, color=colr, lw=0.7, ls="--", alpha=0.7)
            y0, y1 = axis.get_ylim()
            span_lo = y0 if lo_ui is None else lo_ui
            span_hi = y1 if hi_ui is None else hi_ui
            if span_hi > span_lo:
                axis.axhspan(span_lo, span_hi, color=colr, alpha=0.10, lw=0)
            if lo_ui is None or hi_ui is None:
                axis.set_ylim(y0, y1)

            # The shots that made it into the list
            if k == 0 and self._day_plot_ns:
                hit_x, hit_y = [], []
                for r in self._day_rows:
                    try:
                        v = _quantize_col(cc, float(r.get(cc, "")))
                    except (TypeError, ValueError):
                        continue
                    hit_x.append(_ns_to_prague(int(r["_ns"])))
                    hit_y.append(_diff_ui_value(cc, v))
                if hit_x:
                    axis.plot(hit_x, hit_y, "o", ms=3, color="#d11", alpha=0.85,
                              label="in range", zorder=5)

        # The picked hours of this day, so a window narrower than the day is visible
        win = self._day_windows().get(dr.day)
        if win:
            ax.axvspan(_ns_to_prague(win[0]), _ns_to_prague(win[1]),
                       color="#2d7dff", alpha=0.06, lw=0)

        ax.set_xlabel("Prague time", fontsize=8)
        # Straight, never at an angle: a slanted label is read letter by letter, and
        # "09:00" is short enough to stand upright at every width the window has. The
        # spacing of the labels is what gives them room (_retick_day_xaxis) — which
        # is also why autofmt_xdate() is NOT used here: it tilts them by 30°, and on
        # a figure with a second y axis it blanks them altogether.
        ax.tick_params(axis="x", labelsize=7, rotation=0)
        self._retick_day_xaxis(draw=False)
        ax.grid(True, color="#e4e8ee", lw=0.6)
        ax.set_title(f"{dr.day}" + (f"  ({dr.cam})" if dr.cam else ""), fontsize=8)
        if not drawn:
            ax.text(0.5, 0.5, "no samples for "
                    + (", ".join(missing) if missing else "this day"),
                    transform=ax.transAxes, ha="center", va="center",
                    fontsize=9, color="#777")
        elif missing:
            ax.set_title(f"{dr.day} — no samples for {', '.join(missing)}",
                         fontsize=8, color="#a11")
        _eng = getattr(self._day_fig, "get_layout_engine", None)
        if _eng is None or _eng() is None:
            try:
                self._day_fig.tight_layout()      # only where the engine is missing
            except Exception:
                pass
        # After the axes exist: clear() took the old band's patch with it, and a
        # second unit's axis lies on top and would get the mouse instead.
        self._install_day_zoom_span()
        # clear() took the old range bands with them.
        self._day_range_artists = []
        self._draw_range_bands()

    # ── right button: zoom the time axis ──────────────────────────────────────

    def _day_top_ax(self):
        """The axes that get the mouse: a second unit's axis lies over the first."""
        extra = getattr(self, "_day_ax_extra", None) or []
        return extra[-1] if extra else self._day_ax

    def _install_day_zoom_span(self):
        old = getattr(self, "_day_zoom_span", None)
        if old is not None:
            try:
                old.set_active(False)
            except Exception:
                pass
        self._day_zoom_span = None
        # Toolbar Home / Back / Pan move the axis too, and the labels have to follow.
        # Connected here, per drawing: clear() gives the axes a new callback registry.
        try:
            self._day_ax.callbacks.connect(
                "xlim_changed", lambda _ax: self._retick_day_xaxis(draw=False))
        except Exception:
            pass
        try:
            from matplotlib.widgets import SpanSelector
        except Exception:
            return
        kw = dict(useblit=False, interactive=False, button=3)
        try:
            self._day_zoom_span = SpanSelector(
                self._day_top_ax(), self._on_day_zoom_span, "horizontal",
                props=dict(alpha=0.20, facecolor="#FF6600"), **kw)
        except TypeError:
            # matplotlib < 3.5 spells the same thing "rectprops".
            self._day_zoom_span = SpanSelector(
                self._day_top_ax(), self._on_day_zoom_span, "horizontal",
                rectprops=dict(alpha=0.20, facecolor="#FF6600"), **kw)
        # Left button: a drag makes a new range (blue, the colour of the bands).
        old = getattr(self, "_day_range_span", None)
        if old is not None:
            try:
                old.set_active(False)
            except Exception:
                pass
        kw = dict(useblit=False, interactive=False, button=1)
        try:
            self._day_range_span = SpanSelector(
                self._day_top_ax(), self._on_day_range_span, "horizontal",
                props=dict(alpha=0.25, facecolor="#2f6fd0"), **kw)
        except TypeError:
            self._day_range_span = SpanSelector(
                self._day_top_ax(), self._on_day_range_span, "horizontal",
                rectprops=dict(alpha=0.25, facecolor="#2f6fd0"), **kw)

    _DAY_CLICK_SLOP_PX = 5

    def _day_is_drag(self, x_from: float, x_to: float) -> bool:
        """Measured in PIXELS: a minute is a long drag on a zoomed axis and no
        movement at all on a whole day."""
        try:
            (a, _), (b, _) = self._day_ax.transData.transform(
                [(x_from, 0.0), (x_to, 0.0)])
            return abs(b - a) > self._DAY_CLICK_SLOP_PX
        except Exception:
            return abs(x_to - x_from) > 0.0

    def _day_toolbar_busy(self) -> bool:
        """Pan or Zoom armed in the toolbar: the drag belongs to it."""
        try:
            return bool(getattr(self._day_toolbar, "mode", ""))
        except Exception:
            return False

    def _on_day_zoom_span(self, x_from: float, x_to: float):
        lo, hi = sorted((float(x_from), float(x_to)))
        if self._day_ax is None or not self._day_is_drag(lo, hi):
            return
        tb = self._day_toolbar
        # Both views onto the toolbar's history, as its own Zoom does it, so Back
        # and Forward walk through right-drag zooms too.
        if tb is not None:
            try:
                tb.push_current()
            except Exception:
                pass
        self._day_xlim_stack.append(tuple(self._day_ax.get_xlim()))
        self._day_ax.set_xlim(lo, hi)
        if tb is not None:
            try:
                tb.push_current()
            except Exception:
                pass
        self._retick_day_xaxis(draw=False)
        self._day_canvas.draw_idle()

    def _day_zoom_out(self):
        """One step back out — never changes which shot is picked."""
        if not self._day_xlim_stack or self._day_ax is None:
            return
        lo, hi = self._day_xlim_stack.pop()
        self._day_ax.set_xlim(lo, hi)
        if self._day_toolbar is not None:
            try:
                self._day_toolbar.push_current()
            except Exception:
                pass
        self._retick_day_xaxis(draw=False)
        self._day_canvas.draw_idle()

    def _on_day_graph_release(self, event):
        if event.button == 1:
            # Left click WITHOUT moving = pick the nearest shot; a drag was a new
            # range (_on_day_range_span) and picks nothing.
            x0, self._day_lpress_x = getattr(self, "_day_lpress_x", None), None
            if (x0 is None or self._day_toolbar_busy() or event.inaxes is None
                    or event.xdata is None):
                return
            if self._day_is_drag(x0, float(event.xdata)):
                return
            self._pick_day_shot_at(x0)
            return
        x0, self._day_press_x = self._day_press_x, None
        if event.button != 3 or x0 is None or self._day_toolbar_busy():
            return
        if event.inaxes is None or event.xdata is None:
            return
        if self._day_is_drag(x0, float(event.xdata)):
            return              # a drag — the zoom band has had it
        self._day_zoom_out()

    def _retick_day_xaxis(self, draw: bool = True):
        """Space the time labels by the width the curve actually has.

        Every label stands upright, so they need room of their own: "09:00" at 7 pt
        is about 26 px, and a whole day at two-hour steps is thirteen of them. A pane
        dragged narrow gets fewer labels instead of overlapping ones."""
        ax = self._day_ax
        if ax is None or self._day_canvas is None:
            return
        try:
            import matplotlib.dates as _mdates
        except Exception:
            return
        w = max(self._day_canvas.width(), 1)
        step = 2 if w >= 700 else (3 if w >= 480 else 6)
        try:
            lo, hi = ax.get_xlim()
            span_h = (hi - lo) * 24.0           # date numbers count in days
        except Exception:
            span_h = 24.0
        try:
            if span_h >= 6.0:
                ax.xaxis.set_major_locator(
                    _mdates.HourLocator(byhour=range(0, 24, step)))
            else:
                # Zoomed in (right drag): fixed hours would leave no label at all.
                ax.xaxis.set_major_locator(_mdates.AutoDateLocator(
                    minticks=3, maxticks=max(3, w // 90)))
            # One day, so the date on every label is noise — the title names it.
            ax.xaxis.set_major_formatter(_mdates.DateFormatter(
                "%H:%M:%S" if span_h < 10.0 / 60.0 else "%H:%M"))
            for lbl in ax.get_xticklabels():
                lbl.set_rotation(0)
                lbl.set_horizontalalignment("center")
        except Exception:
            return
        # Day line, weekend tint and the tick levels (hour / 15 / 5 / 1 min) for the
        # range now in view. The axis numbers are naive Prague wall clock, so they
        # are read as UTC. Every zoom, Back / Forward and pan comes through here.
        try:
            paint_time_marks(ax, timezone.utc)
        except Exception:
            pass
        if draw:
            self._day_canvas.draw_idle()

    def _move_day_marker(self, ns):
        """Move the vertical line to the picked shot without replotting — a day can
        hold tens of thousands of samples and picking shot after shot would redraw
        all of them."""
        if self._day_ax is None or self._day_canvas is None or ns is None:
            return
        x = _ns_to_prague(int(ns))
        if self._day_marker is not None:
            try:
                self._day_marker.set_xdata([x, x])
                self._day_canvas.draw_idle()
                return
            except Exception:
                self._day_marker = None
        self._day_marker = self._day_ax.axvline(x, color="#111", lw=1.1, alpha=0.85)
        self._day_canvas.draw_idle()

    def _on_day_graph_click(self, event):
        """Both buttons only note where they went down here. The left one picks the
        nearest shot when it comes up without moving, or makes a range when it was
        dragged; the right one zooms (see _on_day_graph_release)."""
        x = (float(event.xdata) if event.inaxes is not None
             and event.xdata is not None else None)
        if event.button == 3:
            self._day_press_x = x
        elif event.button == 1:
            self._day_lpress_x = x

    @staticmethod
    def _axis_x_to_ns(x: float) -> "int | None":
        """A time-axis number → epoch ns. The axis carries Prague wall clock as NAIVE
        datetimes (see _ns_to_prague), and num2date hands them back labelled UTC —
        so the tz has to be replaced, not converted."""
        try:
            import matplotlib.dates as mdates
            clicked = mdates.num2date(float(x)).replace(tzinfo=None)
        except Exception:
            return None
        tz = PRAGUE if PRAGUE else timezone.utc
        return int(clicked.replace(tzinfo=tz).timestamp() * 1_000_000_000)

    def _pick_day_shot_at(self, x: float) -> None:
        """The shot of the list nearest to time-axis position `x`."""
        if not self._day_plot_ns:
            return
        want_ns = self._axis_x_to_ns(x)
        if want_ns is not None:
            self._select_day_shot_by_ns(want_ns)

    def _on_day_range_span(self, x_from: float, x_to: float):
        """Left drag over the curve: a new range over that stretch of time."""
        lo, hi = sorted((float(x_from), float(x_to)))
        if self._day_ax is None or self._day_dr is None or self._day_toolbar_busy():
            return
        if not self._day_is_drag(lo, hi):
            return                      # a click — the release handler picks a shot
        t0, t1 = self._axis_x_to_ns(lo), self._axis_x_to_ns(hi)
        if t0 is None or t1 is None:
            return
        self._range_add(self._day_dr.day, t0, t1)

    # ── the shot slider under the curve ───────────────────────────────────────
    #
    # It walks the list and nothing else: every step only moves the selection in the
    # table, and the picture, the caption and the line on the curve are drawn by
    # _show_day_shot — the one place every way of picking a shot ends up in. So there
    # is no second notion of "the shot being shown" that could disagree with the one
    # the table has.

    def _on_day_slider_pressed(self):
        self._day_scrubbing = True

    def _on_day_slider_released(self):
        self._day_scrubbing = False
        self._queue_preview_prefetch()

    def _on_day_slider_changed(self, val: int):
        if self._day_slider_busy or not self._day_open():
            return
        idx = max(0, min(int(val), self._day_table.rowCount() - 1))
        if idx == self._day_table.currentRow():
            return
        # Which way the handle is travelling — the frames AHEAD of it are the ones
        # worth reading before they are asked for.
        if self._day_last_idx >= 0 and idx != self._day_last_idx:
            self._day_step_dir = 1 if idx > self._day_last_idx else -1
        self._day_table.selectRow(idx)
        item = self._day_table.item(idx, 0)
        if item is not None:
            self._day_table.scrollToItem(item)

    def _day_sync_slider(self, idx: int):
        """Put the handle on the shot the table is on — a row clicked in the list or
        a click on the curve has to move it too."""
        sl = self._day_slider
        if sl is None or not sl.isEnabled():
            return
        if sl.value() == idx:
            return
        self._day_slider_busy = True
        sl.setValue(max(sl.minimum(), min(idx, sl.maximum())))
        self._day_slider_busy = False

    # ── the Frame time column of the shot list ────────────────────────────────

    def _day_frame_time_text(self, path: Path) -> str:
        """What the Frame time cell says: the moment the frame itself carries, in
        Prague time and in the same shape as the Prague Time column, so the two can be
        read against each other. The file name is the fallback for anything not named
        the archive's way."""
        ts_ns = _ts_from_stem(path)
        if ts_ns is None:
            return path.name
        return _ns_to_prague(int(ts_ns)).strftime("%H:%M:%S.%f")[:-3]

    def _day_set_image_cell(self, row_idx: int, img, problem: str = "",
                            gen: "int | None" = None):
        """Fill one Frame time cell once the path is known (main thread only).

        The cell's UserRole is the memory of what the share answered, and it has THREE
        states, not two: a path (there it is), "" (asked, and there is no frame) and
        None (not asked yet). Without the empty string, a shot with no frame was asked
        about again on every click and every arrow key.

        `gen`: the fill generation the answer was asked under — a stale one (the
        list was closed or refilled since) is not written."""
        if gen is not None and gen != self._day_fill_gen:
            return
        if self._day_dr is None or self._day_img_col < 0:
            return
        if row_idx < 0 or row_idx >= self._day_table.rowCount():
            return
        item = self._day_table.item(row_idx, self._day_img_col)
        if item is None:
            return
        if img is None:
            item.setText("no image")
            item.setForeground(QColor("#cc0000"))
            item.setToolTip(problem or "No frame found for this shot")
            item.setData(Qt.ItemDataRole.UserRole, "")
            return
        p = Path(img)
        item.setText(self._day_frame_time_text(p))
        item.setForeground(QColor("#2d7dff"))
        item.setToolTip(f"{p}\nDouble-click this row to open the folder with this "
                        f"frame selected")
        item.setData(Qt.ItemDataRole.UserRole, str(p))

    def _day_cell_known(self, row: int):
        """What the share has already answered for that row (main thread only):
        a path, "" for "there is no frame", or None for "not asked yet"."""
        if self._day_img_col < 0 or row < 0 or row >= self._day_table.rowCount():
            return None
        item = self._day_table.item(row, self._day_img_col)
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _on_day_row_double_clicked(self, index):
        """DOUBLE-click a row — anywhere on it — opens the folder with that shot's
        frame selected, resolving the path first when it is not known yet (off the UI
        thread: it is a reading of the share).

        Double-click and not a single click: browsing the list with the mouse must not
        throw an Explorer window per row. And since Qt sends `clicked` before
        `doubleClicked`, a single-click reveal would fire on every double-click too."""
        if self._day_dr is None or index is None or not index.isValid():
            return
        if self._day_dr.status == "data":
            self._log("The pictures were not read — press Load images first.")
            return
        row = index.row()
        item = (self._day_table.item(row, self._day_img_col)
                if self._day_img_col >= 0 else None)
        if item is None:
            return
        known = item.data(Qt.ItemDataRole.UserRole)
        if known:
            self._reveal_in_explorer(known)
            return
        if known == "":
            # Already asked, and there is no frame. Asking again would only cost
            # another reading of the share.
            self._log(f"No frame for this shot — {item.toolTip() or 'nothing found'}")
            return
        if row >= len(self._day_rows):
            return
        dr = self._day_dr
        shot = self._day_rows[row]
        dt_obj = shot.get("_dt")
        cam = self._day_cam
        if dt_obj is None or not cam:
            self._day_set_image_cell(row, None, "no camera for these results")
            return
        item.setText("looking…")
        item.setForeground(QColor("#777"))
        cache = self._day_hour_cache
        # This row asked to be revealed, not just filled in.
        self._day_reveal_row = row
        # Taken here, on the main thread: the answer belongs to THIS opening of the
        # day list, and is dropped if the list has moved on by the time it lands.
        gen = self._day_fill_gen
        scan = self._scan_cache
        images_root = self._images_root
        day_dir = dr.hour_folder.parent if dr.hour_folder is not None else None
        sig = self._preview_sig

        def _resolve():
            try:
                img = _find_image_in_day(dr.day, cam, dt_obj, shot.get("_ns"), cache,
                                         images_root=images_root, day_dir=day_dir,
                                         scan_cache=scan)[0]
            except Exception:
                img = None
            try:
                sig.day_img.emit(row, str(img) if img else "",
                                 "" if img else "no frame within "
                                 f"{IMG_MATCH_TOL_NS/1e9:.0f}s of this shot", gen)
            except RuntimeError:
                pass                     # the tab is gone (program closing)

        threading.Thread(target=_resolve, daemon=True).start()

    def _on_day_img_resolved(self, row_idx: int, img_str: str, problem: str,
                             gen: int = -1):
        """Worker → main thread: the Frame time cell of one shot, and reveal it if the
        click is what asked for it. An answer asked under another fill generation
        (the day was closed, or another day or camera opened since) is stale."""
        if gen != self._day_fill_gen:
            return
        self._day_set_image_cell(row_idx, img_str or None, problem, gen=gen)
        if img_str and self._day_reveal_row == row_idx:
            self._reveal_in_explorer(img_str)
        self._day_reveal_row = -1

    def _reveal_in_explorer(self, img_path):
        try:
            # /select, and the path must stay ONE argument (comma included)
            subprocess.Popen(f'explorer /select,"{img_path}"')
            self._log(f"EXPLORER: select {img_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error",
                                 f"Could not open folder:\n{type(e).__name__}: {e}")

    def _day_selected_rows(self) -> "list[dict]":
        idxs = sorted(set(i.row() for i in self._day_table.selectedIndexes()))
        return [self._day_rows[i] for i in idxs if i < len(self._day_rows)]

    # ── picking one shot, a stretch or the whole day ─────────────────────────

    def _day_here(self) -> int:
        """The row of the shot on screen in the shot list, -1 for none."""
        n = len(self._day_rows)
        if 0 <= self._day_last_idx < n:
            return self._day_last_idx
        sel = sorted(set(i.row() for i in self._day_table.selectedIndexes()))
        return sel[0] if sel else -1

    # ── RANGES: stretches of time picked in the day window ───────────────────
    #
    # A range is {no, day, t0, t1, take}: a stretch of one day's time (epoch ns,
    # both ends included) and which of its shots are taken — ("all", 0),
    # ("best", 1), ("spread", n) or ("every", n). Times, not rows: the shot list
    # is PV-derived and the same in every camera tab, so one range means the same
    # shots whichever camera is in front, and it outlives a new search over the
    # same day. Ranges pile up over days (picks accumulate): a number is handed
    # out once and stays, Renumber closes the gaps, every gesture is one Undo
    # step (Ctrl+Z). While the day window is open and there is a range, the
    # senders and Save act on the ranges (_export_scope).

    _TAKE_KINDS = (("all", "All"), ("best", "Best"), ("spread", "Spread"),
                   ("every", "Every"))

    def _dr_for_day(self, day):
        """The day result of `day` in the tab in front that has shots in range."""
        dr = self._day_dr
        if dr is not None and dr.day == day and dr.rows_in_tol:
            return dr
        for dr in self._send_results():
            if dr.day == day and dr.rows_in_tol:
                return dr
        return None

    @staticmethod
    def _rows_in_range(dr, t0: int, t1: int) -> list:
        """The shots in range of `dr` inside [t0, t1], in time order."""
        if dr is None:
            return []
        out = []
        for row in dr.rows_in_tol:
            ns = _row_ns(row)
            if ns is not None and t0 <= ns <= t1:
                out.append((ns, row))
        out.sort(key=lambda p: p[0])
        return [row for _ns, row in out]

    def _range_by_no(self, no) -> "dict | None":
        return next((r for r in self._ranges if r["no"] == no), None)

    def _range_jobs(self, take=None) -> list:
        """(range, day result, shot row) of every image the ranges give in the tab
        in front — in time order, each shot once (ranges may overlap). `take`
        replaces every range's own Images choice (the Save window's override)."""
        out, seen = [], set()
        for rg in sorted(self._ranges, key=lambda r: (r["day"], r["t0"], r["no"])):
            dr = self._dr_for_day(rg["day"])
            if dr is None:
                continue
            rows = self._rows_in_range(dr, rg["t0"], rg["t1"])
            for row in _thin_rows(rows, take or rg["take"], dr.col, dr.target_csv):
                key = (rg["day"], _row_ns(row))
                if key in seen:
                    continue
                seen.add(key)
                out.append((rg, dr, row))
        return out

    def _range_send_items(self, jobs: "list | None" = None) -> list:
        """(day result, camera, shot row, known) for the senders — `known` is what
        the open day's shot list has already answered for that shot."""
        jobs = self._range_jobs() if jobs is None else jobs
        cam_here = self._current_cam_key() or self._active_cam
        idx = ({id(r): i for i, r in enumerate(self._day_rows)}
               if self._day_dr is not None else {})
        out = []
        for _rg, dr, row in jobs:
            kn = None
            if dr is self._day_dr:
                i = idx.get(id(row))
                if i is not None:
                    kn = self._day_cell_known(i)
            out.append((dr, dr.cam or cam_here, row, kn))
        return out

    # ── changing the ranges ──────────────────────────────────────────────────

    def _range_push_undo(self) -> None:
        self._range_undo.append(([dict(r) for r in self._ranges], self._range_seq))
        del self._range_undo[:-50]

    def _range_undo_last(self) -> None:
        if not self._range_undo:
            self._day_hint("Nothing to undo.")
            return
        self._ranges, self._range_seq = self._range_undo.pop()
        self._ranges_changed()

    def _range_add(self, day, t0: int, t1: int, take=None) -> "dict | None":
        t0, t1 = sorted((int(t0), int(t1)))
        dr = self._dr_for_day(day)
        if dr is not None and not self._rows_in_range(dr, t0, t1):
            self._day_hint("No shot in range inside that stretch — nothing added.")
            return None
        self._range_push_undo()
        self._range_seq += 1
        rg = {"no": self._range_seq, "day": day, "t0": t0, "t1": t1,
              "take": tuple(take) if take else ("all", 0)}
        self._ranges.append(rg)
        self._range_mark_a = None
        self._ranges_changed(select_no=rg["no"])
        return rg

    def _range_remove(self, no) -> None:
        if self._range_by_no(no) is None:
            return
        self._range_push_undo()
        self._ranges = [r for r in self._ranges if r["no"] != no]
        self._ranges_changed()

    def _range_clear_all(self) -> None:
        if not self._ranges and self._range_mark_a is None:
            return
        if self._ranges:
            self._range_push_undo()
        self._ranges = []
        self._range_mark_a = None
        self._ranges_changed()

    def _range_renumber(self) -> None:
        if not self._ranges:
            return
        self._range_push_undo()
        self._ranges = [dict(r) for r in sorted(
            self._ranges, key=lambda r: (r["day"], r["t0"], r["t1"]))]
        for k, r in enumerate(self._ranges, 1):
            r["no"] = k
        self._range_seq = len(self._ranges)
        self._ranges_changed()

    def _range_set_take(self, no, take) -> None:
        rg = self._range_by_no(no)
        if rg is None or tuple(rg["take"]) == tuple(take):
            return
        self._range_push_undo()
        # A fresh dict: the undo snapshot holds the old one.
        self._ranges = [dict(r, take=tuple(take)) if r["no"] == no else r
                        for r in self._ranges]
        # The cell widget that asked is still being used — only the numbers change.
        self._refresh_range_counts()
        self._sync_export_buttons()

    # ── the buttons under the curve ──────────────────────────────────────────

    def _here_ns(self) -> "int | None":
        i = self._day_here()
        return _row_ns(self._day_rows[i]) if 0 <= i < len(self._day_rows) else None

    def _day_ns_all(self) -> list:
        return [n for n in (_row_ns(r) for r in self._day_rows) if n is not None]

    def _range_from_here(self) -> None:
        ns = self._here_ns()
        if ns is None or self._day_dr is None:
            return
        self._range_mark_a = ns
        self._update_range_hint()
        self._draw_range_bands()

    def _range_to_here(self) -> None:
        ns = self._here_ns()
        if ns is None or self._day_dr is None:
            return
        a = self._range_mark_a
        if a is None:
            allns = self._day_ns_all()
            a = min(allns) if allns else ns
        self._range_add(self._day_dr.day, a, ns)

    def _range_whole_day(self) -> None:
        allns = self._day_ns_all()
        if allns and self._day_dr is not None:
            self._range_add(self._day_dr.day, min(allns), max(allns))

    def _range_this_shot(self) -> None:
        ns = self._here_ns()
        if ns is not None and self._day_dr is not None:
            self._range_add(self._day_dr.day, ns, ns)

    def _day_menu_hook(self, menu, _row: int) -> None:
        """Right-click in the shot list: the selection becomes a range."""
        n = len(self._day_selected_rows())
        menu.addSeparator()
        a = menu.addAction("Make a range of the selection")
        a.setToolTip("One range from the first to the last selected shot")
        a.setEnabled(n > 0 and self._day_dr is not None)
        a.triggered.connect(self._range_from_selection)

    def _range_from_selection(self) -> None:
        ns = [n for n in (_row_ns(r) for r in self._day_selected_rows())
              if n is not None]
        if ns and self._day_dr is not None:
            self._range_add(self._day_dr.day, min(ns), max(ns))

    # ── showing the ranges ───────────────────────────────────────────────────

    def _ranges_changed(self, select_no=None) -> None:
        """Every view of the ranges, after any change."""
        self._fill_ranges_table(select_no)
        self._tint_day_rows()
        self._draw_range_bands()
        self._update_range_hint()
        self._sync_export_buttons()

    def _day_hint(self, text: str) -> None:
        lbl = getattr(self, "_day_pick_lbl", None)
        if lbl is not None:
            lbl.setText(text)
            QTimer.singleShot(4000, self._update_range_hint)

    def _update_range_hint(self) -> None:
        lbl = getattr(self, "_day_pick_lbl", None)
        if lbl is None:
            return
        a = self._range_mark_a
        if a is not None:
            lbl.setText(f"From {_ns_to_prague(a):%H:%M:%S} — pick the last shot, "
                        f"then To here")
        else:
            lbl.setText("or drag with the left button over the curve")

    def _selected_range_no(self):
        tbl = getattr(self, "_ranges_table", None)
        if tbl is None:
            return None
        r = tbl.currentRow()
        it = tbl.item(r, self._RG_C_NO) if r >= 0 else None
        try:
            return int(it.text()) if it is not None else None
        except ValueError:
            return None

    @staticmethod
    def _fmt_span(ns: int) -> str:
        s = max(0, int(ns)) / 1e9
        if s < 60:
            return f"{s:.0f} s"
        if s < 3600:
            return f"{int(s // 60)} min {int(s % 60):02d} s"
        return f"{int(s // 3600)} h {int(s % 3600 // 60):02d} min"

    def _range_stats(self, rg) -> dict:
        dr = self._dr_for_day(rg["day"])
        rows = self._rows_in_range(dr, rg["t0"], rg["t1"])
        taken = _thin_rows(rows, rg["take"], dr.col, dr.target_csv) if dr else []
        vals = []
        if dr is not None:
            for row in rows:
                try:
                    vals.append(_quantize_col(dr.col, float(row.get(dr.col, ""))))
                except (TypeError, ValueError):
                    continue
        return {"dr": dr, "rows": rows, "taken": taken, "vals": vals}

    def _fill_ranges_table(self, select_no=None) -> None:
        tbl = getattr(self, "_ranges_table", None)
        if tbl is None:
            return
        keep = select_no if select_no is not None else self._selected_range_no()
        tbl.blockSignals(True)
        tbl.setUpdatesEnabled(False)
        try:
            tbl.setRowCount(0)
            sel_row = -1
            for rg in sorted(self._ranges, key=lambda r: r["no"]):
                st = self._range_stats(rg)
                dr = st["dr"]
                r = tbl.rowCount()
                tbl.insertRow(r)
                if rg["no"] == keep:
                    sel_row = r

                def put(c, text, tip="", right=False, color=None):
                    it = QTableWidgetItem(text)
                    if tip:
                        it.setToolTip(tip)
                    if right:
                        it.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                            | Qt.AlignmentFlag.AlignVCenter)
                    if color:
                        it.setForeground(QColor(color))
                    tbl.setItem(r, c, it)

                put(self._RG_C_NO, str(rg["no"]), right=True)
                put(self._RG_C_DAY, str(rg["day"]),
                    tip="Double-click the row to open this day zoomed onto the range")
                put(self._RG_C_FROM, f"{_ns_to_prague(rg['t0']):%H:%M:%S}")
                put(self._RG_C_TO, f"{_ns_to_prague(rg['t1']):%H:%M:%S}")
                put(self._RG_C_LEN, self._fmt_span(rg["t1"] - rg["t0"]), right=True)
                if dr is None:
                    put(self._RG_C_SHOTS, "—", right=True, color="#8a5300",
                        tip="This day has no shots in range in the camera tab in "
                            "front — the range gives nothing there")
                else:
                    put(self._RG_C_SHOTS, str(len(st["rows"])), right=True)
                tbl.setCellWidget(r, self._RG_C_IMG, self._make_take_cell(rg))
                put(self._RG_C_TAKEN, str(len(st["taken"])), right=True)
                vals = st["vals"]
                if vals and dr is not None:
                    mean = sum(vals) / len(vals)
                    put(self._RG_C_MEAN, _format_value(dr.col, str(mean)), right=True,
                        tip=f"{self._col_short(dr.col)} — mean over "
                            f"{_plural(len(vals), 'shot')}")
                    put(self._RG_C_MIN, _format_value(dr.col, str(min(vals))),
                        right=True)
                    put(self._RG_C_MAX, _format_value(dr.col, str(max(vals))),
                        right=True)
                else:
                    for c in (self._RG_C_MEAN, self._RG_C_MIN, self._RG_C_MAX):
                        put(c, "—", right=True)
                put(self._RG_C_DEL, "✕", tip="Remove this range", color="#a11818")
                it = tbl.item(r, self._RG_C_DEL)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if sel_row >= 0:
                tbl.selectRow(sel_row)
        finally:
            tbl.setUpdatesEnabled(True)
            tbl.blockSignals(False)
        self._refresh_range_sum()

    def _refresh_range_counts(self) -> None:
        """Only the Taken column and the summary — the Images cells stay."""
        tbl = getattr(self, "_ranges_table", None)
        if tbl is None:
            return
        for r in range(tbl.rowCount()):
            it = tbl.item(r, self._RG_C_NO)
            rg = self._range_by_no(int(it.text())) if it is not None else None
            cell = tbl.item(r, self._RG_C_TAKEN)
            if rg is not None and cell is not None:
                cell.setText(str(len(self._range_stats(rg)["taken"])))
        self._refresh_range_sum()

    def _refresh_range_sum(self) -> None:
        lbl = getattr(self, "_ranges_sum_lbl", None)
        if lbl is None:
            return
        if not self._ranges:
            lbl.setText("none yet — drag over the curve, or use the buttons above")
            return
        shots = sum(len(self._range_stats(rg)["rows"]) for rg in self._ranges)
        images = len(self._range_jobs())
        lbl.setText(f"{_plural(len(self._ranges), 'range')} · "
                    f"{_plural(shots, 'shot')} · {_plural(images, 'image')}")

    def _make_take_cell(self, rg) -> QWidget:
        """The Images cell: All / Best / Spread [n] / Every [n]."""
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(3)
        cb = _NoScrollComboBox()
        for key, text in self._TAKE_KINDS:
            cb.addItem(text, key)
        cb.setToolTip("All — every shot of the range\n"
                      "Best — the one shot closest to the target\n"
                      "Spread — N shots spread evenly over the range\n"
                      "Every — every Nth shot")
        cb.setStyleSheet(
            "QComboBox { padding: 0px 4px; background: #ffffff; color: #16202c;"
            " border: 1px solid #b9c3cf; border-radius: 3px; font-size: 11px; }"
            "QComboBox QAbstractItemView { background: #ffffff; color: #16202c;"
            " selection-background-color: #cfe0f7; selection-color: #10243c; }")
        kind, n = tuple(rg["take"])
        cb.setCurrentIndex(max(0, cb.findData(kind)))
        sb = QSpinBox()
        sb.setRange(2, 9999)
        sb.setValue(max(2, int(n or 2)))
        sb.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        sb.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        sb.setFixedWidth(sb.fontMetrics().horizontalAdvance("9999") + 14)
        sb.setStyleSheet("QSpinBox { background: #ffffff; color: #16202c;"
                         " border: 1px solid #b9c3cf; border-radius: 3px;"
                         " font-size: 11px; }")
        sb.setToolTip("Spread: how many shots. Every: take one shot in this many.")
        sb.setVisible(kind in ("spread", "every"))
        no = rg["no"]

        def changed(*_a):
            k = cb.currentData()
            sb.setVisible(k in ("spread", "every"))
            self._range_set_take(no, (k, sb.value() if k in ("spread", "every")
                                      else (1 if k == "best" else 0)))

        cb.currentIndexChanged.connect(changed)
        sb.valueChanged.connect(changed)
        h.addWidget(cb)
        h.addWidget(sb)
        h.addStretch(1)
        return w

    def _tint_day_rows(self) -> None:
        """Shots of the open day that lie in a range: light blue, dark text kept."""
        tbl = getattr(self, "_day_table", None)
        dr = self._day_dr
        if tbl is None or dr is None or tbl.rowCount() == 0:
            return
        from PySide6.QtGui import QBrush
        spans = [(r["t0"], r["t1"]) for r in self._ranges if r["day"] == dr.day]
        tint = QBrush(QColor("#d9e8fb"))
        cols = tbl.columnCount()
        tbl.setUpdatesEnabled(False)
        try:
            for i, row in enumerate(self._day_rows):
                if i >= tbl.rowCount():
                    break
                ns = _row_ns(row)
                inside = ns is not None and any(a <= ns <= b for a, b in spans)
                for c in range(cols):
                    it = tbl.item(i, c)
                    if it is None:
                        continue
                    if inside:
                        it.setBackground(tint)
                    elif it.data(Qt.ItemDataRole.BackgroundRole) is not None:
                        it.setData(Qt.ItemDataRole.BackgroundRole, None)
        finally:
            tbl.setUpdatesEnabled(True)

    def _draw_range_bands(self) -> None:
        """The ranges of the open day as shaded bands with their numbers, and the
        From here mark as a dashed line. Plain artists on the x-axis transform —
        never axvspan, which re-autoscales the time axis (the date-tick trap)."""
        for a in getattr(self, "_day_range_artists", None) or []:
            try:
                a.remove()
            except Exception:
                pass
        self._day_range_artists = []
        ax = getattr(self, "_day_ax", None)
        dr = self._day_dr
        canvas = getattr(self, "_day_canvas", None)
        if ax is None or dr is None or canvas is None or not ax.has_data():
            return
        try:
            import matplotlib.dates as _mdates
            from matplotlib.patches import Rectangle
            from matplotlib.lines import Line2D
        except Exception:
            return
        tr = ax.get_xaxis_transform()
        sel_no = self._selected_range_no()
        for rg in self._ranges:
            if rg["day"] != dr.day:
                continue
            x0 = _mdates.date2num(_ns_to_prague(rg["t0"]))
            x1 = _mdates.date2num(_ns_to_prague(rg["t1"]))
            on = rg["no"] == sel_no
            p = Rectangle((x0, 0.0), max(0.0, x1 - x0), 1.0, transform=tr,
                          facecolor="#2f6fd0", alpha=0.30 if on else 0.15,
                          edgecolor="#1d4f9c", lw=1.4 if on else 0.7, zorder=0.5)
            ax.add_artist(p)
            t = ax.text((x0 + x1) / 2.0, 0.985, str(rg["no"]), transform=tr,
                        ha="center", va="top", fontsize=8, fontweight="bold",
                        color="#ffffff", zorder=7, clip_on=True,
                        bbox=dict(boxstyle="round,pad=0.2", fc="#1d4f9c", ec="none"))
            self._day_range_artists += [p, t]
        if self._range_mark_a is not None:
            x = _mdates.date2num(_ns_to_prague(self._range_mark_a))
            ln = Line2D([x, x], [0.0, 1.0], transform=tr, color="#1d4f9c", lw=1.3,
                        ls="--", zorder=7)
            ax.add_artist(ln)
            self._day_range_artists.append(ln)
        canvas.draw_idle()

    # ── the ranges table: remove, open ───────────────────────────────────────

    def _range_no_at(self, r: int):
        it = self._ranges_table.item(r, self._RG_C_NO)
        try:
            return int(it.text()) if it is not None else None
        except ValueError:
            return None

    def _on_range_cell_clicked(self, r: int, c: int) -> None:
        if c != self._RG_C_DEL:
            return
        no = self._range_no_at(r)
        if no is not None:
            # After this click has been handled: the row is about to be destroyed.
            QTimer.singleShot(0, lambda n=no: self._range_remove(n))

    def _on_range_double_clicked(self, r: int, c: int) -> None:
        if c == self._RG_C_DEL:
            return
        no = self._range_no_at(r)
        if no is not None:
            QTimer.singleShot(0, lambda n=no: self._open_range(n))

    def _open_range(self, no) -> None:
        """Open the range's day (when another is open) zoomed onto the range, with
        its first shot picked."""
        rg = self._range_by_no(no)
        if rg is None:
            return
        dr = self._dr_for_day(rg["day"])
        if dr is None:
            self._day_hint(f"{rg['day']} has no shots in range in this camera tab.")
            return
        if dr is not self._day_dr:
            results = self._day_results
            i = next((k for k, d in enumerate(results) if d is dr), None)
            if i is not None:
                # Quietly: a selection change in the results closes the window.
                sm = self._table.selectionModel()
                sm.blockSignals(True)
                self._table.selectRow(i)
                sm.blockSignals(False)
                self._table.viewport().update()
            self._show_day_panel(dr)
        self._day_zoom_to(rg["t0"], rg["t1"])
        rows = self._rows_in_range(dr, rg["t0"], rg["t1"])
        if rows:
            self._select_day_shot_by_ns(_row_ns(rows[0]))
        self._fill_ranges_table(select_no=no)
        self._draw_range_bands()

    def _day_zoom_to(self, t0: int, t1: int) -> None:
        ax = getattr(self, "_day_ax", None)
        if ax is None or self._day_canvas is None:
            return
        try:
            import matplotlib.dates as _mdates
        except Exception:
            return
        x0 = _mdates.date2num(_ns_to_prague(int(t0)))
        x1 = _mdates.date2num(_ns_to_prague(int(t1)))
        pad = max((x1 - x0) * 0.10, 60.0 / 86400.0)
        self._day_xlim_stack.append(tuple(ax.get_xlim()))
        ax.set_xlim(x0 - pad, x1 + pad)
        self._retick_day_xaxis(draw=False)
        self._day_canvas.draw_idle()

    def _show_day_shot(self, *_a):
        """Picked shot of the opened day → the panel preview on the right."""
        dr = self._day_dr
        # The window's own visibility, not the panel's: a redraw asked for while
        # another Image Tools tab is in front still belongs to the opened day.
        if dr is None or not self._day_open():
            return
        sel = sorted(set(i.row() for i in self._day_table.selectedIndexes()))
        rows = [self._day_rows[i] for i in sel if i < len(self._day_rows)]
        if not rows:
            return
        row_idx = sel[0]
        row = rows[0]
        dt_obj = row.get("_dt")
        if dt_obj is None:
            return
        cam = self._day_cam
        # Full multi-PV caption (search + also-show), same as a day row
        energy = self._build_energy_text(dr, row, row.get("_ns"))
        self._preview_gen += 1
        gen = self._preview_gen
        gname = self._gradient_cb.currentText()
        auto, gam, con, off = self._bc_args()
        ns = row.get("_ns")
        cache = self._day_hour_cache
        # The handle under the curve follows the list, whichever way the shot was
        # picked, and the next shots to read ahead are the ones past this one.
        self._day_sync_slider(row_idx)
        self._day_last_idx = row_idx
        # The shot to come back to on another camera's tab, and the line on the graph.
        if not self._restoring_focus:
            self._focus_day = dr.day
            self._focus_shot_ns = ns
            self._focus_panel_open = True
        self._move_day_marker(ns)
        if dr.status == "data":
            # Load data: the shot list and the curve are real, the pictures were
            # never asked for. Walking the share for one anyway is exactly the
            # cost that button exists to avoid.
            self._current_preview_path = None
            self._preview_widget.set_placeholder(
                "Numbers only — press Load images for the pictures")
            self._on_preview_ready(None, "", gen)
            return
        if not cam:
            self._log("No camera for these results — nothing to preview.")
            self._current_preview_path = None
            self._on_preview_ready(None, "", gen)
            self._day_set_image_cell(row_idx, None, "no camera for these results")
            return

        # What the share has already answered for this row, read here on the main
        # thread: a path, "" for "there is no frame", or None for "nobody has asked".
        # Holding the down-arrow through a filled list must not cost a reading of the
        # share per row.
        known = self._day_cell_known(row_idx)

        # Already in memory? Then it is painted right here, on the main thread, with
        # no reading of the share at all — this is what makes walking the slider (or
        # holding an arrow key) back over shots already seen instant.
        args = (gname, auto, gam, con, off)
        fill_gen = self._day_fill_gen     # the day list this answer belongs to
        if known:
            hit = self._preview_cache.get(self._preview_key(known, args))
            if hit is not None:
                self._current_preview_path = Path(known)
                self._deliver_preview(hit, energy, gen)
                self._queue_preview_prefetch()
                return

        def _resolve_and_load():
            # Hour folders are resolved per shot on a worker thread: the shots in range
            # span the whole day, and probing an SMB folder on the UI thread freezes it.
            # The reading and decoding of the frame below stays on this thread too,
            # which is why the known-path case is not shortcut on the main thread.
            if known is None:
                img = self._find_image_for_shot(dr, cam, dt_obj, ns, cache)
            else:
                img = Path(known) if known else None
            if gen != self._preview_gen:
                return
            if img is None:
                self._preview_sig.log_msg.emit(
                    f"⚠ no image within {IMG_MATCH_TOL_NS/1e9:.0f}s for "
                    f"{dt_obj:%Y-%m-%d %H:%M:%S} ({cam})")
                self._preview_sig.show.emit(None, "", gen)
                if known is None:
                    self._preview_sig.day_img.emit(
                        row_idx, "",
                        f"no frame within {IMG_MATCH_TOL_NS/1e9:.0f}s of this shot",
                        fill_gen)
                return
            self._current_preview_path = img
            if known is None:
                # The path is now known — the Frame time cell of this row can name it
                # without a second walk of the share.
                self._preview_sig.day_img.emit(row_idx, str(img), "", fill_gen)
            self._load_and_show_preview(img, energy, gen, gname, auto, gam, con, off)

        # On the loader pool, not on a thread of its own: a drag of the slider used
        # to start one thread per shot it passed over. Six at a time is what a share
        # answers well — the read is waiting, not work.
        # Ahead of anything read in advance: the shot being looked at is what the
        # operator is waiting for.
        self._preview_pool.start(_PreviewTask(self, _resolve_and_load, gen), 1)
        self._queue_preview_prefetch()

    def _ranges_open_in_slider(self):
        """The images of the picked ranges to the Image Slider as a discrete folder
        — looked up and copied on a worker, with progress and Stop on the bar under
        the send buttons."""
        plan = [it for it in self._range_send_items() if _shot_dt(it[2]) is not None]
        if not plan:
            QMessageBox.warning(self, "No images", "The ranges give no image in the "
                                                   "camera tab in front.")
            return
        self._send_plan_to_slider(plan)

    def _make_results_table(self) -> QTableWidget:
        table = _ResultsTable(0, len(RES_HEADERS))
        table.setHorizontalHeaderLabels(RES_HEADERS)
        hh = table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Every column fits its contents; the Folder column (the last one) takes
        # whatever width is left, or its path's width when that is more — then the
        # table scrolls sideways. A column the operator drags keeps that width
        # (_ResultsTable).
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # No word wrap: Qt breaks the path after the hyphen of "\\users-L3…" and
        # a one-line row then showed only "\\users-". Two-line PV cells keep
        # their lines — those are real line breaks, not wrapping.
        table.setWordWrap(False)
        table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        hi = table.horizontalHeaderItem(RES_COL_IMG)
        if hi is not None:
            hi.setToolTip("✓ the frame of this row is on the share\n"
                          "✕ looked for, nothing within "
                          f"{IMG_MATCH_TOL_NS / 1e9:.0f} s of the shot\n"
                          "— not looked for yet (press Load images)")
        hd = table.horizontalHeaderItem(RES_COL_DIFF)
        if hd is not None:
            hd.setToolTip("How far the value is from the target.\n"
                          "Range: from the middle of the range;\n"
                          "above / below: from the limit.")
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(_TABLE_QSS)
        # Right-click: Copy / Save as CSV (the table's own), then Pin for compare.
        table.menu_hook = self._results_menu_hook
        table.selectionModel().selectionChanged.connect(self._on_main_selection_changed)
        table.doubleClicked.connect(self._on_table_double_clicked)
        table.cellClicked.connect(self._on_table_cell_clicked)
        return table

    def _rebuild_result_tabs(self, cams: "list", keep_rows: bool = False):
        """One empty tab per camera of the search about to run (None = no camera).

        `keep_rows` is a Load images that follows a Load data over the same days,
        hours, PVs and bands: those rows ARE the answer already, and only their
        picture half is about to be filled in. Emptying the table under the
        operator's hands made a reused run look exactly like a fresh one — the
        list vanished and crawled back day by day. So the tables of the cameras
        that already have rows are carried over, and only a camera picked since
        gets a new, empty one."""
        keep: "dict[object, tuple]" = {}
        if keep_rows:
            keep = {c: (self._cam_tables[c], self._cam_results[c])
                    for c in (cams or [None]) if c in self._cam_tables}
        # The opened day belongs to rows that are about to be thrown away — and even
        # when the rows stay, the _DayResult behind them is replaced by this run.
        self._hide_day_panel()
        # And so do the remembered folder listings. A new search is the one moment
        # where everything is dropped anyway, so it is also where the cache is emptied
        # — otherwise a long session could hold fifteen hundred camera folders in
        # memory, and a re-searched day would keep answering from yesterday's listing.
        # A REUSED run is not a new search: it is the second half of the one whose
        # rows are being kept, over the same days and the same cameras, so emptying
        # the cache here only made it re-read every folder it had just read.
        # Closed hours stay: they can never change, the size cap bounds the memory,
        # and re-listing them was a large part of a repeated search's time.
        if not keep_rows:
            self._scan_cache.forget(open_only=True)
        self._results_tabs.blockSignals(True)
        _kept_tables = [t for t, _r in keep.values()]
        while self._results_tabs.count():
            w = self._results_tabs.widget(0)
            self._results_tabs.removeTab(0)
            if any(w is t for t in _kept_tables):
                continue          # carried over, rows and all — do not cut it loose
            # Cut the old table loose first: it is destroyed later by the event loop,
            # and a selection signal arriving from a table that no longer has a tab
            # would be answered with the NEW tab's rows.
            try:
                w.selectionModel().selectionChanged.disconnect()
            except (RuntimeError, TypeError):
                pass
            w.deleteLater()
        self._cam_tables = {}
        self._cam_results = {}
        self._cam_order = list(cams) if cams else [None]
        # The remembered day/shot described rows that no longer exist.
        self._focus_day = None
        self._focus_shot_ns = None
        self._focus_panel_open = False
        for cam in self._cam_order:
            got = keep.get(cam)
            if got is not None:
                table, rows = got
            else:
                table, rows = self._make_results_table(), []
            self._cam_tables[cam] = table
            self._cam_results[cam] = rows
            label = _clean_cam_for_filename(cam) if cam else "no camera"
            idx = self._results_tabs.addTab(table, label)
            self._results_tabs.setTabToolTip(idx, cam or "No camera selected")
        self._results_tabs.tabBar().setVisible(len(self._cam_order) > 1)
        self._results_tabs.setCurrentIndex(0)
        self._results_tabs.blockSignals(False)
        self._load_rotation_controls()
        # The histogram described rows that were just replaced.
        self._update_shot_hist()
        # The ranges stay (they are times of days, not rows), but their counts
        # are read from the rows that were just replaced.
        if getattr(self, "_ranges", None):
            self._ranges_changed()

    def _clear_results(self):
        """Empty the results table and go back to a single, camera-less tab.

        A finished search leaves one tab per camera it ran with, and every export
        button, the preview and the shot dialog read the tab in front -- so the only way
        back to a clean table used to be running another search."""
        if self._search_running:
            return
        self._rebuild_result_tabs([None])
        # Clearing the table clears what was read for it: Load images must not
        # fill an emptied table from numbers nobody can see any more.
        self._pv_run_key = None
        self._pv_payload = {}
        self._result_lbl.setText("Results")
        # Drop the picture with the rows it belonged to, or it keeps describing a shot
        # that is no longer in the table.
        self._preview_gen += 1
        self._current_preview_path = None
        self._on_preview_ready(None, "", self._preview_gen)
        # Clear means clear: the picked ranges went with the rows.
        if self._ranges:
            self._range_push_undo()
            self._ranges = []
            self._ranges_changed()
        self._sync_export_buttons()
        self._log("Results table cleared.")

    def _current_cam_key(self):
        """The camera whose tab is in front."""
        idx = self._results_tabs.currentIndex()
        if 0 <= idx < len(self._cam_order):
            return self._cam_order[idx]
        return self._cam_order[0] if self._cam_order else None

    @property
    def _table(self) -> QTableWidget:
        return self._cam_tables[self._current_cam_key()]

    @property
    def _day_results(self) -> "list[_DayResult]":
        return self._cam_results[self._current_cam_key()]

    def _all_results(self) -> "list[_DayResult]":
        return [dr for cam in self._cam_order for dr in self._cam_results[cam]]

    def _on_result_tab_changed(self, _idx: int):
        """Another camera's tab came to the front.

        The day and the shot the operator was looking at are the SAME question asked of
        another camera, so they are carried over: the row of that day is selected here
        too, the shot list is reopened and the shot with the same timestamp is picked.
        The shot list is PV-derived, so its timestamps are identical in every tab.
        Before this, switching camera dropped both and left an empty preview."""
        # The Rot controls follow the camera in front (one angle per camera).
        self._load_rotation_controls()
        want_day = self._focus_day
        want_ns = self._focus_shot_ns
        want_panel = self._focus_panel_open
        # The panel belongs to the tab we are leaving. When it is going to be reopened
        # for the same day, the window itself stays up (see _hide_day_panel) and is
        # only refilled; it is hidden at the end if the reopen does not happen.
        self._day_switching = bool(want_panel and want_day is not None)
        try:
            self._hide_day_panel()
            if want_day is None:
                self._on_selection_changed()
                return

            results = self._day_results
            row = next((i for i, dr in enumerate(results) if dr.day == want_day), None)
            if row is None:
                # This camera has not answered for that day (yet). The wish is KEPT,
                # so a row arriving later from a still-running search is selected the
                # moment it lands (_maybe_restore_focus_row) instead of the day being
                # lost.
                self._on_selection_changed()
                return

            self._restore_focus_to_row(row, want_day, want_ns, want_panel)
        finally:
            if self._day_switching:
                # Not reopened after all: close it now, the way it used to close.
                self._day_switching = False
                self._hide_day_panel()

    def _restore_focus_to_row(self, row: int, want_day, want_ns, want_panel: bool):
        """Put the remembered day (and shot) back on screen in the tab now in front."""
        results = self._day_results
        self._restoring_focus = True
        try:
            # Select the day row FIRST: that fires _on_main_selection_changed, which
            # closes the panel. Only then may the panel be reopened.
            self._table.selectRow(row)
            dr = results[row]
            if want_panel and dr.rows_in_tol:
                # A shot list that fails to build must not also cost the selected day
                # row — the row is the cheap half of the answer.
                try:
                    self._show_day_panel(dr)
                    self._select_day_shot_by_ns(want_ns)
                except Exception as exc:
                    self._log(f"Shot list could not be reopened: "
                              f"{type(exc).__name__}: {exc}")
                    self._hide_day_panel()
        finally:
            self._restoring_focus = False
        # Restore left the remembered pick untouched; the preview/buttons still need
        # to be brought in line with the tab that is now in front.
        self._focus_day, self._focus_shot_ns = want_day, want_ns
        self._focus_panel_open = want_panel and self._day_open()
        self._on_selection_changed()

    def _maybe_restore_focus_row(self, cam, day):
        """A row that just arrived for the day the operator is waiting on.

        Switching camera while a search is still running lands on a tab that has not
        been filled that far yet; without this the day was dropped and never came back,
        even once its row appeared."""
        if day != self._focus_day or cam != self._current_cam_key():
            return
        if self._table.selectedIndexes():
            return
        results = self._day_results
        row = next((i for i, dr in enumerate(results) if dr.day == day), None)
        if row is None:
            return
        self._restore_focus_to_row(row, day, self._focus_shot_ns,
                                   self._focus_panel_open)

    def _select_day_shot_by_ns(self, want_ns):
        """Pick the shot of the opened day whose timestamp matches — nearest wins, so
        a camera whose day holds one shot fewer still lands next to the right one."""
        if not self._day_rows:
            return
        if want_ns is None:
            self._day_table.selectRow(0)
            return
        best_i, best_d = 0, None
        for i, row in enumerate(self._day_rows):
            ns = row.get("_ns")
            if ns is None:
                continue
            d = abs(int(ns) - int(want_ns))
            if best_d is None or d < best_d:
                best_i, best_d = i, d
        self._day_table.selectRow(best_i)
        self._day_table.scrollToItem(self._day_table.item(best_i, 0))

    def _on_main_selection_changed(self):
        """A day row was picked in the results table.

        The shot list underneath belongs to the day that was opened, so picking another
        row (or clearing the selection) closes it instead of leaving it describing a day
        that is no longer selected."""
        if not self._restoring_focus:
            rows = sorted(set(i.row() for i in self._table.selectedIndexes()))
            results = self._day_results
            r = rows[0] if rows else -1
            self._focus_day = results[r].day if 0 <= r < len(results) else None
            self._focus_shot_ns = None
            self._focus_panel_open = False
        self._hide_day_panel()
        self._on_selection_changed()
        self._sync_workshop_button()

    def _refresh_preview(self):
        """Re-render what is on screen with the current display settings: the shot
        picked in the opened day list, otherwise the selected day row."""
        if self._day_open() and self._day_table.selectedIndexes():
            self._show_day_shot()
            return
        if self._table.selectedIndexes():
            self._on_selection_changed()

    # ── ROTATION (one angle per camera) ──────────────────────────────────────
    @staticmethod
    def _cam_name(cam) -> str:
        """The plain camera name of a result-tab key, a camera tuple or a path."""
        if cam is None:
            return ""
        if isinstance(cam, (tuple, list)) and cam:
            cam = cam[-1]
        return str(cam)

    def _rotation_for(self, cam) -> "tuple[int, bool]":
        v = self._rot_by_cam.get(self._cam_name(cam))
        if not v:
            return 0, False
        return int(v[0]) % 360, bool(v[1])

    def _rotation_now(self) -> "tuple[int, bool]":
        """The angle of the camera whose tab is in front."""
        try:
            cam = self._current_cam_key()
        except Exception:
            cam = None
        return self._rotation_for(cam)

    def _load_rotation_controls(self) -> None:
        """Put the front camera's angle into the Rot row (no re-render, no save)."""
        if not hasattr(self, "_rotation_slider"):
            return
        deg, fit = self._rotation_now()
        for w, v in ((self._rotation_slider, deg), (self._rotation_sb, deg)):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self._cb_rot_fit.blockSignals(True)
        self._cb_rot_fit.setChecked(fit)
        self._cb_rot_fit.blockSignals(False)

    def _on_rotation_slider_changed(self, value: int) -> None:
        self._rotation_sb.blockSignals(True)
        self._rotation_sb.setValue(int(value))
        self._rotation_sb.blockSignals(False)
        self._on_rotation_changed()

    def _on_rotation_box_changed(self, value: int) -> None:
        self._rotation_slider.blockSignals(True)
        self._rotation_slider.setValue(int(value))
        self._rotation_slider.blockSignals(False)
        self._on_rotation_changed()

    def _set_rotation_preset(self, deg: int) -> None:
        for w in (self._rotation_slider, self._rotation_sb):
            w.blockSignals(True)
            w.setValue(int(deg) % 360)
            w.blockSignals(False)
        self._on_rotation_changed()

    def _on_rotation_changed(self) -> None:
        """Store the Rot row for the front camera, remember it, turn the preview."""
        try:
            cam = self._cam_name(self._current_cam_key())
        except Exception:
            cam = ""
        deg = int(self._rotation_slider.value()) % 360
        fit = bool(self._cb_rot_fit.isChecked())
        if cam:
            if deg == 0 and not fit:
                self._rot_by_cam.pop(cam, None)
            else:
                self._rot_by_cam[cam] = [deg, fit]
            self._remember_choice("rot_by_cam", {k: list(v) for k, v in
                                                 self._rot_by_cam.items()})
        # Turn the picture already on screen again — no new read of the frame.
        last = self._preview_last
        if last is not None and last[2] == self._preview_gen:
            self._on_preview_ready(*last)

    # ── EVENTS ────────────────────────────────────────────────────────────────

    def _on_date_changed(self):
        self._update_date_info()
        self._sync_pick_buttons()
        self._load_cameras()

    # ── PV column helpers ─────────────────────────────────────────────────
    # This tab names a PV by its COLUMN key — a preset key ("sbw4") or, for anything
    # else, the archiver channel itself. The shared PV registry (the one the Image
    # Slider's picker writes, see is_t.pv_registry_save) names the same PVs by their
    # DISPLAY name ("SBW4"), and an added PV there is keyed by its channel. So the two
    # name spaces differ in exactly one place — the presets — and these two functions
    # are the whole translation. Everything else on both sides is left as it was.
    @staticmethod
    def _name_for_col(col: str) -> str:
        """The shared registry's name for one of this tab's columns."""
        sl = _get_slider_module()
        for name, c in sl.PV_DISPLAY_TO_COL.items():
            if c == col:
                return name
        return col

    @staticmethod
    def _col_for_name(name: str) -> str:
        """This tab's column key for a name the shared picker handed back."""
        sl = _get_slider_module()
        return sl.PV_DISPLAY_TO_COL.get(name, name)

    def _col_label(self, col: str) -> str:
        """A name typed in the picker wins over the preset label — wanting to see a
        different name is the only reason anyone renames a PV.

        The names live in the SHARED registry, so a PV renamed in the Image Slider
        reads the same here and the other way round."""
        sl = _get_slider_module()
        return (sl.PV_LABELS.get(self._name_for_col(col))
                or PV_COLUMNS.get(col, col))

    def _col_short(self, col: str) -> str:
        return self._col_label(col).split(" [")[0]

    def _col_channel(self, col: str) -> str:
        """The archiver channel the column actually reads.

        Preset labels ("SBW4 [J]") hide which beamline the channel belongs to —
        SBW4 is L3-SBW4-PM311:Energy, PTM1 is a HAPLS- name — so every place the
        user points at a PV must be able to show this name.  Arbitrary typed-in
        channels are their own name. A formula shows its expression and the channels
        it is computed from."""
        d = _col_formula(col)
        if d is not None:
            chans = ", ".join(_col_read_channels(col)) or "no PV"
            return f"{d.get('expr') or ''}  (from {chans})"
        return CPVA_CHANNEL_MAP.get(col, col)

    # ── SEARCH PROGRESS ───────────────────────────────────────────────────────

    # The bar is driven in permille of the whole job, so a step that takes a minute
    # still moves it; the count printed on it stays in whole days × cameras, which is
    # what the operator counts in.
    _PROG_SCALE = 1000

    def _prog_take(self, owner: str, total_units: float, stage: str) -> None:
        """Hand the one progress bar to `owner` ("search" or "cameras").

        There is a single bar under Load data and two jobs that can want it. The
        search always wins: a camera scan started earlier must go quiet rather than
        overwrite what the search is saying."""
        if owner != "search" and getattr(self, "_prog_owner", None) == "search":
            return
        self._prog_owner = owner
        self._prog_total = max(1e-9, float(total_units))
        self._prog_units = 0.0
        self._prog_t0 = time.monotonic()
        self._prog_stage = stage
        self._prog_hits = 0
        # Nothing can be said about the time left until the job says so. A job that
        # never says anything (the camera scan) therefore shows no estimate at all,
        # which is better than one it cannot stand behind.
        self._prog_eta = -1.0
        self._prog.setRange(0, self._PROG_SCALE)
        self._prog.setValue(0)
        self._prog.setVisible(True)
        self._prog_lbl.setVisible(True)
        stop = getattr(self, "_btn_search_stop", None)
        if stop is not None:
            # Only a search can be stopped from here; the camera scan is short.
            stop.setVisible(owner == "search")
            stop.setEnabled(owner == "search")
        # The elapsed time on the bar ticks every second, even while no step ends.
        tick = getattr(self, "_prog_tick", None)
        if tick is None:
            tick = self._prog_tick = QTimer(self)
            tick.setInterval(1000)
            tick.timeout.connect(
                lambda: self._sync_prog_text(getattr(self, "_prog_units", 0.0)))
        if owner == "search":
            tick.start()
        else:
            tick.stop()
        self._sync_prog_text(0.0)

    def _prog_release(self, owner: str) -> None:
        """Put the bar away — unless the other job has taken it over meanwhile."""
        if getattr(self, "_prog_owner", None) != owner:
            return
        self._prog_owner = None
        tick = getattr(self, "_prog_tick", None)
        if tick is not None:
            tick.stop()
        self._prog.setVisible(False)
        self._prog_lbl.setVisible(False)
        stop = getattr(self, "_btn_search_stop", None)
        if stop is not None:
            stop.setVisible(False)

    def _on_search_stop(self):
        """Stop on the search bar: the worker finishes the day it is on and every
        frame hunt not yet started is dropped. Rows already in the table stay."""
        if not self._search_running:
            return
        self._search_stop.set()
        self._btn_search_stop.setEnabled(False)
        self._prog_stage = "stopping — the rows already found stay"
        self._sync_prog_text(getattr(self, "_prog_units", 0.0))
        self._log("Search: Stop pressed — finishing the day in hand.")

    def _sync_prog_text(self, units: float):
        """How far along and roughly how much is left, on the bar; what is being read
        right now, on the line under it. A bar with no words says nothing about a
        search that runs for minutes.

        The time left is NOT worked out here. It comes from the job itself (the `eta`
        signal), because the work is not one uniform thing: reading the archiver runs
        every day at once and is quick, looking the frames up then walks the share day
        by day and is slow. Spreading one straight line over both halves is what made
        the old estimate jump from two minutes to ten seconds and back."""
        total = max(1.0, float(getattr(self, "_prog_total", 1.0)))
        parts = [f"{int(units)}/{int(round(total))}"]
        hits = getattr(self, "_prog_hits", 0)
        if hits:
            parts.append(f"{hits} found")
        if getattr(self, "_prog_owner", None) == "search":
            # How long the search has run (user, 21.12.2026).
            parts.append(cpva.fmt_elapsed(
                time.monotonic() - getattr(self, "_prog_t0", time.monotonic()))
                + " elapsed")
        eta = float(getattr(self, "_prog_eta", -1.0) or -1.0)
        if eta > 0 and units < total:
            if eta >= 90:
                # Rounded the way people round — 2.5 minutes is "3 min", not the "2"
                # that Python's own rounding of a half gives.
                parts.append(f"~{int(eta / 60 + 0.5)} min left")
            else:
                parts.append(f"~{max(1, int(eta))} s left")
        self._prog.setFormat("  ·  ".join(parts))
        self._prog_lbl.setText(getattr(self, "_prog_stage", "") or "working…")

    def _on_eta(self, secs: float):
        """Seconds still to go, as measured by the job; -1 = say nothing."""
        self._prog_eta = float(secs)
        self._sync_prog_text(getattr(self, "_prog_units", 0.0))

    def _on_progress(self, units: float):
        self._prog_units = float(units)
        total = max(1e-9, float(getattr(self, "_prog_total", 1.0)))
        self._prog.setValue(
            int(min(1.0, self._prog_units / total) * self._PROG_SCALE))
        self._sync_prog_text(self._prog_units)

    def _on_stage(self, text: str):
        if self._search_running and self._search_stop.is_set():
            return                  # the bar keeps saying it is stopping
        self._prog_stage = text
        self._sync_prog_text(getattr(self, "_prog_units", 0.0))

    def _col_unit(self, col: str) -> str:
        if col in MJ_COLUMNS:
            return "mJ"
        if col == "waveplate":
            return "—"
        if col in PV_COLUMNS:
            return "J"
        # An added channel: the same unit its values are printed with.
        return _col_unit_text(col)

    # ── the shared PV picker ──────────────────────────────────────────────
    @staticmethod
    def _is_slider_formula(name: str) -> bool:
        """A name that is one of the Image Slider's computed values — a formula
        or a recipe preset ("Compressed SBW4"). Those are not offered here and a
        saved one is dropped (user, 10.12.2026): as a condition it found nothing."""
        sl = _get_slider_module()
        if name in getattr(sl, "PV_PRESET_RECIPES", {}):
            return True
        return any(str(d.get("name") or "") == name for d in sl.PV_DERIVED)

    def _drop_slider_formulas(self) -> None:
        """Take the Image Slider's computed values out of this tab's saved PV
        list, and say so in the log."""
        gone = [n for n in self._pv_registered if self._is_slider_formula(n)]
        gone += [self._name_for_col(c["col"]) for c in self._pv_cfg
                 if self._is_slider_formula(self._name_for_col(c["col"]))]
        if not gone:
            return
        self._pv_registered = [n for n in self._pv_registered
                               if not self._is_slider_formula(n)]
        self._pv_cfg = [c for c in self._pv_cfg
                        if not self._is_slider_formula(self._name_for_col(c["col"]))]
        self._pv_hidden = {n for n in self._pv_hidden
                           if not self._is_slider_formula(n)}
        self._log("PV list: left out the Image Slider's computed "
                  f"value{'s' if len(set(gone)) > 1 else ''} "
                  + ", ".join(sorted(set(gone))))

    def _warm_channel_list(self):
        """Pull the archiver's channel listing into the shared cache, off the UI
        thread. Nothing here needs the answer — the picker asks for it again and is
        served from memory."""
        def worker():
            try:
                cpva.fetch_channels_cached("**", timeout=CPVA_HTTP_TIMEOUT)
            except Exception:
                pass          # the picker retries and says so itself
        threading.Thread(target=worker, daemon=True).start()

    def _open_pv_config(self, then=None):
        """The Image Slider's PV picker, opened as a plain picker.

        What comes back is split in two, the way the Image Finder splits it: the
        REGISTRY (added PVs, names, units) is shared and goes to the shared store,
        while the BAND each PV is judged against — target, tolerance and whether the
        search filters on it at all — belongs to this tab and is kept here, matched
        back onto the PVs that are still picked.

        Min/Max and "What it is" are switched off: this tab judges a PV against a
        target ± tolerance typed on its own row, so a second alarm band would only
        contradict it, and every PV it can read is an archiver channel."""
        sl = _get_slider_module()
        self._sync_pv_cfg_from_rows()
        picked_names = [self._name_for_col(c["col"]) for c in self._pv_cfg]
        picked_names = [n for n in picked_names if not self._is_slider_formula(n)]
        # The eye is what decides whether a PV gets a row here, so "hidden" is every
        # picked-and-registered PV that has no row.
        hidden = {n for n in self._pv_registered
                  if n not in picked_names and not self._is_slider_formula(n)}
        # No formulas and no recipe presets: those are the Image Slider's computed
        # values (user, 10.12.2026). The shared formulas are left exactly as they are.
        dlg = sl.PvConfigDialog(picked_names + sorted(hidden),
                                sl.PV_CUSTOM_CHANNELS, [], sl.PV_LABELS,
                                hidden=hidden, units=sl.PV_CUSTOM_UNITS,
                                limits=sl.PV_LIMITS, parent=self,
                                show_limits=False, show_kind=False,
                                formulas=False)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self._guide_chain = False
            return
        formula_names = {str(d.get("name") or "") for d in sl.PV_DERIVED}
        formula_limits = {n: v for n, v in sl.PV_LIMITS.items() if n in formula_names}
        sl.PV_CUSTOM_CHANNELS.clear()
        sl.PV_CUSTOM_CHANNELS.update(dlg.custom_channels())
        sl.PV_LABELS.clear()
        sl.PV_LABELS.update(dlg.labels())
        sl.PV_CUSTOM_UNITS.clear()
        sl.PV_CUSTOM_UNITS.update(dlg.custom_units())
        sl.PV_LIMITS.clear()
        sl.PV_LIMITS.update(dlg.limits())
        sl.PV_LIMITS.update(formula_limits)
        sl.pv_registry_save()

        selected = list(dlg.selected_names())
        self._pv_registered = selected
        hidden_now = set(dlg.hidden_names()) & set(selected)
        # A formula is a column like any other: the search reads the PVs it is
        # computed from by itself (_formula_rows_for_day), so they need no row here.
        visible = [n for n in selected if n not in hidden_now]
        # The band each PV was judged against survives the trip: matched back by the
        # column, so re-opening the picker to add one PV cannot retype the others.
        old = {c["col"]: c for c in self._pv_cfg}
        self._pv_cfg = []
        for name in visible:
            col = self._col_for_name(name)
            self._pv_cfg.append(old.get(col) or {
                "col": col, "target": 10.0, "tol": 0.0, "filter": False})
        self._pv_hidden = hidden_now
        self._rebuild_pv_rows()
        self._save_pv_state()
        self._log(f"PV list: {len(self._pv_cfg)} shown"
                  + (f", {len(hidden_now)} hidden" if hidden_now else ""))
        if callable(then):
            QTimer.singleShot(0, then)
        else:
            self._guide_next(pv_done=True)

    def _remove_pv_col(self, col: str):
        """The ✕ on a row: this PV stops being read at all.

        Taken out of the picked set as well, not merely off the panel — the ✕ on a row
        and the ✕ in the picker are two ends of one switch, the way the picker's own
        tick box and its ✕ are."""
        self._sync_pv_cfg_from_rows()
        self._pv_cfg = [c for c in self._pv_cfg if c["col"] != col]
        name = self._name_for_col(col)
        self._pv_registered = [n for n in self._pv_registered if n != name]
        self._pv_hidden.discard(name)
        self._rebuild_pv_rows()
        self._save_pv_state()

    # ── one PV's name and channel (right-click on its row) ─────────────────
    def _on_pv_table_menu(self, pos):
        """Right-click on a conditions-table row (its name cell or the air around a
        box); `pos` is in the table's viewport, as Qt gives it for a scroll area."""
        tbl = self._pv_table_sf
        r = tbl.rowAt(pos.y())
        if 0 <= r < len(self._pv_rows):
            self._on_pv_row_menu(self._pv_rows[r]["col"], pos, tbl.viewport())

    def _on_pv_row_menu(self, col: str, pos, widget=None):
        w = widget if widget is not None else self.sender()
        menu = QMenu(self)
        act_ren = menu.addAction("Rename…")
        act_cpy = menu.addAction("Copy archiver channel name")
        menu.addSeparator()
        act_del = menu.addAction("Remove")
        chosen = menu.exec((w if w is not None else self).mapToGlobal(pos))
        if chosen is act_ren:
            self._rename_pv_col(col)
        elif chosen is act_cpy:
            QApplication.clipboard().setText(self._col_channel(col))
            self._log(f"Copied to clipboard: {self._col_channel(col)}")
        elif chosen is act_del:
            self._remove_pv_col(col)

    def _rename_pv_col(self, col: str):
        """Give a PV the name the operator wants to READ — a channel added by name is
        called "HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy", which is unreadable in a 280 px
        row and over a picture. Display only: the channel stays the identity
        everywhere, so a rename cannot repoint a column at different data.

        The name goes into the SHARED registry, so the Image Slider and the Image
        Finder print the PV under it too — one PV, one name, whichever tab you are in."""
        sl = _get_slider_module()
        name = self._name_for_col(col)
        txt, ok = QInputDialog.getText(
            self, "Rename PV", f"Name shown for\n{self._col_channel(col)}",
            QLineEdit.EchoMode.Normal, self._col_label(col))
        if not ok:
            return
        txt = txt.strip()
        self._sync_pv_cfg_from_rows()
        if txt and txt != PV_COLUMNS.get(col, col) and txt != name:
            sl.PV_LABELS[name] = txt
        else:
            sl.PV_LABELS.pop(name, None)      # back to the PV's own name
        sl.pv_registry_save()
        self._rebuild_pv_rows()
        self._save_pv_state()

    # ── saved PV list ─────────────────────────────────────────────────────
    # The PV list is the one thing in this tab that is typed rather than picked off
    # what is already on screen, so it is the one thing worth surviving a restart —
    # the same reason the Slider persists its PV selection.
    _UI_STATE_PATH = _sf_state_dir() / "shotfinder_ui_state.json"

    def _read_ui_state_file(self) -> dict:
        try:
            data = json.loads(self._UI_STATE_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_ui_state_file(self, updates: dict):
        """Merge into the state file rather than replacing it. The PV list and the
        open/closed panel groups share one document, so a writer that rewrites the whole
        thing silently throws away the other one's half."""
        data = self._read_ui_state_file()
        data.update(updates)
        path = self._UI_STATE_PATH
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Written whole to a side file and swapped in: a write cut off half way
            # must not leave a state file that reads as empty next start.
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            os.replace(tmp, path)
            return True
        except Exception as exc:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            self._state_write_failed(exc)
            return False

    def _state_write_failed(self, exc: Exception) -> None:
        """A settings write that did not happen is said — in the Log every time, and
        once on the status line under Load data (not on every slider move)."""
        msg = (f"Settings not saved ({self._UI_STATE_PATH.name}): "
               f"{type(exc).__name__}: {exc}")
        self._log(msg)
        if getattr(self, "_state_warned", False):
            return
        lbl = getattr(self, "_warn_lbl", None)
        if lbl is None:
            self._state_warn_pending = msg     # shown once the panel exists
            return
        self._state_warned = True
        lbl.setText("⚠ Settings could not be saved — see the Log.")
        lbl.setToolTip(msg)
        lbl.setVisible(True)

    def _on_section_toggled(self, key: str, expanded: bool):
        self._ui_state[f"sec_{key}"] = bool(expanded)
        self._write_ui_state_file({f"sec_{key}": bool(expanded)})

    def _set_all_sections(self, expanded: bool):
        """Expand all / Collapse all — one write for the whole panel."""
        upd = {}
        for key, sec in getattr(self, "_sections", {}).items():
            sec.set_expanded(expanded)
            self._ui_state[f"sec_{key}"] = bool(expanded)
            upd[f"sec_{key}"] = bool(expanded)
        self._write_ui_state_file(upd)

    def _load_pv_state(self):
        # The whole state document, kept so the panel can ask it which groups were
        # left open while it is being built.
        self._ui_state = self._read_ui_state_file()
        data = self._ui_state
        sl = _get_slider_module()
        # The added PVs, their names and their units are SHARED with the Image Slider
        # and the Image Finder now. Load the registry before anything reads a label.
        try:
            sl.pv_registry_load()
        except Exception:
            pass
        if not data:
            return                  # no state yet, or unreadable — start empty

        # One-off migration. This tab used to keep its own names in "pv_labels",
        # keyed by its own column keys. Anything the shared registry does not already
        # know is copied across, so nobody loses a name they typed — and the old key
        # is left in the file, because an older build reading it still wants it.
        labels = data.get("pv_labels")
        if isinstance(labels, dict):
            moved = False
            for k, v in labels.items():
                if not (isinstance(k, str) and isinstance(v, str) and v.strip()):
                    continue
                name = self._name_for_col(k)
                if name not in sl.PV_LABELS:
                    sl.PV_LABELS[name] = v.strip()
                    moved = True
            if moved:
                try:
                    sl.pv_registry_save()
                except Exception:
                    pass

        def _num(entry, key, default):
            try:
                return float(entry.get(key, default))
            except (TypeError, ValueError):
                return default

        for e in (data.get("pv_cfg") or []):
            if not isinstance(e, dict):
                continue
            col = str(e.get("col", "")).strip()
            # SBW4 saved under its other archiver name is the SBW4 preset (one row).
            col = self._col_for_name(sl.pv_fold_name(self._name_for_col(col))) if col else col
            if not col or any(c["col"] == col for c in self._pv_cfg):
                continue
            # Only these keys are read back: a state file written by the version that
            # had a per-PV "scale" must not resurrect it as a hidden factor. A file
            # from before the band modes has no "mode" — it was target ± value.
            # The tick is NOT restored: every launch starts with no PV condition
            # on; the band values are kept for when the operator ticks it again.
            target = _num(e, "target", 10.0)
            tol = _num(e, "tol", 0.0)
            self._pv_cfg.append({"col":    col,
                                 "mode":   _pv_filter_mode(e),
                                 "target": target,
                                 "tol":    tol,
                                 "pct":    _num(e, "pct", 5.0),
                                 "lo":     _num(e, "lo", target - tol),
                                 "hi":     _num(e, "hi", target + tol),
                                 "filter": False})

        # A PV that is picked but has no row (its eye is shut in the picker). Kept
        # apart from _pv_cfg: it has no band, and giving it one the operator never
        # typed is how a hidden PV would come back filtering the search.
        hidden = data.get("pv_hidden")
        self._pv_hidden = {str(n) for n in hidden if isinstance(n, str)} \
            if isinstance(hidden, list) else set()
        # Everything the picker should come up with ticked: the rows, plus the hidden
        # ones. A file written before the picker existed has no list, so it is the
        # rows alone — which is exactly what that build was reading.
        reg = data.get("pv_registered")
        if isinstance(reg, list):
            self._pv_registered = [str(n) for n in reg if isinstance(n, str)]
        else:
            self._pv_registered = [self._name_for_col(c["col"])
                                   for c in self._pv_cfg]
        self._pv_registered = sl.pv_fold_selection(self._pv_registered,
                                                   self._pv_hidden)
        # The Image Slider's computed values ("Compressed SBW4") are not offered
        # here any more; one saved by an older version is dropped.
        self._drop_slider_formulas()

    def _save_pv_state(self):
        # A remembered list is a convenience, never a must — _write_ui_state_file
        # swallows a failed write. The NAMES are not written here any more: they live
        # in the shared registry, written by pv_registry_save.
        self._write_ui_state_file(
            {"pv_cfg": [dict(c) for c in self._pv_cfg],
             "pv_hidden": sorted(self._pv_hidden),
             "pv_registered": list(self._pv_registered)})

    def _make_remove_btn(self, slot) -> QPushButton:
        # 18 px, not 26: the PV row's one line needs the room more than the ✕ does.
        btn = QPushButton("✕")
        btn.setFixedSize(18, 18)
        btn.setToolTip("Remove")
        btn.setStyleSheet(
            "QPushButton { color: #cc0000; font-weight: 700; font-size: 12px; "
            "border: none; padding: 0; background: transparent; }"
            "QPushButton:hover { background: #ffd6d6; border-radius: 3px; }")
        btn.clicked.connect(slot)
        return btn

    def _sync_pv_cfg_from_rows(self):
        """Copy live widget values back into _pv_cfg (the single source of truth)."""
        for r in getattr(self, "_pv_rows", []):
            cfg = r["cfg"]
            cfg["mode"]   = r["mode_cb"].currentData() or "tol"
            cfg["target"] = r["target_sb"].value()
            cfg["tol"]    = r["tol_sb"].value()
            cfg["pct"]    = r["pct_sb"].value()
            cfg["lo"]     = r["lo_sb"].value()
            cfg["hi"]     = r["hi_sb"].value()
            cfg["filter"] = r["chk"].isChecked()

    # The conditions are a table (_PvCondTable), one row per PV, the full name in
    # its own column — never cut, never elided; a table wider than the panel
    # scrolls sideways. Checked by testing/test_sf_pv_row.py.

    _PV_SMALL_LBL_QSS = "font-size: 10px; color: #16202c; background: transparent;"
    _PV_MODE_QSS = (
        "QComboBox { padding: 1px 4px; background: #ffffff; color: #16202c;"
        " border: 1px solid #b8c0ca; border-radius: 3px; font-size: 10px; }"
        "QComboBox QAbstractItemView { background: #ffffff; color: #16202c;"
        " selection-background-color: #cfe0f7; selection-color: #10243c;"
        " font-size: 11px; }")
    # The mode box: sign + word, bold so ≥ / ≤ read well.
    _PV_SIGN_QSS = (
        "QComboBox { padding: 0px 2px; background: #ffffff; color: #16202c;"
        " border: 1px solid #b8c0ca; border-radius: 3px; font-size: 11px;"
        " font-weight: 700; }"
        "QComboBox QAbstractItemView { background: #ffffff; color: #16202c;"
        " selection-background-color: #cfe0f7; selection-color: #10243c;"
        " font-size: 11px; font-weight: 400; }")
    _PV_WARN_QSS = ("QDoubleSpinBox { background: #fff3cd; color: #856404;"
                    " font-weight: 700; }")
    # White, not the app's panel grey: the boxes sit on the group's tinted wash.
    _PV_BOX_QSS = "QDoubleSpinBox { background: #ffffff; color: #16202c; }"

    def _rebuild_pv_rows(self):
        """Rebuild the conditions table, one row per entry in self._pv_cfg:

            [✓] │ [⬌ range▾] │ [-200] – [12345.75] J │ ✕ │ L3-OM1FF-PM312:Energy

        The tick marks a PV the search filters on; the condition box picks how its
        band is given (± value, ± %, Range, ≥ above, ≤ below) and only that mode's
        boxes are shown. Unticked hides the condition box and the boxes — the PV
        is then only reported in the results table + image caption."""
        from PySide6.QtGui import QFontMetrics

        self._sync_pick_buttons()

        tbl = self._pv_table_sf
        # Index widgets go with deleteLater, so a row's ✕ may rebuild the table
        # from inside its own click.
        tbl.setRowCount(0)
        tbl.setRowCount(len(self._pv_cfg))
        tbl.setVisible(bool(self._pv_cfg))

        def _small(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet(self._PV_SMALL_LBL_QSS)
            return lbl

        def _cell(*widgets, center: bool = False, tip: str = "") -> QWidget:
            """A see-through holder for a cell's widget(s), with the cell's air."""
            holder = QWidget()
            holder.setObjectName("pvCell")
            holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            lay = QHBoxLayout(holder)
            # 3 px of air (2 around a centred box), not the name's 6: the
            # controls of every row have to stay in view in the ~260 px panel;
            # only the name, last, runs off to the right.
            side = 2 if center else 3
            lay.setContentsMargins(side, 1, side, 1)
            lay.setSpacing(3)
            if center:
                lay.addStretch(1)
            for wdg in widgets:
                lay.addWidget(wdg, 0, Qt.AlignmentFlag.AlignVCenter)
            lay.addStretch(1)
            if tip:
                holder.setToolTip(tip)
            return holder

        def _box(lo: float, hi: float, value: float, tip: str) -> _TrimSpinBox:
            sb = _CellSpinBox()
            sb.setRange(lo, hi)
            sb.setDecimals(3)
            sb.setValue(value)
            sb.setToolTip(tip)
            sb.setStyleSheet(self._PV_BOX_QSS)
            return sb

        self._pv_rows = []
        for row_i, cfg in enumerate(self._pv_cfg):
            col = cfg["col"]
            # A cfg made before the band modes (or by the picker) gets the rest of
            # the band from what it has: target ± tol is also the range it covers.
            cfg["mode"] = _pv_filter_mode(cfg)
            t0 = float(cfg.get("target", 10.0))
            tol0 = float(cfg.get("tol", 0.0))
            cfg.setdefault("target", t0)
            cfg.setdefault("tol", tol0)
            cfg.setdefault("pct", 5.0)
            cfg.setdefault("lo", t0 - tol0)
            cfg.setdefault("hi", t0 + tol0)

            chk = QCheckBox()
            chk.setStyleSheet(_CHECKBOX_STYLE_PV)
            chk.setChecked(bool(cfg["filter"]))
            full_label = self._col_label(col)
            short_label = self._col_short(col)
            channel = self._col_channel(col)
            chan_line = (f"\nArchiver channel: {channel}"
                         if channel != full_label else "")
            row_tip = (
                f"{full_label}{chan_line}\n"
                "Ticked: search filters on this PV (pick how in the Condition box).\n"
                "Unticked: value is only shown in the results and on the images.\n"
                "Right-click: rename, copy channel name, remove.")
            chk.setToolTip(row_tip)
            # The name: the whole of it, in the table's own dark ink on white —
            # both set, so no style or palette can paint this cell its own way.
            name_item = QTableWidgetItem(short_label)
            name_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            name_item.setToolTip(row_tip)
            name_item.setForeground(QColor("#16202c"))
            name_item.setBackground(QColor("#ffffff"))
            name_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft
                                       | Qt.AlignmentFlag.AlignVCenter)
            tbl.setItem(row_i, _PvCondTable.COL_NAME, name_item)

            mode_cb = _CellSignCombo()
            for m in PV_FILTER_MODES:
                sign = PV_FILTER_MODE_SIGNS[m]
                mode_cb.addItem(sign, m)
                i_m = mode_cb.count() - 1
                mode_cb.setItemData(i_m, sign, _SignComboBox.SIGN_ROLE)
                if m == "range":
                    mode_cb.setItemIcon(i_m, _range_arrow_icon())
                mode_cb.setItemData(i_m, PV_FILTER_MODE_TIPS[m],
                                    Qt.ItemDataRole.ToolTipRole)
            mode_cb.setCurrentIndex(PV_FILTER_MODES.index(cfg["mode"]))
            mode_cb.setStyleSheet(self._PV_SIGN_QSS)
            mode_cb.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            mode_cb.setToolTip(f"How the search filters on {full_label}")
            rm_btn = self._make_remove_btn(
                lambda _=False, c=col: self._remove_pv_col(c))

            # ── the boxes of the chosen mode ─────────────────────────────
            band_w = QWidget()
            band_w.setObjectName("pvCell")
            band_w.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            band_l = QHBoxLayout(band_w)
            band_l.setContentsMargins(0, 0, 0, 0)
            band_l.setSpacing(3)
            unit = self._col_unit(col)
            t_sb = _box(-1e9, 1e9, cfg["target"],
                        f"Target value for {full_label}\n{channel}")
            tol_sb = _box(0.0, 1e9, cfg["tol"],
                          f"Tolerance around the target for {full_label}\n{channel}")
            pct_sb = _box(0.0, 1e6, cfg["pct"],
                          f"Tolerance as % of the target for {full_label}\n{channel}")
            lo_sb = _box(-1e9, 1e9, cfg["lo"],
                         f"Lowest value that matches, for {full_label}\n{channel}")
            hi_sb = _box(-1e9, 1e9, cfg["hi"],
                         f"Highest value that matches, for {full_label}\n{channel}")
            # No "target" word and no ≥ / ≤ in front of the boxes: the sign box
            # right before them already says what they are.
            l_pm = _small("±")
            l_dash = _small("–")
            l_pct = _small("%")
            # The whole unit: the table scrolls sideways rather than cut it.
            l_unit = _small(unit or "")
            if unit:
                l_unit.setToolTip(unit)
            for wdg in (t_sb, l_pm, lo_sb, l_dash, hi_sb,
                        tol_sb, pct_sb, l_pct, l_unit):
                band_l.addWidget(wdg)

            # Which widgets each mode shows. The line above is laid out so that
            # every mode's own subset reads left to right in the right order.
            shown = {
                "tol":   (t_sb, l_pm, tol_sb, l_unit),
                "pct":   (t_sb, l_pm, pct_sb, l_pct),
                "range": (lo_sb, l_dash, hi_sb, l_unit),
                "above": (lo_sb, l_unit),
                "below": (hi_sb, l_unit),
            }
            all_band = (t_sb, l_pm, lo_sb, l_dash, hi_sb,
                        tol_sb, pct_sb, l_pct, l_unit)

            # The cells. Each widget sits in a see-through holder that gives it
            # the cell's air, so every cell is the table's white.
            tbl.setCellWidget(row_i, _PvCondTable.COL_TICK,
                              _cell(chk, center=True, tip=row_tip))
            tbl.setCellWidget(row_i, _PvCondTable.COL_MODE,
                              _cell(mode_cb, tip=row_tip))
            tbl.setCellWidget(row_i, _PvCondTable.COL_VALUES,
                              _cell(band_w, tip=row_tip))
            tbl.setCellWidget(row_i, _PvCondTable.COL_REMOVE,
                              _cell(rm_btn, center=True))

            # Column widths and the table's height follow every change that can
            # widen a cell: the mode, a value's length, the tick, the warning look.
            def _place(*_a, _bw=band_w, _chk=chk):
                _bw.setVisible(_chk.isChecked())
                # A box that grew has told band_w's layout; band_w tells the
                # holder's, so the holder's size hint below is the new one.
                _bw.updateGeometry()
                tbl.fit()

            # A band that lets everything through, or none of it, is never what was
            # meant — the box says so instead of the search quietly returning the
            # whole day (a ±2000 J band once did).
            def _mark(*_a, _cfg=cfg, _t=t_sb, _tol=tol_sb, _pct=pct_sb,
                      _lo=lo_sb, _hi=hi_sb, _cb=mode_cb):
                mode = _cb.currentData()
                warn: "dict[object, str]" = {}
                # Only a POSITIVE target is at risk: a band of ± its own size or
                # more reaches zero. 0 J ± 2 J or −5 ± 2 is a real, narrow band
                # (−2 … 2 J) and must not be painted as a mistake (user, 16.11.2026).
                if mode == "tol" and _t.value() > 0 and _tol.value() > 0 \
                        and _tol.value() >= _t.value():
                    warn[_tol] = ("⚠ This band is wider than the target itself — "
                                  "it reaches zero and below.")
                if mode == "pct" and _t.value() == 0:
                    warn[_pct] = ("⚠ A % of a zero target is zero — the band is "
                                  "exactly 0. Use ± value for a band around 0.")
                elif mode == "pct" and _pct.value() >= 100:
                    warn[_pct] = ("⚠ 100 % or more of the target — the band "
                                  "reaches zero and lets almost everything through.")
                if mode == "range" and _lo.value() > _hi.value():
                    msg = "⚠ From is above To — the two are swapped for the search."
                    warn[_lo] = msg
                    warn[_hi] = msg
                for sb in (_tol, _pct, _lo, _hi):
                    base_tip = sb.toolTip().split("\n⚠")[0]
                    if sb in warn:
                        sb.setStyleSheet(self._PV_WARN_QSS)
                        sb.setToolTip(base_tip + "\n" + warn[sb])
                    else:
                        sb.setStyleSheet(self._PV_BOX_QSS)
                        sb.setToolTip(base_tip)
                # The bold warning look is wider: the boxes may no longer fit
                # beside the name.
                _place()

            def _apply_mode(_idx=None, _cfg=cfg, _cb=mode_cb, _shown=shown,
                            _all=all_band, _t=t_sb, _tol=tol_sb, _lo=lo_sb,
                            _hi=hi_sb, _bw=band_w, _u=l_unit,
                            _has_unit=bool(unit)):
                old = _cfg.get("mode", "tol")
                mode = _cb.currentData() or "tol"
                # Switching keeps the same band where it can: ± value → Range
                # starts at target − tol … target + tol, and back.
                if old != mode and _idx is not None:
                    if old in ("tol", "pct") and mode in ("range", "above", "below"):
                        lo, hi, _ref = _band_of(dict(_cfg, target=_t.value(),
                                                     tol=_tol.value()))
                        _lo.setValue(lo)
                        _hi.setValue(hi)
                    elif old == "range" and mode in ("tol", "pct"):
                        a, b = sorted((_lo.value(), _hi.value()))
                        _t.setValue((a + b) / 2.0)
                        _tol.setValue((b - a) / 2.0)
                _cfg["mode"] = mode
                _bw.setUpdatesEnabled(False)
                for wdg in _all:
                    wdg.setVisible(False)
                for wdg in _shown[mode]:
                    if wdg is _u and not _has_unit:
                        continue
                    wdg.setVisible(True)
                _bw.setUpdatesEnabled(True)
                _mark()

            mode_cb.currentIndexChanged.connect(_apply_mode)
            for sb in (t_sb, tol_sb, pct_sb, lo_sb, hi_sb):
                sb.valueChanged.connect(_mark)
                # A value that gained digits widens its box.
                sb.textChanged.connect(_place)

            def _apply_filter_state(checked, _cfg=cfg, _cb=mode_cb):
                _cfg["filter"] = bool(checked)
                _cb.setVisible(bool(checked))
                _place()
                # Configure PVs is green only while a PV is ticked to search by.
                self._sync_pick_buttons()

            chk.toggled.connect(_apply_filter_state)
            _apply_mode()
            _apply_filter_state(chk.isChecked())

            self._pv_rows.append({"cfg": cfg, "col": col, "chk": chk,
                                  "mode_cb": mode_cb, "target_sb": t_sb,
                                  "tol_sb": tol_sb, "pct_sb": pct_sb,
                                  "lo_sb": lo_sb, "hi_sb": hi_sb,
                                  "name_item": name_item, "band_w": band_w,
                                  "rm_btn": rm_btn})
        tbl.fit()
        # Before the panel has been laid out the table's width is a guess; once it
        # has its real width the columns are fitted again (resizeEvent), and once
        # more after the cells' holders have settled.
        QTimer.singleShot(0, tbl.fit)

    def _filter_cols(self) -> "list[str]":
        """PVs the search filters on (ticked), in pick order."""
        self._sync_pv_cfg_from_rows()
        return [c["col"] for c in self._pv_cfg if c["filter"]]

    def _show_cols(self) -> "list[str]":
        """PVs that are only displayed (unticked), in pick order."""
        self._sync_pv_cfg_from_rows()
        return [c["col"] for c in self._pv_cfg if not c["filter"]]

    def _get_criteria(self) -> "list[dict]":
        """Current filter criteria as [{col, mode, target, tol, pct, lo, hi}, …]."""
        self._sync_pv_cfg_from_rows()
        keys = ("col", "mode", "target", "tol", "pct", "lo", "hi")
        return [{k: c[k] for k in keys if k in c}
                for c in self._pv_cfg if c["filter"]]

    def _update_date_info(self):
        """The line under the two Source buttons: which days, and their hours.

        Few days are named one per line with their own window, because a multi-day
        pick can give every day a different one. Many days collapse to a count and
        the span, or the line would push the whole panel down."""
        wins = self._day_windows()
        if not wins:
            self._date_info_lbl.setText("⚠ No day picked")
            return

        def _txt(d, w):
            s, e = w
            s_dt, e_dt = _ns_to_prague(s), _ns_to_prague(e)
            # The end is exclusive, so a whole day ends at the NEXT day's 00:00 —
            # printed as 24:00, or the line reads "00:00 → 00:00".
            e_txt = "24:00" if (e_dt.date() > d and e_dt.hour == 0
                                and e_dt.minute == 0) else f"{e_dt:%H:%M}"
            return f"{d:%Y-%m-%d}  {s_dt:%H:%M} → {e_txt}"

        days = sorted(wins)
        if len(days) <= 4:
            self._date_info_lbl.setText("\n".join(_txt(d, wins[d]) for d in days))
        else:
            self._date_info_lbl.setText(
                f"{len(days)} days\n{days[0]:%Y-%m-%d} → {days[-1]:%Y-%m-%d}")

    def _build_energy_text(self, dr, row: dict, row_ns) -> str:
        """Multi-PV preview caption: search PVs + 'also show' PVs at this shot.
        Used by both the main-table preview and the per-shot dialog preview so
        an expanded shot keeps the same backreflection / extra-PV info.
        Columns come from dr (search-time state), not the live left panel."""
        return _energy_text_for(dr, row, row_ns, self._col_short)

    def _short_names_for(self, results) -> dict:
        """{column: short name} for every PV of these results — taken on the main
        thread, so a worker building captions never reads the tab's own state."""
        out = {}
        for dr in results:
            for c in list(dr.search_cols) + list(dr.extra_cols):
                if c and c not in out:
                    out[c] = self._col_short(c)
        return out

    def _find_image_for_shot(self, dr, cam: str, dt_obj, ts_ns,
                             hour_cache: dict,
                             scan_cache: "DayScanCache | None" = None) -> Path | None:
        """Image belonging to ONE shot of a day result — see _find_image_in_day.

        dr.hour_folder is the hour of that day's best shot only, while the shots in range
        are spread over the whole day, so the day folder is taken from it and the hour is
        resolved per shot. Using the SEARCH-TIME folder also means a later change of the
        image source cannot send old rows to another share.

        scan_cache: the tab's shared folder listings, so a second shot in an hour that
        has already been read costs no reading at all. It defaults to the tab's own
        cache; the answer is the same either way (the cached path is chosen by the same
        tolerance, from the same listing), only the number of round trips differs."""
        day_dir = dr.hour_folder.parent if dr.hour_folder is not None else None
        return _find_image_in_day(
            dr.day, cam, dt_obj, ts_ns, hour_cache,
            images_root=self._images_root, day_dir=day_dir,
            scan_cache=scan_cache if scan_cache is not None else self._scan_cache)[0]

    # ── WHAT SEND / SAVE ACT ON ───────────────────────────────────────────────
    #
    # One pair of buttons for both scopes: the day rows, or the one shot picked in the
    # day detail. The detail used to carry its own second Open / Save pair.

    def _export_scope(self) -> str:
        """"shot" = the picked ranges: while the day window is open and at least
        one range exists. Otherwise "day" — the selected day rows, or all."""
        if self._ranges and self._day_dr is not None and self._day_open():
            return "shot"
        return "day"

    def _sync_acts_on(self) -> None:
        """The line over the send buttons: what they and Save act on, with counts."""
        lbl = getattr(self, "_acts_on_lbl", None)
        if lbl is None:
            return
        try:
            if self._export_scope() == "shot":
                jobs = self._range_jobs()
                days = len({dr.day for _rg, dr, _row in jobs})
                txt = (f"Acts on: {_plural(len(jobs), 'image')} of "
                       f"{_plural(len(self._ranges), 'range')} "
                       f"({_plural(days, 'day')}) — picked in the day window")
            else:
                results = self._send_results()
                n_sel = len(set(i.row() for i in self._table.selectedIndexes())) \
                    if results else 0
                if not results or (len(results) == 1 and results[0] is None):
                    txt = "Acts on: the found days — none yet"
                elif n_sel:
                    txt = f"Acts on: {_plural(n_sel, 'selected day')}"
                else:
                    txt = (f"Acts on: all {_plural(len(results), 'day')} "
                           f"(none selected)")
                if self._ranges:
                    txt += (f" · the {_plural(len(self._ranges), 'picked range')} "
                            f"count while the day window is open")
        except Exception:
            txt = "Acts on: the found days"
        lbl.setText(txt)

    def _on_send_to_slider(self):
        """Asked first (send_choice.py): the picked cameras alone — a new Slider tab
        on them, with a time window of its own — or the found images, following the
        Acts on line: every shot of the selected days, or the images of the ranges."""
        if self._slider_ref is None or self._tab_widget is None:
            QMessageBox.information(self, "Image Slider",
                "Image Slider is not connected. Run via main.py.")
            return
        cams = [n for _num, n in self._selected_cameras]
        shot = self._export_scope() == "shot"
        results = self._send_results()
        if shot:
            n = len(self._range_jobs())
            label = f"Images of the picked ranges ({n})"
            note = "What the ranges table's Images column takes from each range."
            has = n > 0
        else:
            n = len(set(i.row() for i in self._table.selectedIndexes())) \
                if results else 0
            label = (f"Found images of {n} selected day{'s' if n != 1 else ''}"
                     if n else "Found images")
            note = "Every matching shot of each selected day, as one set."
            has = any(dr.status == "ok" for dr in results)
        what = send_choice.ask_send(
            self, "Image Slider", cams, label, results_note=note,
            results_reason="" if has else "No found image to send.")
        if what == send_choice.CAMERAS:
            if self._slider_ref.open_cameras(cams):
                self._tab_widget.setCurrentIndex(self._slider_idx())
        elif what == send_choice.RESULTS:
            if shot:
                self._ranges_open_in_slider()
            else:
                self._open_in_slider()

    def _slider_idx(self) -> int:
        idx = getattr(self, "_slider_tab_idx", None)
        return 1 if idx is None else idx

    def _confirm_send_all(self, text: str) -> bool:
        """Nothing selected: ask before sending everything (user rule, 11.11.2026)."""
        box = QMessageBox(self)
        box.setWindowTitle("Nothing selected")
        box.setText(text)
        b_all = box.addButton("Send all", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_all)
        box.exec()
        return box.clickedButton() is b_all

    def _on_send_to_finder(self):
        """The found shots' MOMENTS, over in the Image Finder.

        Nothing is copied: what crosses over is the instant of each shot plus the
        camera whose tab is in front, and the Finder looks the frames up itself.
        That is the whole point of sending there rather than to the Slider — the
        same shot of many days lands on one wall, with the statistics and the
        formulas over time beside it.

        It follows the Acts on line like Send / Save do: one moment per day row, or
        the moments of the images the picked ranges give.
        """
        title = "Send to Image Finder"
        fi = getattr(self, "_finder_ref", None)
        tabs = getattr(self, "_tab_widget", None)
        if fi is None or tabs is None:
            QMessageBox.information(self, title, "Image Finder is not connected. "
                                                 "Run via main.py.")
            return

        moments, cam = self._finder_moments()
        # Asked first (send_choice.py): the picked cameras on their own — searched
        # over the Finder's own time window — or the found moments as before.
        cams = [n for _num, n in self._selected_cameras]
        what = send_choice.ask_send(
            self, "Image Finder", cams,
            f"Found shots ({len(moments)} moment{'s' if len(moments) != 1 else ''})",
            results_note="The instants of the found shots, side by side on one wall.",
            results_reason="" if moments else "No found shot to send.")
        if what is None:
            return
        idx = getattr(self, "_finder_tab_idx", None)
        if what == send_choice.CAMERAS:
            if fi.receive_cameras(cams):
                tabs.setCurrentIndex(0 if idx is None else idx)
            return
        if len(moments) > 12:
            if QMessageBox.question(
                    self, title,
                    f"{len(moments)} moments will be looked up in the Image "
                    f"Finder — one archive read per moment and camera.\n\nSend "
                    f"them all?") != QMessageBox.StandardButton.Yes:
                return
        try:
            ok = fi.open_moments(moments, [cam] if cam else None)
        except Exception as e:
            self._log(f"FINDER: open_moments failed — {e}")
            QMessageBox.warning(self, title, f"Could not send the shots:\n{e}")
            return
        if not ok:
            QMessageBox.information(self, title, "No shot to send.")
            return
        tabs.setCurrentIndex(0 if idx is None else idx)
        self._log(f"FINDER: sent {len(moments)} moment(s)"
                  + (f" of {cam}" if cam else ""))

    def _finder_moments(self) -> "tuple[list, str | None]":
        """(moments, camera) the results choice of ➤ Image Finder sends — following
        the Acts on line: one moment per selected (or every) day row, or one per
        image of the picked ranges (asked about first when there are many — every
        moment is a look in the archive per camera)."""
        moments: list = []
        if self._export_scope() == "shot":
            cam = self._current_cam_key() or self._day_cam or self._active_cam
            for _rg, dr, row in self._range_jobs():
                ts = _row_ns(row)
                if ts is not None:
                    moments.append(int(ts))
                    cam = dr.cam or cam
            return moments, cam
        cam = self._current_cam_key() or self._active_cam
        results = self._send_results()
        if results:
            rows_sel = sorted(set(idx.row() for idx in self._table.selectedIndexes()))
            if rows_sel:
                results = [results[r] for r in rows_sel if r < len(results)]
        for dr in results:
            if dr.status == "ok" and dr.ts_ns is not None:
                moments.append(int(dr.ts_ns))
                cam = dr.cam or cam
        return moments, cam

    def _on_save_images(self):
        """💾 Save images — the Save window, for whatever the Acts on line names."""
        if self._send_busy("Save images"):
            return
        self._open_save_window()

    def _send_results(self) -> list:
        """The day rows of the camera tab in front ([] before any search)."""
        try:
            if self._current_cam_key() not in self._cam_results:
                return []
            return list(self._day_results)
        except Exception:
            return []

    def _sync_send_targets(self):
        """➤ Image Finder / ➤ Image Slider are live whenever there is anything to
        send: picked cameras ("Cameras only", before any search too) or found shots."""
        if not hasattr(self, "_btn_open_slider"):
            return
        tabs_ok = getattr(self, "_tab_widget", None) is not None
        slider_ok = getattr(self, "_slider_ref", None) is not None
        finder_ok = getattr(self, "_finder_ref", None) is not None
        has_cams = bool(getattr(self, "_selected_cameras", None))
        results = self._send_results()
        has_img = any(dr.status == "ok" for dr in results)
        # The Finder is sent MOMENTS, so it works off the day rows alone — a day
        # whose picture was never loaded still has the instant of its shot.
        has_shot = any(dr.status == "ok" and dr.ts_ns is not None for dr in results)
        self._btn_open_slider.setEnabled(
            tabs_ok and slider_ok and (has_cams or has_img))
        self._btn_open_finder.setEnabled(
            tabs_ok and finder_ok and (has_cams or has_shot))

    def _sync_export_buttons(self):
        """Send / save / Workshop act on the tab in front, so they follow ITS rows.

        Sending works with no selection too (it then sends every row of the tab), so
        they must not go dead the moment a selection is cleared — only when the tab
        holds no picture at all."""
        if not hasattr(self, "_acts_on_lbl"):
            return                      # still building the panel
        if self._current_cam_key() not in self._cam_results:
            return                      # mid-rebuild: the tabs do not exist yet
        self._sync_acts_on()
        has_img = any(dr.status == "ok" for dr in self._day_results)
        shot = self._export_scope() == "shot"
        can_slider = self._slider_ref is not None and self._tab_widget is not None
        can_finder = self._finder_ref is not None and self._tab_widget is not None
        self._btn_open_slider.setVisible(True)
        self._sync_send_targets()
        self._btn_save_results.setEnabled(has_img)
        self._btn_send_workshop.setEnabled(has_img)
        self._btn_send_workshop.setVisible(True)
        # Three buttons on one row leave no room to spell the choice out in the
        # label, so what each one will act on is said in its tooltip instead.
        what = ("the picked ranges (as many images of each as its Images column "
                "says)" if shot
                else "the selected day rows (all of them when nothing is selected)")
        self._btn_open_slider.setToolTip(
            "Send the picked cameras to a new Image Slider tab (its own time "
            f"window), or every found image of {what}."
            + ("" if can_slider else "\n\nThe Image Slider is not connected."))
        self._btn_open_finder.setToolTip(
            "Send the picked cameras to the Image Finder (search them there), or "
            f"the moments of {what}, with the camera whose tab is in front — the "
            "Finder looks the frames up itself and puts them on one wall."
            + ("" if can_finder else "\n\nThe Image Finder is not connected."))
        self._btn_save_results.setText("💾  Save images")
        self._sync_workshop_button()

    # ── shot histogram ────────────────────────────────────────────────────
    def _apply_hist_visibility(self):
        on = self._cb_hist.isChecked()
        self._shot_hist.setVisible(on)
        self._hist_bin_lbl.setEnabled(on)
        self._hist_bin_cb.setEnabled(on)
        self._cb_hist_log.setEnabled(on)

    def _on_hist_log_toggled(self, on: bool):
        self._write_ui_state_file({"hist_log": bool(on)})
        # Same bars, other axis: an open bar list still describes them.
        self._shot_hist.set_log(on)

    def _on_hist_toggled(self, on: bool):
        self._apply_hist_visibility()
        self._write_ui_state_file({"hist_on": bool(on)})
        self._update_shot_hist()

    def _on_hist_bin_changed(self, _idx: int):
        self._write_ui_state_file(
            {"hist_bin": float(self._hist_bin_cb.currentData() or 0.2)})
        self._update_shot_hist()

    def _update_shot_hist(self):
        """Redraw the histogram for the day rows selected in the tab in front. Several
        rows = their shots together. Values of the first searched PV, converted the
        way the table prints them."""
        # A bar's shot list describes bars that are about to be redrawn.
        self._close_bin_window()
        if not getattr(self, "_cb_hist", None) or not self._cb_hist.isChecked():
            return
        try:
            rows = sorted(set(i.row() for i in self._table.selectedIndexes()))
            results = self._day_results
        except Exception:
            rows, results = [], []
        picked = [results[r] for r in rows if 0 <= r < len(results)]
        picked = [dr for dr in picked if dr.rows_in_tol]
        if not picked:
            self._shot_hist.clear("Pick a day with shots in range")
            return
        first = picked[0]
        crit = (first.criteria_csv or [{}])[0]
        col = crit.get("col") or first.col
        values = []
        shots = []          # (value, day, shot row) — what a click on a bar lists
        for dr in picked:
            for r in dr.rows_in_tol:
                try:
                    v = _quantize_col(col, float(r.get(col, "")))
                except (TypeError, ValueError):
                    continue
                v = _diff_ui_value(col, v)
                values.append(v)
                shots.append((v, dr, r))
        lo, hi = crit.get("lo_ui"), crit.get("hi_ui")
        if "lo_ui" not in crit and "target_csv" in crit:   # a result from before the modes
            tgt = _diff_ui_value(col, crit.get("target_csv", 0.0))
            tol = float(crit.get("tol_ui", 0.0) or 0.0)
            lo, hi = tgt - tol, tgt + tol
        if len(picked) == 1:
            title = f"{first.day}" + (f"  ({first.cam})" if first.cam else "")
        else:
            title = f"{len(picked)} days, {picked[0].day} … {picked[-1].day}"
        self._shot_hist.show_values(
            values, float(self._hist_bin_cb.currentData() or 0.2),
            self._col_short(col), self._col_unit(col), lo, hi, title, shots=shots)
        self._bin_col = col

    # ── one bar's shots, in a window of their own ─────────────────────────
    def _build_bin_window(self) -> QDialog:
        """The list a click on a histogram bar opens. Not modal: the histogram, the
        results and the shot list of the day all stay usable beside it."""
        dlg = QDialog(self)
        dlg.setWindowFlag(Qt.WindowType.Window, True)
        dlg.setModal(False)
        dlg.setStyleSheet("QDialog { background: #f3f3f3; }")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(6, 6, 6, 6)
        tbl = QTableWidget(0, 3)
        tbl.setStyleSheet(_TABLE_QSS)
        tbl.setAlternatingRowColors(True)
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(20)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Several rows (Ctrl / Shift) are what "➤ Workshop" below sends.
        tbl.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        hh = tbl.horizontalHeader()
        for c in range(3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(True)
        tbl.setToolTip("Click a shot (or walk with the arrow keys) to show it")
        tbl.selectionModel().selectionChanged.connect(self._on_bin_row_picked)
        lay.addWidget(tbl)
        self._bin_table = tbl
        send_row = QHBoxLayout()
        send_row.addStretch(1)
        self._btn_bin_workshop = QPushButton("➤ Workshop")
        self._btn_bin_workshop.setStyleSheet(_SEND_BTN_QSS)
        self._btn_bin_workshop.clicked.connect(self._send_bin_to_workshop)
        send_row.addWidget(self._btn_bin_workshop)
        lay.addLayout(send_row)
        tbl.selectionModel().selectionChanged.connect(self._sync_bin_send_button)
        self._bin_window_placed = False
        return dlg

    def _open_bin_shots(self, lo: float, hi: float, shots: list):
        """A histogram bar was clicked: list its shots, in time order."""
        if not shots:
            return
        if self._bin_window is None:
            self._bin_window = self._build_bin_window()
        col = getattr(self, "_bin_col", None)
        unit = self._col_unit(col) if col else ""
        u = f" {unit}" if unit and unit != "—" else ""
        name = self._col_short(col) if col else "Value"
        self._bin_shots = sorted(
            shots, key=lambda s: (s[1].day, s[2].get("_ns") or 0))
        self._bin_hour_cache = {}
        tbl = self._bin_table
        tbl.blockSignals(True)
        tbl.selectionModel().blockSignals(True)
        tbl.clearSelection()
        tbl.setRowCount(len(self._bin_shots))
        tbl.setHorizontalHeaderLabels(
            ["Day", "Time", name + (f" [{unit}]" if u else "")])
        for i, (v, dr, r) in enumerate(self._bin_shots):
            dt = r.get("_dt")
            if dt is None and r.get("_ns") is not None:
                try:
                    dt = datetime.fromtimestamp(int(r["_ns"]) / 1e9, PRAGUE)
                except Exception:
                    dt = None
            cells = (f"{dr.day:%d.%m.%Y}" + (f"  ({dr.cam})" if dr.cam else ""),
                     f"{dt:%H:%M:%S}" if dt is not None else "—",
                     f"{v:g}")
            for c, txt in enumerate(cells):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                tbl.setItem(i, c, it)
        tbl.selectionModel().blockSignals(False)
        tbl.blockSignals(False)
        self._sync_bin_send_button()
        n = len(self._bin_shots)
        self._bin_window.setWindowTitle(
            f"{lo:g} … {hi:g}{u} — {n} shot" + ("" if n == 1 else "s"))
        if not self._bin_window_placed:
            self._place_bin_window()
            self._bin_window_placed = True
        was_up = self._bin_window.isVisible()
        self._bin_window.show()
        if not was_up:
            self._bin_window.raise_()

    def _place_bin_window(self):
        """First open: in the left half of the screen, centred up and down, as tall
        as the list (within reason). Beside the histogram it sat at the bottom of
        the screen with ➤ Workshop under the taskbar, and over the image."""
        win = self._bin_window
        tbl = self._bin_table
        tbl.resizeColumnsToContents()
        # + the vertical scroll bar and the margins: +40 left the value column cut
        w_px = sum(tbl.columnWidth(c) for c in range(tbl.columnCount())) + 64
        rows = max(tbl.rowCount(), 1)
        # + the ➤ Workshop row under the list
        h_px = tbl.horizontalHeader().sizeHint().height() + rows * 20 + 64
        w_px = max(300, min(w_px, 520))
        h_px = max(200, min(h_px, 520))
        win.resize(w_px, h_px)
        # resize() sets the inside; the title bar and frame come on top of it.
        frame_h, frame_w = 40, 16
        try:
            scr = self.window().screen() or QApplication.primaryScreen()
            if scr is None:
                return
            a = scr.availableGeometry()
            h_px = min(h_px, a.height() - frame_h)
            win.resize(w_px, h_px)
            # Centre of the window at a quarter of the screen width.
            x = a.left() + a.width() // 4 - (w_px + frame_w) // 2
            y = a.top() + (a.height() - h_px - frame_h) // 2
            x = max(a.left(), min(x, a.right() - w_px - frame_w))
            y = max(a.top(), min(y, a.bottom() - h_px - frame_h))
            win.move(x, y)
        except Exception:
            pass

    def _close_bin_window(self):
        if getattr(self, "_bin_window", None) is not None and self._bin_window.isVisible():
            self._bin_window.hide()
        self._bin_shots = []

    def _on_bin_row_picked(self, *_a):
        rows = sorted(set(i.row() for i in self._bin_table.selectedIndexes()))
        if not rows:
            return
        # With several rows picked, the one just clicked is the one shown.
        cur = self._bin_table.currentRow()
        row = cur if cur in rows else rows[0]
        if row >= len(self._bin_shots):
            return
        _v, dr, r = self._bin_shots[row]
        try:
            self._show_bin_shot(dr, r)
        except Exception as exc:
            self._log(f"Shot could not be shown: {type(exc).__name__}: {exc}")

    def _show_bin_shot(self, dr, row):
        """Show the image of one shot of a bar in the preview — nothing else.

        The day's shot list is NOT opened: the operator asked for the picture, and
        the list with its curve replaced whatever they were looking at. The results
        table's selection is left alone too: with several days picked, changing it
        would redraw the histogram under the list being read."""
        dt_obj = row.get("_dt")
        ns = row.get("_ns")
        if dt_obj is None and ns is not None:
            try:
                dt_obj = datetime.fromtimestamp(int(ns) / 1e9, PRAGUE)
            except Exception:
                dt_obj = None
        self._preview_gen += 1
        gen = self._preview_gen
        cam = dr.cam or self._active_cam
        if dr.status == "data":
            self._current_preview_path = None
            self._preview_widget.set_placeholder(
                "Numbers only — press Load images for the pictures")
            self._on_preview_ready(None, "", gen)
            return
        if not cam or dt_obj is None or dr.hour_folder is None:
            self._current_preview_path = None
            self._preview_widget.set_placeholder("No preview")
            self._on_preview_ready(None, "", gen)
            return
        self._preview_widget.set_placeholder("No preview")
        energy = self._build_energy_text(dr, row, ns)
        gname = self._gradient_cb.currentText()
        auto, gam, con, off = self._bc_args()
        cache = self._bin_hour_cache

        def _resolve_and_load():
            img = self._find_image_for_shot(dr, cam, dt_obj, ns, cache)
            if gen != self._preview_gen:
                return
            if img is None:
                self._preview_sig.log_msg.emit(
                    f"⚠ no image within {IMG_MATCH_TOL_NS/1e9:.0f}s for "
                    f"{dt_obj:%Y-%m-%d %H:%M:%S} ({cam})")
                self._preview_sig.show.emit(None, "", gen)
                return
            self._current_preview_path = img
            self._load_and_show_preview(img, energy, gen, gname, auto, gam, con, off)

        self._preview_pool.start(_PreviewTask(self, _resolve_and_load, gen), 1)

    def _on_selection_changed(self):
        self._sync_export_buttons()
        self._update_shot_hist()

        # Preview při kliknutí na řádek
        def _clear_preview():
            # Leaving the last picture up makes a row (or a camera tab) with no image
            # of its own look like it has one.
            self._preview_gen += 1
            self._current_preview_path = None
            self._on_preview_ready(None, "", self._preview_gen)

        rows = sorted(set(idx.row() for idx in self._table.selectedIndexes()))
        if not rows or not self._day_results:
            _clear_preview()
            return
        r = rows[0]
        if r >= len(self._day_results):
            _clear_preview()
            return
        dr = self._day_results[r]
        cam = dr.cam or self._active_cam
        dt_obj = dr.best_row.get("_dt")
        # A row of a data run has no picture because none was asked for — the pane
        # says that instead of standing empty as if something had gone wrong.
        self._preview_widget.set_placeholder(
            "Numbers only — press Load images for the pictures"
            if dr.status == "data" else "No preview")
        if dr.status != "ok" or not cam or dr.hour_folder is None or dt_obj is None:
            _clear_preview()
            return
        ts_ns_direct = dr.best_row.get("_ns")
        self._preview_gen += 1
        gen = self._preview_gen
        gradient_name = self._gradient_cb.currentText()
        auto, gamma, contrast, offset = self._bc_args()

        def _resolve_and_load():
            # Folder probing + _find_image_for_ts (os.scandir over SMB) used to
            # run on the UI thread — a row click froze the GUI on a slow share.
            if dr.img_path is not None:
                img = Path(dr.img_path)
            else:
                cam_folder = dr.hour_folder / cam
                if not cam_folder.exists():
                    try:
                        for sub in dr.hour_folder.iterdir():
                            if sub.is_dir() and sub.name.lower() == cam.lower():
                                cam_folder = sub
                                break
                    except Exception:
                        return
                img = _find_image_for_ts(cam_folder, dt_obj, ts_ns_override=ts_ns_direct)
            if gen != self._preview_gen:
                return
            if img is None:
                self._preview_sig.log_msg.emit(
                    f"⚠ no image within {IMG_MATCH_TOL_NS/1e9:.0f}s in "
                    f"{cam_folder} for {dt_obj}")
                self._preview_sig.show.emit(None, "", gen)
                return
            energy_text = self._build_energy_text(dr, dr.best_row, ts_ns_direct)
            self._current_preview_path = img
            self._load_and_show_preview(
                img, energy_text, gen, gradient_name, auto, gamma, contrast, offset,
                blank_cb=lambda _d=dr.day, _c=cam:
                    self._preview_sig.blank.emit(_d, _c))

        threading.Thread(target=_resolve_and_load, daemon=True).start()

    # ── the rendered frame, and the memory of the ones already rendered ───────

    @staticmethod
    def _preview_key(img_path, args) -> tuple:
        """What makes two renderings of a frame the same one: the file, and the
        display settings it was rendered with. Because the settings are part of the
        key, moving contrast, brightness, gamma or the gradient needs no emptying of
        the memory — the old renderings simply stop being asked for."""
        gname, auto, gamma, contrast, offset = args
        return (str(img_path), gname, bool(auto),
                None if gamma is None else round(float(gamma), 4),
                int(contrast), int(offset))

    def _deliver_preview(self, val, energy_text: str, gen: int):
        """Paint a frame taken from memory (main thread).

        The note and the Auto values travel WITH the picture: a frame from memory has
        to say exactly what it said when it was read, or the scale note under the
        preview and the parked Auto sliders would describe a different frame."""
        out_img, note, bc = val
        self._scale_note = note
        self._bc_applied = bc
        self._on_preview_ready(out_img, energy_text, gen)

    _DECODED_KEEP = 16

    def _decoded_frame(self, img_path: Path):
        """(float pixels, PNG info, mode, full scale) of one frame — off the share the
        first time, from memory after that.

        The rendered memory (_preview_cache) is keyed by the display settings too, so
        every new Contrast / Brightness / Gamma / Auto / colour-map value missed it and
        read the file again: 130-160 ms per change. The decoded pixels do not depend on
        those settings, so the last few frames are kept here and a new setting is only
        a re-render. Called from worker threads, hence the lock."""
        from PIL import Image as _PilImg
        import numpy as _np
        key = str(img_path)
        store = self._decoded_store
        with self._decoded_lock:
            hit = store.get(key)
            if hit is not None:
                store.move_to_end(key)
                return hit
            # One read per file at a time: a click and the read-ahead asking for
            # the same frame used to read it off the share twice (14.12.2026).
            reading = self.__dict__.setdefault("_decoded_reading", {})
            rlock = reading.setdefault(key, threading.Lock())
        with rlock:
            with self._decoded_lock:
                hit = store.get(key)
                if hit is not None:
                    store.move_to_end(key)
                    return hit
            try:
                with _PilImg.open(str(img_path)) as pil:
                    if pil.mode in ("I", "I;16"):
                        arr_f = _np.array(pil, dtype=_np.float32)
                    else:
                        arr_f = _np.array(pil.convert("L"), dtype=_np.float32)
                    info, mode = dict(pil.info), pil.mode
                full_scale = _full_scale_for_mode(mode, img_path, info)
                val = (arr_f, info, mode, full_scale)
                with self._decoded_lock:
                    store[key] = val
                    while len(store) > self._DECODED_KEEP:
                        store.popitem(last=False)
            finally:
                with self._decoded_lock:
                    if reading.get(key) is rlock:
                        reading.pop(key, None)
            return val

    def _render_preview_frame(self, img_path: Path, gradient_name: str = "",
                              auto: bool = False, gamma=None,
                              contrast: int = 0, offset: int = 0):
        """Worker thread: read one frame off the share and render it.

        Returns (picture, scale note, applied Auto values) — the three things the
        preview needs — and touches nothing on the widget, so the answer can be kept
        in memory and handed out again later."""
        from PySide6.QtGui import QImage

        arr_f, info, mode, full_scale = self._decoded_frame(img_path)
        # `bc_out` comes back with what the Auto passes actually applied, so the
        # greyed-out sliders can be parked on it and Auto gamma costs no second
        # median pass over the frame.
        bc_out: dict = {}
        # An all-zero frame is not worth offering (the operator said so), and this is
        # the one place it is decoded anyway — so it is tested here and travels with
        # the rendering, instead of costing the search a read of every frame.
        if arr_f.size == 0 or not bool(arr_f.max() > 0):
            bc_out["blank"] = True
        arr = _render_u8(arr_f, auto, full_scale, gamma, contrast, offset, bc_out)
        # The note names what was APPLIED, so the pair comes out of bc_out: while an
        # Auto box is on, the widget it stands for holds a zero.
        a_con = int(bc_out.get("contrast", contrast))
        a_off = int(bc_out.get("offset", offset))
        # The PNG info, not a second open of the same file: a share read is 130–160 ms.
        # Branch on the MODE, not on full_scale: a 16-bit frame shown on its camera's
        # reference range has a full_scale of its own and is not an 8-bit source.
        note = (
            img_scale.meta_from_info(info, arr_f).scale_note(
                auto, gamma, bc_out.get("gamma"),
                img_scale.current_reference_bits(img_scale.camera_from_path(img_path)),
                a_con, a_off)
            if mode in ("I", "I;16")
            else "8-bit source  ·  absolute scale")

        w, h = arr.shape[1], arr.shape[0]

        try:
            _is_mod = _sys.modules.get("image_slider")
            if _is_mod and hasattr(_is_mod, "GRADIENTS"):
                lut = _is_mod.GRADIENTS.get(gradient_name)
            else:
                lut = SF_GRADIENTS.get(gradient_name)
        except Exception:
            lut = SF_GRADIENTS.get(gradient_name, None)

        if lut is not None:
            rgb = _lut_pixels_sf(lut, arr, gradient_name)
            out_img = QImage(rgb.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
        else:
            out_img = QImage(arr.tobytes(), w, h, w, QImage.Format.Format_Grayscale8)
        # .copy() so the picture owns its pixels: built like this it only POINTS at
        # the bytes the line above made, and one that is kept in memory for later
        # must not depend on them still being there.
        return out_img.copy(), note, bc_out

    def _load_and_show_preview(self, img_path: Path, energy_text: str, gen: int,
                               gradient_name: str = "", auto: bool = False,
                               gamma=None, contrast: int = 0, offset: int = 0,
                               blank_cb=None):
        """Worker thread: the picked frame → the preview, through memory.

        The display settings are passed in, not read from the widgets: this runs on a
        worker thread (see _bc_args).

        `blank_cb` is called when the frame turns out to be all zero — the test the
        search no longer pays for. A frame taken from memory answers it too, so the
        row is corrected whether this is the first look at it or the tenth."""
        if gen != self._preview_gen:
            return
        args = (gradient_name, auto, gamma, contrast, offset)
        key = self._preview_key(img_path, args)
        try:
            val = self._preview_cache.get(key)
            if val is None:
                val = self._render_preview_frame(img_path, gradient_name, auto,
                                                 gamma, contrast, offset)
                self._preview_cache.put(key, val)
            if gen != self._preview_gen:
                return
            self._scale_note = val[1]
            self._bc_applied = val[2]
            if blank_cb is not None and (val[2] or {}).get("blank"):
                blank_cb()
            self._preview_sig.show.emit(val[0], energy_text, gen)
        except Exception as exc:
            self._preview_sig.log_msg.emit(
                f"⚠ preview load failed for {Path(img_path).name}: "
                f"{type(exc).__name__}: {exc}")
            self._preview_sig.show.emit(None, energy_text, gen)

    # ── reading the neighbouring shots before they are asked for ──────────────
    #
    # A frame costs 130–160 ms off the share, so a slider that only read when it was
    # asked would stutter on every step. The shots around the picked one are read
    # into memory while nothing is happening, and while the handle is being dragged
    # the ones AHEAD of it are read first. A frame that has not arrived yet leaves
    # the previous picture up — the row in the list and the line on the curve have
    # already moved, so the walk never waits.

    _PREFETCH_RADIUS = 6
    _PREFETCH_AHEAD = 8

    def _queue_preview_prefetch(self):
        if self._day_open() and self._day_slider is not None:
            self._day_prefetch_timer.start(120)

    def _run_preview_prefetch(self):
        if not self._day_open() or self._day_dr is None:
            return
        idx = self._day_table.currentRow()
        n = self._day_table.rowCount()
        if idx < 0 or n <= 1:
            return
        if self._day_scrubbing:
            step = 1 if self._day_step_dir >= 0 else -1
            wanted = [idx + step * k for k in range(1, self._PREFETCH_AHEAD + 1)]
        else:
            wanted = []
            for k in range(1, self._PREFETCH_RADIUS + 1):
                wanted += [idx + k, idx - k]
        gname = self._gradient_cb.currentText()
        auto, gam, con, off = self._bc_args()
        args = (gname, auto, gam, con, off)
        gen = self._preview_gen
        queued = 0
        for j in wanted:
            if not (0 <= j < n):
                continue
            # Only rows whose frame is already NAMED: finding the frame of a shot
            # means reading an hour folder, and that is _start_day_prefill's job.
            known = self._day_cell_known(j)
            if not known:
                continue
            key = self._preview_key(known, args)
            if self._preview_cache.get(key) is not None:
                continue
            self._preview_pool.start(
                _PreviewTask(self, self._make_prefetch_job(known, args, key), gen))
            queued += 1
            if queued >= self._PREFETCH_AHEAD:
                break

    def _make_prefetch_job(self, path: str, args: tuple, key: tuple):
        def _job():
            try:
                val = self._render_preview_frame(Path(path), *args)
            except Exception:
                # A frame read ahead is a convenience: a broken or half-written one
                # is simply not kept, and the shot says so when it is picked.
                return
            self._preview_cache.put(key, val)
        return _job

    def _rescale_preview(self):
        if self._preview_pixmap_orig is None or self._preview_pixmap_orig.isNull():
            return
        self._preview_widget.set_pixmap(self._preview_pixmap_orig)

    def _on_gradient_changed(self):
        self._refresh_preview()

    def _sync_bc_enabled(self):
        """Enable/disable the Contrast, Brightness and Gamma controls. Every
        enable/disable of them goes through here, so the rules cannot overwrite
        each other:
          - Auto on → that row's own slider and reset button are greyed out (the
            app-wide 'checkbox beats slider' rule).
        One rule, and it is the same for all three rows: an Auto box speaks for its own
        row and for nothing else. Gamma used to go dead whenever either of the other two
        Autos was on, because both of those ran a stretch that set the frame's two ends
        itself. Each is now its own slider set automatically (see img_scale.render_u8),
        and gamma composes with them exactly as it always did with the manual sliders.
        The name labels and the numeric readouts stay live either way: while Auto is on,
        the readout is exactly what the user wants to see — the value Auto picked, put
        there by _park_auto_bc."""
        c_live = not self._cb_auto_stretch.isChecked()
        b_live = not self._cb_bright_auto.isChecked()
        self._contrast_slider.setEnabled(c_live)
        self._btn_contrast_reset.setEnabled(c_live)
        self._bright_slider.setEnabled(b_live)
        self._btn_bright_reset.setEnabled(b_live)
        gamma_usable = True
        g_live = gamma_usable and not self._cb_gamma_auto.isChecked()
        self._cb_gamma_auto.setEnabled(gamma_usable)
        self._lbl_gamma.setEnabled(gamma_usable)
        self._lbl_gamma_val.setEnabled(gamma_usable)
        self._gamma_slider.setEnabled(g_live)
        self._btn_gamma_reset.setEnabled(g_live)

    def _bc_args(self):
        """(auto, gamma, contrast, offset) for the render — read on the MAIN thread and
        passed into the loader; never read a widget from a worker.

        Honours the 'Auto checkbox overrides its own slider' rule of each pair, exactly
        as the Slider tab does: Auto contrast zeroes the manual contrast, Auto brightness
        zeroes the manual offset, and each leaves the other one live. `auto` is the
        AUTO_* mask of the boxes that are on — each fills in the value of ITS OWN control
        from the frame (see img_scale.render_u8), so the two are different operations and
        ticking both is the full stretch."""
        auto = img_scale.auto_mask(self._cb_auto_stretch.isChecked(),
                                   self._cb_bright_auto.isChecked())
        gamma = (img_scale.GAMMA_SLIDER_AUTO if self._cb_gamma_auto.isChecked()
                 else int(self._gamma_slider.value()))
        contrast = (0 if (auto & img_scale.AUTO_CONTRAST)
                    else int(self._contrast_slider.value()))
        offset = (0 if (auto & img_scale.AUTO_BRIGHT)
                  else int(self._bright_slider.value()))
        return auto, gamma, contrast, offset

    def _sync_bc_value_labels(self):
        """Write the three numeric readouts from the sliders themselves.

        The sliders are the single source of truth for what is on screen — Auto
        included, because the Auto pass parks its own value there (_park_auto_bc). That
        parking blocks signals, so the handlers do not run and this is called instead."""
        self._lbl_contrast_val.setText(str(int(self._contrast_slider.value())))
        self._lbl_bright_val.setText(str(int(self._bright_slider.value())))
        self._lbl_gamma_val.setText(
            f"{img_scale.gamma_from_slider(int(self._gamma_slider.value())):.2f}")

    def _park_auto_bc(self, applied: "dict | None"):
        """Park each greyed-out slider on the value its Auto pass actually applied to the
        previewed frame, instead of leaving it at 0 while the picture is clearly changed.
        Signals are blocked: no reload.

        DISPLAY ONLY. Unticking an Auto box restores the user's own value instead of
        keeping what was parked (see the toggle handlers) — an Auto checkbox has to be
        undoable, and the parked number is Auto's, not the user's."""
        if not applied:
            return
        c = applied.get("contrast")
        if c is not None and self._cb_auto_stretch.isChecked():
            self._contrast_slider.blockSignals(True)
            self._contrast_slider.setValue(int(c))
            self._contrast_slider.blockSignals(False)
        o = applied.get("offset")
        if o is not None and self._cb_bright_auto.isChecked():
            self._bright_slider.blockSignals(True)
            self._bright_slider.setValue(int(o))
            self._bright_slider.blockSignals(False)
        g = applied.get("gamma")
        if g is not None and self._cb_gamma_auto.isChecked():
            self._gamma_slider.blockSignals(True)
            self._gamma_slider.setValue(img_scale.slider_from_gamma(float(g)))
            self._gamma_slider.blockSignals(False)
        self._sync_bc_value_labels()

    def _reshow_preview(self):
        self._refresh_preview()

    def _on_contrast_slider_changed(self, value: int):
        # Only user moves reach this (_park_auto_bc blocks signals), so this is the value
        # to come back to when Auto is switched off.
        self._contrast_manual = int(value)
        self._lbl_contrast_val.setText(str(int(value)))
        self._bc_debounce.start()

    def _reset_contrast_slider(self):
        self._contrast_slider.setValue(0)

    def _on_auto_stretch_toggled(self, on: bool):
        self._log(f"CONTRAST -> {'auto stretch (per frame)' if on else 'absolute'}")
        self._sync_bc_enabled()
        if not on:
            # Auto off → the slider is live again, so it must not be left on the number
            # Auto parked there: the stretch of a dim frame needs a gain the slider
            # cannot reach, so the parked value saturates and does not reproduce the
            # picture.
            self._contrast_slider.blockSignals(True)
            self._contrast_slider.setValue(int(self._contrast_manual))
            self._contrast_slider.blockSignals(False)
        self._sync_bc_value_labels()
        self._reshow_preview()

    def _on_bright_slider_changed(self, value: int):
        self._bright_manual = int(value)
        self._lbl_bright_val.setText(str(int(value)))
        self._bc_debounce.start()

    def _reset_bright_slider(self):
        self._bright_slider.setValue(0)

    def _on_bright_auto_toggled(self, on: bool):
        self._log(f"BRIGHTNESS -> {'auto level (per frame)' if on else 'manual'}")
        self._sync_bc_enabled()
        if not on:
            # Auto off → back to the user's own offset, not the black level Auto parked
            # on the greyed-out slider. Same rule as contrast: an Auto checkbox has to be
            # undoable.
            self._bright_slider.blockSignals(True)
            self._bright_slider.setValue(int(self._bright_manual))
            self._bright_slider.blockSignals(False)
        self._sync_bc_value_labels()
        self._reshow_preview()

    def _on_gamma_slider_changed(self, value: int):
        self._gamma_manual = int(value)
        self._lbl_gamma_val.setText(f"{img_scale.gamma_from_slider(value):.2f}")
        self._bc_debounce.start()

    def _reset_gamma_slider(self):
        self._gamma_slider.setValue(img_scale.GAMMA_SLIDER_NEUTRAL)

    def _on_gamma_auto_toggled(self, on: bool):
        self._log(f"GAMMA -> {'auto (per frame)' if on else 'manual'}")
        self._sync_bc_enabled()
        if not on:
            # Auto off → the user's own value, not the one Auto parked on the greyed-out
            # slider. An Auto checkbox has to be undoable.
            self._gamma_slider.blockSignals(True)
            self._gamma_slider.setValue(int(self._gamma_manual))
            self._gamma_slider.blockSignals(False)
        self._sync_bc_value_labels()
        self._reshow_preview()

    # ── DATE HELPERS ──────────────────────────────────────────────────────────

    def _qdate_to_date(self, qd: QDate) -> date:
        return date(qd.year(), qd.month(), qd.day())

    def _set_time_window_from_times(self):
        """Rebuild `_tw_windows` from the remembered day + From/To times.

        Used at startup and whenever the picker returns a single day: one window,
        the same shape the multi-day path produces."""
        h_f, m_f, h_t, m_t = self._tw_times
        tz = PRAGUE if PRAGUE else timezone.utc
        start = datetime(self._tw_day.year, self._tw_day.month, self._tw_day.day,
                         h_f, m_f, tzinfo=tz)
        # The end is EXCLUSIVE, and 23:59 means "to the end of the day" — the picker
        # cannot express 24:00, so the last minute must not be lost.
        end_day = self._tw_day
        if (h_t, m_t) <= (h_f, m_f):
            end_day = self._tw_day + timedelta(days=1)
        end = datetime(end_day.year, end_day.month, end_day.day, h_t, m_t, tzinfo=tz)
        if (h_t, m_t) == (23, 59):
            end += timedelta(minutes=1)
        self._tw_windows = [(int(start.timestamp() * 1_000_000_000),
                             int(end.timestamp() * 1_000_000_000))]

    def showEvent(self, event):
        super().showEvent(event)
        # The guided start, once: the first showing opens the Time window.
        if not self._guide_started:
            self._guide_started = True
            QTimer.singleShot(0, self._guide_start)

    def _guide_start(self):
        if not GUIDED_START:
            return
        if self._guide_chain and not self._tw_picked and self.isVisible():
            self._open_time_window()

    def _guide_next(self, pv_done: bool = False):
        """After an OK in the guided start: open the next picker still unanswered.
        `pv_done`: Configure PVs was just OK'd — never reopened, even if left empty."""
        if not self._guide_chain:
            return
        if not self._pv_cfg and not pv_done:
            QTimer.singleShot(0, self._open_pv_config)
        elif not self._selected_cameras:
            QTimer.singleShot(0, self._open_camera_picker)
        else:
            self._guide_chain = False

    def _open_time_window(self, then=None):
        """The Image Slider's own time picker — one calendar, From/To to the minute,
        and a Multiple days mode with an optional per-day window.

        allow_live=False: this tab has no live mode, and a tick that does nothing
        reads as a broken tick (One Moment passes the same).

        `then` is the action that found no day picked; it runs again after OK."""
        slider = _get_slider_module()
        h_f, m_f, h_t, m_t = self._tw_times
        dlg = slider.DatePickerDialog(
            hour_from_init=h_f, hour_to_init=h_t,
            min_from_init=m_f, min_to_init=m_t,
            init_date=self._tw_day, init_segments=self._tw_segments,
            allow_live=False, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self._guide_chain = False
            return
        self._tw_times = dlg.selected_times()
        self._tw_day = dlg.selected_date_obj()
        self._tw_segments = dlg.selected_segments()
        # One (start_ns, end_ns) per picked day, end exclusive — the days need not be
        # contiguous any more, so nothing may re-derive them from a first/last pair.
        self._tw_windows = list(dlg.selected_windows())
        self._tw_picked = True
        self._save_time_window_choice()
        self._on_date_changed()
        if callable(then):
            QTimer.singleShot(0, then)
        else:
            self._guide_next()

    def _day_windows(self) -> "dict[date, tuple[int, int]]":
        """day → (start_ns, end_ns) of the window picked for it.

        A day picked twice (two windows on one day) is merged into the span that
        covers both, since a search reads whole days anyway."""
        out: "dict[date, tuple[int, int]]" = {}
        for s_ns, e_ns in self._tw_windows:
            d = _ns_to_prague(s_ns).date()
            if d in out:
                out[d] = (min(out[d][0], s_ns), max(out[d][1], e_ns))
            else:
                out[d] = (s_ns, e_ns)
        return out

    def _selected_days(self) -> list[date]:
        return sorted(self._day_windows())

    # ── CAMERA LOADING ────────────────────────────────────────────────────────

    def _load_cameras(self):
        """Camera list for the picked Time window: the union over the days in it.

        Only the FIRST day of the range used to be scanned. A long range that begins on
        a weekend, a shutdown day or any day the archiver wrote nothing then gave "No
        cameras found", and the camera search box matched nothing at all -- the range was
        perfectly searchable, but no camera could be added to it. Days are scanned newest
        first (the ones most likely to hold data) and the scan stops once
        CAM_SCAN_DAYS_WITH_DATA of them have answered, so a 48-day range costs no more
        share traffic than a couple of days."""
        days = self._selected_days()
        if not days:
            return
        scan_days = list(reversed(days))[:CAM_SCAN_MAX_DAYS]
        images_root = self._images_root
        # A range change while a scan is in flight must not be answered by the old scan.
        self._cam_load_gen = getattr(self, "_cam_load_gen", 0) + 1
        gen = self._cam_load_gen
        self._cam_scan_days = len(scan_days)
        self._cam_loading = True
        # What this scan covers, so a retry cannot re-walk a window that already
        # answered (see _open_camera_picker).
        self._cam_scan_pending_key = (str(images_root), scan_days[0], scan_days[-1])
        self._cam_status_txt = "Looking for the cameras of the picked day(s)…"
        if hasattr(self, "_btn_cameras"):
            self._sync_cameras_button()

        sig = self._sig_cam = _CamLoadSignals()
        sig.finished.connect(self._on_cameras_loaded)
        sig.log_msg.connect(self._log)
        sig.progress.connect(self._on_cam_progress)
        # Walking the share for the cameras of a new day takes as long as a small
        # search, and it used to show nothing but the words "Loading cameras…".
        self._cam_scan_list = list(scan_days)
        if hasattr(self, "_prog"):
            self._prog_take("cameras", len(scan_days) * 24,
                            f"looking for cameras · {scan_days[0]}")

        scan = self._scan_cache
        day_windows = self._day_windows()

        def _window_hours(day) -> "list[tuple[Path, bool]]":
            """The UTC hour folders the day's picked window covers — the hours a
            search will look in, and through the search's own folder cache, so
            they are not listed a second time when it starts (14.12.2026). The
            whole day used to be listed (24 folders + 48 existence checks)."""
            win = day_windows.get(day)
            if not win:
                s = datetime(day.year, day.month, day.day)
                win = (_ts_ns_target(s, None),
                       _ts_ns_target(s + timedelta(days=1), None))
            h = datetime.fromtimestamp(win[0] // 1_000_000_000, tz=timezone.utc
                                       ).replace(minute=0, second=0, microsecond=0)
            end = datetime.fromtimestamp(win[1] // 1_000_000_000, tz=timezone.utc)
            out = []
            while h < end:
                d = h.date()
                out.append((_images_root_for_year(images_root, d.year)
                            / str(d.year) / str(d.month) / str(d.day) / str(h.hour),
                            _hour_is_closed(d, h.hour)))
                h += timedelta(hours=1)
            return out

        def worker():
            seen: set[str] = set()
            cameras: list[str] = []
            days_with_data = 0
            hours_total = len(scan_days) * 24

            def _scan_hour(hour_dir, closed) -> list[str]:
                # One listing: a missing folder answers empty without the two
                # extra existence checks that each cost a share round trip.
                return scan.hour_cameras(hour_dir, closed)

            for di, day in enumerate(scan_days):
                if gen != self._cam_load_gen:
                    return                      # superseded -- its answer is stale
                hours = _window_hours(day)
                found_here = 0
                try:
                    with ThreadPoolExecutor(max_workers=12) as _hex:
                        _futs = [_hex.submit(_scan_hour, hd, c) for hd, c in hours]
                        for k, _fut in enumerate(as_completed(_futs), 1):
                            try:
                                for _name in _fut.result():
                                    found_here += 1
                                    if _name not in seen:
                                        seen.add(_name)
                                        cameras.append(_name)
                            except Exception:
                                pass
                            # The bar counts 24 steps a day, whatever the window.
                            sig.progress.emit(di * 24 + round(24 * k / len(hours)),
                                              hours_total)
                    if not hours:
                        sig.progress.emit((di + 1) * 24, hours_total)
                except Exception as exc:
                    sig.log_msg.emit(f"Camera load error ({day}): {exc}")
                if found_here:
                    days_with_data += 1
                    sig.log_msg.emit(f"Cameras from {day}: {found_here} folder(s), "
                                     f"{len(cameras)} distinct so far")
                    if days_with_data >= CAM_SCAN_DAYS_WITH_DATA:
                        break
            if gen != self._cam_load_gen:
                return
            cameras.sort(key=str.lower)
            sig.finished.emit(cameras)

        threading.Thread(target=worker, daemon=True).start()

    def _cam_scan_key(self):
        """Identity of the camera scan the current settings call for."""
        days = self._selected_days()
        if not days:
            return None
        # The whole day set, not a first/last pair: a multi-day pick can be any set
        # of days, and two different sets can share their ends.
        scan_days = list(reversed(days))[:CAM_SCAN_MAX_DAYS]
        return (str(self._images_root), tuple(scan_days))

    def _on_cam_progress(self, done: int, total: int):
        """Hour folders read while looking for the cameras of the picked days."""
        if getattr(self, "_prog_owner", None) != "cameras":
            return                      # a search has taken the bar over
        scan_days = getattr(self, "_cam_scan_list", [])
        i = min(done // 24, max(0, len(scan_days) - 1))
        day_txt = f" · {scan_days[i]}" if scan_days else ""
        self._prog_stage = f"looking for cameras{day_txt}"
        self._on_progress(float(done))

    def _on_cameras_loaded(self, camera_names: list):
        self._cam_loading = False
        self._prog_release("cameras")
        self._cam_scanned_key = getattr(self, "_cam_scan_pending_key", None)
        self._all_cameras = []
        for name in camera_names:
            m = _re.match(r"^C\d{2}-(\d{2,3})-", name)
            num = m.group(1) if m else ""
            self._all_cameras.append((num, name))
        n = len(self._all_cameras)
        if n:
            self._cam_status_txt = f"{n} cameras available in the picked day(s)."
        else:
            self._cam_status_txt = (
                f"No cameras found (last {getattr(self, '_cam_scan_days', 1)} "
                "day(s) of the range).")
        self._sync_cameras_button()
        # Cameras sent from another tab were listed before this scan knew them —
        # fill in the numbers the list could not work out then.
        if any(not num for num, _n in self._selected_cameras):
            self._set_selected_cameras([n for _num, n in self._selected_cameras])
        # A picker asked for while this scan was reading opens now.
        want = self._cam_picker_wanted
        self._cam_picker_wanted = None
        if want and self.isVisible():
            QTimer.singleShot(0, lambda: self._open_camera_picker(
                want if callable(want) else None))

    # ── CAMERA PICKER ─────────────────────────────────────────────────────────
    def _cam_num_for(self, name: str) -> str:
        for num, n in self._all_cameras:
            if n == name:
                return num
        m = _re.match(r"^C\d{2}-(\d{2,3})-", name)
        return m.group(1) if m else ""

    def _open_camera_picker(self, then=None):
        """The Cameras button — the Image Slider's own picker, over the cameras
        found in the picked time window. Presets are shared with the Slider, so a
        camera set saved in one tab is offered in the other.

        `then` is the action that found no camera picked; it runs again once
        cameras are picked. While the camera scan is still reading, the picker
        waits for it and opens by itself when it is done."""
        # A scan may never have run for this range (or have failed): let the dialog
        # do its own, so the list is never silently empty.
        if (not self._all_cameras and not getattr(self, "_cam_loading", False)
                and getattr(self, "_cam_scanned_key", None) != self._cam_scan_key()):
            self._load_cameras()
        if not self._all_cameras and getattr(self, "_cam_loading", False):
            self._cam_picker_wanted = then or True
            self._log("Cameras: waiting for the camera list of the picked "
                      "day(s) — the picker opens when it is in.")
            return

        days = self._selected_days()
        day_obj = days[-1] if days else (datetime.now(PRAGUE) if PRAGUE else datetime.now()).date()
        slider = _get_slider_module()
        dlg = slider.CameraPickerDialog(
            day_obj, 0, 23,
            [n for _num, n in self._selected_cameras],
            parent=self,
            preloaded_cameras=list(self._all_cameras),
            # The Slider arranges its multi-camera grid in this dialog; the Shot
            # Finder has no grid, so the whole Layout section would lead nowhere —
            # and it must not rewrite the arrangement the Slider remembers either.
            show_layout=False)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self._guide_chain = False
            return
        self._set_selected_cameras(dlg.selected_camera_names())
        self._log(f"Cameras: {len(self._selected_cameras)} selected")
        if self._selected_cameras:
            self._guide_chain = False
            if callable(then):
                then()

    def _set_selected_cameras(self, names: list):
        """Replace the picked cameras (and the list that shows them)."""
        seen: set = set()
        picked: "list[tuple[str, str]]" = []
        for name in names:
            if not name or name in seen:
                continue
            seen.add(name)
            picked.append((self._cam_num_for(name), name))
        self._selected_cameras = picked
        if picked:
            self._active_cam = picked[0][1]
        else:
            self._active_cam = None
        # The picked cameras are NOT written for the next start any more: a new
        # session starts with none picked — saved camera sets are what the presets
        # are for (user, 22.12.2026).
        self._sync_cameras_button()

    # ── SENT IN FROM ANOTHER TAB (send_choice.py) ─────────────────────────────
    def receive_cameras(self, cam_names, segments=None) -> bool:
        """Public handoff: THESE cameras into the selection, then Load images.

        `segments` (daypicker.PickSeg list) is the sender's time window, passed only
        by its "Cameras + time window" choice; "Cameras only" leaves this tab's own
        window alone. Load images then asks for whatever is still missing — the Time
        window when no day is picked, the PV setup when no condition is — and
        otherwise searches straight away."""
        cams = []
        for c in cam_names or []:
            if c and str(c) not in cams:
                cams.append(str(c))
        if not cams:
            return False
        # Arriving here is the user's own start, not the guided first-show chain.
        self._guide_started = True
        self._guide_chain = False
        if segments:
            self._apply_sent_segments(list(segments))
        self._set_selected_cameras(cams)
        self._log(f"[cameras sent here] {len(cams)} camera(s)"
                  + (f", {len(self._tw_windows)} day(s)" if segments else ""))
        if self._tw_picked:
            QTimer.singleShot(0, lambda: self._start_search(True))
        else:
            # The today this tab starts on is a default, not a pick: ask for the
            # window first (user rule, 11.11.2026), then Load images.
            QTimer.singleShot(0, lambda: self._open_time_window(
                then=lambda: self._start_search(True)))
        return True

    def _apply_sent_segments(self, segs: list):
        """Take over another tab's Time window (one PickSeg per day)."""
        from daypicker import seg_bounds_ns
        segs = sorted(segs, key=lambda s: (s.date, s.h_from, s.m_from))
        first = segs[0]
        self._tw_day = first.date
        self._tw_times = (first.h_from, first.m_from, first.h_to, first.m_to)
        self._tw_segments = segs if len(segs) > 1 else None
        self._tw_windows = [seg_bounds_ns(s) for s in segs]
        self._tw_picked = True
        self._save_time_window_choice()
        self._on_date_changed()

    def _sync_cameras_button(self):
        """The button is a plain name. It used to carry "…" and a picked/available
        count, which named a total nobody can act on and made the label longer than
        the button next to it. Which cameras are picked, and how many the picked
        days offer, is in its tooltip — the panel's own camera list is gone."""
        self._btn_cameras.setText("📷  Cameras")
        picked = list(getattr(self, "_selected_cameras", None) or [])
        lines = ["Choose which cameras to search — the same picker (and the same "
                 "saved presets) as the Image Slider.",
                 "The list is the cameras found in the picked time window."]
        if picked:
            lines.append("")
            lines.append(f"Picked ({len(picked)}):")
            for num, name in picked[:30]:
                lines.append(f"   {num + '  ' if num else ''}{name}")
            if len(picked) > 30:
                lines.append(f"   … and {len(picked) - 30} more")
        else:
            lines += ["", "No camera picked yet."]
        status = getattr(self, "_cam_status_txt", "")
        if status:
            lines += ["", status]
        self._btn_cameras.setToolTip("\n".join(lines))
        self._sync_pick_buttons()
        self._sync_send_targets()

    def _sync_pick_buttons(self):
        """Time window, Cameras and Configure PVs: light green once answered,
        faint red before. Configure PVs is answered only while at least one PV
        below it is TICKED: a search needs one to search by, and a listed but
        unticked PV is only displayed — green then promised a search that the
        "No search PV" message turned down."""
        if not hasattr(self, "_btn_pv_cfg"):
            return
        _paint_pick_button(self._btn_time_window, self._tw_picked)
        _paint_pick_button(self._btn_cameras,
                           bool(getattr(self, "_selected_cameras", None)))
        _paint_pick_button(self._btn_pv_cfg,
                           any(c.get("filter") for c in self._pv_cfg))

    # ── SEARCH ────────────────────────────────────────────────────────────────

    @staticmethod
    def _run_key(day_wins: dict, search_cols, extra_cols, criteria_csv) -> tuple:
        """What a set of loaded numbers IS: the days and hours, the PVs read, and
        the bands they were judged against.

        The cameras are deliberately absent. The numbers do not depend on which
        camera the picture comes from, so picking other cameras after Load data
        still lets Load images use what is already here."""
        return (
            tuple(sorted((d.toordinal(), s, e) for d, (s, e) in day_wins.items())),
            tuple(search_cols), tuple(extra_cols),
            tuple((c["col"], c.get("mode", "tol"), c["target_csv"],
                   c.get("lo_csv"), c.get("hi_csv")) for c in criteria_csv),
        )

    def _start_search(self, want_images: bool = True):
        """Load data (want_images=False) or Load images (True).

        The two share everything except the half that walks the image share. A
        Load images that follows a Load data over the same days, hours, PVs and
        bands skips the archiver entirely and only looks for the frames."""
        if self._search_running:
            self._log("A search is already running — press Stop beside the bar to "
                      "end it first.")
            return

        day_wins = self._day_windows()
        days = sorted(day_wins)
        if not days:
            self._open_time_window(
                then=lambda: self._start_search(want_images))
            return

        # Read the ticked (filter) PVs from the unified PV list
        criteria = self._get_criteria()
        if not criteria and not self._pv_cfg:
            # No PV listed at all: the picker is the answer, not a message.
            self._open_pv_config(then=lambda: self._start_search(want_images))
            return
        if want_images and not self._selected_cameras and not self._active_cam:
            # Load images with no camera would only mark every row "no camera
            # selected": pick them first, then the same Load images runs.
            self._open_camera_picker(then=lambda: self._start_search(True))
            return
        if not criteria:
            QMessageBox.warning(self, "No search PV",
                "Tick at least one PV to search by.\n\n"
                "Unticked PVs are only displayed — they are not filtered on.")
            return

        # The list a search was actually run with is the one worth having back.
        self._save_pv_state()
        # Kept for the results heading: the band the rows below it were judged
        # against, so a surprising result can be checked against it on the spot.
        self._searched_bands = [
            f"{self._col_short(c['col'])} {_band_text(c, self._col_unit(c['col']))}"
            for c in criteria]

        search_cols = [c["col"] for c in criteria]
        col = search_cols[0]  # primary column
        extra_cols = [c for c in self._show_cols() if c not in search_cols]

        # Convert UI-unit criteria to CSV units for each column — the exact inverse
        # of _format_value / _format_diff, or a target typed in the units the table
        # prints would be compared against something else.
        def _to_csv_units(c_col, c_val):
            return c_val / 1000.0 if c_col in MJ_COLUMNS else c_val

        # The band is worked out in the units the operator typed (a % of 20 mJ is a
        # % of 20 mJ), then each end is converted. "target" is the band's reference
        # point — what Δ is measured from and what "closest" means.
        criteria_csv = []
        for crit in criteria:
            c_col = crit["col"]
            lo_ui, hi_ui, ref_ui = _band_of(crit)
            criteria_csv.append({
                "col":        c_col,
                "mode":       _pv_filter_mode(crit),
                "target_csv": _to_csv_units(c_col, ref_ui),
                "lo_csv":     None if lo_ui is None else _to_csv_units(c_col, lo_ui),
                "hi_csv":     None if hi_ui is None else _to_csv_units(c_col, hi_ui),
                "target_ui":  ref_ui,
                "lo_ui":      lo_ui,
                "hi_ui":      hi_ui,
                "band_text":  _band_text(crit, self._col_unit(c_col)),
            })

        # Every camera in the list is searched, each into its own results tab. The list
        # is the input; _active_cam is only which of its rows is highlighted, and used
        # to be the ONLY camera a search ever looked at.
        cams: "list[str | None]" = [name for _num, name in self._selected_cameras]
        if not cams:
            cams = [self._active_cam] if self._active_cam else [None]

        # What this run is reading. The cameras are NOT in it: the numbers do not
        # depend on which camera the picture comes from, so picking other cameras
        # after Load data still gets the fast path.
        run_key = (self._run_key(day_wins, search_cols, extra_cols, criteria_csv)
                   + (_formula_signature(list(search_cols) + list(extra_cols)),))
        # Day by day: a day the archiver could not answer last time is not in the
        # payload, and is read again rather than failing twice for the same reason.
        mem_reuse = (want_images and run_key == self._pv_run_key
                     and any(d in self._pv_payload for d in days))
        # A window entirely in the past read before — in this session or an earlier
        # one — is on disk (PvDiskCache): the archiver is not asked again. Only the
        # file's presence is checked here; the worker reads it.
        disk_reuse = (not mem_reuse and _run_key_in_past(run_key)
                      and self._pv_disk.has(run_key))
        reuse = mem_reuse or disk_reuse
        pv_disk = self._pv_disk

        # Reused numbers keep their rows: only the picture half of them is about to
        # be filled in, one tick at a time. Numbers from disk belong to no row yet.
        self._rebuild_result_tabs(cams, keep_rows=mem_reuse)
        self._search_stop = threading.Event()
        _stop = self._search_stop

        self._btn_open_slider.setEnabled(False)
        self._btn_open_finder.setEnabled(False)
        self._set_busy(True)
        self._run_wants_images = want_images
        self._pending_run_key = run_key
        if not want_images:
            # Nothing per camera happens in a data run, so the bar counts days.
            self._prog_take("search", len(days), "starting…")
        else:
            # One step per (day, camera), but each step is filled in fractions as the
            # PVs are read and the cameras answered — see _ProgressTracker.
            self._prog_take("search", len(days) * max(1, len(cams)), "starting…")
        # "Check the beam with TotalPower", as it stands when the search starts.
        cb_tp = getattr(self, "_cb_tp_check", None)
        self._tp_check_on = bool(cb_tp.isChecked()) if cb_tp is not None else True
        # Where the time goes, written to the Log and search_log.txt at the end
        # (see _on_search_done).
        self._search_clock = cpva.search_clock_start(
            ("Shot Finder: Load images" if want_images else "Shot Finder: Load data")
            + f" ({len(days)} day(s)"
            + (f", {len(cams)} camera(s)" if want_images else "")
            + f"; PVs: {', '.join(self._col_short(c) for c in search_cols)}"
            + ("; numbers from memory" if mem_reuse
               else "; numbers from disk" if disk_reuse else "") + ")")
        self._search_running = True
        self._result_lbl.setText(
            ("Reading PV data for " if not want_images else "Searching ")
            + f"{len(days)} days…"
            + (f" × {len(cams)} cameras" if want_images and len(cams) > 1 else ""))

        self._sig = _SearchSignals()
        self._sig.progress.connect(self._on_progress)
        self._sig.stage.connect(self._on_stage)
        self._sig.eta.connect(self._on_eta)
        self._sig.result.connect(self._on_day_result)
        self._sig.done.connect(self._on_search_done)
        self._sig.log_msg.connect(self._log)

        images_root  = self._images_root
        csv_root     = self._energy_csv_root

        # The hours of the Time window, not just its dates — and EACH DAY HAS ITS OWN
        # window now (the picker's per-day ⚙ editor), so a single start/end pair could
        # not express the selection. The end is exclusive (is_t.seg_bounds_ns).
        tw_by_day = dict(day_wins)

        # What the archiver is asked for: the picked hours, widened by the tolerance
        # the extra-column look-up works with. Without that margin a PV sampled a few
        # seconds before the window would be missing at the first shot of the day and
        # read as "n/a" — with it, the fetch is still a fraction of the whole day.
        _margin_ns = int(EXTRA_COL_MATCH_TOL_S * 2 * 1_000_000_000)
        _span_by_key = {d.strftime("%Y-%m-%d"): (s - _margin_ns, e + _margin_ns)
                        for d, (s, e) in tw_by_day.items()}

        def _span_for_day(date_key: str):
            return _span_by_key.get(date_key)

        # The numbers of the previous run, by day — what makes Load images cheap.
        # Taken by value here: the worker must never read the tab's state.
        payload_by_day = dict(self._pv_payload) if mem_reuse else {}
        if not mem_reuse:
            # This run IS the data; whatever was held for another band is gone.
            self._pv_run_key = None
            self._pv_payload = {}

        _emit_log = self._sig.log_msg.emit
        _emit_stage = self._sig.stage.emit
        _emit_eta = self._sig.eta.emit
        n_cams = max(1, len(cams))

        # ── how long is left, measured instead of extrapolated ────────────────
        # One clock per phase (see _EtaClock): the archiver read is counted in
        # channel-days, the frame walk in day × camera steps. A reused data set
        # has no archiver work at all, and a data run has no frames — the clock
        # is told the totals, so both say the truth without a special case.
        all_cols_pre = list(search_cols) + [c for c in extra_cols
                                            if c not in search_cols]
        _pv_jobs = 0 if reuse else len(days) * max(1, len(all_cols_pre))
        # The second phase is the frames in an image run; in a data run it is the
        # day's own work — matching a hundred thousand samples against the band and
        # building the row. Counting only the archiver there promised a Load data
        # in a second when it took four.
        _frame_steps = len(days) * n_cams if want_images else len(days)
        # A frame step and a day's own work are different units, so they are seeded
        # from a run of the SAME kind — an image run's seconds-per-frame would be a
        # nonsense estimate for a data run's seconds-per-day.
        _seed_name = "_eta_seed_frame" if want_images else "_eta_seed_daywork"
        _eta = _EtaClock(_pv_jobs, _frame_steps, _emit_eta,
                         seed_pv=getattr(self, "_eta_seed_pv", 0.0),
                         seed_frame=getattr(self, _seed_name, 0.0))

        _sig = self._sig
        _short = {c: self._col_short(c) for c in all_cols_pre}

        def _fail_days(day, reason: str, detail: str = "") -> None:
            """A day that produced no searchable result still gets a row — in EVERY
            camera tab, because the archiver data it failed on is the same for all of
            them. Dropping such a day is what made a whole search look empty.
            `detail` says per PV what the archiver answered (the row's tooltip)."""
            for _cam in cams:
                _sig.result.emit(
                    {"day": day, "status": "no_data", "reason": reason,
                     "detail": detail,
                     "search_cols": search_cols, "extra_cols": extra_cols,
                     "criteria_csv": criteria_csv, "cam": _cam})

        def _pv_status_detail(col_meta: dict) -> "tuple[list, str]":
            """(PVs the archiver failed on, one line per PV of what it answered)."""
            words = {"error": "archiver did not answer", "stale": "old samples only",
                     "empty": "no samples archived", "ok": "samples read"}
            failed, lines = [], []
            for c in all_cols_pre:
                m = col_meta.get(c) or {}
                st = m.get("status", "error")
                src = m.get("source")
                if st == "error":
                    failed.append(_short.get(c, c))
                lines.append(f"{_short.get(c, c)}: {words.get(st, st)}"
                             + (" (CSV)" if src == "csv" else ""))
            return failed, "\n".join(lines)

        # How far the search has got, in fractions of a (day × camera) step. The
        # absolute value is emitted, so a step can never be counted twice by two
        # code paths. A data run does no per-camera work, so there its step is
        # the day itself.
        _prog = _ProgressTracker(days, n_cams if want_images else 1,
                                 self._sig.progress.emit)

        def _bump(k: int = 1, _day=None) -> None:
            """One camera of `_day` is finished."""
            if _day is not None:
                _prog.cam_done(_day, k)

        def worker():
            all_cols = list(all_cols_pre)
            # A formula column warms the channels it is computed from.
            _chans = []
            for _c in all_cols:
                for _ch in _col_read_channels(_c):
                    if _ch not in _chans:
                        _chans.append(_ch)
            _day_of = {d.strftime("%Y-%m-%d"): d for d in days}
            _warm_done = [0]
            _warm_total = len(_chans) * len(days)

            def _warmed(_ch, _dk, _n, _tot):
                # Each channel-day belongs to ITS day, so the bar fills the days
                # the warm-up has actually finished — not a single blob that
                # lands at the end.
                _d = _day_of.get(_dk)
                if _d is not None:
                    _prog.pv_step(_d, 1.0 / max(1, len(_chans)))
                _warm_done[0] += 1
                _eta.step("pv")
                _emit_stage(f"reading {len(_chans)} PV(s) over {len(days)} day(s)"
                            f" · {_warm_done[0]}/{_warm_total}")

            def _warm(wave) -> None:
                """Read one wave of days into the shared day cache."""
                if not _chans or not wave:
                    return
                _tw0 = time.perf_counter()
                try:
                    cpva.warm_days(
                        _chans, [d.strftime("%Y-%m-%d") for d in wave],
                        timeout=CPVA_HTTP_TIMEOUT, on_done=_warmed,
                        span_for_day=_span_for_day,
                        max_workers=cpva.FOREGROUND_WARM_WORKERS,
                        piece_ns=_FETCH_PIECE_NS)
                    _tw = time.perf_counter() - _tw0
                    cpva.search_clock_note("PV data read ahead (wall time per wave)", _tw)
                    _emit_log(f"PV data: {len(_chans)} PV(s) × {len(wave)} day(s) "
                              f"read in {_tw:.1f} s")
                except Exception as exc:
                    # Best effort: every day is read again by name below, where a
                    # real failure becomes a red row instead of a silent one.
                    _emit_log(f"  pre-warm stopped: {type(exc).__name__}: {exc}")

            # Pre-warm the shared day cache: the (channel × day) fetches run in
            # parallel through the connection pool, so the per-day loop below is
            # served from memory instead of days × cols × round trips.
            #
            # IN WAVES, not all at once. The cache holds a bounded number of
            # channel-days; a month of three PVs is more than that, so warming
            # the whole month first evicted its own beginning and every one of
            # those days was then fetched a SECOND time by the loop. A wave is
            # sized to what the cache can keep, and the next one is read while
            # the current one is being worked through — so the archiver and the
            # image share are busy at the same time instead of one after the other.
            _disk_days = 0
            if disk_reuse:
                # Read on this thread: a month of samples is a big file, and the
                # window must stay live while it loads. A file that cannot be read
                # leaves every day to be read from the archiver one by one below.
                _got = pv_disk.load(run_key) or {}
                payload_by_day.update(_got)
                _disk_days = sum(1 for d in days if d in _got)
                _emit_log(f"Archiver results from the disk cache: {_disk_days} of "
                          f"{len(days)} day(s)")
            if reuse:
                if mem_reuse:
                    _emit_log("Using the PV data already loaded — "
                              "only the frames are read.")
                waves, _wave_len = [list(days)], max(1, len(days))
            else:
                _wave_len = cpva.days_per_warm_wave(len(_chans))
                waves = [days[i:i + _wave_len]
                         for i in range(0, len(days), _wave_len)]
                _emit_log(f"Reading {len(_chans)} PV(s) over {len(days)} day(s)"
                          + (f" in {len(waves)} waves of {_wave_len}"
                             if len(waves) > 1 else ""))
                _eta.start("pv")

            _ahead = [None]          # the thread reading the NEXT wave, if any

            def _next_wave_ready(idx: int) -> None:
                """Wave `idx` must be in the cache before its days are worked on."""
                if reuse:
                    return
                if _ahead[0] is not None:
                    _ahead[0].join()
                    _ahead[0] = None
                elif idx == 0:
                    _warm(waves[0])
                if idx + 1 < len(waves) and not _stop.is_set():
                    _ahead[0] = threading.Thread(
                        target=_warm, args=(waves[idx + 1],), daemon=True)
                    _ahead[0].start()

            # ── the frames: (day × camera) units, several at a time ───────────
            # The archiver half above goes one day after another, because a warm
            # wave has to be in the cache before its days are worked through. The
            # frame half has no such order — every unit is its own folder walk and
            # spends its time waiting on the share. Doing them strictly one at a
            # time is what made an image run minutes long: one slow camera held up
            # every day queued behind it.
            _frame_pool = (ThreadPoolExecutor(
                max_workers=min(FRAME_UNIT_WORKERS, max(1, len(days) * n_cams)),
                thread_name_prefix="sf-frame") if want_images else None)
            _frame_jobs: list = []
            _hf_memo: dict = {}
            _hf_lock = threading.Lock()

            def _day_folders(day, dt_obj):
                """(day folder, hour folder) of a day, resolved once for all its
                cameras: the hour folder costs up to five probes of the share and
                every camera of that day would otherwise repeat them."""
                with _hf_lock:
                    got = _hf_memo.get(day)
                    if got is not None:
                        return got
                    # One prober per day; the day's other cameras wait for its
                    # answer instead of repeating the same five share probes.
                    day_lock = _hf_memo.setdefault(("lock", day), threading.Lock())
                with day_lock:
                    with _hf_lock:
                        got = _hf_memo.get(day)
                    if got is not None:
                        return got
                    day_dir = _day_image_folder(day, images_root)
                    hour_folder = None
                    if dt_obj is not None and day_dir is not None:
                        hour_utc = _folder_hour_from_prague(dt_obj.hour, day)
                        hour_folder = _find_hour_folder(day, hour_utc,
                                                        images_root=images_root)
                    got = (day_dir, hour_folder)
                    with _hf_lock:
                        _hf_memo[day] = got
                    return got

            _judges: dict = {}
            _judges_lock = threading.Lock()
            # Taken when the search started (_start_search), not read live.
            _tp_on = bool(getattr(self, "_tp_check_on", True))

            def _judge_for(day, cam):
                """The camera's TotalPower judge for this run — ONE object per
                (day, camera), so the read started ahead (_TP_PREFETCH_POOL) is
                the one the frame walk uses, today's included (frame_judge keeps
                only past days)."""
                with _judges_lock:
                    j = _judges.get((day, cam))
                    if j is None:
                        # The background is the TotalPower at the camera's first
                        # frame of the day (22.12.2026), found by name on the share.
                        def _first(_day=day, _cam=cam):
                            return first_frame_of_day_ns(
                                _cam, _day, self._scan_cache, _hour_dir_utc)
                        # "Check the beam with TotalPower" off: the size and the
                        # pixels decide, the archiver is not asked (21.12.2026).
                        j = _judges[(day, cam)] = (cpva.frame_judge(
                            cam, day.strftime("%Y-%m-%d"),
                            span_ns=tw_by_day.get(day), timeout=CPVA_HTTP_TIMEOUT,
                            first_frame=_first)
                            if _tp_on else cpva.NoFrameJudge())
                    return j

            def _hour_dir_utc(h: datetime) -> Path:
                """The folder of one UTC hour on the image share."""
                root = images_root if images_root is not None else IMAGES_ROOT
                return (_images_root_for_year(root, h.year) / str(h.year)
                        / str(h.month) / str(h.day) / str(h.hour))

            _rank_memo: dict = {}
            _rank_lock = threading.Lock()

            def _plain_ranked(base: dict) -> list:
                with _rank_lock:
                    got = _rank_memo.get(id(base))
                    if got is None or got[0] is not base:
                        got = (base, _ranked_candidates(base))
                        _rank_memo[id(base)] = got
                    return got[1]

            def _frame_unit(day, base: dict, dt_obj, best_ns, cam, ci: int) -> None:
                """One (day, camera): that camera's frame of the matched shot, and
                the row for it. Runs on the frame pool — SMB probing stays off the
                UI thread and nothing here touches the tab."""
                _tu0 = time.perf_counter()
                try:
                    if _stop.is_set():
                        # Stopped before this hunt began: no row is sent, so the
                        # row this day already has (if any) stays as it was.
                        return
                    _emit_stage(
                        f"looking for the frame · {day} · "
                        f"{_clean_cam_for_filename(cam) if cam else 'no camera'}"
                        + (f" ({ci + 1}/{n_cams})" if n_cams > 1 else ""))
                    day_dir, hour_folder = _day_folders(day, dt_obj)
                    folder_path = None
                    img_path = None
                    shot_row = base.get("best_row") or {}
                    pick = None
                    tp_dropped = 0
                    if not cam:
                        img_problem = "no camera selected"
                    elif day_dir is None:
                        img_problem = "no images archived for this day"
                    else:
                        def _find(row, _cam=cam):
                            # Through the tab's shared folder cache: twenty cameras
                            # of one shot then cost ONE reading of the hour folder
                            # instead of twenty, and the same answer.
                            r_dt, r_ns = row.get("_dt"), row.get("_ns")
                            p, cam_folder = _find_image_in_day(
                                day, _cam, r_dt, r_ns, {},
                                images_root=images_root, day_dir=day_dir,
                                scan_cache=self._scan_cache)
                            if cam_folder is None:
                                # Nothing of this camera in the shot's hour or its
                                # neighbours — the day HAS pictures, this moment not.
                                return None, None, (
                                    "nothing was recorded at this time of day"
                                    if hour_folder is None
                                    else "this camera was not recording then")
                            return p, cam_folder, _image_problem(
                                p, size=self._scan_cache.known_size(p))

                        # Is there anything ON the frame? The camera's own
                        # TotalPower at the frame's moment says; a camera whose
                        # TotalPower cannot tell has its pixels looked at. An empty
                        # frame sends the walk on to the next shot in the band
                        # (user, 16.11.2026).
                        # Shared per (camera, past day, window): a repeated search, or
                        # the Image Finder, does not read the same TotalPower again.
                        judge = _judge_for(day, cam)

                        def _px_empty(p):
                            arr_f, _info, _mode, fs = self._decoded_frame(p)
                            return cpva.frame_looks_empty(arr_f, fs)

                        # The file size: every frame of the day judged and the
                        # biggest frames — the most beam — tried first (user,
                        # 16.11.2026). Only when TotalPower cannot tell: the size
                        # needs EVERY hour folder of the window listed for this
                        # camera, which over the share is what made a search slow
                        # (10.12.2026) — and TotalPower, when it can tell, wins.
                        sizes = None
                        if not judge.can_tell():
                            try:
                                sizes = _day_size_judge(cam, day_dir,
                                                        tw_by_day.get(day),
                                                        self._scan_cache)
                            except Exception:
                                sizes = None
                        if sizes is not None and sizes.can_tell:
                            ranked = _ranked_candidates(
                                base, size_of=lambda r: sizes.size_at(r.get("_ns")))
                            n_band = len(ranked)
                            # Frames the size calls empty are dropped before the
                            # walk: thousands of them would only use up its budget.
                            lit = [r for r in ranked
                                   if sizes.is_empty_size(sizes.size_at(r.get("_ns")))
                                   is not True]
                            _emit_log(
                                f"{day} {cam}: file size — empty ≈ "
                                f"{sizes.empty_size / 1024:.1f} kB, beam from "
                                f"{sizes.lit_from / 1024:.1f} kB; "
                                f"{n_band - len(lit)} of {n_band} shots in range "
                                f"have an empty frame")
                        else:
                            # The same list for every camera of the day: worked out
                            # once, not once per camera over thousands of rows.
                            ranked = _plain_ranked(base)
                            lit = ranked
                        # TotalPower is judged inside the walk, one shot at a time:
                        # a reading is one archiver request now (22.12.2026), and
                        # judging every shot of the band up front would be
                        # thousands of them. The walk stops at the first lit frame.
                        tp_dropped = 0
                        if judge.can_tell():
                            _emit_log(
                                f"{day} {cam}: TotalPower background "
                                f"{judge.background:.4g} at the day's first image, "
                                f"beam above {judge.empty_level:.4g}")
                        elif _tp_on:
                            _emit_log(f"{day} {cam}: TotalPower cannot tell — "
                                      f"{judge.why or 'no reason given'}")
                        if ranked and not lit and tp_dropped:
                            shot_row = ranked[0]
                            img_path, folder_path = None, None
                            n_empty = len(ranked)
                            img_problem = (
                                "image is empty (TotalPower at background) · "
                                f"all {len(ranked)} shots in range")
                            pick = None
                        elif ranked and not lit:
                            shot_row = ranked[0]
                            img_path, folder_path = None, None
                            n_empty = len(ranked)
                            img_problem = (
                                "image is empty (file size at the empty level) · "
                                f"no frame of the {len(ranked)} shots in range is "
                                "bigger than the empty ones")
                            pick = None
                        else:
                            pick = _pick_lit_frame(
                                lit, _find,
                                lambda row: judge.is_empty(row.get("_ns")),
                                _px_empty,
                                sz_empty=(sizes.is_empty_path
                                          if sizes is not None else None))
                    if pick is not None:
                        shot_row, img_path, folder_path, img_problem, n_empty = pick
                        if img_problem is not None and tp_dropped:
                            # Nothing usable: the row stays the day's best shot, as
                            # before the TotalPower pre-filter, and says why.
                            shot_row = base.get("best_row") or shot_row
                            img_problem += (f" · {tp_dropped} more shots had "
                                            "TotalPower at background")
                        if n_empty and img_problem is None:
                            _emit_log(
                                f"{day} {cam}: {n_empty} closer shot(s) had an empty "
                                f"image — using the shot at "
                                f"{shot_row['_dt'].strftime('%H:%M:%S')}")
                        if img_problem is not None:
                            img_path = None
                    if folder_path is None:
                        folder_path = hour_folder
                    if img_problem is not None:
                        _emit_log(f"{day} {cam or '(no camera)'}: {img_problem} "
                                  f"({dt_obj.strftime('%H:%M:%S') if dt_obj else '?'})")
                    out = dict(base)
                    if shot_row is not base.get("best_row") and shot_row:
                        # This camera's row is ANOTHER shot of the band: its time,
                        # its values. The day's own answer is kept apart for Load
                        # images, which must not inherit one camera's choice.
                        out.update(_shot_fields(base, shot_row, per_col_lookup=(
                            lambda cc, ns, _b=base: _lookup_col_value(
                                _b.get("per_col") or {}, _b.get("col_meta") or {},
                                cc, ns, tol_s=EXTRA_COL_MATCH_TOL_S))))
                        out["day_base"] = base
                    out.update({
                        "cam":         cam,
                        "hour_folder": hour_folder,
                        "folder_path": folder_path,
                        "img_path":    img_path,
                        # A shot without a picture is still a result worth showing
                        # (the values are real), it just cannot be sent on.
                        "status":      "ok" if img_problem is None else "no_image",
                        "reason":      img_problem or "",
                    })
                    self._sig.result.emit(out)
                except Exception as exc:
                    # One camera's folder walk throwing costs that row, not the run —
                    # and the row says so instead of never arriving.
                    out = dict(base)
                    out.update({"cam": cam, "hour_folder": None,
                                "folder_path": None, "img_path": None,
                                "status": "no_image",
                                "reason": f"frame search failed: "
                                          f"{type(exc).__name__}"})
                    self._sig.result.emit(out)
                    _emit_log(f"{day} {cam or '(no camera)'}: frame search failed — "
                              f"{type(exc).__name__}: {exc}")
                finally:
                    _tu = time.perf_counter() - _tu0
                    cpva.search_clock_note("finding the frames (per day × camera)", _tu)
                    cpva.search_clock_item(
                        _tu, f"{day} {_clean_cam_for_filename(cam) if cam else '-'}")
                    _prog.cam_done(day)
                    _eta.step("fr")

            _stopped_at = None
            for i, day in enumerate(days):
                if _stop.is_set():
                    # Stop: what has already arrived stays in the table; the days
                    # not reached keep whatever row they had before this run.
                    _stopped_at = i
                    _emit_log(f"Stopped — {i} of {len(days)} day(s) done.")
                    break
                if i % _wave_len == 0:
                    _next_wave_ready(i // _wave_len)
                if not want_images:
                    # A data run's second phase starts here, with the first day's
                    # own work — not at the end of it, which would make that day free.
                    _eta.start("fr")
                try:
                    payload = payload_by_day.get(day) if reuse else None
                    if payload is not None:
                        # Load images straight after Load data: every number of this
                        # day is already here, so the archiver is not asked anything.
                        best         = payload.get("best_row") or {}
                        rows_in_tol  = payload.get("rows_in_tol") or []
                        per_col      = payload.get("per_col") or {}
                        col_meta     = payload.get("col_meta") or {}
                        display_vals = payload.get("display_vals") or {}
                        day_col      = payload.get("col") or search_cols[0]
                        actual_best  = payload.get("actual")
                        diff_best    = payload.get("diff")
                        target_csv   = payload.get("target_csv", 0.0)
                        dt_obj       = best.get("_dt")
                        best_ns      = best.get("_ns")
                        _prog.pv_done(day)
                    else:
                        _emit_log(f"{day}: querying API+CSV for cols={all_cols}")
                        _emit_stage(f"reading PV data · {day}")

                        def _col_done(_n, _tot, _d=day):
                            # A day the warm-up did not cover (or could not finish) is
                            # read here, one PV at a time — the bar follows that too.
                            _prog.pv_step(_d, 1.0 / max(1, _tot))
                            _emit_stage(f"reading PV data · {_d} · {_n}/{_tot} PV(s)")

                        _tl0 = time.perf_counter()
                        rows, per_col, col_meta = _load_api_for_day(
                            day, all_cols, log=_emit_log, csv_root=csv_root,
                            on_col_done=_col_done, span_ns=tw_by_day.get(day))
                        cpva.search_clock_note("PV data of a day (incl. waiting "
                                               "for the read-ahead)",
                                               time.perf_counter() - _tl0)
                        _prog.pv_done(day)
                        if not rows:
                            st = col_meta.get(search_cols[0], {}).get("status")
                            failed, detail = _pv_status_detail(col_meta)
                            if st == "error":
                                why = ("archiver did not answer for this day ("
                                       + ", ".join(failed) + ")")
                            elif failed:
                                why = ("no samples archived; archiver did not answer "
                                       "for " + ", ".join(failed))
                            else:
                                why = "no samples archived for this PV"
                            _emit_log(f"{day}: no data (API + CSV) — {why}")
                            _fail_days(day, why, detail)
                            _prog.day_done(day)
                            continue

                        # Clip the candidate shots to THIS DAY's picked window. per_col
                        # is left whole on purpose: it only serves value look-ups around
                        # a shot, and a PV sampled just outside the window still
                        # describes a shot inside it.
                        d_start_ns, d_end_ns = tw_by_day.get(
                            day, (rows[0].get("_ns", 0), rows[-1].get("_ns", 0) + 1))
                        n_all = len(rows)
                        rows = [r for r in rows
                                if d_start_ns <= r.get("_ns", 0) < d_end_ns]
                        if not rows:
                            why = "no samples inside the chosen hours"
                            _emit_log(f"{day}: {n_all} samples, none in the time window")
                            _fail_days(day, why,
                                       f"{n_all} sample(s) that day, none between "
                                       f"{_ns_to_prague(d_start_ns):%H:%M} and "
                                       f"{_ns_to_prague(d_end_ns):%H:%M}")
                            _prog.day_done(day)
                            continue

                        self._sig.log_msg.emit(
                            f"{day}: {len(rows)} samples"
                            + (f" (of {n_all}, rest outside the time window)"
                               if len(rows) != n_all else ""))

                        primary_crit = criteria_csv[0]
                        day_col      = primary_crit["col"]
                        target_csv   = primary_crit["target_csv"]
                        day_lo_csv   = primary_crit["lo_csv"]
                        day_hi_csv   = primary_crit["hi_csv"]

                        # Rows in tolerance: primary col within tol, AND all other
                        # criteria match. Values go through _quantize_col first — the
                        # same snap the displayed value and Δ use, or a row could be
                        # excluded here on a number the table never shows.
                        rows_in_tol = []
                        for row in rows:
                            raw_primary = row.get(day_col, "")
                            try:
                                v_primary = _quantize_col(day_col, float(raw_primary))
                            except Exception:
                                continue
                            if not _in_band(v_primary, day_lo_csv, day_hi_csv):
                                continue
                            # Check all secondary criteria using per-col closest-timestamp lookup
                            ok = True
                            row_ns = row.get("_ns", 0)
                            for sec in criteria_csv[1:]:
                                sec_col     = sec["col"]
                                # Try the merged row first
                                raw_sec = row.get(sec_col, "")
                                if not raw_sec:
                                    # Fallback: per-col closest-timestamp (same window
                                    # the display uses — a shot must never qualify on
                                    # one value and show a different one)
                                    raw_sec, _sec_state = _lookup_col_value(
                                        per_col, col_meta, sec_col, row_ns,
                                        tol_s=EXTRA_COL_MATCH_TOL_S)
                                try:
                                    v_sec = _quantize_col(sec_col, float(raw_sec))
                                except Exception:
                                    ok = False
                                    break
                                if not _in_band(v_sec, sec["lo_csv"], sec["hi_csv"]):
                                    ok = False
                                    break
                            if ok:
                                rows_in_tol.append(row)

                        if not rows_in_tol:
                            # No rows match all criteria — find closest to primary target
                            best = _find_best_match(rows, day_col, target_csv)
                        else:
                            # Best = row with minimum sum of normalized distances across all criteria
                            def _norm_dist(row, _crit_csv=criteria_csv, _pc=per_col,
                                           _cm=col_meta):
                                total = 0.0
                                rn = row.get("_ns", 0)
                                for crit in _crit_csv:
                                    cc = crit["col"]; ct = crit["target_csv"]
                                    raw = row.get(cc, "")
                                    if not raw:
                                        raw, _st = _lookup_col_value(
                                            _pc, _cm, cc, rn,
                                            tol_s=EXTRA_COL_MATCH_TOL_S)
                                    try:
                                        v = _quantize_col(cc, float(raw))
                                        total += abs(v - ct) / max(abs(ct), 1e-9)
                                    except Exception:
                                        total += 1e6
                                return total
                            best = min(rows_in_tol, key=_norm_dist)

                        if best is None:
                            why = f"'{_short.get(day_col, day_col)}' has no numeric values here"
                            self._sig.log_msg.emit(f"{day}: {why}")
                            _fail_days(day, why)
                            _prog.day_done(day)
                            continue

                        raw_best = best.get(day_col, "")
                        try:
                            actual_best = _quantize_col(day_col, float(raw_best))
                        except Exception:
                            actual_best = None

                        diff_best = (abs(actual_best - target_csv)
                                     if actual_best is not None else None)
                        dt_obj = best.get("_dt")

                        # Display values for every searched + also-show PV at the best
                        # shot — resolved HERE so the UI thread never hits the network
                        # and the table shows exactly what the search matched on. The
                        # PVs do not depend on the camera, so this is done once for all.
                        best_ns = best.get("_ns")
                        display_vals: dict = {}
                        if best_ns is not None:
                            for cc in dict.fromkeys(search_cols + extra_cols):
                                raw_cc = best.get(cc, "")
                                if raw_cc:
                                    display_vals[cc] = (raw_cc, "ok")
                                else:
                                    display_vals[cc] = _lookup_col_value(
                                        per_col, col_meta, cc, best_ns,
                                        tol_s=EXTRA_COL_MATCH_TOL_S, log=_emit_log)

                        self._sig.log_msg.emit(
                            f"{day}: best={_format_value(day_col, raw_best)} "
                            f"in_tol={len(rows_in_tol)}")

                    # Everything about this day that does not depend on the camera.
                    # Both halves below are built from it, so a row can never say
                    # one thing in a data run and another in an image run.
                    base = {
                        "day":          day,
                        "best_row":     best,
                        "rows_in_tol":  rows_in_tol,
                        "col":          day_col,
                        "actual":       actual_best,
                        "diff":         diff_best,
                        "target_csv":   target_csv,
                        "extra_cols":   extra_cols,
                        "search_cols":  search_cols,
                        "per_col":      per_col,
                        "col_meta":     col_meta,
                        "criteria_csv": criteria_csv,
                        "display_vals": display_vals,
                    }

                    # The half the numbers do not need: the picture. Load data stops
                    # here — the row is complete and honest without it, and the share
                    # is never touched, which is the whole point of the button.
                    if not want_images:
                        for _cam in cams:
                            out = dict(base)
                            out.update({"hour_folder": None, "folder_path": None,
                                        "img_path": None, "cam": _cam,
                                        "status": "data", "reason": ""})
                            self._sig.result.emit(out)
                        _prog.cam_done(day)
                        _eta.step("fr")
                        continue

                    # A day where NOTHING fell inside the tolerance has no shot worth a
                    # picture. The row still names the closest shot, but that shot was
                    # not asked for — and looking for its frame is the slowest thing
                    # this tab does: a moment nothing was recorded near never hits the
                    # early exit in _find_image_in_day, so it walks all five hour
                    # folders of every camera instead of stopping at the first. Those
                    # were the rows the operator watched crawl while the table already
                    # said "nothing in range".
                    if not rows_in_tol:
                        for _cam in cams:
                            out = dict(base)
                            out.update({"hour_folder": None, "folder_path": None,
                                        "img_path": None, "cam": _cam,
                                        "status": "skipped", "reason": ""})
                            self._sig.result.emit(out)
                            # One step PER CAMERA: in an image run the tracker was
                            # built with n_cams steps a day, so stepping once would
                            # leave the bar short of the end by the cameras skipped.
                            _prog.cam_done(day)
                            _eta.step("fr")
                        continue

                    # The frames of this day are handed to the pool and the loop moves
                    # on to the next day's numbers: the share walk of one day now
                    # overlaps the archiver read of the next, and the cameras of a day
                    # are looked for side by side instead of one after another.
                    _eta.start("fr")
                    for _cam in cams:
                        if _cam and _tp_on:
                            # The camera's TotalPower levels are read NOW, beside
                            # the frame walk queue, not when a frame worker first
                            # asks — one small thinned request (21.12.2026).
                            _j = _judge_for(day, _cam)
                            _TP_PREFETCH_POOL.submit(
                                lambda _j=_j: None if _stop.is_set() else _j.prefetch())
                    for _ci, _cam in enumerate(cams):
                        _frame_jobs.append(_frame_pool.submit(
                            _frame_unit, day, base, dt_obj, best_ns, _cam, _ci))

                except Exception as e:
                    self._sig.log_msg.emit(f"{day}: error — {e}")
                    _fail_days(day, f"search failed: {type(e).__name__}: {e}")
                    _prog.day_done(day)

            # Nothing may be reported finished while a frame is still being looked
            # for: the bar, the count and the buttons all read the table.
            if _frame_pool is not None:
                for _job in _frame_jobs:
                    if _stop.is_set() and _job.cancel():
                        continue          # not started yet: dropped
                    try:
                        _job.result()
                    except BaseException as exc:      # noqa: BLE001 — reported
                        _emit_log(f"frame job failed: {type(exc).__name__}: {exc}")
                _frame_pool.shutdown(wait=True)

            # What this run measured, so the next one can say how long it will take
            # from its first second instead of its third day. Handed to the main
            # thread with the done signal — a worker never writes the tab's state.
            _pv_rate, _fr_rate = _eta.rates()
            if _ahead[0] is not None:
                _ahead[0].join()          # never leave a read running behind us
            _emit_eta(-1.0)
            _sig.done.emit({
                "stopped": _stop.is_set(),
                "stopped_at": _stopped_at,
                "eta_pv": _pv_rate or 0.0,
                "eta_frame": _fr_rate or 0.0,
                "seed_name": _seed_name,
                "disk_days": _disk_days,
                "run_key": run_key,
            })

        threading.Thread(target=worker, daemon=True).start()

    def _tab_for(self, cam) -> "tuple[QTableWidget, list]":
        """(table, results) of the tab a result belongs to.

        Keyed by the camera the search ran with — never by which tab is in front, which
        can be any of them while a multi-camera search is still filling them in."""
        if cam not in self._cam_tables:
            # A result for a camera no tab was built for should not exist; land it in
            # the first tab rather than dropping it on the floor.
            cam = self._cam_order[0] if self._cam_order else None
        return self._cam_tables[cam], self._cam_results[cam]

    def _row_slot(self, table: QTableWidget, results: list, day: date, dr) -> int:
        """The row this day already has in that tab, or a new one in date order.

        One row per day per camera, always — so a day that comes round a second
        time (Load images filling in the pictures of rows Load data put there)
        lands in the row it already owns. Appending instead would have doubled
        every row, and emptying the table first is what made the list vanish.

        A new day goes in at its date, not at the end: the frames of the days are
        looked for side by side, so they arrive in whatever order the share
        answers (user, 16.11.2026: "why are the days not sorted by date?"). The
        row index stays the index into `results`."""
        for i, old in enumerate(results):
            if old.day == day:
                results[i] = dr
                return i
        r = len(results)
        for i, old in enumerate(results):
            if old.day > day:
                r = i
                break
        results.insert(r, dr)
        table.insertRow(r)
        return r

    @staticmethod
    def _img_cell(status: str, reason: str) -> "tuple[str, QColor, str]":
        """(mark, ink, tooltip) for the Image column of a row with that status."""
        if status == "ok":
            return (IMG_MARK_FOUND, QColor("#155724"),
                    "The frame of this shot is on the share")
        if status == "no_image":
            return (IMG_MARK_MISSING, QColor("#a11"),
                    reason or "Looked for, no frame found")
        if status == "skipped":
            return (IMG_MARK_NOT_TRIED, QColor("#856404"),
                    "No shot fell inside the band on this day, so no frame "
                    "was looked for.\nWiden the band to search this day.")
        return (IMG_MARK_NOT_TRIED, QColor("#555555"),
                "Not looked for yet — press Load images")

    def _add_failed_row(self, result: dict, day: date, col: str, reason: str):
        """A red row for a day that yielded nothing searchable.

        Every day of the range gets a row in every camera's tab, always. Emitting
        nothing is what turned a search over one busy day (the archiver refuses a whole
        day above ~110k samples) into an empty table with no explanation anywhere but
        the Log box."""
        criteria = result.get("criteria_csv") or []
        pv_str = "\n".join(self._col_short(c["col"]) for c in criteria) \
            or self._col_short(col)
        table, results = self._tab_for(result.get("cam"))
        dr = _DayResult(
            day=day, best_row=None, col=col, actual=None, diff=None,
            target_csv=0.0, hour_folder=None,
            search_cols=result.get("search_cols"),
            extra_cols=result.get("extra_cols"),
            criteria_csv=criteria, cam=result.get("cam"),
            status="no_data", reason=reason)
        # Taken like any other result: within a tab the table row index IS the index
        # into its result list, and every consumer of that list skips non-"ok" entries.
        r = self._row_slot(table, results, day, dr)
        row_bg = QColor("#f8d7da")
        # Why the day has no row of numbers, said where the eye is: the Status cell
        # carries the reason, and hovering ANY cell of the row shows it with what the
        # archiver answered for each PV.
        detail = str(result.get("detail") or "").strip()
        why_tip = f"No data for {day:%Y-%m-%d}: {reason}" + (
            f"\n\n{detail}" if detail else "")
        for c, text in enumerate([day.strftime("%Y-%m-%d"), IMG_MARK_NOT_TRIED,
                                  "—", pv_str, "—", "—", "✕ " + reason, ""]):
            item = QTableWidgetItem(text)
            item.setBackground(row_bg)
            # Light red ground → the house's dark ink, spelled out.
            item.setForeground(QColor("#16202c"))
            item.setToolTip(why_tip)
            if c == RES_COL_STATUS:
                item.setForeground(QColor("#a11"))
                item.setToolTip(why_tip)
            if c == RES_COL_IMG:
                item.setForeground(QColor("#555555"))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setToolTip("Nothing was found for this day, so no frame "
                                "was looked for\n\n" + why_tip)
            table.setItem(r, c, item)
        n_lines = max(pv_str.count("\n") + 1, 1)
        if n_lines > 1:
            table.setRowHeight(r, 18 * n_lines + 8)
        self._maybe_restore_focus_row(result.get("cam"), day)
        if self._pins:
            self._mark_pinned_rows()

    def _remember_day_payload(self, result: dict) -> None:
        """Keep the camera-independent half of one day's answer.

        This is what Load images lives on: the samples, the matched shot and the
        values at it are the same whichever camera the picture comes from, so the
        archiver never has to be asked twice. Nothing is copied — these are the
        very objects the row's _DayResult holds — and the whole store is replaced
        at the start of each run, so it can only ever hold one search.

        A camera whose best shot had an empty image carries another shot; the
        day's own answer then travels as `day_base`, and that is what is kept."""
        result = result.get("day_base") or result
        day = result.get("day")
        if day is None or day in self._pv_payload:
            return                    # one per day; the cameras all say the same
        if result.get("status") == "no_data":
            # A day the archiver could not answer is not an answer to keep. Left
            # out, Load images reads it again instead of repeating the failure.
            return
        self._pv_payload[day] = {
            k: result.get(k) for k in (
                "best_row", "rows_in_tol", "col", "actual", "diff", "target_csv",
                "per_col", "col_meta", "criteria_csv", "search_cols",
                "extra_cols", "display_vals", "status", "reason")}

    def _on_day_result(self, result):
        if result is None:
            return

        day: date         = result["day"]
        status: str       = result.get("status", "ok")
        best_row: dict    = result.get("best_row") or {}
        rows_in_tol: list = result.get("rows_in_tol") or []
        col: str          = result.get("col") or (result.get("search_cols") or [""])[0]
        hour_folder       = result.get("hour_folder")
        cam               = result.get("cam")
        dt_obj: datetime = best_row.get("_dt")
        self._remember_day_payload(result)
        if status == "no_data" or dt_obj is None:
            self._add_failed_row(result, day, col,
                                 result.get("reason") or "nothing found for this day")
            return

        per_col = result.get("per_col", {})
        dr = _DayResult(
            day=day, best_row=best_row, col=col,
            actual=result["actual"], diff=result["diff"],
            target_csv=result["target_csv"], hour_folder=hour_folder,
            rows_in_tol=rows_in_tol, per_col=per_col,
            search_cols=result.get("search_cols"),
            extra_cols=result.get("extra_cols"),
            criteria_csv=result.get("criteria_csv"),
            cam=cam,
            col_meta=result.get("col_meta"),
            img_path=result.get("img_path"),
            status=status, reason=result.get("reason", ""))
        table, results = self._tab_for(cam)
        # What "N found" on the bar counts: a picture in an image run, a day with a
        # match in a data run — where there are no pictures to count.
        if status == "ok" or (status == "data" and cam == self._cam_order[0]):
            self._prog_hits = getattr(self, "_prog_hits", 0) + 1

        # Folder + matched image were resolved in the worker (SMB off UI thread)
        folder_path = result.get("folder_path")
        img_path    = result.get("img_path")
        folder_str  = (str(folder_path) if folder_path
                       else ("—" if status in ("data", "skipped") else "Not found"))

        prague_str = dt_obj.strftime("%H:%M:%S.%f")[:-3]
        best_ns    = best_row.get("_ns")

        criteria_csv_res = result.get("criteria_csv", [])
        if not criteria_csv_res:
            criteria_csv_res = [{"col": col, "target_csv": result["target_csv"],
                                 "lo_csv": None, "hi_csv": None}]

        display_vals = result.get("display_vals", {})

        def _val_at(cc):
            """(raw, state) at the best shot — precomputed in the worker."""
            hit = display_vals.get(cc)
            if hit is not None:
                return hit
            raw = best_row.get(cc, "")
            return (raw, "ok") if raw else ("", "not_found")

        def _diff_ui(cc, target_csv):
            """Return (diff_in_ui_units, formatted_str)."""
            raw, state = _val_at(cc)
            try:
                v = _quantize_col(cc, float(raw))
            except (ValueError, TypeError):
                return None, (cpva.PV_TEXT_ERROR if state == "error"
                              else cpva.PV_TEXT_NOT_FOUND)
            d = abs(v - target_csv)
            return _diff_ui_value(cc, d), _format_diff(cc, d)

        def _off_band(cc, crit) -> bool:
            """The best shot's value lies outside this PV's searched band."""
            raw, _state = _val_at(cc)
            try:
                v = _quantize_col(cc, float(raw))
            except (ValueError, TypeError):
                return False
            if "lo_csv" in crit:
                return not _in_band(v, crit["lo_csv"], crit["hi_csv"])
            return (_diff_ui_value(cc, abs(v - crit["target_csv"]))
                    > crit.get("tol_ui", 0.0))

        # PV / Δ columns keep one line per search PV; the Value cell is a single
        # combined line with EVERY searched PV (+ also-show extras).
        pv_lines, val_parts, diff_lines, off_pvs = [], [], [], []
        pv_tips = []
        for crit in criteria_csv_res:
            cc = crit["col"]
            short = self._col_short(cc)
            pv_lines.append(short)
            # The cell has room for the short name only — the channel it was read
            # from goes in the tooltip.
            pv_tips.append(f"{short} — {self._col_channel(cc)}")
            raw_cc, state_cc = _val_at(cc)
            val_parts.append(f"{short}: {_format_value_state(cc, raw_cc, state_cc)}")
            dval, dstr = _diff_ui(cc, crit["target_csv"])
            diff_lines.append(f"{short}: {dstr}")
            if dval is not None and _off_band(cc, crit):
                off_pvs.append(f"{short} off {dstr}")

        # 'Also show' PVs appended to the Value cell
        extra_cols = result.get("extra_cols", [])
        for ec in extra_cols:
            raw_ec, state_ec = _val_at(ec)
            val_parts.append(f"{self._col_short(ec)}: {_format_value_state(ec, raw_ec, state_ec)}")

        pv_str   = "\n".join(pv_lines)
        val_str  = " | ".join(val_parts)
        diff_str = "\n".join(diff_lines)

        n_tol = len(rows_in_tol)
        if status == "skipped":
            # Nothing was in range, so no picture was looked for. Yellow, like every
            # other "nothing in range" row — it is a finding, not a failure, and the
            # row says plainly that the share was never walked for it.
            status_str = "⚠ nothing in range · closest shot"
            if off_pvs:
                status_str += " · " + "; ".join(off_pvs)
            status_str += " · image not searched"
            status_color = QColor("#856404")
            row_bg       = QColor("#fff3cd")
        elif status == "data":
            # Load data: nothing failed, so nothing here is red. The row says what
            # was found and that the picture has simply not been asked for.
            # n_tol == 0: the day answered, but no shot is inside the tolerance.
            # The row still shows the CLOSEST one — it must not be called a match
            # (a 0.02 J reading was labelled "✓ match" against a 20 J target).
            status_str   = ("⚠ nothing in range · closest shot" if n_tol == 0 else
                            f"✓ {n_tol} values in range" if n_tol > 1 else "✓ match")
            if off_pvs:
                status_str += " · " + "; ".join(off_pvs)
            status_str  += " · no image loaded"
            _green = (not off_pvs) and n_tol > 0
            status_color = QColor("#155724") if _green else QColor("#856404")
            row_bg       = QColor("#d4edda") if _green else QColor("#fff3cd")
        elif status == "no_image":
            # The numbers are real, the picture is not there — red, because the point of
            # this tab is the picture. Any PV-off note is kept, the row still explains
            # what was matched.
            status_str   = "✕ " + "; ".join(
                [result.get("reason") or "no image"] + off_pvs)
            status_color = QColor("#a11")
            row_bg       = QColor("#f8d7da")
        elif off_pvs:
            status_str   = "⚠ " + "; ".join(off_pvs)
            status_color = QColor("#856404")
            row_bg       = QColor("#fff3cd")
        elif n_tol > 1:
            # "values", not "shots": this counts the archived samples of the searched
            # PV that fall inside the band, and the archiver stores more than one
            # sample per shot. Calling them shots made a day of a wide-open band look
            # like tens of thousands of shots that never happened.
            status_str   = f"✓ {n_tol} values in range"
            status_color = QColor("#155724")
            row_bg       = QColor("#d4edda")
        else:
            status_str   = "✓ match"
            status_color = QColor("#155724")
            row_bg       = None

        r = self._row_slot(table, results, day, dr)
        img_mark, img_ink, img_tip = self._img_cell(status, result.get("reason", ""))
        cells = [
            day.strftime("%Y-%m-%d"),
            img_mark,
            prague_str,
            pv_str,
            val_str,
            diff_str,
            status_str,
            folder_str,
        ]
        # Which band the row was actually judged against — the panel's boxes may
        # already have been retyped, and a row that looks wrong is nearly always a
        # band that was wider than intended.
        band_tips = []
        for crit in criteria_csv_res:
            cc = crit["col"]
            unit = self._col_unit(cc)
            t_ui = crit.get("target_ui")
            if t_ui is None:
                t_ui = crit.get("target_csv", 0.0)
            band = crit.get("band_text") or (
                f"{t_ui:g} ± {crit.get('tol_ui', 0.0):g}"
                + (f" {unit}" if unit else ""))
            band_tips.append(
                f"{self._col_short(cc)}: {band}"
                + f"  ({self._col_channel(cc)})")
        band_tip = "Searched band:\n" + "\n".join(band_tips)

        for c, text in enumerate(cells):
            item = QTableWidgetItem(text)
            if row_bg:
                item.setBackground(row_bg)
            # PV / Value / Δ all name the same PVs — every one of them says which
            # archiver channel it read.
            if c in (RES_COL_PV, RES_COL_VALUE, RES_COL_DIFF) and pv_tips:
                item.setToolTip("\n".join(pv_tips))
            if c == RES_COL_STATUS:
                item.setForeground(status_color)
                item.setToolTip(band_tip)
            if c == RES_COL_IMG:
                # The ink is the mark's own, never the row's status colour: a green
                # row whose picture is missing must still show a red cross.
                item.setForeground(img_ink)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setToolTip(img_tip)
            if c == RES_COL_FOLDER:
                if folder_path is not None:
                    item.setData(Qt.ItemDataRole.UserRole, str(folder_path))
                    if img_path is not None:
                        item.setData(Qt.ItemDataRole.UserRole + 1, str(img_path))
                        item.setToolTip("Click to open the folder with the image selected")
                    else:
                        item.setToolTip("Click to open this folder in Explorer "
                                        "(matched image not found)")
                    item.setForeground(QColor("#2d7dff"))
                elif status == "data":
                    # Not "not found" — not looked for. Grey, and it says so.
                    item.setForeground(QColor("#555555"))
                    item.setToolTip("The pictures were not read — press Load images")
                else:
                    item.setForeground(QColor("#cc0000"))
                    item.setToolTip("Image folder not found on the share")
            table.setItem(r, c, item)
        # Row height scales with the number of stacked lines
        n_lines = max(len(pv_lines), len(diff_lines), 1)
        if n_lines > 1:
            table.setRowHeight(r, 18 * n_lines + 8)
        self._maybe_restore_focus_row(cam, day)
        if self._pins:
            self._mark_pinned_rows()

    def _on_row_blank(self, day, cam):
        """The frame of that row turned out to be all zero — say so on the row.

        The search stopped decoding every frame it finds (megabytes a row off the
        share); the preview decodes one anyway, so a blank frame is found there and
        the row it belongs to is corrected here: the tick becomes a cross and the
        Status cell says why. The row then behaves exactly as it did when the search
        itself decoded the frame: it cannot be saved or sent to the Slider, and
        picking it again shows the placeholder instead of the blank frame."""
        table = self._cam_tables.get(cam)
        results = self._cam_results.get(cam)
        if table is None or results is None:
            return
        reason = "image is blank (all zero)"
        for i, dr in enumerate(results):
            if dr.day != day or dr.status != "ok":
                continue
            dr.status = "no_image"
            dr.reason = reason
            mark, ink, tip = self._img_cell("no_image", reason)
            it = table.item(i, RES_COL_IMG)
            if it is not None:
                it.setText(mark)
                it.setForeground(ink)
                it.setToolTip(tip)
            st = table.item(i, RES_COL_STATUS)
            if st is not None:
                st.setText("✕ " + reason)
                st.setForeground(QColor("#a11"))
            self._log(f"{day} {cam or '(no camera)'}: {reason}")
            self._sync_export_buttons()
            return

    def _on_table_cell_clicked(self, row: int, col: int):
        """Click the Folder cell: open Explorer with the matched image selected;
        fall back to opening the folder when the image is unknown."""
        if col != RES_COL_FOLDER:
            return
        item = self._table.item(row, col)
        if item is None:
            return
        folder = item.data(Qt.ItemDataRole.UserRole)
        img = item.data(Qt.ItemDataRole.UserRole + 1)
        if not folder and not img:
            self._log("EXPLORER: no folder resolved for this row")
            return
        try:
            if img:
                # /select, and the path must stay ONE argument (comma included)
                subprocess.Popen(f'explorer /select,"{img}"')
                self._log(f"EXPLORER: select {img}")
            else:
                subprocess.Popen(["explorer", str(folder)])
                self._log(f"EXPLORER: {folder} (image not resolved — opening folder)")
        except Exception as e:
            QMessageBox.critical(self, "Error",
                                 f"Could not open folder:\n{type(e).__name__}: {e}")

    def _on_table_double_clicked(self, index):
        """Double-click a day row — that day's shots open in a window of their own.

        The window carries the shot list and the day's PV curve, nothing else: the
        picked shot is drawn in the preview on the right of the main window, where the
        day row's own picture already appears."""
        r = index.row()
        if r < 0 or r >= len(self._day_results):
            return
        dr = self._day_results[r]
        if dr.status == "no_data":
            QMessageBox.information(self, "Nothing to show", f"{dr.day}: {dr.reason}.")
            return
        if not dr.rows_in_tol:
            QMessageBox.information(self, "Nothing in range",
                                    f"No values within the band for {dr.day}.")
            return
        self._show_day_panel(dr)

    def _on_search_done(self, info=None):
        info = info if isinstance(info, dict) else {}
        self._search_running = False
        self._set_busy(False)
        self._prog_release("search")
        stopped = bool(info.get("stopped"))
        clock = getattr(self, "_search_clock", None)
        self._search_clock = None
        if clock is not None:
            cpva.search_clock_stop(clock)
            n_ok_rows = sum(1 for dr in self._all_results() if dr.status == "ok")
            text = (clock.summary()
                    + f"\n  {n_ok_rows} row(s) with an image"
                    + (" — stopped" if stopped else ""))
            self._log(text)
            threading.Thread(target=cpva.append_search_log, args=(text,),
                             daemon=True).start()
        # What the run measured, so the next one can give a time from its first
        # second. Returned by the worker — it never writes these itself.
        if info.get("eta_pv"):
            self._eta_seed_pv = float(info["eta_pv"])
        if info.get("eta_frame") and info.get("seed_name") in ("_eta_seed_frame",
                                                               "_eta_seed_daywork"):
            setattr(self, info["seed_name"], float(info["eta_frame"]))
        # The numbers now on screen are the ones Load images may build on. After a
        # Stop too: the payload is kept per day, and a day missing from it is read
        # again by the next run rather than taken as empty.
        self._pv_run_key = self._pending_run_key
        self._store_pv_payload_on_disk(info)
        if stopped:
            self._log("Search stopped — the rows already found are kept.")
        # A day picked while the search ran may have been filled in since.
        self._update_shot_hist()
        # Counted over every camera tab, not just the visible one: a search that filled
        # three tabs must not report only the one in front.
        all_results = self._all_results()
        n = len(all_results)
        # Rows that produced a picture vs rows that are only a red explanation.
        # Reporting the row count alone would call a table full of failures a success.
        n_ok = sum(1 for dr in all_results if dr.status == "ok")
        n_cams = len(self._cam_order)
        bands = getattr(self, "_searched_bands", [])
        if not self._run_wants_images:
            # A data run has no pictures to count. What it found is days with a
            # shot in the band, and how many samples fell inside it.
            per_cam = [dr for dr in all_results
                       if dr.cam == (self._cam_order[0] if self._cam_order else None)]
            # "With a match" means a shot INSIDE the tolerance. A day that
            # answered but holds nothing that close is counted apart: calling it
            # a match while the count of values in range said 0 was a
            # contradiction the operator had to resolve by reading every row.
            answered = [dr for dr in per_cam if dr.status == "data"]
            n_days  = sum(1 for dr in answered if dr.rows_in_tol)
            n_vals  = sum(len(dr.rows_in_tol) for dr in answered)
            n_close = len(answered) - n_days
            n_none  = len(per_cam) - len(answered)
            self._result_lbl.setText(
                ("Stopped · " if stopped else "")
                + f"Data: {n_days} day(s) with a match, {n_vals} value(s) in range"
                + (f", {n_close} with nothing in range" if n_close else "")
                + (f", {n_none} without data" if n_none else "")
                + (f"   ·   {' , '.join(bands)}" if bands else ""))
            self._log(f"Load data done — {n_days} day(s) with a match, "
                      f"{n_vals} value(s) in range"
                      + (f", {n_close} day(s) with nothing in range" if n_close else ""))
            self._sync_export_buttons()
            return
        # Rows the search deliberately did not walk the share for are counted apart:
        # lumping them under "without" would read as a failed look-up on a day where
        # nothing was ever looked up.
        n_skip = sum(1 for dr in all_results if dr.status == "skipped")
        n_miss = n - n_ok - n_skip
        self._result_lbl.setText(
            ("Stopped · " if stopped else "")
            + f"Results: {n_ok} with an image"
            + (f", {n_miss} without" if n_miss else "")
            + (f", {n_skip} skipped (nothing in range)" if n_skip else "")
            + (f"  ({n_cams} cameras)" if n_cams > 1 else "")
            + (f"   ·   {' , '.join(bands)}" if bands else ""))
        self._log(f"Search done — {n} row(s), {n_ok} with an image"
                  + (f", {n_skip} skipped (nothing in range)" if n_skip else ""))
        # _set_busy(False) re-enables every control, so the export buttons must be
        # re-evaluated afterwards: they act on the tab in front, not on the whole search.
        self._sync_export_buttons()

    # ── ARCHIVER RESULTS ON DISK ──────────────────────────────────────────────

    def _store_pv_payload_on_disk(self, info: dict) -> bool:
        """Keep this run's archiver numbers on disk — only for a window entirely in
        the past (today's samples are still arriving), never after a Stop, and not
        when every day came from the disk already. Written on a worker thread."""
        if info.get("stopped") or not self._pv_disk.enabled:
            return False
        key = self._pv_run_key
        if key is None or not self._pv_payload or not _run_key_in_past(key):
            return False
        if int(info.get("disk_days", 0) or 0) >= len(self._pv_payload):
            return False
        snap = dict(self._pv_payload)          # the dict is replaced, never edited
        cache = self._pv_disk
        self._log(f"Archiver results of {len(snap)} day(s) kept on disk for the "
                  f"next search of the same window.")
        threading.Thread(target=cache.save, args=(key, snap), daemon=True,
                         name="sf-pv-disk").start()
        return True

    def _clear_pv_disk_cache(self) -> int:
        n = self._pv_disk.clear()
        self._log(f"Archiver cache cleared — {n} file(s) removed.")
        return n

    def _pv_disk_cache_text(self) -> str:
        mb = self._pv_disk.size_bytes() / (1024 * 1024)
        return f"Clear archiver cache ({mb:.0f} MB)" if mb >= 1 else \
            "Clear archiver cache"

    # ── COMPARE SHOTS ─────────────────────────────────────────────────────────

    @staticmethod
    def _pin_key(p: dict) -> tuple:
        return (p.get("cam"), p["dr"].day, p["row"].get("_ns"))

    def _pinnable_rows(self, rows) -> "list[int]":
        res = self._day_results
        return [r for r in rows if 0 <= r < len(res) and res[r].status != "no_data"
                and res[r].best_row.get("_ns") is not None]

    def _results_menu_hook(self, menu, _row: int) -> None:
        """The Shot Finder's own entries under Copy / Save as CSV."""
        rows = self._table.selected_row_indexes() if hasattr(
            self._table, "selected_row_indexes") else []
        pinnable = self._pinnable_rows(rows)
        keys = {self._pin_key(p) for p in self._pins}
        cam = self._current_cam_key()
        pinned_sel = [r for r in pinnable
                      if (self._day_results[r].cam or cam, self._day_results[r].day,
                          self._day_results[r].best_row.get("_ns")) in keys]
        menu.addSeparator()
        a_pin = menu.addAction("Pin for compare")
        a_pin.setEnabled(bool(pinnable) and len(pinned_sel) < len(pinnable))
        a_pin.triggered.connect(lambda: self._pin_rows(pinnable))
        a_unpin = menu.addAction("Unpin")
        a_unpin.setEnabled(bool(pinned_sel))
        a_unpin.triggered.connect(lambda: self._unpin_rows(pinned_sel))
        menu.addSeparator()
        a_clear = menu.addAction(self._pv_disk_cache_text())
        a_clear.setToolTip("Remove the archiver results kept on disk for past windows")
        a_clear.triggered.connect(self._clear_pv_disk_cache)

    def _pin_rows(self, rows) -> int:
        """Pin the best shot of these day rows (tab in front) for the Compare panel."""
        cam = self._current_cam_key()
        keys = {self._pin_key(p) for p in self._pins}
        n = 0
        for r in self._pinnable_rows(rows):
            dr = self._day_results[r]
            p = {"dr": dr, "row": dr.best_row, "cam": dr.cam or cam}
            if self._pin_key(p) in keys:
                continue
            self._pins.append(p)
            keys.add(self._pin_key(p))
            n += 1
        self._refresh_compare()
        return n

    def _unpin_rows(self, rows) -> None:
        cam = self._current_cam_key()
        drop = set()
        for r in rows:
            if 0 <= r < len(self._day_results):
                dr = self._day_results[r]
                drop.add((dr.cam or cam, dr.day, dr.best_row.get("_ns")))
        self._pins = [p for p in self._pins if self._pin_key(p) not in drop]
        self._refresh_compare()

    def _unpin_all(self) -> None:
        self._pins = []
        self._refresh_compare()

    @staticmethod
    def _pin_dot_icon():
        from PySide6.QtGui import QPainter, QIcon
        pm = QPixmap(12, 12)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QColor("#10243c"))
        p.setBrush(QColor("#2d7dff"))
        p.drawEllipse(1, 1, 9, 9)
        p.end()
        return QIcon(pm)

    def _mark_pinned_rows(self) -> None:
        """A blue dot in the Date cell of every pinned day row, in every camera tab."""
        keys = {self._pin_key(p) for p in self._pins}
        icon = None
        for cam, table in self._cam_tables.items():
            results = self._cam_results.get(cam) or []
            for r, dr in enumerate(results):
                it = table.item(r, RES_COL_DATE)
                if it is None:
                    continue
                on = (dr.cam or cam, dr.day, dr.best_row.get("_ns")) in keys
                if on:
                    icon = icon or self._pin_dot_icon()
                    it.setIcon(icon)
                    it.setToolTip("Pinned for Compare")
                elif not it.icon().isNull():
                    from PySide6.QtGui import QIcon
                    it.setIcon(QIcon())
                    it.setToolTip("")

    def _refresh_compare(self) -> None:
        """Rebuild the Compare panel from the pinned shots (hidden with none)."""
        box = getattr(self, "_cmp_box", None)
        if box is None:
            return
        pins = self._pins
        self._cmp_title.setText(f"Compare · {len(pins)} pinned shot"
                                f"{'s' if len(pins) != 1 else ''}")
        tbl = self._cmp_table
        tbl.setRowCount(0)
        headers, rows, _deltas = compare_table(pins, self._col_short)
        tbl.setColumnCount(len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        delta_cols = {i for i, h in enumerate(headers) if h.startswith("Δ ")}
        for line in rows:
            r = tbl.rowCount()
            tbl.insertRow(r)
            for c, text in enumerate(line):
                it = QTableWidgetItem(text)
                it.setForeground(QColor("#16202c"))
                if c in delta_cols:
                    # A light tint, so the dark ink stays readable.
                    it.setBackground(QColor("#eef3fa"))
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                        | Qt.AlignmentFlag.AlignVCenter)
                elif c > 0:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                        | Qt.AlignmentFlag.AlignVCenter)
                tbl.setItem(r, c, it)
        # Every column as wide as its widest text — the two-line shot headings
        # included — set here and kept: the table's own auto-fit would otherwise
        # stretch the last column over the free width afterwards.
        hdr = tbl.horizontalHeader()
        tbl._user_sized = set(range(tbl.columnCount()))
        for c in range(tbl.columnCount()):
            tbl._set_width(c, max(tbl.sizeHintForColumn(c),
                                  hdr.sectionSizeHint(c)) + 6)
        tbl.resizeRowsToContents()
        # As big as its content and no bigger: an empty white strip under or beside
        # three rows of numbers reads as rows that failed to arrive.
        fw = tbl.frameWidth() * 2
        head_h = tbl.horizontalHeader().sizeHint().height()
        h = fw + head_h + sum(tbl.rowHeight(r) for r in range(tbl.rowCount()))
        w = fw + sum(tbl.columnWidth(c) for c in range(tbl.columnCount()))
        if h > 190:                       # many PVs: scroll inside a capped box
            h = 190
            w += tbl.verticalScrollBar().sizeHint().width()
        room = max(200, self._results_tabs.width() - 16)
        if w > room:                      # many pinned shots: room for the side bar
            h += tbl.horizontalScrollBar().sizeHint().height()
        tbl.setFixedHeight(max(h, head_h + fw + 4))
        # Fixed, not a maximum: a left-aligned widget is laid out at its size hint.
        tbl.setFixedWidth(min(w + 2, room))
        self._btn_cmp_send.setEnabled(bool(pins) and self._slider_ref is not None
                                      and self._tab_widget is not None)
        box.setVisible(bool(pins))
        self._mark_pinned_rows()

    def _send_pins_to_slider(self) -> bool:
        if self._slider_ref is None or self._tab_widget is None:
            QMessageBox.information(self, "Image Slider",
                                    "Image Slider is not connected. Run via main.py.")
            return False
        plan = [(p["dr"], p["cam"], p["row"], None) for p in self._pins]
        return self._send_plan_to_slider(plan)

    # ── OPEN IN SLIDER ────────────────────────────────────────────────────────

    def _send_busy(self, title: str) -> bool:
        """Send to the Slider, Save images and ➤ Workshop share the bar under the
        send buttons, one job at a time. A second click while one runs says so."""
        if self._wk_find_busy or self._wk_find.busy():
            self._log(f"{title}: still busy with the last send or save — wait for it "
                      f"or press Stop.")
            QMessageBox.information(
                self, title, "Still busy with the last send or save.\n"
                             "Wait for it, or press Stop on the bar under the buttons.")
            return True
        return False

    def _new_send_temp_dir(self) -> Path:
        """A fresh folder for one send to the Slider — listed, so it is removed at
        exit (and only folders on that list are ever removed)."""
        d = tempfile.mkdtemp(prefix="SF_slider_")
        self._temp_dirs.append(d)
        return Path(d)

    def _drop_temp_dir(self, d) -> None:
        """Remove one of this tab's own send folders. Anything not on the list of
        folders it made is left alone."""
        d = str(d)
        if d not in self._temp_dirs:
            return
        try:
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
        self._temp_dirs.remove(d)
        if self._temp_dir == d:
            self._temp_dir = None

    def _send_plan_to_slider(self, plan: list, title: str = "Image Slider") -> bool:
        """Look up and copy the frames of `plan` on a worker, with progress and Stop
        on the bar under the send buttons; hand them to the Slider when done.

        plan: (day result, camera, shot row, known) — known is a path, "" for "no
        frame" or None for "not asked yet". Returns False when nothing was started."""
        if not plan:
            QMessageBox.warning(self, "No images found",
                                "Could not find matching images.\n\n"
                                "Make sure the camera is correct and the data exists.")
            return False
        if self._send_busy(title):
            return False
        temp_path = self._new_send_temp_dir()
        # Made here so the workers only read and fill dicts nobody else touches.
        hour_caches: dict = {}
        for dr, cam, _row, _kn in plan:
            key = (dr.day, cam)
            if key not in hour_caches:
                hour_caches[key] = (dict(self._day_hour_cache)
                                    if dr is self._day_dr and cam == self._day_cam
                                    else {})
        shorts = self._short_names_for([p[0] for p in plan])
        find_fn = self._find_image_for_shot
        state: dict = {}

        def work(progress, cancelled):
            return _slider_copy_job(plan, temp_path, hour_caches, find_fn,
                                    lambda c: shorts.get(c, c), state,
                                    progress, cancelled)

        def done(result, error):
            self._wk_find_busy = False
            self._finish_slider_send(temp_path, state,
                                     stopped=(result is None and not error),
                                     error=error, title=title)

        self._wk_find_busy = True
        # A short caption: the bar shares a 275 px row with its Stop button.
        if not self._wk_find.run(work, done, "To Slider", total=2 * len(plan)):
            self._wk_find_busy = False
            self._drop_temp_dir(temp_path)
            return False
        return True

    def _finish_slider_send(self, temp_path: Path, state: dict, stopped: bool,
                            error: str = "", title: str = "Image Slider") -> None:
        """Main thread, after the copy job: what was copied goes to the Slider —
        after a Stop too (Stop keeps what has arrived)."""
        for line in state.get("logs", []):
            self._log(line)
        copied = int(state.get("copied", 0))
        if error:
            self._log(f"{title}: send failed — {error}")
        if copied == 0:
            self._drop_temp_dir(temp_path)
            if stopped:
                self._log("Send to Image Slider stopped — nothing was copied yet.")
                return
            QMessageBox.warning(self, "No images found",
                                "Could not find matching images.\n\n"
                                "Make sure the camera is correct and the data exists."
                                + (f"\n\n{error}" if error else ""))
            return
        missing = int(state.get("missing", 0))
        self._log(f"Copied {copied} image(s) → {temp_path}"
                  + (f", {missing} shot(s) without a frame" if missing else "")
                  + (" — stopped, sending what was copied" if stopped else ""))
        if self._slider_ref is None or self._tab_widget is None:
            self._drop_temp_dir(temp_path)
            return
        send_cam = state.get("cam") or self._active_cam
        energy_map = dict(state.get("energy_map") or {})
        # Hand over through receive_external_folder: it clears whatever the Slider was
        # set to (multi-cam grid, live mode, subtraction reference, focus mode, a
        # previous energy map) so the images always land. Falls back to the plain entry
        # point when running against an older is_t.py.
        self._tab_widget.setCurrentIndex(self._slider_idx())
        recv = getattr(self._slider_ref, "receive_external_folder", None)
        if callable(recv):
            ok = recv(temp_path, energy_map=energy_map, discrete=True,
                      cam_name=send_cam)
            if ok is False:
                self._drop_temp_dir(temp_path)
                QMessageBox.warning(self, "Image Slider",
                                    f"Slider refused the folder:\n{temp_path}")
                return
        else:
            self._slider_ref._discrete_mode = True
            self._slider_ref._sf_energy_map = energy_map
            self._slider_ref.open_folder_path(temp_path)
        self._log(f"Sent {copied} image(s) to Image Slider")
        # The PREVIOUS send's folder goes only now, once the Slider is pointed at the
        # new one — deleting it up front yanked the files out from under a Slider still
        # showing the last send.
        prev = self._temp_dir
        self._temp_dir = str(temp_path)
        if prev and prev != self._temp_dir:
            self._drop_temp_dir(prev)

    def _open_in_slider(self):
        if self._slider_ref is None or self._tab_widget is None:
            QMessageBox.information(self, "Image Slider",
                "Image Slider is not connected. Run via main.py.")
            return

        if not self._day_results:
            return

        # The camera picked at SEARCH time (dr.cam) is what the results belong to;
        # self._active_cam is only a fallback for results that carry none. Sending
        # must not fail just because the camera list was edited after the search.
        cam = self._active_cam

        # EVERY matching shot of each selected day, each paired with the day and the
        # shot row it came from (the caption is built from that row — never from a
        # position in some other list). It used to send ONE file per day, the day's
        # best match, so a three-day search handed the Slider three images
        # (reported 11.11.2026).
        selected_rows = sorted(set(
            idx.row() for idx in self._table.selectedIndexes()
        ))
        if selected_rows:
            results_to_open = [self._day_results[r] for r in selected_rows
                               if r < len(self._day_results)]
        else:
            n_ok = sum(1 for dr in self._day_results if dr.status == "ok")
            if not self._confirm_send_all(
                    f"No day is selected in the table.\n\nSend every found image "
                    f"of all {n_ok} day(s) to the Image Slider?"):
                return
            results_to_open = list(self._day_results)

        # Only the PLAN is made here; looking the frames up and copying them runs on
        # a worker (_send_plan_to_slider) — a hundred shots off the share used to
        # freeze the whole window for as long as that took.
        plan: list = []
        for dr in results_to_open:
            if dr.status != "ok":
                self._log(f"{dr.day}: {dr.reason or 'nothing found'}, skipping")
                continue
            dr_cam = dr.cam or cam
            shots = list(dr.rows_in_tol or []) or [dr.best_row]
            # What the open day's shot list already knows is taken as it is.
            open_here = (dr is self._day_dr and self._day_open()
                         and dr_cam == self._day_cam and bool(dr.rows_in_tol))
            for k, row in enumerate(shots):
                plan.append((dr, dr_cam, row,
                             self._day_cell_known(k) if open_here else None))
        self._send_plan_to_slider(plan)

    # ── 💾 Save images: the Save window ───────────────────────────────────────

    def _save_day_rows(self, which: str) -> list:
        """The day rows Save acts on: the selected ones ("sel") or all."""
        results = self._send_results()
        if which == "sel":
            rows = sorted(set(i.row() for i in self._table.selectedIndexes()))
            return [results[r] for r in rows if r < len(results)]
        return results

    def _save_items(self, opts: dict) -> list:
        """(day result, camera, shot row, known, group) of every image the Save
        window's choice gives — group is ("range", no) or ("day", day)."""
        if self._export_scope() == "shot":
            jobs = self._range_jobs(opts.get("take"))
            items = self._range_send_items(jobs)
            return [(dr, cam, row, kn, ("range", rg["no"]))
                    for (rg, _d, _r), (dr, cam, row, kn) in zip(jobs, items)]
        cam_here = self._current_cam_key() or self._active_cam
        open_idx = ({id(r): i for i, r in enumerate(self._day_rows)}
                    if self._day_dr is not None and self._day_open() else {})
        out = []
        for dr in self._save_day_rows(opts.get("days", "all")):
            if dr is None:
                continue
            cam = dr.cam or cam_here
            if opts.get("what") == "every":
                here = dr is self._day_dr
                for row in dr.rows_in_tol:
                    i = open_idx.get(id(row)) if here else None
                    out.append((dr, cam, row,
                                self._day_cell_known(i) if i is not None else None,
                                ("day", dr.day)))
            elif dr.status == "ok" and dr.img_path is not None:
                out.append((dr, cam, dr.best_row, str(dr.img_path), ("day", dr.day)))
        return out

    def _save_plan(self, opts: dict, count_only: bool, captions: dict, fm):
        """The Save window's frames for a choice (or only how many there are).

        A frame is the Image Finder composer's dict — path (a key naming the shot:
        camera @ ns, the same in every choice), cam, day, pick, ts_ns, tags — plus
        what this tab needs to find and caption it (_dr, _cam, _row, _known, and
        the file it goes into: _grp, _grp_title, _grp_name). The PV caption of each
        shot goes into `captions`, which the snapshot's pv_text reads."""
        items = self._save_items(opts)
        if count_only:
            return len(items)
        shorts = self._short_names_for({id(it[0]): it[0] for it in items}.values())
        short_of = lambda c: shorts.get(c, c)     # noqa: E731
        rgs = {rg["no"]: rg for rg in self._ranges}
        frames = []
        for dr, cam, row, kn, grp in items:
            ns = _row_ns(row)
            name = self._cam_name(cam)
            key = f"{name}@{ns if ns is not None else id(row)}"
            day_txt = fm._save_day_txt(dr.day)
            iso = dr.day.strftime("%Y-%m-%d") if hasattr(dr.day, "strftime") \
                else str(dr.day)
            if grp[0] == "range":
                rg = rgs.get(grp[1]) or {}
                t0 = fm._save_time_txt(rg.get("t0"))
                t1 = fm._save_time_txt(rg.get("t1"))
                tags = [f"range {grp[1]}"]
                g_title = f"Range {grp[1]}   ·   {day_txt}  {t0} – {t1}"
                g_name = fm._safe_name(f"range{int(grp[1]):02d}_{iso}_"
                                       f"{t0.replace(':', '-')}")
            else:
                tags = []
                g_title = f"{day_txt}   ·   {name}"
                g_name = fm._safe_name(f"{name}_{iso}")
            if key not in captions:
                try:
                    captions[key] = _energy_text_for(dr, row, row.get("_ns"),
                                                     short_of)
                except Exception:
                    captions[key] = ""
            frames.append({"path": key, "cam": name, "day": dr.day, "pick": None,
                           "ts_ns": ns, "tags": tags,
                           "_dr": dr, "_cam": cam, "_row": row, "_known": kn,
                           "_grp": grp, "_grp_title": g_title, "_grp_name": g_name})
        return frames

    def _save_snap_factory(self, captions: dict):
        """snap_for(cap, tick, stop): the Image Finder composer's snapshot for the
        Save window and the save — every setting read here, on the main thread
        (palette, Con / Bri / Gam, each camera's rotation); the frames are looked
        up on the share and drawn on workers. A frame found once is remembered
        (snap_for.resolve), so the save does not look up again what the preview
        already found."""
        grad = self._gradient_cb.currentText()
        bc = self._bc_args()
        rot_mod = _get_slider_module()
        rot_map = {k: (int(v[0]) % 360, bool(v[1]))
                   for k, v in dict(self._rot_by_cam).items()}
        cam_name = self._cam_name
        images_root, scan_cache = self._images_root, self._scan_cache
        hour_caches: dict = {}
        if self._day_dr is not None and self._day_cam:
            hour_caches[(self._day_dr.day, self._day_cam)] = dict(self._day_hour_cache)
        found: dict = {}
        lock = threading.Lock()

        def resolve(f) -> "Path | None":
            key = f["path"]
            with lock:
                if key in found:
                    return found[key]
            kn = f.get("_known")
            p = None
            if kn:
                p = Path(kn)
            elif kn is None:
                dr, cam, row = f["_dr"], f["_cam"], f["_row"]
                dt_obj = _shot_dt(row)
                if dt_obj is not None and cam:
                    with lock:
                        hc = hour_caches.setdefault((dr.day, cam), {})
                    try:
                        p = _find_image_in_day(
                            dr.day, cam, dt_obj, row.get("_ns"), hc,
                            images_root=images_root,
                            day_dir=(dr.hour_folder.parent
                                     if dr.hour_folder is not None else None),
                            scan_cache=scan_cache)[0]
                    except Exception:
                        p = None
            with lock:
                found[key] = p
            return p

        def pv_text(path, _cols, allow_network=True):
            return captions.get(str(path), "")

        def snap_for(cap: int = 0, tick=None, stop=None) -> dict:
            def render(f):
                if stop is not None and stop():
                    return None
                try:
                    p = resolve(f)
                    if p is None:
                        return None
                    deg, fit = rot_map.get(cam_name(f.get("_cam")), (0, False))
                    rotate = ((lambda im: rot_mod.rotate_qimage(im, deg, fit))
                              if deg else None)
                    w = int(f.get("_max_w") or 0)
                    if cap:
                        w = min(w, int(cap)) if w else int(cap)
                    return _shot_frame_qimage(p, grad, bc, rotate, w)
                except Exception:
                    return None
                finally:
                    if tick is not None:
                        tick()

            return {"render": render, "raw": {}, "adj": {}, "ov": {}, "colors": {},
                    "disp": {}, "disp_by_path": {}, "pv_cols": ["shot"],
                    "pv_cache": {}, "pv_text": pv_text, "comments": {},
                    "com_style": None}

        snap_for.resolve = resolve
        return snap_for

    def _open_save_window(self):
        """💾 Save images: the window (what, how, a preview), then the folder or
        file, then the writing on a worker with progress and Stop on the bar under
        the send buttons."""
        shot = self._export_scope() == "shot"
        results = self._send_results()
        if not shot and not any(dr is not None and (dr.rows_in_tol or dr.status == "ok")
                                for dr in results):
            QMessageBox.information(self, "Save images",
                                    "No found image to save in this camera tab.")
            return
        fm = _get_finder_module()
        captions: dict = {}
        snap_for = self._save_snap_factory(captions)

        def planner(opts, count_only=False):
            return self._save_plan(opts, count_only, captions, fm)

        n_sel = (len(set(i.row() for i in self._table.selectedIndexes()))
                 if results else 0)
        last = (getattr(self, "_ui_state", {}) or {}).get("shot_save")
        dlg = _ShotSaveWindow(shot, planner, snap_for, len(self._ranges), n_sel,
                              len(results), fm, last if isinstance(last, dict) else {},
                              self)
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        self._remember_choice("shot_save", dlg.memo())
        if not ok:
            return
        o = dlg.options()
        frames, groups = dlg.frames(), dlg.groups()
        if not frames:
            return
        fmt = o["format"]
        orig = o["as"] == "orig"
        if fmt == "gif" and not orig:
            groups = [g for g in groups if len(g["frames"]) >= 2]
            if not groups:
                QMessageBox.information(self, "Save images",
                                        "A GIF needs two images or more.")
                return
        one_pdf = fmt == "pdf" and o["pdf_one"] and len(groups) > 1
        single = not orig and (len(groups) == 1 or one_pdf)
        ext = {"pdf": ".pdf", "png": ".png", "jpeg": ".jpg", "gif": ".gif"}[fmt]
        # NEVER hand the file dialog a UNC path — it pays the full SMB timeout
        # (about 48 s) before it draws.
        start = self._last_save_dir
        start_dir = (str(start) if start and not str(start).startswith("\\\\")
                     else str(Path.home() / "Downloads"))
        if single:
            name = groups[0]["name"] if len(groups) == 1 else dlg.all_name()
            filt = {"pdf": "PDF document (*.pdf)", "png": "PNG image (*.png)",
                    "jpeg": "JPEG image (*.jpg)", "gif": "GIF animation (*.gif)"}[fmt]
            got, _ = QFileDialog.getSaveFileName(
                self, "Save images", str(Path(start_dir) / (name + ext)), filt)
            if not got:
                return
            dest = Path(got)
            if dest.suffix.lower() not in (ext, ".jpeg" if fmt == "jpeg" else ext):
                dest = dest.with_suffix(ext)
            self._set_last_save_dir(dest.parent)
        else:
            what = (_plural(len(frames), "file") if orig
                    else fm._save_unit(fmt, len(groups)))
            got = QFileDialog.getExistingDirectory(
                self, f"Save {what} into folder", start_dir)
            if not got:
                return
            dest = Path(got)
            self._set_last_save_dir(dest)
        self._run_shot_save(o, frames, groups, snap_for, dest, single, fm)

    def _run_shot_save(self, o: dict, frames: list, groups: list, snap_for,
                       dest: Path, single: bool, fm) -> None:
        """The writing, on a worker: every frame looked up on the share first (eight
        at a time), then copied or drawn into the files. A Stop keeps what is
        written."""
        if self._send_busy("Save images"):
            return
        n = len(frames)
        orig = o["as"] == "orig"
        fmt = o["format"]
        pv_on = bool(o["pv"]) and fmt != "gif"
        grid = {"layout": "rows", "per_row": int(o.get("per_row") or 0)}
        resolve = snap_for.resolve
        state = {"written": [], "failed": [], "missing": 0}
        total = 2 * max(1, n)

        def work(progress, cancelled):
            lock = threading.Lock()
            looked = [0]

            def one(f):
                if cancelled():
                    return
                resolve(f)
                with lock:
                    looked[0] += 1
                    progress(looked[0], total, f"finding {looked[0]} / {n}")

            with ThreadPoolExecutor(max_workers=8) as ex:
                list(ex.map(one, frames))
            if cancelled():
                return None
            state["missing"] = sum(1 for f in frames if resolve(f) is None)
            drawn = [0]

            def tick():
                drawn[0] += 1
                progress(n + min(n, drawn[0]), total,
                         f"{'copying' if orig else 'drawing'} {drawn[0]} / {n}")

            if orig:
                dest.mkdir(parents=True, exist_ok=True)
                for f in frames:
                    if cancelled():
                        return None
                    p = resolve(f)
                    if p is not None:
                        dst = fm._unique_path(dest / p.name)
                        try:
                            shutil.copy2(p, dst)
                            state["written"].append(dst)
                        except Exception as exc:
                            state["failed"].append(f"{p.name}: {exc}")
                    tick()
                return state
            snap = snap_for(0, tick, cancelled)
            if fmt == "gif":
                if not single:
                    dest.mkdir(parents=True, exist_ok=True)
                for g in groups:
                    if cancelled():
                        return None
                    arrs = fm._gif_compose(g["frames"], snap, stop=cancelled)
                    if cancelled():
                        return None
                    path = dest if single else fm._unique_path(
                        dest / f"{g['name']}.gif")
                    err = fm._gif_write(arrs, path, o["gif_ms"], o["gif_loop"])
                    if err:
                        state["failed"].append(f"{g['name']}: {err}")
                    else:
                        state["written"].append(path)
                return state
            if fmt == "pdf" and single:
                fm._save_write(groups, snap, "pdf", True, dest, pv_on,
                               state["written"], state["failed"], grid=grid)
                return None if cancelled() else state
            for g in groups:
                if cancelled():
                    return None
                fm._save_write([g], snap, fmt, single, dest, pv_on,
                               state["written"], state["failed"], grid=grid)
            return None if cancelled() else state

        def done(result, error):
            self._wk_find_busy = False
            written = list(state["written"])
            stopped = result is None and not error
            lines = [f"Saved: {_plural(len(written), 'file')}"
                     + (f" of {n} image{'s' if n != 1 else ''}" if orig else "")]
            if stopped:
                lines[0] = f"Stopped — {lines[0].lower()} so far"
            if state["missing"]:
                lines.append(f"{_plural(state['missing'], 'shot')} without a frame "
                             f"on the share")
            for msg in state["failed"][:8]:
                lines.append(msg)
            if len(state["failed"]) > 8:
                lines.append(f"… and {len(state['failed']) - 8} more")
            lines.append("")
            lines.append(f"{'File' if single else 'Folder'}: {dest}")
            if error:
                lines.append("")
                lines.append(str(error))
            for msg in state["failed"]:
                self._log(f"SAVE: {msg}")
            self._log(f"SAVE: {len(written)} file(s) → {dest}"
                      + (" (stopped)" if stopped else ""))
            _get_slider_module().show_saved_box(self, "Save images", "\n".join(lines),
                                                written)

        self._wk_find_busy = True
        if not self._wk_find.run(work, done, "Saving", total=total):
            self._wk_find_busy = False

    # ── ➤ Workshop: one shot, a stretch or the whole day ────────────────────

    def _workshop_plan(self) -> "tuple[str, list]":
        """What "➤ Workshop" would send now, without touching the share.

        ("shots", [(day result, camera, shot row, known)]) — the images of the
        picked ranges (Acts on = ranges).
        ("days", []) — the day rows: a window asks which days and which shots
        (_send_days_to_workshop), so nothing is counted here."""
        if self._export_scope() == "shot":
            return "shots", self._range_send_items()
        return "days", []

    def _sync_workshop_button(self):
        b = getattr(self, "_btn_send_workshop", None)
        if b is None or not hasattr(self, "_acts_on_lbl"):
            return
        try:
            kind, items = self._workshop_plan()
        except Exception:
            kind, items = "days", []
        n = len(items)
        b.setText(f"➤ Workshop ({n})" if n > 1 else "➤ Workshop")
        if kind == "days":
            b.setToolTip("Send to the Workshop — a window asks which days (the "
                         "selected rows or every day) and which images (the best shot "
                         "of each day or every shot in range)")
        else:
            b.setToolTip(f"Send the images of the picked ranges to the Workshop — "
                         f"{_plural(n, 'image')}, turned like the preview")

    @staticmethod
    def _cam_label(p: Path) -> str:
        cam = _re.sub(r"[-_]+IMG$", "", p.parent.name, flags=_re.IGNORECASE).rstrip("-_")
        return f"{cam}  |  {p.name}"

    def _send_to_workshop(self):
        """One shot, a stretch or the whole day into the Workshop, read off the share
        on worker threads with the progress in the bar under the buttons."""
        wk = getattr(self, "_workshop_ref", None)
        if wk is None:
            return
        if self._wk_find_busy:
            QMessageBox.information(self, "Workshop",
                                    "Still looking up the frames of the last send.")
            return
        if self._export_scope() == "day":
            self._send_days_to_workshop(wk)
            return
        _kind, items = self._workshop_plan()
        items = [it for it in items if it[1]]
        if not items:
            QMessageBox.information(self, "Workshop",
                                    "The ranges give no image in the camera tab in "
                                    "front.")
            return
        # What the open day's shot list already knows is taken as it is.
        self._wk_send_shots(wk, items)

    def _send_days_to_workshop(self, wk):
        """Acting on the day rows: a window asks which days, and the best shot of
        each or every shot in range."""
        rows_sel = sorted(set(i.row() for i in self._table.selectedIndexes()))
        sel = [self._day_results[r] for r in rows_sel if r < len(self._day_results)]
        every = list(self._day_results)
        dlg = _WorkshopDaysWindow(sel, every, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        o = dlg.result_options()
        days = sel if o["days"] == "sel" else every
        cam_here = self._current_cam_key() or self._active_cam
        if o["what"] == "best":
            pairs = [(Path(dr.img_path), dr.cam or cam_here) for dr in days
                     if dr.status == "ok" and dr.img_path is not None]
            if not pairs:
                QMessageBox.information(self, "Workshop", "No image to send.")
                return
            paths = [p for p, _c in pairs]
            rots = [self._rotation_for(c) for _p, c in pairs]
            wk.receive_paths(paths, [self._cam_label(p) for p in paths],
                             bar=self._wk_bar, parent=self,
                             rotations=[r[0] for r in rots],
                             rotation_fits=[r[1] for r in rots])
            return
        jobs = []
        for dr in days:
            cam = dr.cam or cam_here
            open_here = dr is self._day_dr and self._day_open()
            for k, row in enumerate(dr.rows_in_tol):
                jobs.append((dr, cam, row,
                             self._day_cell_known(k) if open_here else None))
        self._wk_send_shots(wk, jobs)

    def _send_bin_to_workshop(self):
        """➤ Workshop in a histogram bar's list: the shots picked there when more
        than one is, else every shot of the bar."""
        wk = getattr(self, "_workshop_ref", None)
        if wk is None:
            return
        if self._wk_find_busy:
            QMessageBox.information(self, "Workshop",
                                    "Still looking up the frames of the last send.")
            return
        shots = self._bin_send_shots()
        if not shots:
            return
        self._wk_send_shots(wk, [(dr, dr.cam or self._active_cam, r, None)
                                 for _v, dr, r in shots])

    def _bin_send_shots(self) -> list:
        tbl = getattr(self, "_bin_table", None)
        shots = list(getattr(self, "_bin_shots", None) or [])
        if tbl is None:
            return shots
        rows = sorted(set(i.row() for i in tbl.selectedIndexes()))
        if len(rows) > 1:
            return [shots[i] for i in rows if i < len(shots)]
        return shots

    def _sync_bin_send_button(self, *_):
        b = getattr(self, "_btn_bin_workshop", None)
        if b is None:
            return
        n = len(self._bin_send_shots())
        picked = len(set(i.row() for i in self._bin_table.selectedIndexes())) > 1
        b.setText(f"➤ Workshop ({n})" if n > 1 else "➤ Workshop")
        b.setEnabled(n > 0 and getattr(self, "_workshop_ref", None) is not None)
        b.setToolTip(("Send the shots picked in this list" if picked
                      else "Send every shot of this bar (pick several rows with Ctrl or "
                           "Shift to send only those)") + " to the Workshop")

    def _wk_send_shots(self, wk, jobs: list):
        """Shots into the Workshop: the frame of each one is looked up on the share
        first, on workers, with the progress in the bar under the send buttons.

        jobs: (day result, camera, shot row, known) — known is what the open day's
        shot list already answered: a path, "" for "no frame", None for "not asked"."""
        if not jobs:
            QMessageBox.information(self, "Workshop", "No shot to send.")
            return
        images_root, scan_cache = self._images_root, self._scan_cache
        # One hour → camera folder map per day and camera, made here so the workers
        # only ever read the dict of dicts. The open day's map is already filled.
        hour_caches: dict = {}
        for dr, cam, _row, _kn in jobs:
            key = (dr.day, cam)
            if key not in hour_caches:
                hour_caches[key] = (dict(self._day_hour_cache)
                                    if dr is self._day_dr and cam == self._day_cam
                                    else {})
        plan = [(dr.day, cam, _shot_dt(row), row.get("_ns"),
                 dr.hour_folder.parent if dr.hour_folder is not None else None, kn)
                for dr, cam, row, kn in jobs]

        def find(progress, cancelled):
            out = [None] * len(plan)

            def one(k):
                if cancelled():
                    return
                day, cam, dt_obj, ns, day_dir, kn = plan[k]
                if kn:
                    out[k] = Path(kn)
                elif kn is None and dt_obj is not None:
                    try:
                        out[k] = _find_image_in_day(
                            day, cam, dt_obj, ns, hour_caches[(day, cam)],
                            images_root=images_root, day_dir=day_dir,
                            scan_cache=scan_cache)[0]
                    except Exception:
                        out[k] = None
                done_n[0] += 1
                progress(done_n[0], len(plan), f"{done_n[0]} / {len(plan)}")

            done_n = [0]
            with ThreadPoolExecutor(max_workers=8) as ex:
                list(ex.map(one, range(len(jobs))))
            return out

        def found(result, error):
            self._wk_find_busy = False
            if error:
                QMessageBox.warning(self, "Workshop", f"Could not look the frames up:\n"
                                                      f"{error}")
                return
            if result is None:
                self._log("WORKSHOP: send stopped while looking frames up")
                return
            # Each frame keeps its camera, so it arrives turned like that camera's
            # preview (the Rot row, one angle per camera).
            pairs = [(p, plan[k][1]) for k, p in enumerate(result) if p is not None]
            paths = [p for p, _c in pairs]
            missing = len(result) - len(paths)
            if not paths:
                QMessageBox.information(self, "Workshop", "No frames found for these "
                                                          "shots.")
                return
            self._log(f"WORKSHOP: {len(paths)} frame(s) to send"
                      + (f", {missing} shot(s) without a frame" if missing else ""))
            rots = [self._rotation_for(c) for _p, c in pairs]
            wk.receive_paths(paths, [self._cam_label(p) for p in paths],
                             bar=self._wk_bar, parent=self, what="shots",
                             rotations=[r[0] for r in rots],
                             rotation_fits=[r[1] for r in rots])

        self._wk_find_busy = True
        if not self._wk_find.run(find, found, "Finding frames", total=len(jobs)):
            self._wk_find_busy = False


# ── WHEEL GUARD ───────────────────────────────────────────────────────────────
def install_wheel_guard(app):
    """A value must never change just because the pointer crossed its control.

    Number boxes, drop-downs and sliders answer the wheel only after they were
    CLICKED (or reached with Tab), and only while the pointer is over them --
    Qt delivers a wheel notch to the control under the pointer, so a selected
    field elsewhere on the page is never touched. Moving the pointer away keeps
    the field selected (the keyboard still edits it); the wheel works on it
    again when the pointer comes back. Selecting another control ends it. An
    unselected field passes the notch to the panel behind it, so a settings
    panel still scrolls when the pointer happens to pass over a field. The
    focus a freshly opened window HANDS its first field does not count.

    A control meant to take the wheel at any time carries the "wheelAlways"
    property -- the frame sliders set it, because stepping through shots with
    the wheel is the whole point of them. Scroll bars are left out: they are
    sliders too, and the wheel is how a pane gets scrolled.

    One app-wide filter, installed once, so a dialog built much later is
    covered as well. It is spelled out in every entry point rather than
    imported once: each tab also runs on its own, and a sibling module would
    have to survive the frozen build (the same reason `_import_img_scale` is
    copied into each tab). The copies in main.py, is_t.py, if_t.py and sf_t.py
    are identical (testing/test_wheel_guard.py checks it).
    """
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSlider,
                                   QAbstractSpinBox, QApplication, QComboBox,
                                   QScrollBar)

    app = app or QApplication.instance()
    if app is None or getattr(app, "_wheel_guard", None) is not None:
        return

    class _WheelGuard(QObject):
        _GUARDED = (QAbstractSpinBox, QComboBox, QAbstractSlider)
        _EARNED = (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason,
                   Qt.FocusReason.BacktabFocusReason,
                   Qt.FocusReason.ShortcutFocusReason)
        # Focus that leaves only for a moment and comes back to the same field:
        # another window was activated, or the drop-down's own list opened.
        _KEEP = (Qt.FocusReason.ActiveWindowFocusReason,
                 Qt.FocusReason.PopupFocusReason)

        def eventFilter(self, obj, ev):
            """EVERY event in the program passes through here, so it may not
            raise -- ever. An exception escaping a Python override on the whole
            application leaves PySide6 in an error state and the process dies
            later with an access violation (measured 2026-09-17), and `obj` can
            be a widget Qt is tearing down. A stray scroll is the cheaper loss.
            """
            try:
                return self._filter(obj, ev)
            except Exception:
                return False

        def _filter(self, obj, ev):
            t = ev.type()
            if t == QEvent.Type.Polish and isinstance(obj, self._GUARDED):
                # Spin boxes and drop-downs come with WheelFocus: Qt hands them
                # the focus, as a MOUSE focus, the moment a wheel notch lands on
                # them -- before the notch itself is delivered. That made every
                # untouched field "clicked" just in time to take the notch.
                # StrongFocus still takes a click or Tab, never the wheel.
                if obj.focusPolicy() == Qt.FocusPolicy.WheelFocus:
                    obj.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                return False
            if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
                # A click is what selects the field -- also the field that
                # already HAD the focus (the first one of a window is handed
                # it), where no FocusIn follows the click. The press lands on
                # the spin box's own text line, so look one or two levels up.
                w = obj
                for _ in range(3):
                    if isinstance(w, self._GUARDED):
                        w.setProperty("wheelReady", True)
                        break
                    w = w.parentWidget() if hasattr(w, "parentWidget") else None
                    if w is None:
                        break
                return False
            if t == QEvent.Type.FocusIn and isinstance(obj, self._GUARDED):
                if ev.reason() in self._EARNED:
                    obj.setProperty("wheelReady", True)
                return False
            if t == QEvent.Type.FocusOut and isinstance(obj, self._GUARDED):
                if ev.reason() not in self._KEEP:
                    obj.setProperty("wheelReady", False)
                return False
            if t != QEvent.Type.Wheel:
                return False
            if not isinstance(obj, self._GUARDED) or isinstance(obj, QScrollBar):
                return False
            if (obj.property("wheelAlways")
                    or (obj.hasFocus() and obj.property("wheelReady"))):
                return False
            pane = obj.parentWidget()
            while pane is not None and not isinstance(pane, QAbstractScrollArea):
                pane = pane.parentWidget()
            if pane is not None:
                QApplication.sendEvent(pane.viewport(), ev)
            return True

    guard = _WheelGuard(app)
    app.installEventFilter(guard)
    app._wheel_guard = guard


# ── STANDALONE ENTRY POINT ────────────────────────────────────────────────────

def main():
    app = QApplication.instance() or QApplication(_sys.argv)
    install_wheel_guard(app)
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget     { background: #f3f3f3; color: #111; }
        QLabel      { background: transparent; }
        QPushButton { padding: 5px 8px; }
        QComboBox   { padding: 3px 6px; }
    """ + _SCROLLBAR_QSS)
    win = QMainWindow()
    if getattr(_sys, "frozen", False):
        win.setWindowTitle(Path(_sys.executable).stem)
    else:
        win.setWindowTitle("Shot Finder")
    screen = QApplication.primaryScreen().availableGeometry()
    win.resize(min(1100, screen.width()), min(700, screen.height()))
    win.move(screen.left(), screen.top())
    try:
        if getattr(_sys, "frozen", False):
            _base = Path(_sys.executable).resolve().parent
        else:
            _base = Path(__file__).resolve().parent
        _icon_path = _base / "icon.ico"
        if _icon_path.exists():
            win.setWindowIcon(QIcon(str(_icon_path)))
    except Exception:
        pass
    widget = ShotFinderWidget()
    win.setCentralWidget(widget)
    win.show()
    _sys.exit(app.exec())


if __name__ == "__main__":
    main()
