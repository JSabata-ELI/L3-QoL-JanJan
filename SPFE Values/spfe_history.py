"""
spfe_history.py  --  the History window: one number of the log, as dots in time.

Every recorded moment is one dot: X is the moment's date and time, Y the value.
The dots are coloured by the moment they belong to (Morning, At the end, other
times) and each kind can be switched off, so "only the mornings" is one click.

Nothing here reads the network: the rows are the ones the main window already
holds in memory, and the reference range is the one it already uses for the
colours of the table.

The time axis follows the house rule used by every program of the suite (the
same helpers as Pulser Monitor's): horizontal labels, a tick every 2.5-5 % of
the axis on round local times, the date on a second line under the first tick
of each day.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import matplotlib
import matplotlib.dates as mdates
import matplotlib.ticker
import numpy as np
from matplotlib.backends.backend_qtagg import (
    FigureCanvasQTAgg, NavigationToolbar2QT,
)
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)

import spfe_limits as limits
import spfe_store as store
from spfe_store import SLOT_EVENING, SLOT_MORNING

try:                                   # inside CSS Logger
    from cpva_core import TZ_PRAGUE
except ImportError:                    # standalone
    from spfe_core import TZ_PRAGUE

_PLOT_TZ = TZ_PRAGUE

# The three kinds of moment, each with its own colour. Dark enough to read as
# dots on white; never left to matplotlib's colour cycle.
KIND_MORNING = "morning"
KIND_EVENING = "evening"
KIND_OTHER = "other"
KIND_COLOURS = {
    KIND_MORNING: "#1565C0",
    KIND_EVENING: "#E65100",
    KIND_OTHER: "#616161",
}
KIND_NAMES = {
    KIND_MORNING: "Morning",
    KIND_EVENING: "At the end",
    KIND_OTHER: "Other times",
}

# The periods offered, in days; None is everything in the log.
PERIODS = (("Last 30 days", 30), ("Last 90 days", 90),
           ("Last year", 365), ("All", None))

INK = "#111111"
INK_MUTED = "#666666"
PAPER = "#FFFFFF"
GROUND = "#F5F5F5"
REF_EDGE = "#C62828"
REF_FILL = "#C8E6C9"


# ── what can be plotted ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class Quantity:
    """One entry of the Quantity box."""
    name: str                   # as the box shows it
    column: str = ""            # a CSV column, for a recorded number
    setup_kind: str = ""        # or a setup line: its kind ...
    setup_label: str = ""       # ... and its label
    unit: str = ""


def quantities(fields: store.Fields, setups: dict) -> list[Quantity]:
    """Every number the log can show: each number of each row, then every
    Spider / GDD line that was ever set, by its label."""
    out: list[Quantity] = []
    for row in fields.rows:
        if row.is_text or row.setup:
            continue
        for col in row.columns:
            part = row.part_label(col)
            name = row.base_label + (f" {part}" if part else "")
            if row.group and row.group not in name:
                name = f"{row.group} - {name}"
            out.append(Quantity(name=name, column=col, unit=row.unit))
    for kind, sdef in fields.setups.items():
        labels: list[str] = [lab for lab, _v in sdef.initial if lab]
        for key in sorted(setups):
            entry = setups[key] or {}
            for lab, _v in store._clean_lines((entry.get("rows") or {}).get(kind)):
                if lab and lab not in labels:
                    labels.append(lab)
        for lab in labels:
            out.append(Quantity(name=f"{sdef.label} - {lab}", setup_kind=kind,
                                setup_label=lab, unit=sdef.unit))
    return out


def kind_of(slot: str) -> str:
    if slot == SLOT_MORNING:
        return KIND_MORNING
    if slot == SLOT_EVENING:
        return KIND_EVENING
    return KIND_OTHER


def _number(text) -> float | None:
    return limits.as_number(text)


def points(rows: list[dict], q: Quantity, *, fields: store.Fields,
           setups: dict, kinds: set[str], since: date | None
           ) -> list[tuple[datetime, float, str]]:
    """(when, value, kind) of every recorded moment that has a value for `q`,
    is of one of `kinds` and falls on or after `since`. Sorted by time."""
    out = []
    setup_cache: dict[date, dict] = {}
    for r in rows:
        stamp = str(r.get("datetime", ""))
        try:
            when = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=_PLOT_TZ)
        except ValueError:
            continue
        if since is not None and when.date() < since:
            continue
        kind = kind_of(str(r.get("slot", "")))
        if kind not in kinds:
            continue
        if q.column:
            v = _number(r.get(q.column, ""))
        else:
            day = when.date()
            if day not in setup_cache:
                setup_cache[day] = store.setup_for(setups, fields, day)
            lines = setup_cache[day].get(q.setup_kind, [])
            v = next((_number(val) for lab, val in lines
                      if lab == q.setup_label), None)
        if v is None:
            continue
        out.append((when, v, kind))
    out.sort(key=lambda p: p[0])
    return out


# ── the house time axis (copied from Pulser Monitor, the suite's reference) ──
_TIME_STEPS_MIN = (1 / 60, 2 / 60, 5 / 60, 10 / 60, 15 / 60, 30 / 60,
                   1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360, 720,
                   1440, 2 * 1440, 7 * 1440)
_TIME_STEPS_MON = (1, 2, 3, 6, 12)
_TIME_TICKS_MAX = 40          # 2.5 % of the axis
_TIME_TICKS_MIN = 20          # 5 % of the axis


def _time_ticks(lo_num: float, hi_num: float, px_width: float,
                label_px: float = 58.0) -> list:
    """Round local times (matplotlib date numbers) for an axis lo..hi."""
    if not (np.isfinite(lo_num) and np.isfinite(hi_num)) or hi_num <= lo_num:
        return []
    span_min = (hi_num - lo_num) * 1440.0
    step = None
    for s in _TIME_STEPS_MIN:
        lp = label_px * (1.5 if s < 1 else 1.3 if s >= 1440 else 1.0)
        n_max = max(2, min(_TIME_TICKS_MAX, int(px_width // max(lp, 1.0))))
        if span_min / s <= n_max - 1:
            step = s
            break
    if step is None:
        n_max = max(2, min(_TIME_TICKS_MAX,
                           int(px_width // max(label_px * 1.3, 1.0))))
        months = span_min / 1440.0 / 30.44
        n_mon = next((m for m in _TIME_STEPS_MON if months / m <= n_max - 1),
                     _TIME_STEPS_MON[-1])
        lo_d = mdates.num2date(lo_num, tz=_PLOT_TZ)
        hi_d = mdates.num2date(hi_num, tz=_PLOT_TZ)
        y, mo = lo_d.year, lo_d.month
        out = []
        while (y, mo) <= (hi_d.year, hi_d.month):
            if (y * 12 + mo - 1) % n_mon == 0:
                v = mdates.date2num(datetime(y, mo, 1, tzinfo=_PLOT_TZ))
                if lo_num <= v <= hi_num:
                    out.append(v)
            mo += 1
            if mo > 12:
                y, mo = y + 1, 1
        return out
    lo_dt = mdates.num2date(lo_num, tz=_PLOT_TZ)
    hi_dt = mdates.num2date(hi_num, tz=_PLOT_TZ)
    out = []
    day = lo_dt.date() - timedelta(days=1)
    last = hi_dt.date()
    if step >= 1440:
        n_days = step // 1440
        while day <= last:
            if day.toordinal() % n_days == 0:
                m = datetime(day.year, day.month, day.day, tzinfo=_PLOT_TZ)
                v = mdates.date2num(m)
                if lo_num <= v <= hi_num:
                    out.append(v)
            day += timedelta(days=1)
        return out
    while day <= last:
        midnight = datetime(day.year, day.month, day.day, tzinfo=_PLOT_TZ)
        step_s = int(round(step * 60))
        since = int((lo_dt - midnight).total_seconds())
        k = (-(-since // step_s)) * step_s if since > 0 else 0
        while k < 86400:
            v = mdates.date2num(midnight + timedelta(seconds=k))
            if v > hi_num:
                break
            if v >= lo_num:
                out.append(v)
            k += step_s
        day += timedelta(days=1)
    return out


def _time_labels(values) -> list:
    """'HH:MM' per tick, the date under each day's first tick (or at both ends
    inside one day). Day-or-coarser steps print the date only."""
    dts = [mdates.num2date(v, tz=_PLOT_TZ) for v in values]
    if not dts:
        return []
    days = [d.date() for d in dts]
    whole_days = len(dts) > 1 and all(d.hour == 0 and d.minute == 0 for d in dts)
    if whole_days:
        return [d.strftime("%d.%m.") + (f"\n{d.year}" if i == 0
                                        or d.year != dts[i - 1].year else "")
                for i, d in enumerate(dts)]
    one_day = len(set(days)) == 1
    secs = any(d.second for d in dts)
    out = []
    for i, d in enumerate(dts):
        hm = d.strftime("%H:%M:%S" if secs else "%H:%M")
        if one_day:
            dated = i == 0 or i == len(dts) - 1
        else:
            dated = i == 0 or days[i] != days[i - 1]
        out.append(f"{hm}\n{d.strftime('%d.%m.')}" if dated else hm)
    return out


class _TimeLocator(matplotlib.ticker.Locator):
    def __call__(self):
        lo, hi = self.axis.get_view_interval()
        return self.tick_values(lo, hi)

    def tick_values(self, vmin, vmax):
        lo, hi = (vmin, vmax) if vmin <= vmax else (vmax, vmin)
        try:
            px = float(self.axis.axes.bbox.width)
            dpi = float(self.axis.axes.figure.dpi)
        except Exception:
            px, dpi = 800.0, 100.0
        try:
            fs = float(self.axis._major_tick_kw.get("labelsize", 0)) or 10.0
        except Exception:
            fs = 10.0
        label_px = fs * dpi / 72.0 * 0.62 * 5 * 1.08
        return _time_ticks(lo, hi, px, label_px)


class _TimeFormatter(matplotlib.ticker.Formatter):
    def __init__(self):
        self._labels = {}

    def format_ticks(self, values):
        labels = _time_labels(list(values))
        self._labels = dict(zip(values, labels))
        return labels

    def __call__(self, x, pos=None):
        if x in self._labels:
            return self._labels[x]
        return mdates.num2date(x, tz=_PLOT_TZ).strftime("%d.%m. %H:%M")


def _time_axis(ax) -> None:
    ax.xaxis.set_major_locator(_TimeLocator())
    ax.xaxis.set_major_formatter(_TimeFormatter())
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.tick_params(axis="x", labelrotation=0)


# ── the toolbar, with icons that stay dark (as in Image Tools) ───────────────
def _make_toolbar(canvas, parent=None):
    """matplotlib's toolbar with its icons repainted in a fixed dark ink: left
    to the palette they come out white on the light panel."""
    host = QWidget(parent)
    hp = host.palette()
    hp.setColor(QPalette.ColorRole.Window, QColor("#f0f0f0"))
    hp.setColor(QPalette.ColorRole.Button, QColor("#f0f0f0"))
    hp.setColor(QPalette.ColorRole.WindowText, QColor("#202020"))
    hp.setColor(QPalette.ColorRole.ButtonText, QColor("#202020"))
    host.setPalette(hp)
    toolbar = NavigationToolbar2QT(canvas, host)
    toolbar.setStyleSheet(
        "QToolBar { background: #f0f0f0; border: none; spacing: 1px; }"
        "QToolButton { background: transparent; padding: 3px; }"
        "QToolButton:hover { background: #e8f0fe; border-radius: 3px; }"
        "QToolButton:checked { background: #bbd4f8; border-radius: 3px; }"
        "QToolButton:checked:hover { background: #a8c6f5; border-radius: 3px; }"
        "QLabel { color: #202020; }")
    _repaint_toolbar_icons(toolbar)
    host.setFixedSize(0, 0)
    host.hide()
    return toolbar


def _repaint_toolbar_icons(toolbar, ink: str = "#1e2530",
                           ink_off: str = "#9aa0a8") -> None:
    try:
        from matplotlib import cbook
    except Exception:
        return
    by_text = {a.text(): a for a in toolbar.actions() if a.text()}
    for item in getattr(toolbar, "toolitems", ()):
        text, _tip, image_file, _cb = item
        act = by_text.get(text)
        if act is None or not image_file:
            continue
        try:
            path = cbook._get_data_path("images", image_file + ".png")
            large = path.with_name(path.name.replace(".png", "_large.png"))
            base = QPixmap(str(large if large.exists() else path))
            if base.isNull():
                continue
            icon = QIcon()
            for mode, col in ((QIcon.Mode.Normal, ink), (QIcon.Mode.Active, ink),
                              (QIcon.Mode.Selected, ink),
                              (QIcon.Mode.Disabled, ink_off)):
                pm = QPixmap(base.size())
                pm.fill(Qt.GlobalColor.transparent)
                p = QPainter(pm)
                p.drawPixmap(0, 0, base)
                p.setCompositionMode(
                    QPainter.CompositionMode.CompositionMode_SourceIn)
                p.fillRect(pm.rect(), QColor(col))
                p.end()
                for state in (QIcon.State.Off, QIcon.State.On):
                    icon.addPixmap(pm, mode, state)
            act.setIcon(icon)
        except Exception:
            continue


# ── the window ───────────────────────────────────────────────────────────────
_LABEL = f"color:{INK};font-weight:700;"
# The combo boxes: the box itself is styled, its drop-down part is NOT -- a
# styled drop-down loses its arrow.
_COMBO = (f"QComboBox{{background:{PAPER};color:{INK};border:1px solid #9A9A9A;"
          "border-radius:2px;padding:2px 6px;font-size:10pt;}"
          f"QComboBox QAbstractItemView{{background:{PAPER};color:{INK};"
          "selection-background-color:#CFE3FF;selection-color:#111111;}")


def _check_style(colour: str) -> str:
    return (f"QCheckBox{{color:{colour};font-weight:700;spacing:5px;}}"
            f"QCheckBox::indicator{{width:14px;height:14px;"
            f"border:1px solid #6E6E6E;background:{PAPER};}}"
            f"QCheckBox::indicator:checked{{background:{colour};"
            f"border:1px solid {colour};}}")


class HistoryWindow(QDialog):
    """Built once by the main window and then only hidden and shown again."""

    def __init__(self, owner, *, ground_style: str, button_style: str,
                 palette_fn=None):
        super().__init__(owner)
        self._owner = owner
        self.setWindowTitle("History")
        self.resize(1100, 640)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFont(owner.font())
        if palette_fn is not None:
            self.setPalette(palette_fn(self.palette()))
        self.setStyleSheet(ground_style)
        self._quantities: list[Quantity] = []
        self._shown: list[tuple[datetime, float, str]] = []
        self._annot = None

        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(6)
        lbl = QLabel("Quantity")
        lbl.setStyleSheet(_LABEL)
        row.addWidget(lbl)
        self.cmb_quantity = QComboBox()
        self.cmb_quantity.setStyleSheet(_COMBO)
        self.cmb_quantity.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_quantity.setMaxVisibleItems(30)
        self.cmb_quantity.currentIndexChanged.connect(self.redraw)
        row.addWidget(self.cmb_quantity)
        row.addSpacing(14)

        self.chk: dict[str, QCheckBox] = {}
        for kind in (KIND_MORNING, KIND_EVENING, KIND_OTHER):
            cb = QCheckBox(KIND_NAMES[kind])
            cb.setChecked(True)
            cb.setStyleSheet(_check_style(KIND_COLOURS[kind]))
            cb.toggled.connect(self.redraw)
            self.chk[kind] = cb
            row.addWidget(cb)
        row.addSpacing(14)

        lbl = QLabel("Period")
        lbl.setStyleSheet(_LABEL)
        row.addWidget(lbl)
        self.cmb_period = QComboBox()
        self.cmb_period.setStyleSheet(_COMBO)
        self.cmb_period.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        for text, days in PERIODS:
            self.cmb_period.addItem(text, days)
        self.cmb_period.setCurrentIndex(1)
        self.cmb_period.currentIndexChanged.connect(self.redraw)
        row.addWidget(self.cmb_period)
        row.addStretch(1)
        v.addLayout(row)

        self.figure = Figure(figsize=(10, 5), dpi=100, facecolor=PAPER)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.ax = self.figure.add_subplot(111)
        self.toolbar = _make_toolbar(self.canvas, self)
        v.addWidget(self.toolbar)
        v.addWidget(self.canvas, 1)
        self.canvas.mpl_connect("motion_notify_event", self._on_hover)

        foot = QHBoxLayout()
        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet(f"color:{INK_MUTED};")
        foot.addWidget(self.lbl_count)
        foot.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setStyleSheet(button_style)
        btn_close.clicked.connect(self.hide)
        foot.addWidget(btn_close)
        v.addLayout(foot)

    # -- data --------------------------------------------------------------
    def reload(self) -> None:
        """Fill the Quantity box from what the program knows now, keeping the
        quantity that was picked, then draw."""
        owner = self._owner
        picked = self.cmb_quantity.currentText()
        self._quantities = quantities(owner.fields,
                                      owner.store.setups_cached())
        self.cmb_quantity.blockSignals(True)
        self.cmb_quantity.clear()
        for q in self._quantities:
            self.cmb_quantity.addItem(q.name)
        idx = self.cmb_quantity.findText(picked) if picked else -1
        if idx < 0:
            # DAZZ2 first when nothing was picked: the number this window was
            # asked for in the first place.
            idx = next((i for i, q in enumerate(self._quantities)
                        if "dazz2" in q.column.lower()), 0)
        self.cmb_quantity.setCurrentIndex(max(0, idx))
        self.cmb_quantity.blockSignals(False)
        self.redraw()

    def _since(self) -> date | None:
        days = self.cmb_period.currentData()
        if not days:
            return None
        return datetime.now(_PLOT_TZ).date() - timedelta(days=int(days))

    def current_points(self) -> list[tuple[datetime, float, str]]:
        i = self.cmb_quantity.currentIndex()
        if i < 0 or i >= len(self._quantities):
            return []
        owner = self._owner
        kinds = {k for k, cb in self.chk.items() if cb.isChecked()}
        return points(owner._rows, self._quantities[i], fields=owner.fields,
                      setups=owner.store.setups_cached(), kinds=kinds,
                      since=self._since())

    # -- drawing -----------------------------------------------------------
    def redraw(self, *_args) -> None:
        ax = self.ax
        ax.clear()
        self._annot = None
        ax.set_facecolor(PAPER)
        for side in ("left", "bottom", "right", "top"):
            ax.spines[side].set_color("#9A9A9A")
        ax.tick_params(colors=INK, labelsize=9)
        ax.grid(True, color="#E3E3E3", linewidth=0.8)
        ax.set_axisbelow(True)

        i = self.cmb_quantity.currentIndex()
        q = self._quantities[i] if 0 <= i < len(self._quantities) else None
        pts = self.current_points()
        self._shown = pts
        if q is None or not pts:
            ax.set_xticks([])
            ax.set_yticks([])
            ax.text(0.5, 0.5, "No values for this choice.",
                    transform=ax.transAxes, ha="center", va="center",
                    color=INK_MUTED, fontsize=12)
            self.lbl_count.setText("")
            self.figure.tight_layout()
            self.canvas.draw_idle()
            return

        for kind in (KIND_MORNING, KIND_EVENING, KIND_OTHER):
            sel = [(t, y) for t, y, k in pts if k == kind]
            if not sel:
                continue
            ax.scatter([t for t, _ in sel], [y for _, y in sel], s=26,
                       color=KIND_COLOURS[kind], edgecolors="white",
                       linewidths=0.6, label=f"{KIND_NAMES[kind]} ({len(sel)})",
                       zorder=3)

        if q.column:
            entry = limits.normalise(self._owner._refs.get(q.column) or {})
            lo, hi = entry["min"], entry["max"]
            if lo is not None and hi is not None:
                ax.axhspan(lo, hi, color=REF_FILL, alpha=0.45, zorder=1,
                           lw=0)
            for edge in (lo, hi):
                if edge is not None:
                    ax.axhline(edge, color=REF_EDGE, lw=1.0, ls="--", zorder=2)

        _time_axis(ax)
        # A little room either side, so the first and last dot are not on the
        # frame. Set by hand: axhspan must not widen the time axis.
        t0, t1 = pts[0][0], pts[-1][0]
        pad = max((t1 - t0) * 0.02, timedelta(hours=6))
        ax.set_xlim(t0 - pad, t1 + pad)
        unit = f" ({q.unit})" if q.unit else ""
        ax.set_ylabel(q.name + unit, color=INK, fontsize=10)
        leg = ax.legend(loc="upper left", fontsize=9, frameon=True)
        leg.get_frame().set_facecolor(PAPER)
        leg.get_frame().set_edgecolor("#9A9A9A")
        for text in leg.get_texts():
            text.set_color(INK)
        days = len({t.date() for t, _, _ in pts})
        self.lbl_count.setText(f"{len(pts)} values on {days} days, "
                               f"{t0:%d.%m.%Y} - {t1:%d.%m.%Y}.")
        self.figure.tight_layout()
        self.canvas.draw_idle()

    def _on_hover(self, event) -> None:
        """Date, time and value of the dot under the mouse."""
        if event.inaxes is not self.ax or not self._shown:
            if self._annot is not None and self._annot.get_visible():
                self._annot.set_visible(False)
                self.canvas.draw_idle()
            return
        xy = self.ax.transData.transform(
            [(mdates.date2num(t), y) for t, y, _ in self._shown])
        d = np.hypot(xy[:, 0] - event.x, xy[:, 1] - event.y)
        j = int(np.argmin(d))
        if d[j] > 8:
            if self._annot is not None and self._annot.get_visible():
                self._annot.set_visible(False)
                self.canvas.draw_idle()
            return
        t, y, kind = self._shown[j]
        text = f"{t:%d.%m.%Y %H:%M}\n{KIND_NAMES[kind]}: {y:g}"
        if self._annot is None:
            self._annot = self.ax.annotate(
                "", xy=(0, 0), xytext=(10, 10), textcoords="offset points",
                fontsize=9, color=INK, zorder=5,
                bbox=dict(boxstyle="round,pad=0.3", fc="#FFFFE1",
                          ec="#9A9A9A"))
        self._annot.xy = (mdates.date2num(t), y)
        self._annot.set_text(text)
        self._annot.set_visible(True)
        self.canvas.draw_idle()
