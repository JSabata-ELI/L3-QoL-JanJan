"""
full_stats.py  —  The "Full statistics" window of the CSS Logger.

Opened from the button in the selection-statistics heading under the graph
(the button is there only while the statistics cards are shown). It shows, for
every signal of the blue selection, what the small cards have no room for:

  * a histogram of the values — is the scatter one even spread, or two levels?
    the average (solid line), the median (dashed) and ±1 σ (shaded band);
  * the values against time with a straight-line fit — the drift, given as
    "per hour" in the signal's units and as a percentage of the average, and
    the change the fit makes over the whole selection;
  * the numbers: N, average, median, Std, min, max, P-P.

Two views: a grid with one tile per signal, and one signal on the whole window
(double-click a tile; "All signals" goes back). The window follows the
selection: a new region, a live tick, a condition — it redraws itself, at most
every REDRAW_MIN_S seconds so a Live selection does not keep it busy.

No CSS Logger import here: the host hands over plain arrays (see
:meth:`FullStatsWindow.set_data`), so the window can be tested on its own.
"""

from __future__ import annotations

import math
import time
import warnings

import numpy as np

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget,
)

import matplotlib.dates as mdates
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from cpva_core import TZ_PRAGUE, _fmt_cursor_value, _fmt_percent_of, state_name

REDRAW_MIN_S = 2.0           # a Live selection redraws the window at most this often
TILE_W, TILE_H = 380, 330    # one tile of the grid, in pixels
DRAW_POINTS_MAX = 4000       # dots drawn in the trend plot (the fit uses every value)
_NS_PER_H = 3.6e12

_INK = "#111111"
_GRID = "#e2e2e2"

_WINDOW_QSS = (
    "QWidget#fullStats{background:#f3f3f3;}"
    "QLabel{color:#111;background:transparent;}"
    "QPushButton{background:#ffffff;color:#111;border:1px solid #9aa3ad;"
    "border-radius:3px;padding:3px 12px;}"
    "QPushButton:hover{background:#e8f0fb;}"
    "QScrollArea{background:#f3f3f3;border:none;}"
    "QWidget#fullStatsGrid{background:#f3f3f3;}"
)


# ── numbers ──────────────────────────────────────────────────────────────────

