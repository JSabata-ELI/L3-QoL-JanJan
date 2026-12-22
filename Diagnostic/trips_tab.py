"""The Trips tab: every Warning/Alarm episode the PV Monitor recorded.

Top: filters (period, level, group, name), the totals line and Export CSV.
Middle: one row per trip, newest first, any column sortable.
Bottom left: one row per PV — how many trips, how long, the longest, the
last one. Double-click a PV there to show only its trips.
Bottom right: trips per day, Warning and Alarm stacked.

The record itself lives in trips.py and is filled by monitor_tab (one
`_note_trip` per PV per poll). This module only reads it.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QTimer,
)
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout,
    QHeaderView,
    QLabel, QLineEdit, QMessageBox, QSplitter, QTableView, QVBoxLayout,
    QWidget,
)

import matplotlib.dates as mdates
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

import cpva_api as api
import monitor_tab as mt
import trips as tl

_SORT = Qt.ItemDataRole.UserRole + 1
_TABLE_STYLE = (
    "QTableView { background:#ffffff; color:#111; gridline-color:#ddd; "
    "selection-background-color:#2f6fb5; selection-color:#ffffff; }"
    "QHeaderView::section { background:#e3e3e3; color:#111; "
    "font-weight:600; padding:4px; border:1px solid #c8c8c8; }")
_LEVEL_BG = {tl.WARNING: QColor(mt.WARN_CELL_COLOR),
             tl.ALARM: QColor(mt.ALARM_COLOR)}

DAY_NS = 86400 * 10**9
PERIODS = (("Last 24 hours", 1), ("Last 7 days", 7), ("Last 30 days", 30),
           ("Last 365 days", 365), ("Everything", None),
           ("Picked days", "picked"))
LEVELS = (("Warning and Alarm", None), ("Alarm only", tl.ALARM),
          ("Warning only", tl.WARNING))


def _with_units(x, units: str) -> str:
    s = tl.fmt_num(x)
    return f"{s} {units}".strip() if s else ""


def _short_time(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, tl.TZ).strftime("%d.%m.%Y %H:%M")


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class TripModel(QAbstractTableModel):
    COLS = ("Start", "End", "Duration", "Display name", "Group", "Level",
            "Worst value", "Limit", "Time in Alarm", "Messages", "Rule", "PV")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tl.Trip] = []
        self.now = api.now_ns()

    def set_rows(self, rows, now):
        self.beginResetModel()
        self.rows, self.now = list(rows), now
        self.endResetModel()

    def touch(self, now):
        """Durations of ongoing trips move on; nothing else changes."""
        self.now = now
        if self.rows:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self.rows) - 1,
                                             len(self.COLS) - 1))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.COLS)

    def headerData(self, s, orient, role=Qt.DisplayRole):
        if orient == Qt.Horizontal and role == Qt.DisplayRole:
            return self.COLS[s]
        return None

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        t, c = self.rows[idx.row()], idx.column()
        name = self.COLS[c]
        if role == Qt.DisplayRole:
            return self._text(t, name)
        if role == _SORT:
            return self._key(t, name)
        if name == "Level":
            if role == Qt.BackgroundRole:
                return _LEVEL_BG.get(t.level)
            if role == Qt.ForegroundRole:
                return QColor("#ffffff")
        if role == Qt.FontRole and (
                (name == "End" and t.ongoing) or name == "Level"):
            f = QFont()
            f.setBold(True)
            return f
        if role == Qt.ForegroundRole and name == "End" and t.ongoing:
            return QColor(mt.ALARM_COLOR)
        if role == Qt.ToolTipRole:
            return self._tip(t)
        if role == Qt.TextAlignmentRole and name in (
                "Duration", "Worst value", "Limit", "Time in Alarm",
                "Messages"):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def _text(self, t: tl.Trip, name: str) -> str:
        if name == "Start":
            return _short_time(t.start_ns)
        if name == "End":
            return "ongoing" if t.ongoing else _short_time(t.end_ns)
        if name == "Duration":
            return tl.fmt_span(t.duration_ns(self.now))
        if name == "Display name":
            return t.name
        if name == "Group":
            return t.group
        if name == "Level":
            return tl.LEVEL_NAME.get(t.level, "?")
        if name == "Worst value":
            return _with_units(t.worst, t.units)
        if name == "Limit":
            arrow = "≥ " if t.side == "high" else "≤ " if t.side == "low" else ""
            lim = _with_units(t.limit, t.units)
            return f"{arrow}{lim}" if lim else ""
        if name == "Time in Alarm":
            return tl.fmt_span(t.alarm_ns) if t.alarm_ns else ""
        if name == "Messages":
            return str(t.messages)
        if name == "Rule":
            return t.rule or "Global"
        if name == "PV":
            return t.pv
        return ""

    def _key(self, t: tl.Trip, name: str):
        if name == "Start":
            return t.start_ns
        if name == "End":
            return t.end_ns or 2**62
        if name == "Duration":
            return t.duration_ns(self.now)
        if name == "Level":
            return t.level
        if name == "Worst value":
            return t.worst if t.worst is not None else float("-inf")
        if name == "Limit":
            return t.limit if t.limit is not None else float("-inf")
        if name == "Time in Alarm":
            return t.alarm_ns
        if name == "Messages":
            return t.messages
        return self._text(t, name).lower()

    def _tip(self, t: tl.Trip) -> str:
        lines = [f"{t.name}  ({t.pv})",
                 f"{tl.fmt_time(t.start_ns)} → "
                 + ("still going" if t.ongoing else tl.fmt_time(t.end_ns)),
                 f"Lowest {_with_units(t.vmin, t.units)}, "
                 f"highest {_with_units(t.vmax, t.units)} while outside "
                 "the limits"]
        if t.note:
            lines.append(f"Ended: {t.note}")
        return "\n".join(lines)


class StatsModel(QAbstractTableModel):
    COLS = ("Display name", "Group", "Trips", "Alarm", "Warning",
            "Total time", "Longest", "Average", "Time in Alarm", "Messages",
            "Last trip")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tl.PVStats] = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.COLS)

    def headerData(self, s, orient, role=Qt.DisplayRole):
        if orient == Qt.Horizontal and role == Qt.DisplayRole:
            return self.COLS[s]
        return None

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        s, name = self.rows[idx.row()], self.COLS[idx.column()]
        vals = {
            "Display name": (s.name, s.name.lower()),
            "Group": (s.group, s.group.lower()),
            "Trips": (str(s.trips) + (f" ({s.ongoing} going)" if s.ongoing
                                      else ""), s.trips),
            "Alarm": (str(s.alarms), s.alarms),
            "Warning": (str(s.warnings), s.warnings),
            "Total time": (tl.fmt_span(s.total_ns), s.total_ns),
            "Longest": (tl.fmt_span(s.longest_ns), s.longest_ns),
            "Average": (tl.fmt_span(s.mean_ns), s.mean_ns),
            "Time in Alarm": (tl.fmt_span(s.alarm_ns) if s.alarm_ns else "",
                              s.alarm_ns),
            "Messages": (str(s.messages), s.messages),
            "Last trip": (_short_time(s.last_start_ns), s.last_start_ns),
        }
        if role == Qt.DisplayRole:
            return vals[name][0]
        if role == _SORT:
            return vals[name][1]
        if role == Qt.ToolTipRole:
            return f"{s.name}  ({s.pv}) — double-click to list only its trips"
        if role == Qt.TextAlignmentRole and name not in ("Display name",
                                                         "Group"):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


def _table(model) -> tuple:
    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.setSortRole(_SORT)
    view = QTableView()
    view.setModel(proxy)
    view.setStyleSheet(_TABLE_STYLE)
    view.setSortingEnabled(True)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)
    view.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.verticalHeader().setVisible(False)
    view.setWordWrap(False)
    hh = view.horizontalHeader()
    hh.setSectionResizeMode(QHeaderView.ResizeToContents)
    # The room the columns leave over goes to the last one: no grey strip.
    hh.setStretchLastSection(True)
    hh.setHighlightSections(False)
    return view, proxy


# ---------------------------------------------------------------------------
# Trips per day
# ---------------------------------------------------------------------------

_DAY_STEPS = (1, 2, 3, 4, 5, 7, 10, 14, 30, 61, 91, 182, 365)


class DayChart(QWidget):
    """Stacked bars: Warning trips and Alarm trips that started on each day."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.fig = Figure(figsize=(5, 3), dpi=100, facecolor="#ffffff")
        self.canvas = FigureCanvas(self.fig)
        self.canvas.setMinimumHeight(160)
        lay.addWidget(self.canvas)
        self.ax = self.fig.add_subplot(111)
        self._data = ({}, None, None)
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(60)
        self._redraw.timeout.connect(self._draw)
        self._watch = mt._OnResize(self.canvas, self._redraw.start)

    def set_data(self, counts: dict, first: date | None, last: date | None):
        self._data = (counts, first, last)
        self._draw()

    def _draw(self):
        counts, first, last = self._data
        ax = self.ax
        ax.clear()
        ax.set_facecolor("#ffffff")
        ax.set_title("Trips per day", fontsize=10, color="#111")
        if counts:
            first = min([first] + list(counts) if first else list(counts))
            last = max([last] + list(counts) if last else list(counts))
        if not first or not last:
            ax.text(0.5, 0.5, "No trips in this selection", ha="center",
                    va="center", color="#555", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
            self.canvas.draw_idle()
            return
        days = tl.day_span(first, last)
        xs = [mdates.date2num(datetime(d.year, d.month, d.day)) for d in days]
        warn = [counts.get(d, [0, 0])[0] for d in days]
        alarm = [counts.get(d, [0, 0])[1] for d in days]
        width = 0.8
        ax.bar(xs, warn, width=width, color=mt.WARN_COLOR, label="Warning",
               align="center")
        ax.bar(xs, alarm, width=width, bottom=warn, color=mt.ALARM_COLOR,
               label="Alarm", align="center")
        ax.set_xlim(xs[0] - 0.6, xs[-1] + 0.6)
        top = max((w + a for w, a in zip(warn, alarm)), default=0)
        ax.set_ylim(0, max(1, top) * 1.15)
        ax.yaxis.get_major_locator().set_params(integer=True)
        ax.set_ylabel("Trips", fontsize=9, color="#111")
        self._day_ticks(days)
        ax.tick_params(colors="#111", labelsize=8)
        ax.grid(axis="y", color="#e2e2e2", linewidth=0.8)
        ax.set_axisbelow(True)
        if any(warn) or any(alarm):
            ax.legend(loc="upper left", fontsize=8, frameon=False)
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def _day_ticks(self, days: list):
        """Horizontal 'dd.mm.' labels at a step that fits the width (a tick
        every ~2.5-5 % of the axis), the year under the first and last one
        and under every 1 January."""
        width_px = max(200, self.canvas.width())
        label_px = 44              # "28.11." at 8 pt plus a gap
        max_ticks = max(2, min(40, int(width_px / label_px)))
        step = next((s for s in _DAY_STEPS if len(days) / s <= max_ticks),
                    _DAY_STEPS[-1])
        picked = days[::step]
        if days[-1] not in picked and len(days) > 1:
            # closer than 3/4 of a step: the two labels would touch
            if (days[-1] - picked[-1]).days < max(2, step * 0.75):
                picked[-1] = days[-1]           # no two labels on top of each other
            else:
                picked.append(days[-1])
        labels = []
        for i, d in enumerate(picked):
            year_line = (i == 0 or i == len(picked) - 1
                         or (d.month == 1 and d.day <= step))
            labels.append(d.strftime("%d.%m.") + (f"\n{d.year}" if year_line
                                                  else ""))
        self.ax.set_xticks([mdates.date2num(datetime(d.year, d.month, d.day))
                            for d in picked])
        self.ax.set_xticklabels(labels, rotation=0)


# ---------------------------------------------------------------------------
# The tab
# ---------------------------------------------------------------------------

class TripsTab(QWidget):

    def __init__(self, monitor, parent=None):
        super().__init__(parent)
        self.mon = monitor
        self._picked: list = []          # [(start_ns, end_ns)] from the calendar
        self._seen_version = -1
        self._filter_key = None

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Period"))
        self.period = mt._NoWheelComboBox()
        for label, _v in PERIODS:
            self.period.addItem(label)
        self.period.setCurrentIndex(2)               # last 30 days
        self.period.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.period.setToolTip(
            "Trips that were going at any time in this period. 'Picked days' "
            "uses the days chosen with the Pick days button.")
        row.addWidget(self.period)
        self.btn_days = mt._btn("Pick days", mt.SECONDARY_STYLE)
        self.btn_days.setToolTip(
            "Choose days (and hours) in the calendar: Ctrl+click adds a day, "
            "Ctrl+Shift+click a stretch of days.")
        self.btn_days.clicked.connect(self._pick_days)
        row.addWidget(self.btn_days)
        row.addSpacing(12)
        row.addWidget(QLabel("Level"))
        self.level = mt._NoWheelComboBox()
        for label, _v in LEVELS:
            self.level.addItem(label)
        self.level.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.level.setToolTip("A trip counts as Alarm if it reached Alarm at "
                              "any moment, otherwise as Warning.")
        row.addWidget(self.level)
        row.addSpacing(12)
        row.addWidget(QLabel("Group"))
        self.group = mt._NoWheelComboBox()
        self.group.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        row.addWidget(self.group)
        row.addSpacing(12)
        row.addWidget(QLabel("Name"))
        self.text = QLineEdit()
        self.text.setPlaceholderText("name or PV")
        self.text.setClearButtonEnabled(True)
        self.text.setFixedWidth(
            self.text.fontMetrics().horizontalAdvance("name or PV") + 60)
        self.text.setToolTip(
            "Only the trips whose display name or PV name contains every word "
            "typed here (any case) — a part of a name gives every PV it fits.")
        row.addWidget(self.text)
        row.addSpacing(12)
        self.btn_csv = mt._btn("Export CSV", mt.SECONDARY_STYLE)
        self.btn_csv.setToolTip(
            "Save the trips listed below (with the filters applied) as a CSV "
            "file that Excel opens directly.")
        self.btn_csv.clicked.connect(self._export)
        row.addWidget(self.btn_csv)
        row.addStretch(1)
        root.addLayout(row)

        self.summary = QLabel("")
        self.summary.setStyleSheet("color:#111; font-weight:600;")
        root.addWidget(self.summary)

        self.trip_model = TripModel(self)
        self.trip_view, self.trip_proxy = _table(self.trip_model)
        self.trip_view.sortByColumn(0, Qt.DescendingOrder)
        self._keep = mt._KeepColourWhenSelected(self.trip_view)
        self.trip_view.setItemDelegateForColumn(
            TripModel.COLS.index("Level"), self._keep)

        self.stats_model = StatsModel(self)
        self.stats_view, self.stats_proxy = _table(self.stats_model)
        self.stats_view.sortByColumn(2, Qt.DescendingOrder)
        self.stats_view.doubleClicked.connect(self._stats_double_clicked)

        self.chart = DayChart(self)

        bottom = QSplitter(Qt.Horizontal)
        stats_box = QWidget()
        sl = QVBoxLayout(stats_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(2)
        cap = QLabel("Per PV")
        cap.setStyleSheet("color:#111; font-weight:600;")
        sl.addWidget(cap)
        sl.addWidget(self.stats_view, 1)
        bottom.addWidget(stats_box)
        bottom.addWidget(self.chart)
        # The per-PV table gets the room its eleven columns need; the chart
        # takes what is left.
        bottom.setStretchFactor(0, 5)
        bottom.setStretchFactor(1, 2)
        bottom.setSizes([1150, 450])

        split = QSplitter(Qt.Vertical)
        split.addWidget(self.trip_view)
        split.addWidget(bottom)
        split.setSizes([420, 300])
        root.addWidget(split, 1)

        for w in (self.period, self.level, self.group):
            w.currentIndexChanged.connect(self._on_filter)
        self.text.textChanged.connect(self._on_filter)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(5000)
        self._fill_groups()

    # --- filters ----------------------------------------------------------
    def _fill_groups(self):
        groups = sorted({t.group for t in self.mon.all_trips() if t.group}
                        | {p.group for p in self.mon.pvs if p.group})
        cur = self.group.currentText()
        self.group.blockSignals(True)
        self.group.clear()
        self.group.addItem("All groups")
        self.group.addItems(groups)
        i = self.group.findText(cur)
        self.group.setCurrentIndex(max(0, i))
        self.group.blockSignals(False)

    def _windows(self, now: int):
        """(windows for filter_trips, first day, last day) for the period."""
        val = PERIODS[self.period.currentIndex()][1]
        today = tl.local_day(now)
        if val is None:
            return None, None, today
        if val == "picked":
            if not self._picked:
                return [], None, None
            first = tl.local_day(min(w[0] for w in self._picked))
            last = tl.local_day(max(w[1] for w in self._picked) - 1)
            return list(self._picked), first, last
        start = now - val * DAY_NS
        return [(start, now + DAY_NS)], tl.local_day(start), today

    def _pick_days(self):
        try:
            dp = mt._import_daypicker()     # by path: see its docstring
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Pick days",
                                f"The calendar could not be loaded:\n{e}")
            return
        # Whole days unless hours are chosen: a trip at 03:00 is a trip too.
        dlg = dp.DayTimePicker(self, hour_from_init=0, min_from_init=0,
                               hour_to_init=23, min_to_init=59,
                               allow_live=False, title="Trips — days")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._picked = dlg.selected_windows()
        idx = [v for _l, v in PERIODS].index("picked")
        if self.period.currentIndex() == idx:
            self._on_filter()
        else:
            self.period.setCurrentIndex(idx)      # refreshes by itself

    def _on_filter(self, *_a):
        self.refresh(force=True)

    def _stats_double_clicked(self, idx):
        src = self.stats_proxy.mapToSource(idx)
        if src.isValid():
            self.text.setText(self.stats_model.rows[src.row()].name)

    # --- refresh ------------------------------------------------------------
    def showEvent(self, ev):
        super().showEvent(ev)
        self.refresh(force=True)

    def _tick(self):
        if self.isVisible():
            self.refresh()

    def refresh(self, force: bool = False):
        now = api.now_ns()
        version = getattr(self.mon, "_trips_version", 0)
        if not force and version == self._seen_version:
            # Nothing new: only the running clock of ongoing trips moves.
            if any(t.ongoing for t in self.trip_model.rows):
                self.trip_model.touch(now)
                self._fill_stats(now)
            return
        self._seen_version = version
        self._fill_groups()
        windows, first, last = self._windows(now)
        lvl = LEVELS[self.level.currentIndex()][1]
        grp = "" if self.group.currentIndex() <= 0 else self.group.currentText()
        rows = tl.filter_trips(self.mon.all_trips(), now, windows=windows,
                               level=lvl, group=grp, text=self.text.text())
        self.trip_model.set_rows(rows, now)
        self._fill_stats(now)
        self.chart.set_data(tl.per_day(rows), first, last)

    def _fill_stats(self, now: int):
        rows = self.trip_model.rows
        self.stats_model.set_rows(tl.stats_by_pv(rows, now))
        tot = tl.totals(rows, now)
        if not tot["trips"]:
            text = "No trips in this selection."
            if PERIODS[self.period.currentIndex()][1] == "picked" \
                    and not self._picked:
                text = "No days picked yet — use Pick days."
        else:
            parts = [f"{tot['trips']} trip{'s' if tot['trips'] != 1 else ''}"
                     f" on {tot['pvs']} PV{'s' if tot['pvs'] != 1 else ''}",
                     f"{tot['alarms']} Alarm", f"{tot['warnings']} Warning",
                     f"{tl.fmt_span(tot['total_ns'])} outside the limits "
                     "in total",
                     f"{tot['messages']} messages sent"]
            if tot["ongoing"]:
                parts.append(f"{tot['ongoing']} still going")
            text = "  ·  ".join(parts)
        self.summary.setText(text)

    # --- export -------------------------------------------------------------
    def _export(self):
        rows = sorted(self.trip_model.rows, key=lambda t: t.start_ns)
        if not rows:
            QMessageBox.information(self, "Export CSV",
                                    "There are no trips to export.")
            return
        folder = Path.home() / "Downloads"
        name = f"trips_{datetime.now(tl.TZ).strftime('%Y%m%d_%H%M')}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export trips", str(folder / name), "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(tl.to_csv(rows, api.now_ns()))
        except OSError as e:
            QMessageBox.warning(self, "Export CSV",
                                f"The file could not be written:\n{e}")
            return
        self.mon._log(f"Exported {len(rows)} trip(s) to {path}")