def trend_of(t_ns, v):
    """Straight-line fit of ``v`` over time: (slope per hour, change over the
    whole span, span in hours) — or None when there is nothing to fit (fewer
    than three values, or all at one moment)."""
    t_ns = np.asarray(t_ns, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    ok = np.isfinite(t_ns) & np.isfinite(v)
    t_ns, v = t_ns[ok], v[ok]
    if v.size < 3:
        return None
    h = (t_ns - t_ns[0]) / _NS_PER_H
    span_h = float(h[-1] - h[0]) if h.size else 0.0
    if span_h <= 1e-9 or float(np.ptp(h)) <= 1e-9:
        return None
    slope, _icpt = np.polyfit(h, v, 1)
    slope = float(slope)
    return slope, slope * span_h, span_h


def numbers_of(t_ns, v, states=None):
    """The rows shown under a tile: [(label, text, tooltip), …]."""
    v = np.asarray(v, dtype=np.float64)
    t_ns = np.asarray(t_ns, dtype=np.float64)
    if t_ns.shape != v.shape:
        t_ns = np.full(v.shape, np.nan)
    ok = np.isfinite(v)
    v, t_ns = v[ok], t_ns[ok]
    if not v.size:
        return [("N", "0", "No value of this signal in the selection.")]
    n = int(v.size)
    mean = float(np.mean(v))
    lo, hi = float(np.min(v)), float(np.max(v))
    if states is not None:
        return [
            ("N", f"{n:,}", "Number of values in the selection."),
            ("Min", state_name(states, lo), "Lowest state in the selection."),
            ("Max", state_name(states, hi), "Highest state in the selection."),
        ]
    rows = [
        ("N", f"{n:,}", "Number of values in the selection."),
        ("Avg", _fmt_cursor_value(mean), "Average (arithmetic mean)."),
        ("Median", _fmt_cursor_value(float(np.median(v))),
         "The middle value: half the values are lower, half higher."),
        ("Std", _fmt_percent_of(float(np.std(v)), mean),
         "Standard deviation (population σ), as a percentage of the average."),
        ("Min", _fmt_cursor_value(lo), "Smallest value."),
        ("Max", _fmt_cursor_value(hi), "Largest value."),
        ("P-P", _fmt_percent_of(hi - lo, mean),
         "Peak-to-peak = Max − Min, as a percentage of the average."),
    ]
    tr = trend_of(t_ns, v)
    if tr is None:
        rows.append(("Trend", "—", "Too few values, or all at one moment."))
    else:
        slope, change, _span = tr
        rows.append(("Trend", f"{_signed(slope)} /h  ({_signed_pct(slope, mean)} /h)",
                     "Slope of the straight line fitted through the values: how "
                     "much the signal drifts per hour, in its own units and as a "
                     "percentage of the average."))
        rows.append(("Change", f"{_signed(change)}  ({_signed_pct(change, mean)})",
                     "How far the fitted line moves from the start of the "
                     "selection to its end."))
    return rows


def _signed(x):
    s = _fmt_cursor_value(abs(x))
    return ("+" if x >= 0 else "−") + s


def _signed_pct(x, ref):
    if not ref or not math.isfinite(ref) or abs(ref) < 1e-300:
        return "—"
    p = 100.0 * x / abs(ref)
    if abs(p) >= 1000:
        return "—"
    return ("+" if p >= 0 else "−") + f"{abs(p):.2f} %"


# ── drawing ──────────────────────────────────────────────────────────────────

def draw_signal(fig, entry, big=False):
    """Histogram (top) and values over time with the fitted line (bottom) of
    one signal into ``fig``."""
    # AutoDateLocator warns on some short spans and then picks a usable step
    # anyway; the warning only fills the console.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        _draw_signal(fig, entry, big)


def _draw_signal(fig, entry, big=False):
    fig.clear()
    fig.set_facecolor("#ffffff")
    color = entry.get("color") or "#1f77b4"
    t_ns = np.asarray(entry.get("t_ns", []), dtype=np.float64)
    v = np.asarray(entry.get("v", []), dtype=np.float64)
    ok = np.isfinite(v) & np.isfinite(t_ns)
    t_ns, v = t_ns[ok], v[ok]
    states = entry.get("states")
    fs = 9 if big else 7
    ax_h = fig.add_subplot(2, 1, 1)
    ax_t = fig.add_subplot(2, 1, 2)
    for ax in (ax_h, ax_t):
        ax.set_facecolor("#ffffff")
        ax.tick_params(colors=_INK, labelsize=fs)
        for sp in ax.spines.values():
            sp.set_color("#8a8a8a")
        ax.grid(True, color=_GRID, linewidth=0.6)
        ax.set_axisbelow(True)
    if not v.size:
        ax_h.text(0.5, 0.5, "No value in the selection", ha="center", va="center",
                  transform=ax_h.transAxes, color="#555", fontsize=fs + 1)
        ax_t.set_visible(False)
        fig.tight_layout(pad=0.6)
        return

    if states is not None:
        # A state signal: how many values in each state, by name.
        idx = np.rint(v).astype(int)
        uniq, counts = np.unique(idx, return_counts=True)
        names = [state_name(states, u) for u in uniq]
        ax_h.bar(range(len(uniq)), counts, color=color, alpha=0.8,
                 edgecolor="#ffffff")
        ax_h.set_xticks(range(len(uniq)))
        ax_h.set_xticklabels(names, fontsize=fs, rotation=0)
        ax_h.set_ylabel("count", fontsize=fs, color=_INK)
    else:
        n = v.size
        nb = int(min(60 if big else 30, max(5, round(math.sqrt(n)))))
        lo, hi = float(np.min(v)), float(np.max(v))
        if hi - lo <= 0:
            lo, hi = lo - 0.5, hi + 0.5
        ax_h.hist(v, bins=nb, range=(lo, hi), color=color, alpha=0.75,
                  edgecolor="#ffffff", linewidth=0.5)
        mean, sd, med = float(np.mean(v)), float(np.std(v)), float(np.median(v))
        if sd > 0:
            ax_h.axvspan(mean - sd, mean + sd, color="#9e9e9e", alpha=0.18,
                         linewidth=0, zorder=0)
        ax_h.axvline(mean, color=_INK, linewidth=1.2, label="average")
        ax_h.axvline(med, color=_INK, linewidth=1.0, linestyle="--", label="median")
        ax_h.set_xlim(lo - (hi - lo) * 0.03, hi + (hi - lo) * 0.03)
        ax_h.set_ylabel("count", fontsize=fs, color=_INK)
        leg = ax_h.legend(fontsize=fs - 1, loc="upper right", frameon=True)
        leg.get_frame().set_facecolor("#ffffff")
        leg.get_frame().set_edgecolor("#bdbdbd")
        for txt in leg.get_texts():
            txt.set_color(_INK)

    # Values over time, with the straight line through them.
    x = mdates.date2num(np.array(t_ns, dtype="datetime64[ns]"))
    step = max(1, int(math.ceil(x.size / DRAW_POINTS_MAX)))
    ax_t.plot(x[::step], v[::step], linestyle="none", marker=".",
              markersize=3 if big else 2, color=color, alpha=0.7)
    tr = trend_of(t_ns, v) if states is None else None
    if tr is not None:
        h = (t_ns - t_ns[0]) / _NS_PER_H
        slope, icpt = np.polyfit(h, v, 1)
        ax_t.plot([x[0], x[-1]], [icpt, icpt + slope * h[-1]], color=_INK,
                  linewidth=1.4)
    # minticks 3 / maxticks 4 left spans no step could satisfy (a warning and
    # a 30-unit fallback on every render).
    loc = mdates.AutoDateLocator(tz=TZ_PRAGUE, minticks=2, maxticks=7 if big else 5)
    ax_t.xaxis.set_major_locator(loc)
    span_d = float(x[-1] - x[0]) if x.size else 0.0
    fmt = ("%d.%m. %H:%M" if span_d > 1.0 else
           "%H:%M:%S" if span_d < 10 / 1440 else "%H:%M")
    ax_t.xaxis.set_major_formatter(mdates.DateFormatter(fmt, tz=TZ_PRAGUE))
    if x.size and x[-1] > x[0]:
        pad = (x[-1] - x[0]) * 0.02
        ax_t.set_xlim(x[0] - pad, x[-1] + pad)
    if states is not None:
        ax_t.set_yticks(range(len(states)))
        ax_t.set_yticklabels(states, fontsize=fs)
    fig.tight_layout(pad=0.6, h_pad=1.0)


class _SignalCanvas(FigureCanvasQTAgg):
    """A small matplotlib canvas that reports a double-click."""

    def __init__(self, on_double=None):
        super().__init__(Figure(figsize=(3.6, 2.4), dpi=96))
        self._on_double = on_double
        self.setStyleSheet("background:#ffffff;")

    def mouseDoubleClickEvent(self, ev):
        if self._on_double is not None:
            self._on_double()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)


def _numbers_grid(rows, font_px=11):
    """Label + value pairs in two columns per row of the grid."""
    w = QWidget()
    w.setObjectName("statNums")
    w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    w.setStyleSheet("QWidget#statNums{background:transparent;}")
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(8)
    g.setVerticalSpacing(1)
    half = (len(rows) + 1) // 2
    for i, (lbl, val, tip) in enumerate(rows):
        r, c = (i, 0) if i < half else (i - half, 3)
        k = QLabel(lbl + ":")
        k.setStyleSheet(f"color:#555;font-size:{font_px}px;")
        k.setToolTip(tip)
        vv = QLabel(val)
        vv.setStyleSheet(f"color:#111;font-size:{font_px}px;font-weight:600;")
        vv.setToolTip(tip)
        vv.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        g.addWidget(k, r, c)
        g.addWidget(vv, r, c + 1)
    # The two pairs of columns sit side by side; the spare width goes to the
    # right of them, not into a gap between a label and its number.
    g.setColumnMinimumWidth(2, 14)
    g.setColumnStretch(5, 1)
    return w


class _Tile(QFrame):
    """One signal in the grid: name, histogram + trend, numbers."""

    def __init__(self, entry, on_open):
        super().__init__()
        self.key = entry.get("key")
        color = entry.get("color") or "#1f77b4"
        self.setObjectName("statTile")
        self.setStyleSheet(
            f"QFrame#statTile{{background:#ffffff;border:1px solid #cfcfcf;"
            f"border-top:3px solid {color};border-radius:4px;}}")
        self.setFixedSize(TILE_W, TILE_H)
        self.setToolTip("Double-click to show this signal on the whole window")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(2)
        self._title = QLabel()
        self._title.setStyleSheet(f"color:{color};font-weight:700;font-size:12px;")
        lay.addWidget(self._title)
        self.canvas = _SignalCanvas(on_double=lambda: on_open(self.key))
        lay.addWidget(self.canvas, stretch=1)
        self._nums_holder = QVBoxLayout()
        self._nums_holder.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self._nums_holder)
        self._on_open = on_open
        self.update_entry(entry)

    def update_entry(self, entry):
        self._title.setText(entry.get("name", ""))
        self._title.setToolTip(entry.get("name", ""))
        draw_signal(self.canvas.figure, entry, big=False)
        self.canvas.draw_idle()
        while self._nums_holder.count():
            it = self._nums_holder.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self._nums_holder.addWidget(_numbers_grid(
            numbers_of(entry.get("t_ns", []), entry.get("v", []),
                       entry.get("states")), font_px=10))

    def mouseDoubleClickEvent(self, ev):
        self._on_open(self.key)
        ev.accept()


class FullStatsWindow(QWidget):
    """The window itself. ``set_data(entries, title)`` with one entry per signal:
    ``{"key", "name", "color", "t_ns", "v", "states"}``."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setObjectName("fullStats")
        self.setWindowTitle("Full statistics")
        self.setStyleSheet(_WINDOW_QSS)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.resize(3 * TILE_W + 70, 2 * TILE_H + 110)
        self._entries = []
        self._title_text = ""
        self._tiles = {}
        self._big_key = None
        self._last_draw = 0.0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._redraw)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self._btn_back = QPushButton("All signals")
        self._btn_back.setToolTip("Back to the grid of every signal")
        self._btn_back.clicked.connect(lambda: self.show_signal(None))
        self._btn_back.hide()
        head.addWidget(self._btn_back)
        self._lbl_title = QLabel("")
        self._lbl_title.setStyleSheet("font-weight:700;color:#1565C0;font-size:12px;")
        self._lbl_title.setWordWrap(True)
        head.addWidget(self._lbl_title, stretch=1)
        lay.addLayout(head)

        self._stack = QStackedWidget()
        lay.addWidget(self._stack, stretch=1)

        # Page 0: the grid.
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._grid_host = QWidget()
        self._grid_host.setObjectName("fullStatsGrid")
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(8)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._scroll.setWidget(self._grid_host)
        self._stack.addWidget(self._scroll)

        # Page 1: one signal, big.
        big = QFrame()
        big.setObjectName("statBig")
        big.setStyleSheet("QFrame#statBig{background:#ffffff;border:1px solid #cfcfcf;"
                          "border-radius:4px;}")
        bl = QVBoxLayout(big)
        bl.setContentsMargins(8, 6, 8, 6)
        self._big_title = QLabel("")
        self._big_title.setStyleSheet("font-weight:700;font-size:14px;")
        bl.addWidget(self._big_title)
        body = QHBoxLayout()
        self._big_canvas = _SignalCanvas()
        body.addWidget(self._big_canvas, stretch=1)
        self._big_nums = QVBoxLayout()
        self._big_nums.setContentsMargins(6, 0, 0, 0)
        nums_host = QWidget()
        nums_host.setObjectName("statNums")
        nums_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nums_host.setStyleSheet("QWidget#statNums{background:transparent;}")
        nums_host.setFixedWidth(250)
        nums_host.setLayout(self._big_nums)
        body.addWidget(nums_host)
        bl.addLayout(body, stretch=1)
        self._stack.addWidget(big)

        self._lbl_empty = QLabel("")
        self._lbl_empty.setStyleSheet("color:#555;font-size:12px;padding:20px;")
        self._lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._stack.addWidget(self._lbl_empty)

    # ── data in ──────────────────────────────────────────────────────────────
    def set_data(self, entries, title=""):
        """New numbers (a new selection, a live tick). Drawn at once the first
        time, then at most every REDRAW_MIN_S seconds."""
        self._entries = list(entries or [])
        self._title_text = title or ""
        wait = REDRAW_MIN_S - (time.monotonic() - self._last_draw)
        if wait <= 0 or not self._tiles:
            self._timer.start(0)
        elif not self._timer.isActive():
            self._timer.start(int(wait * 1000))

    def set_waiting(self, text, title=""):
        """No numbers yet (every sample of the selection is being read)."""
        self._entries = []
        self._title_text = title or ""
        self._lbl_title.setText(self._title_text)
        self._lbl_empty.setText(text)
        self._btn_back.hide()
        self._stack.setCurrentWidget(self._lbl_empty)

    def entries(self):
        return list(self._entries)

    # ── drawing ──────────────────────────────────────────────────────────────
    def _redraw(self):
        self._last_draw = time.monotonic()
        self._lbl_title.setText(self._title_text)
        if not self._entries:
            self._lbl_empty.setText("No selection. Drag with the left button "
                                    "over the graph to select a stretch.")
            self._btn_back.hide()
            self._stack.setCurrentWidget(self._lbl_empty)
            return
        keys = [e.get("key") for e in self._entries]
        if list(self._tiles) != keys:
            for t in self._tiles.values():
                t.setParent(None)
                t.deleteLater()
            self._tiles = {}
            for e in self._entries:
                self._tiles[e.get("key")] = _Tile(e, self.show_signal)
            self._relayout()
        else:
            for e in self._entries:
                self._tiles[e.get("key")].update_entry(e)
        if self._big_key is not None and self._big_key not in self._tiles:
            self._big_key = None
        self.show_signal(self._big_key)

    def show_signal(self, key):
        """One signal on the whole window (key), or the grid (None)."""
        self._big_key = key
        entry = next((e for e in self._entries if e.get("key") == key), None)
        if key is None or entry is None:
            self._big_key = None
            self._btn_back.hide()
            self._stack.setCurrentWidget(self._scroll)
            return
        color = entry.get("color") or "#1f77b4"
        self._big_title.setText(entry.get("name", ""))
        self._big_title.setStyleSheet(
            f"font-weight:700;font-size:14px;color:{color};")
        draw_signal(self._big_canvas.figure, entry, big=True)
        self._big_canvas.draw_idle()
        while self._big_nums.count():
            it = self._big_nums.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        rows = numbers_of(entry.get("t_ns", []), entry.get("v", []),
                          entry.get("states"))
        for lbl, val, tip in rows:
            row = QLabel(f"<span style='color:#555'>{lbl}:</span>  <b>{val}</b>")
            row.setStyleSheet("color:#111;font-size:12px;")
            row.setToolTip(tip)
            row.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._big_nums.addWidget(row)
        self._big_nums.addStretch()
        self._btn_back.show()
        self._stack.setCurrentIndex(1)

    def _relayout(self):
        """Tiles in as many columns as the window is wide."""
        while self._grid.count():
            self._grid.takeAt(0)
        avail = max(TILE_W, self._scroll.viewport().width())
        cols = max(1, int((avail + 8) // (TILE_W + 8)))
        for i, key in enumerate(self._tiles):
            self._grid.addWidget(self._tiles[key], i // cols, i % cols)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self._tiles:
            self._relayout()
