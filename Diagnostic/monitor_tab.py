"""
PV Monitor tab for the Diagnostic app.

Watches a user-chosen list of CPVA archiver PVs (temperatures, humidity, …)
against user-set warning/alarm limits and, on a committed state change, sends
an alert to every enabled channel (Email, Webex, Teams). Alerts include a PNG
trend of the offending PV over the last N hours; there is also a manual
"Send plot now" button.

Adapted from the former standalone PV Monitor app: the QMainWindow became this
embeddable QWidget (toolbar -> button row, no statusbar/geometry), the single
TeamsClient became a NotificationHub, and a worker-thread plot renderer +
dispatcher were added so the UI never blocks on network/render.

See cpva_api.py (archiver client) and alerting.py (state machine + notifiers).
"""

from __future__ import annotations

import copy
import json
import os
import re
import socket
import textwrap
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Optional

import numpy as np
from PySide6.QtCore import (
    QAbstractTableModel, QByteArray, QMimeData, QModelIndex, QObject, QRunnable,
    Qt, QThreadPool, QTimer, Signal,
)
from PySide6.QtCore import QEvent, QLocale
from PySide6.QtGui import (
    QColor, QCursor, QFont, QIcon, QPainter, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QComboBox,
    QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QPlainTextEdit, QProgressBar, QProgressDialog, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStyle,
    QStyledItemDelegate, QStyleOptionViewItem, QTableView, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

import chart_history
import cpva_api as api
import shared_pvs
from alerting import (
    AlertEvaluator, AlertLevel, AlertPayload, AlertState, EvalConfig,
    Notification, NotificationHub, Thresholds, Trend, _raw_severity,
    classify_trend, fast_rise_check,
    describe_reason, fmt_duration, write_run_status,
    REPEAT_CHOICES, repeat_text,
)
import bot_commands
import trips as trip_log
import memstats
import notify_provision
import okbase_menu
import system_alerts
from secrets_util import encrypt_secret

# ---------------------------------------------------------------------------
# Shared styles (kept local so this module has no import cycle with main.py)
# ---------------------------------------------------------------------------

BUTTON_STYLE = """
QPushButton {
    background: #1565C0;
    color: white;
    border: none;
    border-radius: 4px;
    padding: 6px 14px;
    font-weight: bold;
}
QPushButton:hover { background: #0D47A1; }
QPushButton:disabled { background: #bbb; color: #888; }
"""

STOP_BUTTON_STYLE = """
QPushButton {
    background: #c0392b;
    color: white;
    border: none;
    border-radius: 4px;
    padding: 6px 14px;
    font-weight: bold;
}
QPushButton:hover { background: #a93226; }
QPushButton:disabled { background: #bbb; color: #888; }
"""

SECONDARY_STYLE = """
QPushButton {
    background: #e8e8e8;
    color: #111;
    border: 1px solid #bbb;
    border-radius: 4px;
    padding: 5px 12px;
}
QPushButton:hover { background: #d8e8ff; }
"""

LOG_STYLE = """
QPlainTextEdit {
    background: #ffffff;
    color: #222;
    font-family: Consolas, monospace;
    font-size: 11px;
    border: 1px solid #ccc;
}
"""


def _btn(label, style=BUTTON_STYLE):
    b = QPushButton(label)
    b.setStyleSheet(style)
    return b


class LogWidget(QPlainTextEdit):
    # The log is the one part of this app that grows for as long as it is left
    # open, and it is meant to be left open for weeks. Capping the number of
    # lines Qt keeps means the oldest line drops off instead of the log slowly
    # eating memory; 20 000 lines is far more than a day's worth here.
    MAX_LINES = 20000

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setStyleSheet(LOG_STYLE)
        self.setMaximumBlockCount(self.MAX_LINES)

    def append_line(self, text):
        self.appendPlainText(text)
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())


# ---------------------------------------------------------------------------
# Wheel-safe inputs
# ---------------------------------------------------------------------------
# Spin boxes and combo boxes change their value on mouse-wheel by default,
# which silently edits fields while you scroll a dialog. These variants only
# react to the wheel once the field has keyboard focus (click or Tab into it);
# otherwise the wheel scrolls the surrounding form as expected.

class _NoWheelMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Drop WheelFocus so scrolling over the widget doesn't focus it.
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()   # let the scroll area handle it instead


class _NoWheelSpinBox(_NoWheelMixin, QSpinBox):
    pass


def _point_locale() -> QLocale:
    """Decimal point ".", no thousands separator, and a comma is never read
    as one: on a PC set to US English "22,500" used to become 22500."""
    loc = QLocale.c()
    loc.setNumberOptions(QLocale.OmitGroupSeparator
                         | QLocale.RejectGroupSeparator)
    return loc


class _DecimalCommaMixin:
    """A number box that takes "22,5" and "22.5" alike — both mean 22.5.

    The box works in the C locale (decimal point, no thousands grouping) and
    turns a typed or pasted comma into the decimal point, so the Windows
    region setting can never make a comma mean thousands."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setLocale(_point_locale())

    def keyPressEvent(self, event):
        if event.text() == ",":
            self.lineEdit().insert(".")
            return
        super().keyPressEvent(event)

    def validate(self, text, pos):
        return super().validate(text.replace(",", "."), pos)

    def valueFromText(self, text):
        return super().valueFromText(text.replace(",", "."))

    def fixup(self, text):
        return super().fixup(text.replace(",", "."))


class _NoWheelDoubleSpinBox(_DecimalCommaMixin, _NoWheelMixin, QDoubleSpinBox):
    pass


class _NoWheelComboBox(_NoWheelMixin, QComboBox):
    pass


class _RoomPickCombo(_NoWheelComboBox):
    """A drop-down of the Webex room names, re-read from the rooms table each time it
    opens (a room added or renamed a moment ago is offered). As wide as its text."""

    def __init__(self, names_fn, current: str, parent=None):
        super().__init__(parent)
        self._names_fn = names_fn
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self._fill(current)

    def _fill(self, keep: str):
        names = [n for n in self._names_fn() if n]
        if keep and keep not in names:
            names.insert(0, keep)
        self.blockSignals(True)
        self.clear()
        self.addItems(names)
        if keep:
            self.setCurrentText(keep)
        self.blockSignals(False)

    def showPopup(self):
        self._fill(self.currentText())
        super().showPopup()


class _FitDoubleBox(_NoWheelDoubleSpinBox):
    """A number box as wide as the number it holds (room for two digits at
    least), growing while a longer one is typed. No spin arrows."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.lineEdit().textChanged.connect(lambda _t: self.updateGeometry())

    def sizeHint(self):
        hint = super().sizeHint()
        fm = self.fontMetrics()
        text = self.lineEdit().text() if self.lineEdit() else self.text()
        w = max(fm.horizontalAdvance(text), fm.horizontalAdvance("00"))
        hint.setWidth(w + 18)
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()


class _FitIntBox(_NoWheelSpinBox):
    """_FitDoubleBox for whole numbers: as wide as the number, no arrows."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.lineEdit().textChanged.connect(lambda _t: self.updateGeometry())

    def sizeHint(self):
        hint = super().sizeHint()
        fm = self.fontMetrics()
        text = self.lineEdit().text() if self.lineEdit() else self.text()
        w = max(fm.horizontalAdvance(text), fm.horizontalAdvance("00"))
        hint.setWidth(w + 18)
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()


class _FitSpinBox(_NoWheelSpinBox):
    """A whole-number box with up/down arrows, as wide as its number plus
    the arrows — never a roomy fixed width."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.lineEdit().textChanged.connect(lambda _t: self.updateGeometry())

    def sizeHint(self):
        hint = super().sizeHint()
        fm = self.fontMetrics()
        text = self.lineEdit().text() if self.lineEdit() else self.text()
        w = max(fm.horizontalAdvance(text), fm.horizontalAdvance("00"))
        hint.setWidth(w + 34)
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()


# ---------------------------------------------------------------------------
# Dialog styles (carried over from the original app for dialog widgets)
# ---------------------------------------------------------------------------

PRIMARY, PRIMARY_HOVER = "#1565C0", "#0D47A1"
SUCCESS = "#2E7D32"
DANGER = "#B71C1C"
WARN_COLOR = "#cc6600"
ALARM_COLOR = "#cc2200"
NODATA_COLOR = "#9e9e9e"
BADDATA_COLOR = "#8e24aa"  # out-of-range sensor error (distinct from grey no-data)
# Monitoring stopped: values keep coming in, but nothing is evaluated or sent.
# The State cell keeps its real reading and gets this background instead.
STOPPED_COLOR = "#7f0000"
# The PV keeps delivering the exact same reading (or its newest sample stopped
# advancing): data arrives, but it is not live. Own colour so a frozen PV can't
# be confused with a healthy steady one, with grey no-data or purple bad-data.
FROZEN_COLOR = "#00695c"

_BTN_PRIMARY = (
    "QPushButton { background:#1565C0; color:white; font-weight:700; "
    "padding:7px 10px; border-radius:4px; }"
    "QPushButton:hover { background:#0D47A1; }"
    "QPushButton:disabled { background:#bbb; color:#888; }"
)
_BTN_SUCCESS = (
    "QPushButton { background:#2E7D32; color:white; font-weight:700; "
    "padding:7px 10px; border-radius:4px; }"
    "QPushButton:hover { background:#1B5E20; }"
    "QPushButton:disabled { background:#bbb; color:#888; }"
)
# The quieter button, for the second-choice action beside a primary one. Painted
# rather than left to the theme: this PC runs Windows in dark mode, so an
# unstyled button comes out dark grey text on a dark grey ground.
_BTN_PLAIN = (
    "QPushButton { background:#f2f2f2; color:#111; font-weight:600; "
    "padding:7px 10px; border:1px solid #9a9a9a; border-radius:4px; }"
    "QPushButton:hover { background:#e2e8f0; border-color:#1565C0; }"
    "QPushButton:disabled { background:#e0e0e0; color:#8a8a8a; "
    "border-color:#c0c0c0; }"
)
_CHK_STYLE = """
QCheckBox { spacing: 6px; padding: 2px 4px; font-weight: 600; color: #111; }
QCheckBox::indicator {
    width: 17px; height: 17px;
    border: 2px solid #4a4a4a; border-radius: 3px; background: #fff;
}
QCheckBox::indicator:hover  { border-color: #1565C0; background: #e8f0fe; }
QCheckBox::indicator:checked { border-color: #1565C0; background: #1565C0; }
"""
_GROUP_STYLE = """
QGroupBox {
    font-weight: 700; padding-top: 14px; margin-top: 8px;
    border: 1px solid #ccc; border-radius: 4px;
}
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
"""

# The table's Warning cell carries white text, so it is a darker orange than
# the graph's warning line: #cc6600 under white text was hard to read.
WARN_CELL_COLOR = "#a65200"

_STATE_BG = {
    AlertLevel.OK: QColor("#e6f4ea"),
    AlertLevel.WARNING: QColor(WARN_CELL_COLOR),
    AlertLevel.ALARM: QColor(ALARM_COLOR),
}


class _OnResize(QObject):
    """Calls `fn` whenever the watched widget changes size (event filter)."""

    def __init__(self, widget, fn):
        super().__init__(widget)
        self._fn = fn
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802 - Qt name
        if event.type() == QEvent.Resize:
            self._fn()
        return False


class _KeepColourWhenSelected(QStyledItemDelegate):
    """For the State and Alarm-status cells: a selected row keeps the cell's
    own colour (red Alarm, orange Warning, …) and its own text colour, with a
    blue frame to show the selection — the row's blue selection used to paint
    over exactly the cell that matters most."""

    _FRAME = QColor("#1565C0")

    def paint(self, painter, option, index):
        if not (option.state & QStyle.State_Selected):
            super().paint(painter, option, index)
            return
        bg = index.data(Qt.BackgroundRole)
        if bg is None:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        opt.state &= ~QStyle.State_Selected
        painter.save()
        painter.fillRect(option.rect, QColor(bg))
        painter.restore()
        super().paint(painter, opt, index)
        painter.save()
        pen = QPen(self._FRAME)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
        painter.restore()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

CONFIG_FILE = api.APP_DIR / "monitor_config.json"


def _log_file_path() -> Path:
    """Where the Log tab is also written, so an outage can be looked into
    afterwards. Beside the exe when built; when run from source, in the
    user's local app data (never the source folder, which is on OneDrive)."""
    import sys
    if getattr(sys, "frozen", False):
        return api.APP_DIR / "diagnostic_log.txt"
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Diagnostic" / "diagnostic_log.txt"


# Set when the window closes. Every long archive read asks it between requests,
# so closing does not leave the process running on for minutes — still holding
# the lock that tells Lab Assistant the app is up.
_APP_CLOSING = threading.Event()

LOG_FILE = _log_file_path()
LOG_FILE_MAX_BYTES = 5 * 1024 * 1024   # then moved to .1, which it replaces
_LOG_FILE_LOCK = threading.Lock()


def _append_log_lines(lines: list) -> None:
    """Append lines to LOG_FILE; never raises. Past LOG_FILE_MAX_BYTES the
    file becomes diagnostic_log.1.txt (the previous .1 goes), so at most about
    twice that is kept."""
    with _LOG_FILE_LOCK:
        try:
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            try:
                if LOG_FILE.stat().st_size > LOG_FILE_MAX_BYTES:
                    os.replace(LOG_FILE, LOG_FILE.with_suffix(".1.txt"))
            except OSError:
                pass
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("".join(ln + "\n" for ln in lines))
        except OSError:
            pass


# Log lines are written by one background thread, never by the caller. A built
# copy writes its log beside the exe, and an exe started from the share has its
# log on the share: every Log line then cost the window a stat, an mkdir and an
# append over the network — and a share leg that has gone away blocks one such
# call for tens of seconds (INFRASTRUCTURE.md). Queued, a slow share only
# delays the file; the window keeps running.
import queue as _queue
import atexit as _atexit

_LOG_QUEUE: "_queue.SimpleQueue" = _queue.SimpleQueue()
_LOG_WRITER: list = []          # the writer thread, once started
_LOG_QUEUE_MAX = 20000          # beyond this, lines are dropped (share stuck)


def _log_writer_loop() -> None:
    while True:
        items = [_LOG_QUEUE.get()]
        try:
            while len(items) < 500:
                items.append(_LOG_QUEUE.get_nowait())
        except _queue.Empty:
            pass
        lines = [x for x in items if isinstance(x, str)]
        if lines:
            _append_log_lines(lines)
        for x in items:                 # _log_flush markers: written up to here
            if isinstance(x, threading.Event):
                x.set()


def _log_flush(timeout_s: float = 5.0) -> bool:
    """Wait (bounded) until every line queued so far is in LOG_FILE."""
    if not _LOG_WRITER:
        return True
    done = threading.Event()
    _LOG_QUEUE.put(done)
    return done.wait(timeout_s)


def _write_log_file(line: str) -> None:
    """Queue one line for LOG_FILE; returns at once, never raises."""
    if _LOG_QUEUE.qsize() > _LOG_QUEUE_MAX:
        return
    _LOG_QUEUE.put(line)
    if not _LOG_WRITER:
        t = threading.Thread(target=_log_writer_loop, daemon=True,
                             name="log-file-writer")
        _LOG_WRITER.append(t)
        t.start()


@_atexit.register
def _flush_log_queue() -> None:
    """Write what is still queued when the program ends (the writer is a
    daemon thread and dies with the process)."""
    lines = []
    try:
        while True:
            x = _LOG_QUEUE.get_nowait()
            if isinstance(x, str):
                lines.append(x)
    except _queue.Empty:
        pass
    if lines:
        _append_log_lines(lines)


# One background writer for the program's own files (monitor_config.json,
# bot_history.jsonl). They sit beside the exe, which can be on the share: a
# write there that stalls for tens of seconds used to stall the whole window.
# Jobs run one at a time, in the order given, so the newest config always
# lands last.
_IO_QUEUE: "_queue.SimpleQueue" = _queue.SimpleQueue()
_IO_WRITER: list = []


def _io_writer_loop() -> None:
    while True:
        job = _IO_QUEUE.get()
        try:
            job()
        except Exception as e:  # noqa: BLE001
            _write_log_file(f"Background file write failed: {e!r}")


def _io_submit(job) -> None:
    """Run job() on the file-writer thread; returns at once."""
    _IO_QUEUE.put(job)
    if not _IO_WRITER:
        t = threading.Thread(target=_io_writer_loop, daemon=True,
                             name="file-writer")
        _IO_WRITER.append(t)
        t.start()


def _io_drain(timeout_s: float = 5.0) -> bool:
    """Wait (bounded) until every job queued so far has run. Used on close;
    a share that has gone away cannot hold the program open."""
    done = threading.Event()
    _io_submit(done.set)
    return done.wait(timeout_s)


DEFAULT_SETTINGS = {
    # monitoring
    "poll_interval_s": 30,
    # Max PVs fetched concurrently per poll. The archiver call is I/O-bound
    # HTTP, so a pass's wall-clock is ~ceil(N / this) * per-request time; too
    # low a value makes a pass with many PVs overrun the interval, which skips
    # ticks and makes the table lag (see _PollWorker / _start_poll).
    "poll_max_workers": 24,
    "avg_last_n": 25,
    "sample_window_s": 60,
    "http_timeout_s": 10.0,
    # Reminder of a Warning/Alarm that goes on, for every PV without its own
    # "Repeat message" interval (PVConfig.repeat_minutes). Hourly, asked for
    # 21.12.2026.
    "renotify_cooldown_minutes": 60,
    "recovery_notify": True,
    "debounce_count": 2,
    "settle_minutes": 7.0,
    "stable_seconds": 120,
    # Grace after the limits in force change. A PV with conditional rules gets
    # a different band the moment its dependency PVs move (shot rate down, high
    # power off, chillers being switched off at the end of the day), and the
    # measured value needs time to reach the new band. Alerting for that PV is
    # held for this long after every such change, so the switch itself never
    # raises an alarm — only a value that still misses the new band once the
    # wait is over does. 0 = no grace (alert straight away on the new limits).
    "rule_change_grace_minutes": 20.0,
    # Trend-adaptive reminders: for an already-alarming PV, speed up / slow down
    # the re-notify reminders based on its recent value trend (worsening ->
    # faster, self-correcting -> slower). Only touches the reminder rhythm, not
    # the alert state machine.
    "trend_adaptive_enabled": True,
    "trend_lookback_minutes": 10.0,
    "trend_flat_frac": 0.02,        # < this relative change (old->new) = "flat"
    "trend_speedup_factor": 2.0,    # worsening: reminder cooldown / this
    "trend_slowdown_factor": 2.0,   # improving: reminder cooldown * this
    "history_minutes": 720,
    # Refresh watchdog: how long the program may go without completing a read
    # before everything it shows counts as out of date (status bar, State
    # column, chat replies). Raised automatically when the poll rhythm alone
    # could not meet it — see _refresh_limit_s.
    "refresh_alarm_minutes": 3.5,
    # …and how long a stall has to last before it is also said in the chat.
    # Short stalls are cured by the wedge watchdog in _start_poll seconds
    # later, so announcing those woke people for nothing; a stall this long is
    # not curing itself and nobody would otherwise know the values are frozen.
    # One message when it passes this, one more when reading resumes. 0 = never
    # say it in the chat (marking on screen only).
    "refresh_alert_minutes": 30.0,
    # Data watchdog ("Data connection" message): alerts when every monitored
    # PV fails to fetch data (a network/archiver outage, not a single PV's own
    # no-data). On/off lives here (/datawatchdog); its timings and texts are in
    # system_alerts.json, which is re-read while the program runs.
    "data_watchdog_enabled": True,
    # "Not updating" check: the archiver answers, but its newest sample for this
    # PV stops advancing, so the value shown is old. Reported in the State
    # column and, with frozen_alert_enabled, once per episode over the alert
    # channels. How old the newest sample may get is not a setting of its own —
    # it follows the poll pacing, see _sample_age_limit_s. A value that simply
    # does not change is NOT this fault; that half of the check was removed on
    # 16 Sep 2026, see _update_frozen.
    "frozen_check_enabled": True,
    "frozen_alert_enabled": True,
    # "Rising fast above set point" early warning, for PVs with a set point PV
    # (the chillers' TempSP): one alert when the value is rise_above_sp_c over
    # its set point AND rose at least rise_per_5min_c in the last 5 min; one
    # short message when the rise is over. Silent while the set point sits at
    # rise_shutdown_sp_c — the evening shutdown always sets 15 °C first. See
    # alerting.fast_rise_check for the 4 Nov 2026 DA3 failure it is built on.
    "rise_alert_enabled": True,
    "rise_above_sp_c": 1.0,
    "rise_per_5min_c": 0.3,
    "rise_shutdown_sp_c": 15.0,
    "learn_days_default": 7,
    "warn_k_default": 3.0,
    "alarm_k_default": 5.0,
    # Sensor-error sanity range applied to every PV unless it overrides:
    # readings outside [valid_min_default, valid_max_default] are discarded.
    # None = no bound on that side. The ceiling has two values: pressure PVs
    # (Torr, mbar, Pa, …) use valid_max_pressure_default, everything else
    # (temperatures, flow, unit-less) uses valid_max_default — a ceiling of
    # 80 that suits a chiller threw away a vented chamber's ~800 Torr.
    "valid_min_default": None,
    "valid_max_default": 80.0,
    "valid_max_pressure_default": None,
    # Sensor-error ranges per kind of PV (Settings → "Sensor-error ranges"):
    #   [{"name": "Pressure", "groups": [...], "units": [...],
    #     "min": <float|None>, "max": <float|None>}, ...]
    # A PV takes the first row naming its group or subgroup; failing that, the
    # first row listing its unit; failing that, valid_min_default /
    # valid_max_default above ("everything else"). None on a side = no bound.
    # None as a whole = not set up yet: _seed_valid_ranges builds the rows
    # from the old temperature/pressure fields, so nothing changes on upgrade.
    # valid_max_pressure_default is still written (from the "Pressure" row)
    # for copies of the program older than this table.
    "valid_ranges": None,
    "graph_window_minutes": 60,
    # Graph legend placement, set from the graph's right-click menu. Local-only
    # (a per-user view preference, see SHARE_LOCAL_ONLY_KEYS): "best" lets
    # matplotlib pick the emptiest corner, a fixed corner name pins it there,
    # "outside" parks it beside the plot, "off" hides it, and "custom" uses
    # graph_legend_anchor — the (x, y) in axes fractions the user dragged it to.
    "graph_legend_loc": "best",
    "graph_legend_anchor": [],
    # PV list beside the graph: a fixed, scrollable list of the plotted curves
    # (colour sample + name) shown left of the plot. While it is on, no legend
    # is drawn inside the plot — the two are alternatives, and the list is the
    # default because matplotlib re-picks a "best" legend corner on every
    # redraw, which made the legend appear to jump around. Local-only, like the
    # legend keys above.
    "graph_pv_panel": True,
    # Several graphs side by side (graph right-click menu → Graphs); the default
    # is one graph per unit. "one" draws
    # every unit into one graph (extra units on right-hand axes); "units" gives
    # each unit the graph number in graph_unit_slot ({unit key: 1, 2, …}), a unit
    # missing there getting a graph of its own. graph_grid_units is the per-unit
    # grid switch ({unit key: bool}); a unit missing there gets grid lines when
    # it owns a graph's left axis. Local-only view preferences.
    # "custom" (Graphs → Choose graphs and PVs) draws graph_count graphs and
    # puts each PV into the graph numbered in graph_pv_slot ({PV name: 1, 2,
    # …}); a PV missing there goes to graph 1. Inside one graph each further
    # unit still gets its own right-hand axis.
    "graph_split": "units",
    "graph_unit_slot": {},
    "graph_grid_units": {},
    "graph_count": 2,
    "graph_pv_slot": {},
    "start_monitoring_on_launch": False,
    # alert graph
    "alert_plot_hours": 12,
    # /plot over a long window. plot_max_workers is deliberately well below
    # poll_max_workers: a plot can now run for a minute or more, and it shares
    # both the archiver and the 64-connection pool with the live poll. Let it
    # take too many and a poll pass overruns its interval, which posts a
    # "not refreshed" alert to everyone — an alarm caused by drawing a graph.
    "plot_max_workers": 10,
    "plot_request_budget": 600,     # requests before it samples instead
    "plot_bins": 900,               # points across the picture
    # Resolution of every picture sent to the chat, alert plots included. The
    # figure is 8 x 4 inches, so 600 dpi is 4800 x 2400 px — see CHART_DPI for
    # the measured cost of each setting. One /plot can override it with
    # `; 300dpi`.
    "chart_dpi": 600,
    # channels
    "teams_enabled": True,
    "email_enabled": False,
    "webex_enabled": False,
    # teams
    "teams_webhook_url": "",
    # email
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_security": "starttls",     # none | starttls | ssl
    "smtp_user": "",
    "smtp_password": "",
    "email_from": "",
    "email_contacts": [],   # [{"address":..., "description":..., "enabled":...}, ...]
    # webex
    "webex_mode": "bot",             # webhook | bot  (bot supports the PNG graph)
    "webex_webhook_url": "",
    "webex_bot_token": "",
    "webex_rooms": [],      # [{"name":..., "room_id":..., "enabled":..., "listen":...}, ...]
    # webex two-way commands (bot mode only)
    "webex_commands_enabled": True,
    "webex_command_poll_s": 5,   # <5 s tends to trip Webex HTTP 429 rate limits
    "webex_command_allowlist": [],   # sender emails allowed; empty = anyone in room
    # Muting the alert channels — set from the chat (/channels, /quiet) and,
    # for the rules, in Settings. LOCAL-ONLY like the channels themselves, and
    # deliberately NOT the *_enabled flags above: those come from the build
    # and are never saved, so a mute written into them would be gone after a
    # restart. See bot_commands.channel_hold_reason for how they are judged.
    #   channel_off_until: {"email": <end ns> | "forever"} — manual mutes.
    #   quiet_rules: recurring windows, see bot_commands.parse_quiet_rule.
    #   quiet_rules_enabled: master switch — off suspends every rule at once
    #   without losing them.
    "channel_off_until": {},
    "quiet_rules_enabled": True,
    "quiet_rules": [],
    # canteen menu (/food) — read from the OKbase portal, see okbase_menu.py.
    # LOCAL-ONLY, every one of them: the credentials are this Windows account's
    # DPAPI blobs, and the rest only makes sense next to them.
    "okbase_enabled": False,
    "okbase_base_url": "",          # blank = okbase_menu.BASE_DEFAULT
    "okbase_username": "",
    "okbase_password": "",
    # Which work account to pick in the sign-in window. Two work accounts on one
    # PC is the normal case here, Microsoft always asks which, and only one of
    # them is the one the portal knows — so without this the automatic sign-in
    # stops on a question nobody is watching for.
    "okbase_account": "",
    # Webex addresses allowed to ORDER lunch, not just read the menu. Empty
    # means nobody: the sign-in is one person's, so an order placed with it
    # spends that person's money, and a Webex room is a shared place.
    "okbase_order_emails": [],
    # The unused single-use ordering codes, as one salt plus a fingerprint each
    # (see okbase_menu.new_order_codes). Empty = no order is accepted.
    "okbase_order_codes": {},
    "okbase_session_cookie": "",    # browser JSESSIONID, for Microsoft sign-in
    "okbase_canteen_id": "",        # blank = 1, the canteen this site uses
    "okbase_user_id": "",           # the portal wants it in the query; from a capture
    "okbase_filter": {},            # request body that worked; blank = try them all
    "okbase_timeout_s": 20.0,
    "okbase_refresh_hour": 6,       # local hour of the once-a-day refresh
    # How often the borrowed browser session is touched so it does not idle out.
    # A web session dies of being UNUSED, so this is what turns a paste good for
    # one timeout into one good until the portal restarts.
    "okbase_keepalive_min": 10,
    # The morning "no lunch ordered for today" message (okbase_menu.
    # lunch_reminder_due). Blank address = the work account above.
    "okbase_remind_enabled": True,
    "okbase_remind_hour": 8,
    "okbase_remind_email": "",
    "okbase_remind_sent_day": "",   # written by the app/listener, not typed
    "okbase_remind_skip_until": "",  # `/food skip N`: no reminder up to this day
    # Morning digest to the Webex listen room: the night's alerts, what is still
    # out of limits, mutes in force and alerts that did not go out.
    "digest_enabled": True,
    "digest_hour": 7,
    "digest_sent_day": "",          # written by the app, not typed
    # shared PV list: the list itself, and the shared part of these settings,
    # live on the scratch share (see shared_pvs.py) so every copy of the app
    # monitors the same PVs with the same limits and pacing. These four keys are
    # LOCAL-ONLY (they are what points this PC at the share in the first place)
    # — see SHARE_LOCAL_ONLY_KEYS / shared_settings_subset.
    "shared_pv_list_enabled": True,
    "shared_pv_list_path": "",          # blank = autodetect; folder or full .json
    "shared_pv_list_timeout_s": 3.0,    # max seconds startup may spend on the share
    "_shared_pv_root_cache": "",        # written by the app: last root that worked
}

# Settings that must never leave this PC: the share plumbing (publishing it
# would point every other copy at whichever leg this PC used), plus purely
# personal view preferences that would otherwise reshuffle everyone's graph.
SHARE_LOCAL_ONLY_KEYS = (
    "shared_pv_list_enabled", "shared_pv_list_path", "shared_pv_list_timeout_s",
    "_shared_pv_root_cache",
    "graph_legend_loc", "graph_legend_anchor", "graph_pv_panel",
    "graph_split", "graph_unit_slot", "graph_grid_units",
    "graph_count", "graph_pv_slot",
    # The canteen sign-in is one person's, on one PC: the password is a DPAPI
    # blob that decrypts for this Windows account only, and a session cookie is
    # a live login. Neither has any business on an open scratch share — the
    # menu itself travels instead, in menu_cache.json.
    "okbase_enabled", "okbase_base_url", "okbase_username", "okbase_password",
    "okbase_session_cookie", "okbase_canteen_id", "okbase_user_id",
    "okbase_filter", "okbase_timeout_s", "okbase_refresh_hour",
    "okbase_keepalive_min", "okbase_account", "okbase_order_emails",
    "okbase_order_codes", "okbase_remind_enabled", "okbase_remind_hour",
    "okbase_remind_email", "okbase_remind_sent_day", "okbase_remind_skip_until",
    # The digest goes out from each PC's own copy, through its own channels.
    "digest_enabled", "digest_hour", "digest_sent_day",
    # Channel mutes belong to the channels, which are this PC's (from the
    # build): another copy may alert through different ones.
    "channel_off_until", "quiet_rules_enabled", "quiet_rules",
)


def shared_settings_subset(settings: dict) -> dict:
    """The part of `settings` that travels over the share.

    Everything the Settings dialog configures — poll pacing, debounce/settle,
    re-notify and trend behaviour, learn and valid-range defaults, watchdog,
    graph and alert-plot windows — minus:

      * SHARE_LOCAL_ONLY_KEYS (per-PC plumbing),
      * the notification channels, which come from the build
        (notify_provision) and whose secrets are per-account DPAPI blobs that
        would be useless — and unwelcome — on a scratch share.

    Unknown keys are dropped, so a hand-edited or stale shared file can never
    inject settings this version does not know.
    """
    skip = set(SHARE_LOCAL_ONLY_KEYS) | set(notify_provision.PROVISIONED_KEYS)
    return {k: v for k, v in settings.items()
            if k in DEFAULT_SETTINGS and k not in skip}


# Trailing debounce for publishing to the share. persist() fires on every single
# checkbox click, and an SMB write costs tens to hundreds of ms, so writing
# per-call would stutter the most-used interaction in the tab and republish the
# whole list dozens of times. Coalescing needs no changes at persist()'s many
# call sites.
SHARED_WRITE_DEBOUNCE_MS = 2000
# The LOCAL config is coalesced too, but briefly: a write + fsync on the UI
# thread on every tick of a checkbox made a burst of clicks stutter. Shutdown
# flushes it synchronously, so nothing is lost on close.
LOCAL_WRITE_DEBOUNCE_MS = 400

# --- long-run memory watch --------------------------------------------------
# This app is meant to be left running for weeks, and the thing that fails
# first on a Windows PC left up that long is not RAM but the COMMIT limit
# (RAM + page file, promised across every process): once it is full, nothing
# new starts. So the app's own committed memory and the PC's commit charge are
# shown in the status line and written to the log at intervals — the log line
# is what turns "it feels slower today" into a number that either climbs or
# does not. It doubles as an "I am still alive" heartbeat in the log.
# --- canteen menu (/food) ---------------------------------------------------
# One clock, two jobs (see _menu_tick): the menu itself is fetched at most once
# a calendar day, while the borrowed OKbase sign-in is touched every tick so it
# does not expire from disuse. The tick therefore runs at the keepalive rate
# (`okbase_keepalive_min`), not at the menu's.
MENU_FIRST_LOOK_MS = 30 * 1000            # after the launch has settled
# Only one menu job runs at a time. The thread cannot be cancelled, so if one
# never answers the flag alone would switch the whole feature off for the rest
# of the run — /food would keep repeating the last verdict for ever. After this
# long the missing job is written off and a new one is allowed to start.
MENU_JOB_WEDGE_S = 180.0

MEM_LOG_INTERVAL_MS = 30 * 60 * 1000     # every half hour
MEM_WARN_PCT = 90.0                       # PC commit this full -> warn in the log
MEM_WARN_REPEAT_NS = int(3600e9)          # …and at most once an hour


# Settings no code reads any more; dropped on load so the local file stops
# carrying them (the "value unchanged" check went on 16 Sep 2026, hysteresis
# before that).
RETIRED_SETTINGS = ("frozen_after_minutes", "frozen_min_points",
                    "hysteresis_frac")


def _config_problem(text: str) -> None:
    """A load/save problem of monitor_config.json: a built app has no console,
    so a print() alone was never seen — it goes to the log file as well."""
    line = f"[monitor config] {text}"
    print(line)
    _write_log_file(f"{datetime.now():%Y-%m-%d %H:%M:%S}  ⚠ {line}")


def load_config() -> dict:
    data = {"version": 1, "settings": {}, "pvs": []}
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            data.update(loaded)
        except Exception as e:  # noqa: BLE001 - a bad config must not block launch
            # Not fatal, but no longer invisible: this path silently yields an
            # empty PV list, which used to be indistinguishable from "nothing
            # configured yet".
            _config_problem(f"load failed, using defaults: {e}")
    settings = dict(DEFAULT_SETTINGS)
    settings.update(data.get("settings") or {})
    for k in RETIRED_SETTINGS:
        settings.pop(k, None)
    _migrate_settings(settings)
    # Channels baked into the build win over whatever this PC has locally, so
    # every copy alerts through the same accounts with no per-PC setup (and the
    # local file never has to carry the credentials). See notify_provision.
    settings.update(notify_provision.load())
    # The canteen sign-in belongs to the Windows account, not to this copy of
    # the program — see okbase_menu.OKBASE_KEYS. Overlaid the same way the
    # provisioned channels are, so a rebuild inherits it instead of losing it.
    user_food = okbase_menu.load_user_settings()
    if not user_food:
        # One-time move: it used to be written into this file, beside the
        # program. save_config() no longer keeps it here, so without this the
        # first save after upgrading would throw the sign-in away.
        stale = {k: v for k, v in (data.get("settings") or {}).items()
                 if k in okbase_menu.OKBASE_KEYS}
        if stale:
            okbase_menu.save_user_settings(stale)
            user_food = okbase_menu.load_user_settings()
    settings.update(user_food)
    data["settings"] = settings
    data.setdefault("pvs", [])
    return data


# The units of the two kinds of PV the program started out with, as the seed
# for the "Sensor-error ranges" table. Compared lower-case.
PRESSURE_UNITS = ("pa", "kpa", "mpa", "bar", "mbar", "torr", "mtorr",
                  "psi", "psig", "psia")
TEMPERATURE_UNITS = ("degc", "°c", "c", "k", "degf")


def _seed_valid_ranges(settings: dict) -> bool:
    """Build the sensor-error table from the old fields, once.

    Run after the shared settings are merged, so the seed carries the
    group's own ceilings, not this PC's. True when it built something.
    """
    if settings.get("valid_ranges") is not None:
        return False
    floor = settings.get("valid_min_default")
    settings["valid_ranges"] = [
        {"name": "Pressure", "groups": [], "units": list(PRESSURE_UNITS),
         "min": floor, "max": settings.get("valid_max_pressure_default")},
        {"name": "Temperature", "groups": [],
         "units": list(TEMPERATURE_UNITS),
         "min": floor, "max": settings.get("valid_max_default")},
    ]
    return True


def valid_range_for(settings: dict, group: str, subgroup: str,
                    units: str) -> tuple:
    """(min, max, row name) of the sensor-error range a PV falls under.

    A row naming the PV's group or subgroup wins over a row listing its
    unit — a group is the more deliberate choice ("Helium" says more than
    "psi") — and within each kind the first row wins. No row = the
    "Everything else" pair.
    """
    rows = settings.get("valid_ranges") or []
    names = {(group or "").strip().lower(), (subgroup or "").strip().lower()}
    names.discard("")
    for row in rows:
        if names & {g.strip().lower() for g in row.get("groups") or []}:
            return row.get("min"), row.get("max"), row.get("name") or "?"
    key = (units or "").strip().lower()
    if key:
        for row in rows:
            if key in {u.strip().lower() for u in row.get("units") or []}:
                return row.get("min"), row.get("max"), row.get("name") or "?"
    return (settings.get("valid_min_default"),
            settings.get("valid_max_default"), "Everything else")


def _migrate_settings(settings: dict) -> None:
    """One-time upgrade from the old single-email/single-room schema."""
    if not settings.get("email_contacts") and settings.get("email_recipients"):
        settings["email_contacts"] = [
            {"address": addr, "description": "", "enabled": True}
            for addr in settings["email_recipients"]
        ]
    settings.pop("email_recipients", None)

    if not settings.get("webex_rooms") and settings.get("webex_room_id"):
        settings["webex_rooms"] = [{
            "name": "Main", "room_id": settings["webex_room_id"],
            "enabled": True, "listen": True,
        }]
    settings.pop("webex_room_id", None)


_PROVISIONED_KEYS: Optional[frozenset] = None


def save_config(data: dict) -> None:
    # Never write provisioned channel settings to disk: they are supplied by the
    # build and would otherwise be sitting in a plain JSON next to the exe (and
    # would shadow a later rebuild's values). The blob belongs to the build and
    # cannot change while the program runs, so it is decoded once per session.
    global _PROVISIONED_KEYS
    if _PROVISIONED_KEYS is None:
        _PROVISIONED_KEYS = frozenset(notify_provision.load())
    skip = set(_PROVISIONED_KEYS) | set(okbase_menu.OKBASE_KEYS)
    settings = {k: v for k, v in (data.get("settings") or {}).items()
                if k not in skip}
    data = {**data, "settings": settings}
    try:
        # Atomic: this file is the offline fallback whose PV list can seed the
        # share, and load_config() degrades a truncated file to an empty list.
        shared_pvs.write_json_atomic(CONFIG_FILE, data)
    except Exception as e:  # noqa: BLE001
        _config_problem(f"save failed: {e}")


@dataclass
class PVListChoice:
    """Outcome of deciding which PV list a session runs on.

    ``shared_ok`` is the write guard. False means "this copy is NOT the
    authority, never publish": if the shared list could not be read, writing our
    in-memory list back would overwrite everyone else's list with whatever stale
    copy this PC happened to have.

    ``seed_needed`` is True only when the shared file is missing and we have PVs
    to put there. Republishing an identical list at every launch would bump the
    file's mtime for everyone and make other copies report a phantom conflict.

    ``settings`` is the shared settings block that came with the list, to be laid
    over this PC's local settings. Empty when there was nothing to read.
    """
    pv_dicts: list
    shared_ok: bool
    path: Optional[Path]
    logs: list
    seed_needed: bool = False
    mtime: Optional[float] = None
    settings: dict = field(default_factory=dict)


def load_shared_pv_list(settings: dict, local_pvs: list) -> PVListChoice:
    """Decide which PV list this session runs on (see PVListChoice)."""
    logs: list[str] = []
    res = shared_pvs.load_shared(
        override=str(settings.get("shared_pv_list_path", "") or ""),
        cached_root=str(settings.get("_shared_pv_root_cache", "") or ""),
        timeout_s=float(settings.get("shared_pv_list_timeout_s", 3.0) or 3.0))

    if not res.root:
        logs.append(f"Shared PV list UNAVAILABLE — {res.detail}. Using this PC's "
                    f"local list ({len(local_pvs)} PV(s)); changes will NOT be "
                    f"shared this session.")
        return PVListChoice(local_pvs, False, None, logs)

    settings["_shared_pv_root_cache"] = res.root

    if not res.existed:
        if local_pvs:
            logs.append(f"No shared PV list yet — seeding {res.path} with this "
                        f"PC's {len(local_pvs)} PV(s).")
            return PVListChoice(local_pvs, True, res.path, logs, seed_needed=True)
        logs.append(f"No shared PV list yet and no local PVs — nothing to seed. "
                    f"Will publish to {res.path} once PVs are added.")
        return PVListChoice(local_pvs, True, res.path, logs)

    if res.pvs is None:
        logs.append(f"Shared PV list UNREADABLE — {res.detail}. Using this PC's "
                    f"local list ({len(local_pvs)} PV(s)); it will NOT be "
                    f"overwritten, so the shared file can be repaired by hand.")
        return PVListChoice(local_pvs, False, res.path, logs)

    shared_settings = shared_settings_subset(res.settings or {})
    if shared_settings:
        logs.append(f"Adopted {len(shared_settings)} shared setting(s) "
                    f"(limits, pacing, defaults) from {res.path}.")

    if not res.pvs and local_pvs:
        # The deployed share copy writes its own empty config, so an empty
        # shared list next to a populated local one is far more likely to be
        # that accident than a deliberate "monitor nothing".
        logs.append(f"Shared PV list at {res.path} is EMPTY while this PC has "
                    f"{len(local_pvs)} PV(s) — keeping the local list and NOT "
                    f"publishing, to avoid wiping everyone's PVs. Delete the "
                    f"shared file if you really want to start over.")
        return PVListChoice(local_pvs, False, res.path, logs,
                            settings=shared_settings)

    # A file written by an older version carries no settings block. Publish this
    # PC's once, so the group has a shared baseline from then on (costs one
    # extra write and one phantom-conflict log elsewhere, once).
    seed = not shared_settings and bool(shared_settings_subset(settings))
    if seed:
        logs.append("Shared file has no settings block yet — publishing this "
                    "PC's limits and pacing as the shared baseline.")
    return PVListChoice(res.pvs, True, res.path, logs, mtime=res.mtime,
                        settings=shared_settings, seed_needed=seed)


class _SharedWriteSignals(QObject):
    done = Signal(object)   # (ok, mtime_or_None, was_stale, error)


def _shared_write_job(sig, path, pv_dicts, settings, host, expect_mtime):
    try:
        mtime, stale = shared_pvs.write_shared(
            path, pv_dicts, settings, host, expect_mtime)
        _safe_emit(sig.done.emit, (True, mtime, stale, ""))
    except Exception as e:  # noqa: BLE001 - reported to the UI, never raised
        _safe_emit(sig.done.emit, (False, None, False, str(e)))


def _parse_recipients(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[;,]", text or "") if p.strip()]


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class PVConfig:
    name: str
    display_name: str = ""
    units: str = ""
    group: str = ""
    subgroup: str = ""
    enabled: bool = False
    # Whether the PV is drawn in the trend graph (the 'Show' column).
    show_in_graph: bool = True
    # Default thresholds — used when no conditional profile below matches (the
    # ordinary single-profile case, and the fallback for the gated case).
    warn_low: Optional[float] = None
    warn_high: Optional[float] = None
    alarm_low: Optional[float] = None
    alarm_high: Optional[float] = None
    # Optional state gating on up to two "dependency" PVs (e.g. hall state +
    # sys-rate). ``gate_pvs`` holds their names (0, 1 or 2). ``profiles`` is an
    # ordered list of conditional rules; the first whose conditions all match
    # the current dependency-PV values (and whose thresholds are set) wins,
    # otherwise the default thresholds above apply. Each profile is a dict:
    #   {"label": str,
    #    "conds": [[min, max], ...],   # one [min, max] per entry in gate_pvs
    #    "warn_low", "warn_high", "alarm_low", "alarm_high"}
    # A None edge in a cond means "unbounded on that side"; a [None, None] cond
    # (or a missing one) means "any value" for that dependency.
    gate_pvs: list = field(default_factory=list)
    profiles: list = field(default_factory=list)
    # Sanity range: readings outside [valid_min, valid_max] are treated as
    # sensor errors and dropped (not plotted, not alarmed, excluded from Learn).
    # None on a side = fall back to the global valid_*_default setting.
    valid_min: Optional[float] = None
    valid_max: Optional[float] = None
    # Take part in the frozen-value ("not updating") check. Off for PVs that
    # legitimately hold one value for hours — switch positions, setpoints,
    # enable flags — which would otherwise be reported as stuck for ever.
    frozen_check: bool = True
    # The PV holding this value's set point (a chiller's TempSP). Set = the
    # "rising fast above set point" early warning watches this PV; empty = off.
    setpoint_pv: str = ""
    learned_at: Optional[str] = None
    learn_stats: Optional[dict] = None
    # Snoozed from the chat (/snooze): no alert for this PV goes out until
    # then — an end in ns, or bot_commands.FOREVER; None = not snoozed. Kept on
    # the PV rather than in memory so a restart cannot end a snooze early, and
    # shared with the PV list like `enabled` is.
    snoozed_until: object = None
    snoozed_by: str = ""
    # How often a Warning/Alarm that goes on is repeated in the chat, in
    # minutes: None = the global "Re-notify cooldown" (Settings, hourly by
    # default), 0 = never repeat. The first message and the "Recovered" one
    # are sent as always. Shared with the PV list like the limits are.
    repeat_minutes: Optional[float] = None

    def __post_init__(self):
        if not self.display_name:
            self.display_name = api.shorten_pv_name(self.name)

    def thresholds(self) -> Thresholds:
        """Default thresholds (used when no conditional profile matches)."""
        return Thresholds(self.warn_low, self.warn_high,
                          self.alarm_low, self.alarm_high)

    @staticmethod
    def profile_thresholds(prof: dict) -> Thresholds:
        """Thresholds carried by a conditional profile."""
        return Thresholds(prof.get("warn_low"), prof.get("warn_high"),
                          prof.get("alarm_low"), prof.get("alarm_high"))

    @staticmethod
    def _profile_matches(prof: dict, gate_values: list) -> bool:
        """True if every dependency condition in ``prof`` holds for the current
        dependency-PV values. A [None, None] (or missing) cond is 'any'; a cond
        with a real edge against an unknown (None) value never matches."""
        conds = prof.get("conds") or []
        for i, cond in enumerate(conds):
            lo, hi = (cond + [None, None])[:2] if cond else (None, None)
            if lo is None and hi is None:
                continue                       # 'any value' for this dependency
            gv = gate_values[i] if i < len(gate_values) else None
            if gv is None:
                return False                   # condition set but value unknown
            if lo is not None and gv < lo:
                return False
            if hi is not None and gv > hi:
                return False
        return True

    def match_profile(self, gate_values: list) -> Optional[dict]:
        """First conditional profile whose conditions match and whose thresholds
        are set, else None (caller falls back to the default thresholds)."""
        for prof in self.profiles:
            if (self._profile_matches(prof, gate_values)
                    and self.profile_thresholds(prof).is_active()):
                return prof
        return None

    def to_dict(self) -> dict:
        return {
            "name": self.name, "display_name": self.display_name,
            "units": self.units, "group": self.group,
            "subgroup": self.subgroup, "enabled": self.enabled,
            "show_in_graph": self.show_in_graph,
            "warn_low": self.warn_low, "warn_high": self.warn_high,
            "alarm_low": self.alarm_low, "alarm_high": self.alarm_high,
            "gate_pvs": list(self.gate_pvs),
            "profiles": [dict(p) for p in self.profiles],
            "valid_min": self.valid_min, "valid_max": self.valid_max,
            "frozen_check": self.frozen_check,
            "setpoint_pv": self.setpoint_pv,
            "learned_at": self.learned_at, "learn_stats": self.learn_stats,
            "snoozed_until": self.snoozed_until,
            "snoozed_by": self.snoozed_by,
            "repeat_minutes": self.repeat_minutes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PVConfig":
        gate_pvs, profiles = cls._read_gating(d)
        return cls(
            name=d["name"], display_name=d.get("display_name", ""),
            units=d.get("units", ""), group=d.get("group", ""),
            subgroup=d.get("subgroup", ""),
            enabled=bool(d.get("enabled", False)),
            show_in_graph=bool(d.get("show_in_graph", True)),
            warn_low=d.get("warn_low"), warn_high=d.get("warn_high"),
            alarm_low=d.get("alarm_low"), alarm_high=d.get("alarm_high"),
            gate_pvs=gate_pvs, profiles=profiles,
            valid_min=d.get("valid_min"), valid_max=d.get("valid_max"),
            frozen_check=bool(d.get("frozen_check", True)),
            setpoint_pv=cls._read_setpoint_pv(d),
            learned_at=d.get("learned_at"), learn_stats=d.get("learn_stats"),
            snoozed_until=d.get("snoozed_until"),
            snoozed_by=d.get("snoozed_by") or "",
            repeat_minutes=cls._read_repeat(d.get("repeat_minutes")),
        )

    @staticmethod
    def _read_repeat(v) -> Optional[float]:
        """A stored repeat interval; anything unreadable or negative is the
        global setting, never an error."""
        if v is None or isinstance(v, bool):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f >= 0 else None

    @staticmethod
    def _read_setpoint_pv(d: dict) -> str:
        """The stored set point PV; a chiller saved before the field existed
        gets its own TempSP. The PV list lives on the share, so this is the
        one place the chillers can be switched on for every copy. Once saved,
        the key is present — an emptied box stays empty."""
        if "setpoint_pv" in d:
            return (d.get("setpoint_pv") or "").strip()
        m = re.fullmatch(r"(L3-UTIL-CHL03-00[1-6]):Temp", d.get("name") or "")
        return f"{m.group(1)}:TempSP" if m else ""

    @staticmethod
    def _read_gating(d: dict) -> tuple:
        """Return (gate_pvs, profiles), migrating the old single-gate schema
        (gate_pv + gate_run_* + run_* thresholds) into one profile."""
        if d.get("gate_pvs") is not None or d.get("profiles") is not None:
            return list(d.get("gate_pvs") or []), [dict(p) for p in
                                                   (d.get("profiles") or [])]
        old_gate = d.get("gate_pv") or None
        if not old_gate:
            return [], []
        run_thr = {
            "warn_low": d.get("run_warn_low"), "warn_high": d.get("run_warn_high"),
            "alarm_low": d.get("run_alarm_low"), "alarm_high": d.get("run_alarm_high"),
        }
        if not any(v is not None for v in run_thr.values()):
            return [old_gate], []          # gate existed but had no run limits
        prof = {"label": "running",
                "conds": [[d.get("gate_run_min"), d.get("gate_run_max")]], **run_thr}
        return [old_gate], [prof]


# ---------------------------------------------------------------------------
# Graph history: every archived reading, in numpy arrays
# ---------------------------------------------------------------------------
#
# Until 23 Sep 2026 the graph held one number per poll: the mean of the last
# `avg_last_n` readings. Measured that day on L3-UTIL-CHL03-006 (Utility
# Chiller), that hid the thing the operator was looking for. The PV is written
# 1.09x/s and takes five values all morning - 10.0, 19.9, 20.0, 20.1, 29.9 -
# and dropped to 10.0 three times, for one sample each. The graph drew 19.54,
# 19.56 and 19.20, which are not readings at all: they are 24 twenties and a
# ten over 25, and 23 twenties and two tens over 25. CS Studio showed 10.
#
# The readings were already being fetched: every poll downloads the whole
# `sample_window_s` and throws all but `avg_last_n` of them away. Keeping them
# costs nothing on the network - only memory, which is why the storage below
# is two numpy arrays rather than the deque of tuples it replaces. At the
# measured 45.4 readings/s across the 31 monitored PVs, twelve hours is ~2.0 M
# readings: ~235 MB as Python tuples, ~32 MB as int64 + float64.

# Per-PV ceiling, as a rate, when converting `history_minutes` to a sample
# count. 5 Hz is a 2.6x margin over the fastest PV measured (1.9 Hz gauges).
HISTORY_ASSUMED_MAX_HZ = 5.0
# ...and an absolute ceiling, so one PV suddenly written at 1 kHz cannot eat
# the machine while nobody is looking. 400 k readings is 6.4 MB.
HISTORY_HARD_CAP = 400_000
# Total across all PVs above which the log says so, once.
HISTORY_TOTAL_WARN_BYTES = 256 * 1024 * 1024

# Data older than "History kept", read when the graph's X axis is set to reach
# further back. Held apart from the live history (which keeps pruning to its
# own span) and already reduced to each stretch's extremes as it is read, so
# four days of 31 PVs is ~20 MB rather than ~200 MB of raw readings.
OLDER_MAX_POINTS = 40_000            # per PV
OLDER_MAX_DAYS = 14                  # furthest back one request reaches
OLDER_STALL_NS = int(30 * 60e9)      # a read silent this long is given up on
OLDER_PREVIEW_S = 5.0                # graph updated with the read so far

_EMPTY_T = np.zeros(0, dtype=np.int64)
_EMPTY_V = np.zeros(0, dtype=np.float64)


def _envelope(t_ns, values, max_points: int):
    """Reduce a series to at most `max_points` points, keeping every extreme.

    The samples are split into equal-count columns and each column contributes
    its lowest and its highest reading, in the order the two actually happened.

    Why not simply keep every n-th reading, which is what this replaces: at 1 Hz
    over a twelve-hour history a column is ~55 readings wide, so even thinning
    keeps one of 55 and drops the rest. The three one-sample dips to 10 degC of
    23 Sep 2026 fell in the 54. Taking the extremes instead cannot lose them -
    a one-sample dip is its column's minimum by definition.

    Guarantees the graph relies on:
      * the times come back non-decreasing  -> np.searchsorted in _snap_at;
      * the last point is the true newest reading -> _apply_limits takes it as
        the right edge of the rolling window, and drawstyle="steps-post" draws
        the final segment from it.
    """
    n = int(np.size(t_ns))
    if n <= max_points:
        return t_ns, values
    ncol = max(1, max_points // 2)
    per = -(-n // ncol)                       # ceil: readings per column
    pad = per * ncol - n
    if pad:
        # Pad with the newest reading repeated. It can only fall in the last
        # column, and it is a value that really occurred, so it can neither
        # invent an extreme nor move one.
        tt = np.concatenate((t_ns, np.full(pad, t_ns[-1], dtype=t_ns.dtype)))
        vv = np.concatenate((values, np.full(pad, values[-1], dtype=np.float64)))
    else:
        tt, vv = t_ns, values
    T = tt.reshape(ncol, per)
    V = vv.reshape(ncol, per)
    lo = V.argmin(axis=1)
    hi = V.argmax(axis=1)
    first = np.minimum(lo, hi)                # whichever extreme came first
    second = np.maximum(lo, hi)
    rows = np.arange(ncol)
    out_t = np.empty(ncol * 2, dtype=t_ns.dtype)
    out_v = np.empty(ncol * 2, dtype=np.float64)
    out_t[0::2], out_v[0::2] = T[rows, first], V[rows, first]
    out_t[1::2], out_v[1::2] = T[rows, second], V[rows, second]
    if out_t[-1] != t_ns[-1]:                 # never lose the newest reading
        out_t = np.append(out_t, t_ns[-1])
        out_v = np.append(out_v, values[-1])
    return out_t, out_v


def _envelope_bands(t_ns, values, max_cols: int):
    """Reduce a series to at most `max_cols` columns of (average, lowest, highest).

    What the live graph draws: a line through each column's average, with a
    light band from its lowest to its highest reading behind it. Drawing the
    extremes themselves as the line (what _envelope gives) turns any noisy PV
    into a solid comb of colour; the average keeps the trend readable and the
    band still reaches every one-sample spike, because a spike is its column's
    minimum or maximum by definition.

    Returns (t, mean, lo, hi). `t` is each column's first reading, so the
    columns are drawn as steps ("steps-post"). The true newest reading is
    appended as a point of its own, as _envelope does, so the right edge of the
    rolling window and the last step stay where the data really ends.

    A series short enough to draw whole comes back unchanged, with lo and hi
    the very values array — no spread, no band.
    """
    n = int(np.size(t_ns))
    if n <= max_cols:
        return t_ns, values, values, values
    ncol = max(1, int(max_cols) - 1)          # one point kept for the newest
    per = -(-n // ncol)                       # ceil: readings per column
    # Whole columns are reduced as a reshaped view and the short last column
    # on its own. Padding it instead meant copying both arrays — the whole
    # 12 h history of every PV — on every poll.
    t_ns = np.asarray(t_ns)
    vv = np.asarray(values, dtype=np.float64)
    nfull = n // per
    cut = nfull * per
    V = vv[:cut].reshape(nfull, per)
    lo = V.min(axis=1)
    hi = V.max(axis=1)
    mean = V.mean(axis=1)
    out_t = t_ns[:cut:per].copy()
    if cut < n:
        rest = vv[cut:]
        lo = np.append(lo, rest.min())
        hi = np.append(hi, rest.max())
        mean = np.append(mean, rest.mean())
        out_t = np.append(out_t, t_ns[cut])
    if out_t[-1] != t_ns[-1]:                 # never lose the newest reading
        last = float(values[-1])
        out_t = np.append(out_t, t_ns[-1])
        mean = np.append(mean, last)
        lo = np.append(lo, last)
        hi = np.append(hi, last)
    return out_t, mean, lo, hi


class _SampleHistory:
    """One PV's archived readings, as two numpy arrays.

    Looks enough like the `deque` it replaces (`append`, `len`, truthiness,
    iteration, `[0]`, `.maxlen`) that code and tests which only know about a
    deque keep working, and adds `arrays()` for callers that want the numpy
    pair with no copy.

    Storage is linear, not a wrap-around ring: `arrays()` is called for every
    curve on every redraw, and a ring would have to concatenate its two halves
    each time. The dead head left by pruning is reclaimed in one memmove, and
    only once it is worth the move, so appending stays O(1) amortised.

    Bounded twice. By time, which is what the operator sets ("History kept"),
    and by a per-PV sample count, which is the memory backstop for a PV written
    far faster than any measured here. Both invariants below are load-bearing:

      * times are non-decreasing - np.searchsorted reads them;
      * the last element is the newest reading - the graph's right edge.
    """

    _START_CAP = 4096          # 64 kB; doubles from here rather than
    #                            allocating the full cap for every PV at launch

    def __init__(self, span_ns: int, cap: int, initial=()):
        self._span_ns = max(0, int(span_ns))
        self._cap = max(16, int(cap))
        size = min(self._cap, self._START_CAP)
        self._t = np.zeros(size, dtype=np.int64)
        self._v = np.zeros(size, dtype=np.float64)
        self._n = 0
        self.version = 0
        self.dropped_old = 0   # readings the cap threw away, for the log
        if len(initial):
            t = np.fromiter((p[0] for p in initial), np.int64, len(initial))
            v = np.fromiter((p[1] for p in initial), np.float64, len(initial))
            self.append_samples(t, v)

    # -- deque-compatible surface ------------------------------------------

    def __len__(self) -> int:
        return self._n

    def __bool__(self) -> bool:
        return self._n > 0

    def __iter__(self):
        return zip(self._t[:self._n].tolist(), self._v[:self._n].tolist())

    def __getitem__(self, i):
        if isinstance(i, slice):
            return list(zip(self._t[:self._n][i].tolist(),
                            self._v[:self._n][i].tolist()))
        if i < 0:
            i += self._n
        if not 0 <= i < self._n:
            raise IndexError(i)
        return int(self._t[i]), float(self._v[i])

    def append(self, pair) -> None:
        t, v = pair
        self.append_samples(np.array([int(t)], dtype=np.int64),
                            np.array([float(v)], dtype=np.float64))

    @property
    def maxlen(self) -> int:
        return self._cap

    # -- what the graph and the trend want ---------------------------------

    def arrays(self):
        """(times_ns, values) as views of the storage - no copy."""
        return self._t[:self._n], self._v[:self._n]

    def since(self, start_ns: int):
        """The readings at or after `start_ns`, as (ts, value) pairs."""
        if not self._n:
            return []
        i = int(np.searchsorted(self._t[:self._n], int(start_ns), side="left"))
        return list(zip(self._t[i:self._n].tolist(), self._v[i:self._n].tolist()))

    @property
    def newest_ns(self) -> int:
        return int(self._t[self._n - 1]) if self._n else 0

    @property
    def oldest_ns(self) -> int:
        return int(self._t[0]) if self._n else 0

    @property
    def nbytes(self) -> int:
        return int(self._t.nbytes + self._v.nbytes)

    # -- mutation ----------------------------------------------------------

    def append_samples(self, t, v) -> int:
        """Add readings newer than the newest stored. Returns how many landed.

        Every poll asks for `sample_window_s` but runs every `poll_interval_s`,
        so with the shipped 60 s / 30 s roughly half of each answer is already
        stored. Dropping the overlap here rather than in the caller makes
        "sorted, no duplicates" a property of the type: the simulation path and
        the backfill get it without knowing about it.
        """
        t = np.asarray(t, dtype=np.int64)
        v = np.asarray(v, dtype=np.float64)
        if t.size == 0:
            return 0
        if t.size > 1 and not np.all(np.diff(t) >= 0):
            order = np.argsort(t, kind="stable")
            t, v = t[order], v[order]
        if self._n:
            # Strictly newer. Two distinct readings sharing one nanosecond are
            # indistinguishable on a graph, and keeping both would break the
            # ordering that searchsorted depends on.
            k = int(np.searchsorted(t, self._t[self._n - 1], side="right"))
            t, v = t[k:], v[k:]
            if t.size == 0:
                return 0
        self._make_room(t.size)
        self._t[self._n:self._n + t.size] = t
        self._v[self._n:self._n + v.size] = v
        self._n += t.size
        self._prune()
        self.version += 1
        return int(t.size)

    def prepend_samples(self, t, v) -> int:
        """Put older readings in front of what is already held (backfill).

        When the two together overrun the cap it is the *incoming, older* block
        that gets reduced to its extremes - never the live tail. Reducing the
        tail would delete the freshest readings to make room for the stalest.
        """
        t = np.asarray(t, dtype=np.int64)
        v = np.asarray(v, dtype=np.float64)
        if t.size == 0:
            return 0
        if t.size > 1 and not np.all(np.diff(t) >= 0):
            order = np.argsort(t, kind="stable")
            t, v = t[order], v[order]
        if self._n:
            k = int(np.searchsorted(t, self._t[0], side="left"))
            t, v = t[:k], v[:k]         # strictly older than what we hold
            if t.size == 0:
                return 0
        if self._span_ns:
            cut = self.newest_ns or int(t[-1])
            i = int(np.searchsorted(t, cut - self._span_ns, side="left"))
            t, v = t[i:], v[i:]
        room = self._cap - self._n
        if room <= 0:
            return 0
        if t.size > room:
            t, v = _envelope(t, v, room)
            if t.size > room:
                # _envelope may add one point to land on the newest reading of
                # the block it was given. Here that ceiling is free space, not
                # a drawing budget, so give up the oldest point rather than
                # the one that abuts the live tail.
                t, v = t[-room:], v[-room:]
        n_new = int(t.size)
        self._grow_to(self._n + n_new)
        self._t[n_new:n_new + self._n] = self._t[:self._n]
        self._v[n_new:n_new + self._n] = self._v[:self._n]
        self._t[:n_new] = t
        self._v[:n_new] = v
        self._n += n_new
        self.version += 1
        return n_new

    def set_retention(self, span_ns: int, cap: int) -> None:
        """Apply a changed "History kept" setting to what is already held."""
        self._span_ns = max(0, int(span_ns))
        self._cap = max(16, int(cap))
        self._prune()
        # Hand memory back when the operator lowers the setting - that is
        # usually why they lowered it.
        want = max(self._START_CAP, self._n)
        if self._t.size > want * 2:
            self._t = self._t[:self._n].copy()
            self._v = self._v[:self._n].copy()
        self.version += 1

    def clear(self) -> None:
        self._n = 0
        self.version += 1

    # -- internals ---------------------------------------------------------

    def _prune(self) -> None:
        drop = 0
        if self._span_ns and self._n:
            cut = int(self._t[self._n - 1]) - self._span_ns
            drop = int(np.searchsorted(self._t[:self._n], cut, side="left"))
        over = self._n - drop - self._cap
        if over > 0:
            # The cap, not the clock, is what bit: this PV is written faster
            # than HISTORY_ASSUMED_MAX_HZ allowed for. Drop a quarter at a time
            # so it is not one memmove per reading from here on.
            drop += max(over, self._cap // 4)
            self.dropped_old += 1
        if drop <= 0:
            return
        drop = min(drop, self._n)
        # Only actually compact once the dead head is worth a memmove.
        if drop < self._n // 4 and self._n < self._t.size:
            return
        self._t[:self._n - drop] = self._t[drop:self._n]
        self._v[:self._n - drop] = self._v[drop:self._n]
        self._n -= drop

    def _make_room(self, extra: int) -> None:
        if self._n + extra <= self._t.size:
            return
        self._prune()
        if self._n + extra > self._t.size:
            self._grow_to(self._n + extra)

    def _grow_to(self, need: int) -> None:
        if need <= self._t.size:
            return
        size = max(self._START_CAP, self._t.size)
        while size < need:
            size *= 2
        t = np.zeros(size, dtype=np.int64)
        v = np.zeros(size, dtype=np.float64)
        t[:self._n] = self._t[:self._n]
        v[:self._n] = self._v[:self._n]
        self._t, self._v = t, v


def _history_arrays(hist):
    """(times_ns, values) for a _SampleHistory or for a plain deque of pairs.

    The fast path is the point: _SampleHistory hands back views of its own
    storage, so the graph reduces the arrays it already holds. The deque path
    is there because the tests build PVRuntime(history=deque([...])) directly,
    two of them newest-first - everything downstream assumes oldest-first, so
    the sort belongs here rather than in each caller.
    """
    fast = getattr(hist, "arrays", None)
    if fast is not None:
        return fast()
    n = len(hist)
    if not n:
        return _EMPTY_T, _EMPTY_V
    t = np.fromiter((p[0] for p in hist), np.int64, n)
    v = np.fromiter((p[1] for p in hist), np.float64, n)
    if n > 1 and not np.all(np.diff(t) >= 0):
        order = np.argsort(t, kind="stable")
        t, v = t[order], v[order]
    return t, v


def _history_retune(hist, span_ns: int, cap: int):
    """Apply a changed retention setting; returns the buffer to keep."""
    fn = getattr(hist, "set_retention", None)
    if fn is not None:
        fn(span_ns, cap)
        return hist
    if getattr(hist, "maxlen", None) != cap:      # a plain deque (tests)
        return deque(hist, maxlen=cap)
    return hist


def _history_since(hist, start_ns: int):
    """Just the recent readings, for callers that filter by time anyway."""
    fn = getattr(hist, "since", None)
    return fn(start_ns) if fn is not None else hist


@dataclass
class PVRuntime:
    current_value: Optional[float] = None
    current_units: str = ""
    last_update_ns: int = 0
    alert: AlertState = field(default_factory=AlertState)
    history: deque = field(default_factory=lambda: deque(maxlen=2000))
    last_error: str = ""
    rejected_count: int = 0
    bad_data: bool = False   # last poll returned samples but all out of range
    # Most recent raw reading regardless of range, kept so the Value column
    # can still show what the PV reports while it's out of [min, max] and
    # current_value is None (bad data). Not used for alerting/history.
    raw_value: Optional[float] = None
    # Conditional profile in force at the last poll (None = default thresholds).
    active_profile: Optional[dict] = None
    # Which threshold set that was, as a comparable key ("" before the first
    # poll), and until when alerting is held because it changed. A value cannot
    # jump to a new band the instant the rule does — see
    # rule_change_grace_minutes.
    limits_key: str = ""
    grace_until_ns: int = 0
    grace_reason: str = ""       # "0,2 Hz → Global", for the table and the log
    # Which threshold set the user pinned in the 'Depends on' dropdown:
    # None = Automatic (follow the first matching rule), -1 = Global forced,
    # i >= 0 = pin profiles[i] (its limits apply unconditionally).
    dep_view: Optional[int] = None
    # Delivery state of the current non-OK episode's alert, for the "Alarm status"
    # column: "" (nothing to send / OK), "sending", "sent", "failed".
    notify_status: str = ""
    notify_error: str = ""
    # Severity of the latest reading taken straight from the thresholds, with no
    # debounce/settle state behind it. Kept fresh on every poll so the table can
    # show a truthful state while monitoring is stopped and the evaluator (which
    # owns `alert`) is not running.
    live_level: Optional[AlertLevel] = None
    # Timestamp of the newest archive sample actually seen at the last poll
    # (0 = the window held nothing). last_update_ns falls back to "now" so the
    # Updated column always shows something; this one never does, so the
    # freshness checks below use it.
    data_ts_ns: int = 0
    # "Not updating" check (see _update_frozen): the archiver answers, but the
    # newest sample it has stops advancing, so the value on screen is old. A
    # value that merely stays the same is not this — see _update_frozen for the
    # chiller measurement that removed that half of the check.
    frozen: bool = False
    frozen_reason: str = ""
    # One notification per episode (and one when it clears).
    frozen_notified: bool = False
    # "Rising fast above set point" early warning (see _check_fast_rise):
    # consecutive polls the rule held, whether this episode was announced, and
    # since when the rise has been over (0 = still rising / no episode).
    rise_pending: int = 0
    rise_notified: bool = False
    rise_quiet_since_ns: int = 0
    # The set point the rise check last saw, and when it last changed (0 =
    # not since the program started).
    rise_sp_seen: Optional[float] = None
    rise_sp_changed_ns: int = 0
    # Acknowledged from the chat (/ack): the level somebody said they know
    # about. Reminders of that level are held; any other level — worse, or
    # back to OK — clears it and is announced as usual. Memory only: after a
    # restart the alert episode itself starts over anyway.
    acked_level: Optional[AlertLevel] = None
    acked_by: str = ""
    acked_ns: int = 0
    # A snooze that ran out while this PV was still bad owes one fresh alert;
    # set when an alert was held by the snooze, cleared when it is paid.
    snooze_owed: bool = False

    def in_grace(self, now_ns: int = 0) -> bool:
        """True while alerting is held because the limits in force just
        changed."""
        if not self.grace_until_ns:
            return False
        return (now_ns or api.now_ns()) < self.grace_until_ns

    def display_level(self, monitoring: bool = True):
        """AlertLevel for colouring, or None for NODATA."""
        if self.current_value is None:
            return None
        if not monitoring or self.in_grace():
            # Evaluator idle (or held after a rule change): `alert` is frozen at
            # whatever it was, so report the raw severity instead — the cell has
            # to show where the value really sits against the limits now.
            return self.live_level if self.live_level is not None \
                else self.alert.level
        return self.alert.level


# ---------------------------------------------------------------------------
# Workers (QThreadPool + QRunnable)
# ---------------------------------------------------------------------------

def _out_of_range(v: float, vmin, vmax) -> bool:
    return (vmin is not None and v < vmin) or (vmax is not None and v > vmax)


def _avg_recent_numeric(samples: list[dict], avg_n: int, vmin=None, vmax=None,
                        avg_from_ns: int = 0):
    """Return (avg_or_None, units, last_ts_ns, n_rejected, last_raw, pairs).

    Readings outside [vmin, vmax] are treated as sensor errors and dropped
    from the average used for alerting/history; n_rejected counts how many
    were discarded this pass. last_raw is the most recent decoded reading
    regardless of range, for display purposes only.

    `pairs` is (times_ns, values) of every in-range reading — the graph's
    history. It used to be thrown away here, which is why a sub-second dip
    could never reach the screen; see the note above _SampleHistory.

    `avg_from_ns` exists for the one case where the fetched window is wider
    than the configured one: after a skipped poll pass the next fetch reaches
    back to the last reading already stored, so the graph has no hole. Only
    the graph may see that extra stretch. Everything the thresholds use — the
    average, n_rejected, last_ts, last_raw — is still taken from the
    configured window alone, because n_rejected feeds the error string and the
    bad-data flag, and widening it silently would change alerting.
    """
    vals, units, last_ts, rejected = [], "", 0, 0
    last_raw, last_raw_ts = None, -1
    hist_t, hist_v = [], []
    for s in samples:
        v = api.cpva_decode_value(s)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            fv = float(v)
            u = api.cpva_decode_units(s)
            if u:
                units = u
            t = s.get("time")
            ts = int(t) if isinstance(t, (int, float)) else 0
            in_range = not _out_of_range(fv, vmin, vmax)
            if in_range and ts:
                # A reading with no usable time cannot be placed on the graph;
                # it still counts towards the average, as it always has.
                hist_t.append(ts)
                hist_v.append(fv)
            if ts and ts < avg_from_ns:
                continue            # fetched only to close a gap in the graph
            if ts >= last_raw_ts:
                last_raw, last_raw_ts = fv, ts
            if not in_range:
                rejected += 1
                if ts:
                    last_ts = max(last_ts, ts)  # note freshness even if bad
                continue
            vals.append(fv)
            if ts:
                last_ts = max(last_ts, ts)
    pairs = (np.asarray(hist_t, dtype=np.int64),
             np.asarray(hist_v, dtype=np.float64)) if hist_t else (_EMPTY_T, _EMPTY_V)
    if not vals:
        return None, units, last_ts, rejected, last_raw, pairs
    recent = vals[-max(1, avg_n):]
    return sum(recent) / len(recent), units, last_ts, rejected, last_raw, pairs


def _safe_emit(sig_fn, value):
    try:
        sig_fn(value)
    except RuntimeError:
        pass  # signal source deleted (dialog/tab closed while worker ran)


class _PollSignals(QObject):
    done = Signal(object)   # {name: (val, units, last_ts_ns, err, n_rejected,
    #                                 raw_val, (times_ns, values))}
    log = Signal(str)


# How far back a pass may reach to close a gap, as a multiple of the configured
# sample window. A pass is skipped when the previous one is still fetching; the
# next window then no longer touches the last stored reading and those readings
# would be lost for good, because nothing ever asks for them again. Ten windows
# (10 min at the shipped 60 s) covers any realistic stall without turning a
# morning of downtime into one enormous request.
POLL_GAP_MAX_WINDOWS = 10

# "Rising fast above set point" (see MonitorWidget._check_fast_rise). The rise
# is measured over RISE_WINDOW_S between two RISE_AVG_S medians; the rule must
# hold on RISE_CONFIRM_POLLS passes in a row; the episode ends after
# RISE_QUIET_S without it. A set point within RISE_SHUTDOWN_TOL of the
# shutdown value (or above it) counts as the evening switch-off.
RISE_WINDOW_S = 300.0
RISE_AVG_S = 60.0
RISE_CONFIRM_POLLS = 2
RISE_QUIET_S = 300.0
RISE_SHUTDOWN_TOL = 0.25
# Morning switch-on (11 Dec 2026, DA3): the value falls from its overnight
# warmth, undershoots, bounces back and settles — normal, never "cooling lost".
# No warning while the value is still below where it was within the last
# RISE_COOLING_S, nor within one rise window (+ its median) after the set
# point changed: the 5-min-old value then belongs to the old set point (15 °C
# at the switch-on, then 11.7 — the bounce got compared with the new one).
RISE_COOLING_S = 900.0
RISE_SP_CHANGE_TOL = 0.05


def _error_kind(exc: BaseException) -> str:
    """What kind of failure a read was, in words for the Data connection
    message: could not connect / no answer in time / an HTTP code / other."""
    req = api.requests
    if isinstance(exc, (api.ArchiveUnreachable, req.ConnectionError)):
        return "could not connect"            # incl. connect timeout, refused
    if isinstance(exc, req.Timeout):
        return "no answer in time"
    code = getattr(getattr(exc, "response", None), "status_code", None)
    if code:
        return f"HTTP {code}"
    if isinstance(exc, ValueError):
        return "unreadable answer"
    return type(exc).__name__


# Asked only when a whole poll failed, to tell "this PC is off the network"
# from "the archiver is down". A TCP connect, nothing more: a host that takes
# the connection is reachable, whatever its service then does.
NET_PROBE_TIMEOUT_S = 3.0


def _probe_targets() -> list[tuple[str, str, int]]:
    def host_port(url: str) -> tuple[str, int]:
        u = api.urllib.parse.urlsplit(url)
        return u.hostname or "", u.port or (443 if u.scheme == "https" else 80)

    out = [("archiver", *host_port(api.CPVA_BASE_URL))]
    for i, url in enumerate(api.L3_PROXY_BASE_URLS):
        out.append((f"L3 proxy {i + 1}", *host_port(url)))
    dc = os.environ.get("LOGONSERVER", "").strip("\\ ")
    if dc and dc.upper() != os.environ.get("COMPUTERNAME", "").upper():
        out.append((f"domain server {dc}", dc, 389))
    return out


def _probe_network(timeout: float = NET_PROBE_TIMEOUT_S
                   ) -> list[tuple[str, bool]]:
    """[(label, reachable)] for the archiver, its proxies and the domain
    server, all asked at once."""
    targets = _probe_targets()

    def one(t):
        _label, host, port = t
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    with ThreadPoolExecutor(max_workers=max(1, len(targets))) as ex:
        return [(t[0], ok) for t, ok in zip(targets, ex.map(one, targets))]


class _PollResult(dict):
    """A poll's {name: result}, plus why reads failed: `kinds` counts each
    failure kind, `probe` is _probe_network() when every PV failed (else
    None)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.kinds: dict = {}
        self.probe = None


def _is_conn_failure(res) -> bool:
    """A PV whose read failed outright (not one with only bad readings)."""
    if res is None:
        return True
    # A slice, not a full unpack: this cares about three fields, so the next
    # time the poll result grows a member it stays correct.
    val, _units, _ts, err, rejected = res[:5]
    return val is None and rejected == 0 and bool(err)


def _describe_cause(kinds: dict, probe) -> str:
    """One sentence for the Data connection message: what failed, and whose
    side that points to."""
    what = ", ".join(f"{k} ({n}×)" for k, n in
                     sorted(kinds.items(), key=lambda kv: -kv[1]))
    parts = [f"Reads failed: {what}." if what else ""]
    if probe:
        up = [lab for lab, ok in probe if ok]
        down = [lab for lab, ok in probe if not ok]
        arch_up = dict(probe).get("archiver", False)
        others_up = any(ok for lab, ok in probe if lab != "archiver")
        if not up:
            verdict = ("Nothing answers — not the archiver, its proxies nor "
                       "the domain server: this PC is off the network "
                       "(our side).")
        elif arch_up:
            verdict = ("The archiver takes connections but its reads fail "
                       "— archiver side.")
        elif others_up:
            verdict = ("The archiver cannot be reached while the rest of the "
                       "network answers — archiver side.")
        else:
            verdict = ""
        parts.append(verdict)
        if up and down:
            parts.append(f"Not reachable: {', '.join(down)}.")
    return " ".join(p for p in parts if p)


class _PollWorker(QRunnable):
    def __init__(self, sig: _PollSignals, names: list[str], settings: dict,
                 ranges: Optional[dict] = None, newest: Optional[dict] = None):
        super().__init__()
        self._sig = sig
        self._names = names
        self._s = settings
        self._ranges = ranges or {}
        self._newest = newest or {}    # {name: newest reading already stored}

    def run(self):
        window_ns = int(self._s["sample_window_s"] * 1e9)
        avg_n = int(self._s["avg_last_n"])
        timeout = float(self._s["http_timeout_s"])
        end = api.now_ns()
        start = end - window_ns
        floor = end - window_ns * POLL_GAP_MAX_WINDOWS
        out = _PollResult()
        kinds_lock = threading.Lock()

        def fetch_one(name):
            lo, hi = self._ranges.get(name, (None, None))
            # Reach back to the last reading already held when a skipped pass
            # left a gap, but never past the floor, and never let the extra
            # stretch touch the numbers the thresholds see (avg_from_ns).
            held = int(self._newest.get(name) or 0)
            fetch_start = max(floor, min(start, held + 1)) if held else start
            try:
                samples = api.cpva_fetch_samples(name, fetch_start, end, timeout)
                val, units, last_ts, rejected, raw_val, pairs = _avg_recent_numeric(
                    samples, avg_n, lo, hi, avg_from_ns=start)
                if rejected:
                    err = (f"dropped {rejected} out-of-range reading(s) "
                           f"[{_fmt(lo)}..{_fmt(hi)}]")
                else:
                    err = ""
                # last_ts is reported raw (0 = the window held no sample): the
                # caller needs to tell "the archiver has nothing newer" from
                # "we asked just now", which a fallback to `end` would hide.
                return (val, units, last_ts, err, rejected, raw_val, pairs)
            except Exception as e:  # noqa: BLE001 - one bad PV can't kill the pass
                kind = _error_kind(e)
                with kinds_lock:
                    out.kinds[kind] = out.kinds.get(kind, 0) + 1
                return (None, "", 0, str(e) or kind, 0, None,
                        (_EMPTY_T, _EMPTY_V))

        # Archiver responses can take seconds each; fetching sequentially made
        # a full pass slower than the poll interval, so results were always
        # stale. Fetch PVs concurrently instead (same pattern as
        # cpva_fetch_samples_chunked). Concurrency is user-tunable
        # (poll_max_workers) because the ceiling that keeps a pass under the
        # poll interval scales with the number of monitored PVs.
        workers = int(self._s.get("poll_max_workers", 24))
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(self._names)))) as ex:
            futures = {ex.submit(fetch_one, n): n for n in self._names}
            for fut in as_completed(futures):
                out[futures[fut]] = fut.result()
        if out and all(_is_conn_failure(r) for r in out.values()):
            # Nothing at all came back: ask the network who still answers,
            # so the Data connection message can say whose side it is.
            try:
                out.probe = _probe_network()
            except Exception:  # noqa: BLE001 - a probe must never cost the pass
                out.probe = None
        _safe_emit(self._sig.done.emit, out)


class _BackfillSignals(QObject):
    done = Signal(object)   # {name: (times_ns, values)} oldest first
    log = Signal(str)
    progress = Signal(int, int)   # requests answered, requests planned
    partial = Signal(object)      # same shape as done: what is read so far


def _assemble(blocks: dict, locks: dict, max_points: int) -> dict:
    """The per-chunk pieces of every PV joined into one sorted, reduced
    (times_ns, values) pair. Takes each PV's lock only to copy its list, so it
    is safe while other threads are still appending."""
    out = {}
    for name, parts in blocks.items():
        with locks[name]:
            parts = list(parts)
        if not parts:
            continue
        parts.sort(key=lambda p: int(p[0][0]))
        t = np.concatenate([a for a, _ in parts])
        v = np.concatenate([b for _, b in parts])
        if t.size > 1 and not np.all(np.diff(t) >= 0):
            order = np.argsort(t, kind="stable")
            t, v = t[order], v[order]
        if t.size > max_points:
            t, v = _envelope(t, v, max_points)
        out[name] = (t, v)
    return out


def _decode_pairs(samples, vmin, vmax):
    """Archiver dicts -> (times_ns, values), in range and with a usable time."""
    t, v = [], []
    for s in samples:
        val = api.cpva_decode_value(s)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        ts = s.get("time")
        ts = int(ts) if isinstance(ts, (int, float)) else 0
        fv = float(val)
        if not ts or _out_of_range(fv, vmin, vmax):
            continue
        t.append(ts)
        v.append(fv)
    if not t:
        return _EMPTY_T, _EMPTY_V
    ta = np.asarray(t, dtype=np.int64)
    va = np.asarray(v, dtype=np.float64)
    if ta.size > 1 and not np.all(np.diff(ta) >= 0):
        order = np.argsort(ta, kind="stable")
        ta, va = ta[order], va[order]
    return ta, va


class _BackfillWorker(QRunnable):
    """Fill the graph's history from the archive, reducing as it reads.

    Rewritten 23 Sep 2026, when the graph started keeping every reading rather
    than one average per poll. The old shape collected every chunk of every PV
    into Python lists and only reduced at the end, so "load older data" for
    twelve hours would have held ~2 M readings of JSON for 31 PVs at once —
    cpva_api.cpva_run_chunks says exactly this in its own docstring, and a raw
    pull of that size has taken this PC down before.

    So: one request at a time per worker, each answer decoded, reduced and
    dropped in the thread that received it. What stays in memory is bounded by
    the number of workers, not by the length of the window.
    """

    def __init__(self, sig: _BackfillSignals, names: list[str],
                 start_ns: int, end_ns: int, timeout: float,
                 ranges: dict, max_points: int, workers: int = 24,
                 full: bool = False, label: str = "History backfill",
                 preview_s: float = 0.0):
        super().__init__()
        self._sig = sig
        self._names = names
        self._start = start_ns
        self._end = end_ns
        self._timeout = timeout
        self._ranges = ranges
        self._max_points = max(10, max_points)
        self._workers = max(1, workers)
        # Read every hour of the range, never sample stretches of it: a range
        # the user picked on the X axis is looked at for gaps, and sampling
        # would draw gaps that are not there.
        self._full = full
        self._label = label     # how its Log lines start
        # Seconds between "what is read so far" snapshots on the partial
        # signal, so the graph fills while a long read runs; 0 = only at the
        # end. Each request also reads newest-first then, so the drawn part
        # grows as one piece from "now" back into the past.
        self._preview_s = max(0.0, float(preview_s))

    def run(self):
        names = list(self._names)
        if not names or self._end <= self._start:
            _safe_emit(self._sig.done.emit, {})
            return
        workers = min(self._workers, max(1, len(names)))

        # An hour per request: the span the archiver is reliable at, and the
        # one cpva_api splits further by itself if an hour still comes back too
        # large. plan_tasks caps the total, so an absurd window is sampled
        # across the whole range instead of refused or run for an hour.
        span = {n: api.CHUNK_SIZE_NS for n in names}
        try:
            tasks, mode, _planned = chart_history.plan_tasks(
                names, self._start, self._end, span,
                budget=chart_history.DEFAULT_BUDGET, detail=self._full,
                newest_first=self._preview_s > 0)
        except Exception as e:  # noqa: BLE001 - PlotTooBig, and anything like it
            # Nothing is read, but the caller MUST still hear back: it clears
            # the in-flight flag on the result, and without one the backfill
            # would stay "running" until the app is restarted.
            _safe_emit(self._sig.log.emit, f"{self._label}: {e}")
            _safe_emit(self._sig.done.emit, {})
            return
        if mode not in ("full", "detail"):
            # Sampling spreads the stretches over the whole range rather than
            # stopping partway, but each stretch is still a full chunk, so it
            # saves far less reading than it looks. Memory is bounded either
            # way — the wait is not, so say so.
            _safe_emit(self._sig.log.emit,
                       f"{self._label}: that is too much to read in full — "
                       f"taking {len(tasks)} stretches spread across the whole "
                       f"range instead. This will take a few minutes; the "
                       f"graph keeps working while it runs.")
        else:
            hours = (self._end - self._start) / 3.6e12
            _safe_emit(self._sig.log.emit,
                       f"{self._label}: reading {hours:.1f} h of "
                       f"{len(names)} PV(s) in {len(tasks)} requests.")

        per_pv = max(1, len(tasks) // len(names))
        # Each chunk keeps its own share of the per-PV budget, so the PV ends
        # up near max_points however many chunks it took.
        per_chunk = max(64, self._max_points // per_pv)
        blocks: dict = {n: [] for n in names}
        locks = {n: threading.Lock() for n in names}
        failed: dict = {}
        said = {"pct": -1}
        said_lock = threading.Lock()
        emit_progress = getattr(getattr(self._sig, "progress", None),
                                "emit", None)
        emit_partial = getattr(getattr(self._sig, "partial", None),
                               "emit", None)
        preview = {"at": time.monotonic(), "busy": False}

        def send_preview():
            # One snapshot at a time; a thread that finds one being built
            # simply skips it, the next answer will try again.
            if not self._preview_s or emit_partial is None:
                return
            with said_lock:
                if (preview["busy"] or
                        time.monotonic() - preview["at"] < self._preview_s):
                    return
                preview["busy"] = True
            try:
                snap = _assemble(blocks, locks, self._max_points)
                if snap:
                    emit_partial(snap)
            except RuntimeError:
                pass  # signal source deleted (see _safe_emit)
            finally:
                with said_lock:
                    preview["at"] = time.monotonic()
                    preview["busy"] = False

        def progress(seen, total):
            send_preview()
            # At most one signal per whole percent.
            if emit_progress is None:
                return
            pct = seen * 100 // max(1, total)
            with said_lock:
                if pct <= said["pct"]:      # threads finish out of order
                    return
                said["pct"] = pct
            try:
                emit_progress(seen, total)
            except RuntimeError:
                pass  # signal source deleted (see _safe_emit)

        def absorb(task, samples):
            lo, hi = self._ranges.get(task.channel, (None, None))
            t, v = _decode_pairs(samples, lo, hi)
            if t.size > per_chunk:
                t, v = _envelope(t, v, per_chunk)
            if t.size:
                with locks[task.channel]:
                    blocks[task.channel].append((t, v))
            # `samples` dies here, which is the whole point of this rewrite.

        def note_failure(task, exc):
            with locks[task.channel]:
                failed.setdefault(task.channel, str(exc) or type(exc).__name__)

        # The same 24 GB backstop the plot reader uses. Its log callback runs
        # in a worker thread and the signal may already be gone by then, so it
        # goes through _safe_emit like every other cross-thread line here.
        guard = chart_history._MemoryGuard(
            None, lambda msg: _safe_emit(self._sig.log.emit, msg))
        try:
            api.cpva_run_chunks(
                tasks, timeout=self._timeout, max_workers=workers,
                on_result=absorb, on_error=note_failure, progress_fn=progress,
                cancel_fn=lambda: _APP_CLOSING.is_set() or guard(),
                span_hint={})
        except Exception as e:  # noqa: BLE001 - keep whatever was read
            _safe_emit(self._sig.log.emit,
                       f"{self._label} stopped early: {e}")
        if guard.tripped:
            _safe_emit(self._sig.log.emit,
                       f"{self._label} stopped: {guard.reason}. Using what "
                       f"was read.")

        for name, why in failed.items():
            _safe_emit(self._sig.log.emit,
                       f"{self._label}: part of {api.shorten_pv_name(name)} "
                       f"could not be read ({why}); using the rest.")

        _safe_emit(self._sig.done.emit,
                   _assemble(blocks, locks, self._max_points))


class _ChannelsSignals(QObject):
    done = Signal(object)
    error = Signal(str)


class _ChannelsWorker(QRunnable):
    def __init__(self, sig: _ChannelsSignals, timeout: float):
        super().__init__()
        self._sig = sig
        self._timeout = timeout

    def run(self):
        try:
            channels = api.cpva_fetch_channels(self._timeout)
            _safe_emit(self._sig.done.emit, channels)
        except Exception as e:  # noqa: BLE001
            _safe_emit(self._sig.error.emit, str(e))


class _LearnSignals(QObject):
    done = Signal(object)   # dict of thresholds + stats
    error = Signal(str)
    log = Signal(str)
    progress = Signal(object)   # (done_chunks, total_chunks)


class _LearnWorker(QRunnable):
    def __init__(self, sig: _LearnSignals, name: str, days: int,
                 warn_k: float, alarm_k: float, timeout: float,
                 valid_min=None, valid_max=None, cancel_fn=None):
        super().__init__()
        self._sig = sig
        self._name = name
        self._days = days
        self._cancel_fn = cancel_fn     # True = stop at the next request
        self._warn_k = warn_k
        self._alarm_k = alarm_k
        self._timeout = timeout
        self._vmin = valid_min
        self._vmax = valid_max

    def run(self):
        try:
            end = api.now_ns()
            start = end - int(self._days * 86400 * 1e9)
            _safe_emit(self._sig.log.emit,
                       f"Fetching {self._days} d of history for {self._name}…")
            # errors={}: a week of history is 168 requests, and losing all of
            # them to one refused hour after minutes of waiting is the worst
            # possible answer. Learn from what came back and say what did not.
            bad = {}
            # Each hour is reduced to plain numbers as it arrives: up to 90 days
            # kept as raw archive records was gigabytes for one fast PV — the
            # kind of pull that has frozen this PC before.
            guard = chart_history._MemoryGuard(
                None, lambda msg: _safe_emit(self._sig.log.emit, msg))
            user_cancel = self._cancel_fn
            try:
                vals, units = api.cpva_fetch_values_reduced(
                    self._name, start, end, self._timeout,
                    log_fn=lambda m: _safe_emit(self._sig.log.emit, m),
                    progress_fn=lambda d, t: _safe_emit(
                        self._sig.progress.emit, (d, t)),
                    errors=bad,
                    cancel_fn=lambda: _APP_CLOSING.is_set() or bool(
                        user_cancel and user_cancel()),
                    mem_guard=guard)
            except api.FetchCancelled as e:
                _safe_emit(self._sig.error.emit,
                           f"Stopped ({e}). Limits left unchanged.")
                return
            if bad:
                _safe_emit(self._sig.log.emit,
                           f"  part of the history could not be read "
                           f"({bad[self._name]}); learning from the rest.")
            keep = np.ones(vals.shape, dtype=bool)
            if self._vmin is not None:
                keep &= vals >= self._vmin
            if self._vmax is not None:
                keep &= vals <= self._vmax
            rejected = int(vals.size - keep.sum())
            vals = vals[keep]
            if rejected:
                _safe_emit(self._sig.log.emit,
                           f"Dropped {rejected} out-of-range point(s) "
                           f"[{_fmt(self._vmin)}..{_fmt(self._vmax)}].")
            if len(vals) < 30:
                _safe_emit(self._sig.error.emit,
                           f"Insufficient history ({len(vals)} in-range points). "
                           "Limits left unchanged.")
                return
            result = compute_baseline(vals, self._warn_k, self._alarm_k)
            result["units"] = units
            result["n"] = int(vals.size)
            result["rejected"] = rejected
            result["days"] = self._days
            # Record exactly where the data came from, so it survives Save.
            result["window_start"] = api.ns_to_prague(start).isoformat(
                timespec="seconds")
            result["window_end"] = api.ns_to_prague(end).isoformat(
                timespec="seconds")
            _safe_emit(self._sig.done.emit, result)
        except Exception as e:  # noqa: BLE001
            _safe_emit(self._sig.error.emit, str(e))


def compute_baseline(v: np.ndarray, warn_k: float, alarm_k: float) -> dict:
    """Derive warn/alarm limits from a sample array (mean±k·std, robust fallback)."""
    mean = float(np.mean(v))
    std = float(np.std(v))
    med = float(np.median(v))
    mad = 1.4826 * float(np.median(np.abs(v - med)))
    # Prefer robust center/spread when the distribution is outlier-dominated.
    if mad > 0 and std > 3 * mad:
        center, spread, method = med, mad, "median_mad"
    else:
        center, spread, method = mean, std, "mean_std"
    if spread <= 0:
        spread = abs(center) * 0.01 or 1.0

    p01, p99 = (float(x) for x in np.percentile(v, [1, 99]))
    vmin, vmax = float(np.min(v)), float(np.max(v))

    warn_low = min(center - warn_k * spread, p01)
    warn_high = max(center + warn_k * spread, p99)
    alarm_low = min(center - alarm_k * spread, vmin)
    alarm_high = max(center + alarm_k * spread, vmax)

    return {
        "warn_low": round(warn_low, 6), "warn_high": round(warn_high, 6),
        "alarm_low": round(alarm_low, 6), "alarm_high": round(alarm_high, 6),
        "center": round(center, 6), "spread": round(spread, 6), "method": method,
    }


_STAT_KEYS = ("center", "spread", "method", "n", "rejected", "days",
              "window_start", "window_end")


def _stats_from_result(r: dict) -> dict:
    """Pull the provenance/stats subset of a Learn result for storage on a PV."""
    return {k: r[k] for k in _STAT_KEYS if k in r}


def _apply_result_to_pv(pv: "PVConfig", r: dict) -> None:
    """Write learned limits + provenance onto a PV (used by batch Learn)."""
    pv.warn_low = r["warn_low"]
    pv.warn_high = r["warn_high"]
    pv.alarm_low = r["alarm_low"]
    pv.alarm_high = r["alarm_high"]
    if r.get("units") and not pv.units:
        pv.units = r["units"]
    pv.learned_at = datetime.now(api.TZ_PRAGUE).isoformat(timespec="seconds")
    pv.learn_stats = _stats_from_result(r)


# ---------------------------------------------------------------------------
# Table model
# ---------------------------------------------------------------------------

COLS = ["On", "Show", "Display name", "PV name", "Value", "Units", "State",
        "Alarm status", "Depends on", "Alarm ≤", "Warn ≤", "Warn ≥",
        "Alarm ≥", "Updated"]

# Column indices, kept as one place so data(), flags(), the view and the
# double-click handler stay in sync.
(COL_ON, COL_SHOW, COL_NAME, COL_PV, COL_VALUE, COL_UNITS, COL_STATE,
 COL_ALARM_STATUS, DEP_COL) = range(9)
COL_UPDATED = 13

# Threshold columns (double-click opens the limits popup).
THR_COLS = (9, 10, 11, 12)

PV_MIME = "application/x-pv-monitor-row"
GROUP_HEADER_BG = QColor("#d7e3f4")
SUBGROUP_HEADER_BG = QColor("#e9f0fa")
GROUP_HEADER_FG = QColor("#0D47A1")
UNGROUPED_LABEL = "Ungrouped"

# 'Show in graph' column: layer-panel style eye instead of a checkbox.
# Visible = open dark eye, hidden = closed eyelid (kept dark enough to stay
# legible on coloured rows), mixed (on group/subgroup rows) = mid-grey eye.
EYE_GLYPH = "\U0001F441"       # 👁 open eye
EYE_OFF_GLYPH = "◡"       # ◡ closed eyelid
EYE_ON_FG = QColor("#1c1c1c")
EYE_MIXED_FG = QColor("#8fa3bd")
EYE_OFF_FG = QColor("#4a5560")


def _fmt(x) -> str:
    return "–" if x is None else f"{x:g}"


def _fmt_range(cond) -> str:
    lo, hi = (list(cond) + [None, None])[:2] if cond else (None, None)
    if lo is None and hi is None:
        return "any"
    if lo is not None and hi is not None:
        return f"{_fmt(lo)}..{_fmt(hi)}"
    return f"≥{_fmt(lo)}" if hi is None else f"≤{_fmt(hi)}"


def _describe_profile(pv: "PVConfig", prof: dict) -> str:
    """One-line human summary of a conditional profile, e.g.
    'sys-rate: HALL=1  RATE=10 → warn 20/24 alarm 18/26'."""
    conds = prof.get("conds") or []
    parts = []
    for i, name in enumerate(pv.gate_pvs):
        cond = conds[i] if i < len(conds) else None
        parts.append(f"{api.shorten_pv_name(name)} {_fmt_range(cond)}")
    thr = pv.profile_thresholds(prof)
    when = "  ".join(parts) if parts else "always"
    label = prof.get("label") or "rule"
    return (f"{label}: {when} → "
            f"warn {_fmt(thr.warn_low)}/{_fmt(thr.warn_high)} "
            f"alarm {_fmt(thr.alarm_low)}/{_fmt(thr.alarm_high)}")


FROZEN_LABEL = "not updating"

# Said of the program itself rather than of a PV: the numbers on screen are the
# ones from the last pass that worked, and no newer pass has landed since. Kept
# apart from FROZEN_LABEL ("this PV's reading is dead") because the cure is
# different — one is a sensor/archiver fault, the other means this program has
# stopped reading and everything it shows is out of date.
NOT_REFRESHED_LABEL = "not refreshed"


def _frozen_tooltip(rt: "PVRuntime") -> str:
    """Why this PV is flagged as not updating, spelled out for the table."""
    lines = [f"⚠ NOT UPDATING — {rt.frozen_reason}."]
    lines.append("The archiver answers, but it has no newer reading to give, "
                 "so the value shown is old and any alert about it is based on "
                 "old data.")
    lines.append("A value that simply does not move is NOT reported here: as "
                 "long as new readings keep arriving the PV is live, however "
                 "steady the number is.")
    lines.append("If this PV is archived only now and then on purpose, untick "
                 "'Report this PV as not updating…' in Edit PV.")
    return "\n".join(lines)


def _alarm_status_text(pv: "PVConfig", rt: Optional["PVRuntime"]) -> str:
    """One-cell summary of alert delivery for the 'Alarm status' column.

    Blank while OK/off; once a PV is in Warning/Alarm it reports when its first
    alert of the current episode went out ("sent HH:MM:SS"), that it is still
    in flight ("sending…"), that delivery failed ("⚠ not sent"), or that a
    committed alert has nothing to send yet ("pending")."""
    if rt is None or not pv.enabled:
        return ""
    # Snoozed from the chat: said first, because it outranks everything below
    # — whatever the state, nothing about this PV is being sent.
    if bot_commands.mute_live(pv.snoozed_until, api.now_ns()):
        return "snoozed " + bot_commands.until_text(
            pv.snoozed_until, api.now_ns()).replace("until ", "→ ")
    # Held because the limits themselves just changed. Shown even while the
    # state is still OK: the value may already be outside the new band, and
    # this is the only cell that says why nothing is being raised about it.
    if rt.in_grace():
        return "new limits → " + api.ns_to_prague(
            rt.grace_until_ns).strftime("%H:%M")
    if rt.alert.level == AlertLevel.OK:
        return ""
    if rt.alert.settle_until_ns:
        return "settling → " + api.ns_to_prague(
            rt.alert.settle_until_ns).strftime("%H:%M")
    if rt.alert.hold_since_ns:
        return "stabilising…"
    if rt.notify_status == "failed":
        return "⚠ not sent"
    if rt.notify_status == "sending":
        return "sending…"
    if rt.notify_status == "held":
        return "held (quiet)"
    if rt.acked_level is not None and rt.acked_level == rt.alert.level:
        return "acknowledged"
    if rt.alert.first_notified_ns:
        return "sent " + api.ns_to_prague(
            rt.alert.first_notified_ns).strftime("%H:%M:%S")
    return "pending"


def _grace_tooltip(rt: "PVRuntime") -> str:
    """Why this PV is not raising anything right after its limits changed."""
    until = api.ns_to_prague(rt.grace_until_ns).strftime("%H:%M:%S")
    what = f" ({rt.grace_reason})" if rt.grace_reason else ""
    return (f"The limits in force for this PV changed{what}, so alerting is "
            f"held until {until}. The value needs time to reach the new band, "
            f"and the change alone must not raise an alarm. If it is still "
            f"outside the new limits when the wait is over, it alerts then.")


def _alarm_status_tooltip(pv: "PVConfig", rt: Optional["PVRuntime"]) -> str:
    if rt is None or not pv.enabled:
        return "Alerting off for this PV."
    if bot_commands.mute_live(pv.snoozed_until, api.now_ns()):
        who = f" by {pv.snoozed_by}" if pv.snoozed_by else ""
        return (f"Snoozed{who} "
                f"{bot_commands.until_text(pv.snoozed_until, api.now_ns())}: "
                f"the PV is read and judged as usual, but no alert about it "
                f"is sent. If it is still out of its limits when the snooze "
                f"ends, one alert goes out then. /unsnooze in the chat ends "
                f"it early.")
    if rt.in_grace():
        return _grace_tooltip(rt)
    if rt.alert.level == AlertLevel.OK:
        return "No active alert."
    lines = [f"State: {rt.alert.level.label}"]
    if rt.alert.settle_until_ns:
        lines.append("Settle window open — alert held until " + api.ns_to_prague(
            rt.alert.settle_until_ns).strftime("%H:%M:%S")
            + " to let the value stabilise.")
    if rt.alert.hold_since_ns:
        lines.append("Stability hold — the alert is held until the level has "
                     "stayed unchanged long enough (level last changed at "
                     + api.ns_to_prague(rt.alert.hold_since_ns).strftime("%H:%M:%S")
                     + ").")
    if rt.alert.first_notified_ns:
        lines.append("First alert sent: " + api.ns_to_prague(
            rt.alert.first_notified_ns).strftime("%Y-%m-%d %H:%M:%S"))
    if rt.alert.last_notified_ns:
        lines.append("Last notified: " + api.ns_to_prague(
            rt.alert.last_notified_ns).strftime("%Y-%m-%d %H:%M:%S"))
    if rt.acked_level is not None and rt.acked_level == rt.alert.level:
        lines.append(f"Acknowledged by {rt.acked_by or 'someone'} at "
                     + api.ns_to_prague(rt.acked_ns).strftime("%H:%M:%S")
                     + " — reminders held until the level changes.")
    if rt.notify_status == "failed":
        lines.append("Delivery FAILED — alert not sent:")
        lines.append("  " + (rt.notify_error or "unknown error"))
    elif rt.notify_status == "sending":
        lines.append("Delivery in progress…")
    elif rt.notify_status == "held":
        lines.append("Not sent — every channel is muted or in quiet hours "
                     f"({rt.notify_error}).")
    elif rt.notify_status == "sent":
        lines.append("Delivered to all enabled channels.")
    return "\n".join(lines)


# The table model's data() runs for every cell and every role on each repaint,
# about 2000 calls for one look at the table. PySide resolves a short enum name
# such as Qt.DisplayRole through a slow fallback (~2.5 µs per use, measured),
# and data() used 15-20 of them per call: a whole-table repaint took ~180 ms of
# pure name lookups. Resolved once here instead.
_R_DISPLAY = Qt.ItemDataRole.DisplayRole
_R_TOOLTIP = Qt.ItemDataRole.ToolTipRole
_R_FG = Qt.ItemDataRole.ForegroundRole
_R_BG = Qt.ItemDataRole.BackgroundRole
_R_ALIGN = Qt.ItemDataRole.TextAlignmentRole
_R_FONT = Qt.ItemDataRole.FontRole
_R_CHECK = Qt.ItemDataRole.CheckStateRole
_ALIGN_CENTER = int(Qt.AlignmentFlag.AlignCenter)
_ALIGN_LEFT_V = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
_CHECKED = Qt.CheckState.Checked
_UNCHECKED = Qt.CheckState.Unchecked
_F_ENABLED = Qt.ItemFlag.ItemIsEnabled
_F_DROP = Qt.ItemFlag.ItemIsDropEnabled
_F_HEADER = _F_ENABLED | _F_DROP
_F_PV = (_F_ENABLED | Qt.ItemFlag.ItemIsSelectable
         | Qt.ItemFlag.ItemIsDragEnabled | _F_DROP)
_F_PV_CHECK = _F_PV | Qt.ItemFlag.ItemIsUserCheckable


class PVTableModel(QAbstractTableModel):
    """Flat PV list rendered with per-group (and per-subgroup) header rows.

    ``self.pvs`` is the single source of truth (kept group-contiguous by the
    widget). ``self._display`` is the derived view: a list of ("header", group),
    ("subheader", (group, subgroup)) and ("pv", PVConfig) entries. Header rows
    appear only when at least one PV has a non-empty group, so an ungrouped
    setup looks exactly as before.
    """

    def __init__(self, pvs: list[PVConfig], runtime: dict[str, PVRuntime], parent=None):
        super().__init__(parent)
        self.pvs = pvs
        self.runtime = runtime
        # Mirrors MonitorWidget._monitoring; only affects how the State cell is
        # rendered (values are polled either way).
        self.monitoring = False
        # Mirrors MonitorWidget._refresh_bad: the program has stopped reading,
        # so every cell in the table is a leftover from the last pass that
        # worked. Set by the window's refresh watchdog.
        self.stale = False
        self.stale_since = ""     # clock time of that last working pass
        self._display: list[tuple] = []
        # Collapsed rows: ("g", group) hides a group's contents, ("s", (group,
        # subgroup)) hides one subgroup's PVs. In-memory only (not persisted).
        self.collapsed: set = set()
        self._rebuild()

    def _rebuild(self):
        show_headers = any(p.group or p.subgroup for p in self.pvs)
        disp: list[tuple] = []
        last_g = object()   # sentinel so the first PV always opens a header
        last_s = object()
        for pv in self.pvs:
            if show_headers and pv.group != last_g:
                disp.append(("header", pv.group))
                last_g = pv.group
                last_s = object()
            g_folded = ("g", pv.group) in self.collapsed
            if show_headers and pv.subgroup != last_s:
                if pv.subgroup and not g_folded:
                    disp.append(("subheader", (pv.group, pv.subgroup)))
                last_s = pv.subgroup
            if g_folded or (pv.subgroup and
                            ("s", (pv.group, pv.subgroup)) in self.collapsed):
                continue
            disp.append(("pv", pv))
        self._display = disp

    @staticmethod
    def _collapse_key(kind: str, ref):
        return ("g", ref) if kind == "header" else ("s", ref)

    def _header_pvs(self, kind: str, ref) -> list[PVConfig]:
        """PVs covered by a header/subheader row."""
        if kind == "header":
            return [p for p in self.pvs if p.group == ref]
        g, s = ref
        return [p for p in self.pvs if p.group == g and p.subgroup == s]

    def reset(self):
        """Structural refresh: rebuild the display rows and repaint everything."""
        self.beginResetModel()
        self._rebuild()
        self.endResetModel()

    def pv_at_row(self, row: int) -> Optional[PVConfig]:
        if 0 <= row < len(self._display):
            kind, ref = self._display[row]
            if kind == "pv":
                return ref
        return None

    def rowCount(self, parent=QModelIndex()):
        return len(self._display)

    def columnCount(self, parent=QModelIndex()):
        return len(COLS)

    def headerData(self, section, orientation, role=_R_DISPLAY):
        if role == _R_DISPLAY and orientation == Qt.Orientation.Horizontal:
            return COLS[section]
        return None

    def flags(self, index):
        if not index.isValid():
            return _F_DROP
        kind, _ = self._display[index.row()]
        if kind in ("header", "subheader"):
            return _F_HEADER
        return _F_PV_CHECK if index.column() == COL_ON else _F_PV

    # --- drag & drop reordering ---------------------------------------
    def supportedDropActions(self):
        return Qt.MoveAction

    def supportedDragActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [PV_MIME]

    def mimeData(self, indexes):
        names = []
        for r in sorted({i.row() for i in indexes}):
            pv = self.pv_at_row(r)
            if pv is not None:
                names.append(pv.name)
        md = QMimeData()
        md.setData(PV_MIME, QByteArray("\n".join(names).encode("utf-8")))
        return md

    def canDropMimeData(self, data, action, row, column, parent):
        return data.hasFormat(PV_MIME)

    def dropMimeData(self, data, action, row, column, parent):
        if action != Qt.MoveAction or not data.hasFormat(PV_MIME):
            return False
        names = [n for n in bytes(data.data(PV_MIME)).decode("utf-8").split("\n") if n]
        if not names:
            return False
        if row != -1:
            target = row
        elif parent.isValid():
            target = parent.row()
        else:
            target = len(self._display)
        win = self.parent()
        if isinstance(win, MonitorWidget):
            win.drop_pvs(names, target)
        # The move is done in-place above; returning True lets the view call the
        # (unimplemented, no-op) removeRows without touching our data.
        return True

    def data(self, index, role=_R_DISPLAY):
        if not index.isValid():
            return None
        kind, ref = self._display[index.row()]
        col = index.column()

        if kind in ("header", "subheader"):
            if col == COL_SHOW:
                shown = [p.show_in_graph for p in self._header_pvs(kind, ref)]
                if role == _R_DISPLAY:
                    return EYE_GLYPH if any(shown) else EYE_OFF_GLYPH
                if role == _R_FG:
                    if all(shown):
                        return EYE_ON_FG
                    return EYE_MIXED_FG if any(shown) else EYE_OFF_FG
                if role == _R_ALIGN:
                    return _ALIGN_CENTER
                if role == _R_TOOLTIP:
                    what = "group" if kind == "header" else "subgroup"
                    return (f"Click to show/hide every PV of this {what} "
                            "in the graph.")
            if role == _R_DISPLAY and col == COL_NAME:
                arrow = "▸" if self._collapse_key(kind, ref) in self.collapsed \
                    else "▾"
                if kind == "header":
                    return f"{arrow} " + (ref or UNGROUPED_LABEL)
                return f"      {arrow} {ref[1]}"
            if role == _R_TOOLTIP and col == COL_NAME:
                return "Click to collapse/expand."
            if role == _R_BG:
                return SUBGROUP_HEADER_BG if kind == "subheader" \
                    else GROUP_HEADER_BG
            if role == _R_FG:
                return GROUP_HEADER_FG
            if role == _R_FONT and col == COL_NAME:
                f = QFont()
                f.setBold(kind == "header")
                f.setItalic(kind == "subheader")
                return f
            if role == _R_ALIGN:
                return _ALIGN_LEFT_V
            return None

        pv = ref
        rt = self.runtime.get(pv.name)

        if role == _R_CHECK and col == COL_ON:
            return _CHECKED if pv.enabled else _UNCHECKED
        if col == COL_SHOW:
            if role == _R_DISPLAY:
                return EYE_GLYPH if pv.show_in_graph else EYE_OFF_GLYPH
            if role == _R_FG:
                return EYE_ON_FG if pv.show_in_graph else EYE_OFF_FG
            if role == _R_ALIGN:
                return _ALIGN_CENTER

        if role == _R_TOOLTIP:
            if col == COL_SHOW:
                return "Click to show/hide this PV in the graph."
            if col == COL_ALARM_STATUS:
                return _alarm_status_tooltip(pv, rt)
            if col == COL_STATE:
                parts = []
                if self.stale:
                    parts.append(
                        "This program has stopped reading. Everything in this "
                        "row is what it read at "
                        f"{self.stale_since or 'the last working pass'} — not "
                        "what the PV is doing now.")
                if rt is not None and rt.frozen:
                    parts.append(_frozen_tooltip(rt))
                if rt is not None and pv.enabled and rt.in_grace():
                    parts.append(_grace_tooltip(rt))
                if pv.enabled and not self.monitoring:
                    parts.append("Monitoring is stopped — values are still "
                                 "read and shown, but nothing is evaluated "
                                 "against the limits and no alerts are sent.")
                if parts:
                    return "\n\n".join(parts)
            if col == COL_UPDATED and rt is not None:
                if rt.data_ts_ns:
                    tip = ("Newest sample in the archive: "
                           + api.ns_to_prague(rt.data_ts_ns)
                           .strftime("%Y-%m-%d %H:%M:%S"))
                else:
                    tip = ("The archiver returned no sample at the last poll — "
                           "this is the time of that attempt, not of any data.")
                if rt.frozen:
                    tip += "\n\n" + _frozen_tooltip(rt)
                return tip
            tip = pv.name
            if pv.gate_pvs:
                tip += "\nDepends on: " + ", ".join(pv.gate_pvs)
                for prof in pv.profiles:
                    tip += "\n  • " + _describe_profile(pv, prof)
                active = rt.active_profile if rt else None
                label = (active.get("label") or "conditional") if active else "Global"
                pinned = rt is not None and rt.dep_view is not None
                tip += f"\nActive limits: {label}" + (" (pinned)" if pinned else "")
            if col in THR_COLS:
                tip += "\nDouble-click to edit limits (Global + rules)."
            if rt and rt.frozen:
                tip += f"\n⚠ Not updating: {rt.frozen_reason}"
            if rt and rt.last_error:
                tip += f"\nLast error: {rt.last_error}"
            return tip

        level = rt.display_level(self.monitoring) if rt else None
        bad = bool(rt and rt.bad_data and level is None and pv.enabled)
        # Data arrives but is not live — outranks the level in the State cell,
        # because a limit verdict on a frozen reading means nothing.
        frozen = bool(rt and rt.frozen)
        # Reading is live but nothing is watching it — flag that in the cell.
        stopped = not self.monitoring and pv.enabled

        if role == _R_BG and col == COL_STATE:
            # Same paint for both "not live" states, since they mean the same
            # thing to whoever is looking: do not trust this cell.
            if self.stale or frozen:
                return QColor(FROZEN_COLOR)
            if bad:
                return QColor(BADDATA_COLOR)
            if level is None:
                return QColor(NODATA_COLOR)
            if stopped:
                return QColor(STOPPED_COLOR)
            return _STATE_BG[level]
        if role == _R_FG and col == COL_STATE:
            if self.stale or level in (AlertLevel.WARNING, AlertLevel.ALARM) \
                    or level is None or stopped or frozen:
                return QColor("white")
            return QColor(SUCCESS)
        # The value itself is real but no longer moving: italics mark it as
        # "last known", the tooltip says since when.
        if role == _R_FONT and frozen and col in (COL_VALUE, COL_UPDATED):
            f = QFont()
            f.setItalic(True)
            return f

        # Alarm-status cell: paint red only when a send failed, so a lost alert
        # stands out; other states use plain text.
        if col == COL_ALARM_STATUS and rt is not None:
            if role == _R_BG and rt.notify_status == "failed":
                return QColor(ALARM_COLOR)
            if role == _R_FG and rt.notify_status == "failed":
                return QColor("white")

        if role == _R_ALIGN and col in (
                COL_VALUE, COL_UNITS, COL_STATE, COL_ALARM_STATUS) + THR_COLS:
            return _ALIGN_CENTER

        if role == _R_DISPLAY:
            if col in (COL_ON, COL_SHOW):
                return None
            if col == COL_NAME:
                return pv.display_name
            if col == COL_PV:
                return pv.name
            if col == COL_VALUE:
                if not rt:
                    return "–"
                if rt.current_value is not None:
                    return _fmt(rt.current_value)
                # Bad data (all readings out of range): still show what the
                # PV last reported, rather than blanking the cell.
                if bad and rt.raw_value is not None:
                    return _fmt(rt.raw_value)
                return "–"
            if col == COL_UNITS:
                return (rt.current_units if rt and rt.current_units else pv.units) or ""
            if col == COL_STATE:
                # Nothing has been read for a while: the cell must not keep
                # saying "ok", which reads as "checked just now and fine".
                if self.stale:
                    return NOT_REFRESHED_LABEL
                if frozen:
                    # Shown for disabled PVs too: a stuck sensor is worth
                    # seeing whether or not this PV may raise alerts.
                    text = FROZEN_LABEL
                elif not pv.enabled:
                    return "off"
                elif bad:
                    text = "bad data"
                elif level is None:
                    text = "no data"
                else:
                    text = level.label.lower()
                # Stopped: the reading is real, but no one is evaluating it.
                return f"⏸ {text}" if stopped else text
            if col == COL_ALARM_STATUS:
                return _alarm_status_text(pv, rt)
            if col == DEP_COL:
                if pv.gate_pvs and pv.profiles:
                    return None      # cell is covered by the rule dropdown
                return _cond_summary(pv)
            # Threshold columns show whichever set is currently in force: the
            # matched conditional profile, else the default set. (Which one is
            # active is spelled out in the row tooltip.)
            active = rt.active_profile if rt else None
            thr = pv.profile_thresholds(active) if active is not None \
                else pv.thresholds()
            if col == THR_COLS[0]:
                return _fmt(thr.alarm_low)
            if col == THR_COLS[1]:
                return _fmt(thr.warn_low)
            if col == THR_COLS[2]:
                return _fmt(thr.warn_high)
            if col == THR_COLS[3]:
                return _fmt(thr.alarm_high)
            if col == COL_UPDATED:
                if rt and rt.last_update_ns:
                    return api.ns_to_prague(rt.last_update_ns).strftime("%H:%M:%S")
                return "–"
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.CheckStateRole or index.column() != COL_ON:
            return False
        pv = self.pv_at_row(index.row())
        if pv is None:
            return False
        pv.enabled = (Qt.CheckState(value) == Qt.Checked)
        self.dataChanged.emit(index, index)
        win = self.parent()
        if isinstance(win, MonitorWidget):
            win.persist()
        return True

    def toggle_show(self, row: int):
        """Flip the eye on a PV row; on a (sub)group row show everything unless
        everything is already shown, then hide it all."""
        if not (0 <= row < len(self._display)):
            return
        kind, ref = self._display[row]
        if kind in ("header", "subheader"):
            pvs = self._header_pvs(kind, ref)
            if not pvs:
                return
            target = not all(p.show_in_graph for p in pvs)
            for p in pvs:
                p.show_in_graph = target
        else:
            pvs = [ref]
            ref.show_in_graph = not ref.show_in_graph
        self.refresh_pvs(pvs)    # eyes on parent/child rows update too
        win = self.parent()
        if isinstance(win, MonitorWidget):
            win.persist()
            # Redraws only when the drawn curves really change (All PVs view);
            # with one PV selected the eye changes nothing on the graph.
            win.graph.refresh_data()

    def toggle_collapse(self, row: int):
        """Fold/unfold a group or subgroup header row."""
        if not (0 <= row < len(self._display)):
            return
        kind, ref = self._display[row]
        if kind not in ("header", "subheader"):
            return
        key = self._collapse_key(kind, ref)
        self.collapsed.symmetric_difference_update({key})
        self.reset()

    def refresh_all(self):
        if self._display:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self._display) - 1, len(COLS) - 1))

    def refresh_pvs(self, pvs):
        """Repaint only the rows of ``pvs`` and the (sub)group headers above
        them (their eye / state roll-up), not the whole table."""
        names = {p.name for p in pvs}
        groups = {p.group for p in pvs}
        subs = {(p.group, p.subgroup) for p in pvs}
        last = len(COLS) - 1
        for r, (kind, ref) in enumerate(self._display):
            if ((kind == "pv" and ref.name in names)
                    or (kind == "header" and ref in groups)
                    or (kind == "subheader" and ref in subs)):
                self.dataChanged.emit(self.index(r, 0), self.index(r, last))

    def refresh_pv(self, pv):
        self.refresh_pvs([pv])


# ---------------------------------------------------------------------------
# Optional double field (spinbox + enable checkbox -> None when unchecked)
# ---------------------------------------------------------------------------

class OptionalDoubleField(QWidget):
    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.chk = QCheckBox(label)
        self.chk.setStyleSheet(_CHK_STYLE)
        # As wide as the number it holds (grows while a longer one is typed);
        # a trailing stretch keeps it beside its tick box.
        self.spin = _FitDoubleBox()
        self.spin.setRange(-1e12, 1e12)
        self.spin.setDecimals(4)
        self.spin.setEnabled(False)
        self.chk.toggled.connect(self.spin.setEnabled)
        lay.addWidget(self.chk)
        lay.addWidget(self.spin)
        lay.addStretch(1)

    def setToolTip(self, text: str):
        # Qt shows a child's own tooltip, not the parent's, so a tooltip on this
        # container alone would never appear over the checkbox/spinbox. Push it
        # onto both children (and keep it on self for completeness).
        super().setToolTip(text)
        self.chk.setToolTip(text)
        self.spin.setToolTip(text)

    def value(self) -> Optional[float]:
        return self.spin.value() if self.chk.isChecked() else None

    def set_value(self, v: Optional[float]):
        if v is None:
            self.chk.setChecked(False)
        else:
            self.chk.setChecked(True)
            self.spin.setValue(v)


# ---------------------------------------------------------------------------
# Compact condition parsing/formatting for the thresholds editor
# ---------------------------------------------------------------------------

def _to_float(text) -> Optional[float]:
    """Parse a cell string to float, or None if blank/invalid."""
    try:
        return float(str(text).strip().replace(",", "."))
    except (ValueError, TypeError):
        return None


def _fmt_num(v: Optional[float]) -> str:
    """Compact number for a cell: '' for None, no trailing zeros otherwise."""
    if v is None:
        return ""
    return f"{v:g}"


def _parse_cond(text: str) -> list:
    """Parse a compact dependency condition into ``[lo, hi]`` (None = open).

    '' / 'any' / '*'      -> [None, None]      (any value)
    '5'                   -> [5, 5]            (exactly 5)
    '1-3' / '1..3' / '1:3'-> [1, 3]            (range)
    '>=5' / '≥5' / '>5'   -> [5, None]         (at least)
    '<=5' / '≤5' / '<5'   -> [None, 5]         (at most)
    """
    t = (text or "").strip().lower().replace(" ", "")
    if t in ("", "any", "*", "-", "—"):
        return [None, None]
    for pref in ("≥", ">=", ">"):
        if t.startswith(pref):
            return [_to_float(t[len(pref):]), None]
    for pref in ("≤", "<=", "<"):
        if t.startswith(pref):
            return [None, _to_float(t[len(pref):])]
    for sep in ("..", "…", "–", "—", ":"):
        if sep in t:
            a, _, b = t.partition(sep)
            return [_to_float(a), _to_float(b)]
    # bare hyphen range, but not a leading minus sign (negative number)
    if "-" in t[1:]:
        idx = t.index("-", 1)
        return [_to_float(t[:idx]), _to_float(t[idx + 1:])]
    v = _to_float(t)
    return [v, v]


def _fmt_cond(cond) -> str:
    """Inverse of :func:`_parse_cond` for display in a cell."""
    lo, hi = (list(cond) + [None, None])[:2] if cond else (None, None)
    if lo is None and hi is None:
        return ""
    if lo is not None and hi is not None:
        return _fmt_num(lo) if lo == hi else f"{_fmt_num(lo)}–{_fmt_num(hi)}"
    return f"≥{_fmt_num(lo)}" if hi is None else f"≤{_fmt_num(hi)}"


def _profile_rule_text(pv: "PVConfig", prof: dict) -> str:
    """Compact condition summary of one rule, e.g. 'HighPowerStatus=1' or
    'HALL=1 & RATE≥5'. Empty when the rule has no real conditions."""
    conds = prof.get("conds") or []
    parts = []
    for i, name in enumerate(pv.gate_pvs):
        cond = conds[i] if i < len(conds) else None
        lo, hi = (list(cond) + [None, None])[:2] if cond else (None, None)
        if lo is None and hi is None:
            continue
        short = api.shorten_pv_name(name)
        if lo is not None and hi is not None and lo == hi:
            parts.append(f"{short}={_fmt_num(lo)}")
        else:
            parts.append(f"{short}{_fmt_cond(cond)}")
    return " & ".join(parts)


def _profile_item_text(pv: "PVConfig", i: int, prof: dict) -> str:
    """Dropdown item text for one rule: its label plus the condition summary."""
    rule = _profile_rule_text(pv, prof)
    label = (prof.get("label") or "").strip()
    if label and rule:
        return f"{label}  ({rule})"
    return label or rule or f"Rule {i + 1}"


def _cond_summary(pv: "PVConfig") -> str:
    """One-line, read-only summary of a PV's dependency rules for the table.

    Each rule's active dependencies are ANDed ('&'); rules are ORed (' / ').
    e.g. 'HighPower=1' or 'Low=1 / High=1'."""
    if not pv.gate_pvs or not pv.profiles:
        return ", ".join(api.shorten_pv_name(g) for g in pv.gate_pvs)
    rules = []
    for prof in pv.profiles:
        rule = _profile_rule_text(pv, prof)
        rules.append(rule if rule else (prof.get("label") or "any"))
    return " / ".join(r for r in rules if r)


# ---------------------------------------------------------------------------
# Compact thresholds editor: default limits + conditional rules in one table
# ---------------------------------------------------------------------------

class ThresholdsEditor(QWidget):
    """One compact table editing a PV's alert limits.

    The pinned first row ('Global') holds the limits used when no rule matches.
    Each further row is a conditional rule. Within a row every dependency
    condition must hold (AND); rules are checked top to bottom and the first
    match wins, so separate rows act as OR. An empty limit cell means that side
    is not checked; an empty dependency cell means 'any value'.
    """

    HDR = ["Rule", "Dep 1", "Dep 2", "Alarm ≤", "Warn ≤", "Warn ≥", "Alarm ≥"]
    # Threshold cells sit in columns 3..6, ordered along the number line:
    #   col 3 = alarm_low, col 4 = warn_low, col 5 = warn_high, col 6 = alarm_high.
    # This tuple maps each of those columns to its (wl, wh, al, ah)-tuple index.
    _THR_COL_TO_IDX = (2, 0, 1, 3)   # alarm_low, warn_low, warn_high, alarm_high

    def __init__(self, win, pv: "PVConfig", parent=None):
        super().__init__(parent)
        self._win = win
        self._dep_names = ["", ""]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        dep_box = QGroupBox("Dependency PVs  (other PVs the rules below react to)")
        dep_box.setStyleSheet(_GROUP_STYLE)
        dv = QVBoxLayout(dep_box)
        self.dep_edits: list[QLineEdit] = []
        for i in range(2):
            row = QHBoxLayout()
            row.addWidget(QLabel(f"Dependency PV {i + 1}"))
            edit = QLineEdit()
            edit.setPlaceholderText("blank = not used")
            edit.setToolTip(
                "Another PV whose value a rule below can require to sit in a "
                "range (e.g. High/Low power status, sys-rate). Leave blank to "
                "use fewer dependencies.")
            edit.textChanged.connect(self._refresh_dep_headers)
            row.addWidget(edit, 1)
            br = QPushButton("Browse")
            br.setStyleSheet(SECONDARY_STYLE)
            br.setToolTip("Pick this dependency PV from the CPVA channel list.")
            br.clicked.connect(lambda _=False, e=edit: self._browse_into(e))
            row.addWidget(br)
            self.dep_edits.append(edit)
            dv.addLayout(row)
        lay.addWidget(dep_box)

        self.table = QTableWidget(0, len(self.HDR))
        self.table.setHorizontalHeaderLabels(self.HDR)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setMinimumSectionSize(70)
        for c in range(1, len(self.HDR)):
            hh.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, 95)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(200)
        self.table.setToolTip(
            "Row 'Global' = limits used when no rule matches.\n"
            "Add rules that depend on the PVs above. Within a row all "
            "conditions must hold (AND); the first matching rule wins, so "
            "rules act as OR.\n\n"
            "Condition syntax:  blank = any · 1 = exactly 1 · 1-3 = range · "
            "≥5 = at least 5 · ≤5 = at most 5.\n"
            "Empty limit cell = that side not checked.")
        lay.addWidget(self.table)

        btns = QHBoxLayout()
        add = QPushButton("+ Add rule")
        add.setStyleSheet(SECONDARY_STYLE)
        add.setToolTip("Add a conditional rule (a new row).")
        add.clicked.connect(lambda: self._add_rule())
        rm = QPushButton("Remove rule")
        rm.setStyleSheet(SECONDARY_STYLE)
        rm.setToolTip("Delete the selected rule row(s). The Global row stays.")
        rm.clicked.connect(self._remove_selected)
        btns.addWidget(add)
        btns.addWidget(rm)
        btns.addStretch(1)
        lay.addLayout(btns)

        hint = QLabel(
            "AND within a row · OR across rows (first match wins). Leave a "
            "dependency blank in a rule to mean 'any value'.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#777; font-size:11px;")
        lay.addWidget(hint)

        if pv is not None:
            self.load(pv)

    # --- dependency headers / editability ------------------------------
    def _refresh_dep_headers(self):
        self._dep_names = [e.text().strip() for e in self.dep_edits]
        for i in range(2):
            name = self._dep_names[i]
            hdr = api.shorten_pv_name(name) if name else f"Dep {i + 1} (unused)"
            self.table.horizontalHeaderItem(1 + i).setText(hdr)
        self._sync_dep_editable()

    def _sync_dep_editable(self):
        """Grey out dependency cells with no PV set, and the Default row's."""
        for r in range(self.table.rowCount()):
            is_default = (r == 0)
            for i in range(2):
                item = self.table.item(r, 1 + i)
                if item is None:
                    continue
                usable = bool(self._dep_names[i]) and not is_default
                if usable:
                    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled
                                  | Qt.ItemIsEditable)
                else:
                    item.setText("—" if is_default else "")
                    item.setFlags(Qt.ItemIsSelectable)

    def _browse_into(self, edit: QLineEdit):
        dlg = PVBrowserDialog(self._win, self._win._all_channels,
                              float(self._win.settings["http_timeout_s"]))
        if not self._win._all_channels and dlg._all:
            self._win._all_channels = dlg._all
        if dlg.exec() == QDialog.Accepted and dlg.selected:
            edit.setText(dlg.selected[0])

    # --- rows ----------------------------------------------------------
    def _new_row(self, label: str, label_locked: bool, conds: list, thr: list):
        r = self.table.rowCount()
        self.table.insertRow(r)
        li = QTableWidgetItem(label)
        if label_locked:
            li.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            f = li.font()
            f.setBold(True)
            li.setFont(f)
        self.table.setItem(r, 0, li)
        for i in range(2):
            cond = conds[i] if i < len(conds) else None
            self.table.setItem(r, 1 + i, QTableWidgetItem(_fmt_cond(cond)))
        # thr is (warn_low, warn_high, alarm_low, alarm_high); place each into
        # its number-line column (Alarm ≤, Warn ≤, Warn ≥, Alarm ≥).
        for k, idx in enumerate(self._THR_COL_TO_IDX):
            self.table.setItem(r, 3 + k, QTableWidgetItem(_fmt_num(thr[idx])))
        return r

    def _add_rule(self, prof: Optional[dict] = None):
        conds = (prof.get("conds") or []) if prof else []
        thr = ([prof.get("warn_low"), prof.get("warn_high"),
                prof.get("alarm_low"), prof.get("alarm_high")]
               if prof else [None, None, None, None])
        self._new_row(prof.get("label", "") if prof else "", False, conds, thr)
        self._sync_dep_editable()

    def _remove_selected(self):
        # Row 0 is the pinned Default set and is never removed.
        rows = sorted({i.row() for i in self.table.selectedIndexes()
                       if i.row() > 0}, reverse=True)
        for r in rows:
            self.table.removeRow(r)

    # --- load / apply --------------------------------------------------
    def load(self, pv: "PVConfig"):
        for i in range(2):
            self.dep_edits[i].setText(
                pv.gate_pvs[i] if i < len(pv.gate_pvs) else "")
        self.table.setRowCount(0)
        self._new_row("Global", True, [None, None],
                      [pv.warn_low, pv.warn_high, pv.alarm_low, pv.alarm_high])
        for prof in pv.profiles:
            self._add_rule(prof)
        self._refresh_dep_headers()

    def set_default_thresholds(self, wl, wh, al, ah):
        """Fill the Global row (used by Learn)."""
        thr = (wl, wh, al, ah)
        for k, idx in enumerate(self._THR_COL_TO_IDX):
            self.table.setItem(0, 3 + k, QTableWidgetItem(_fmt_num(thr[idx])))

    def _cell(self, r: int, c: int) -> str:
        item = self.table.item(r, c)
        return item.text().strip() if item else ""

    def order_problem(self) -> str:
        """'' when every row's four limits run alarm low ≤ warn low ≤ warn
        high ≤ alarm high, else what is wrong and in which row. Same check
        /change makes (bot_commands.check_limit_order); without it a warning
        above its alarm (Source pressure: warn 0.09, alarm 0.01) was saved and
        the warning could never fire."""
        if self.table.state() == QAbstractItemView.EditingState:
            self.table.setFocus()           # commit a cell still being typed
        for r in range(self.table.rowCount()):
            vals = {"alarm_low": _to_float(self._cell(r, 3)),
                    "warn_low": _to_float(self._cell(r, 4)),
                    "warn_high": _to_float(self._cell(r, 5)),
                    "alarm_high": _to_float(self._cell(r, 6))}
            why = bot_commands.check_limit_order(vals)
            if why:
                row = self._cell(r, 0) or ("Global" if r == 0 else f"rule {r}")
                return f"{row}: {why}"
        return ""

    def apply_to(self, pv: "PVConfig"):
        """Write edited default limits, dependency PVs and rules back into pv."""
        # If a cell is still in edit mode (Save clicked without first leaving
        # the cell), commit that pending edit before reading — otherwise
        # item.text() returns the OLD value and the typed one is silently
        # dropped. This is the likely reason a hand-set '1' condition reverted
        # to its previous [0, 1].
        if self.table.state() == QAbstractItemView.EditingState:
            self.table.setFocus()
        # Columns 3..6 are Alarm ≤, Warn ≤, Warn ≥, Alarm ≥ (number-line order).
        pv.alarm_low = _to_float(self._cell(0, 3))
        pv.warn_low = _to_float(self._cell(0, 4))
        pv.warn_high = _to_float(self._cell(0, 5))
        pv.alarm_high = _to_float(self._cell(0, 6))
        kept = [(name, slot) for slot, name in
                enumerate(e.text().strip() for e in self.dep_edits) if name]
        pv.gate_pvs = [name for name, _ in kept]
        profiles = []
        for r in range(1, self.table.rowCount()):
            label = self._cell(r, 0)
            conds_full = [_parse_cond(self._cell(r, 1)),
                          _parse_cond(self._cell(r, 2))]
            # Columns 3..6 are Alarm ≤, Warn ≤, Warn ≥, Alarm ≥.
            alarm_low = _to_float(self._cell(r, 3))
            warn_low = _to_float(self._cell(r, 4))
            warn_high = _to_float(self._cell(r, 5))
            alarm_high = _to_float(self._cell(r, 6))
            thr = (warn_low, warn_high, alarm_low, alarm_high)
            cond_set = any(conds_full[slot] != [None, None] for _, slot in kept)
            if not (label or cond_set or any(v is not None for v in thr)):
                continue
            profiles.append({
                "label": label,
                "conds": [conds_full[slot] for _, slot in kept],
                "warn_low": warn_low, "warn_high": warn_high,
                "alarm_low": alarm_low, "alarm_high": alarm_high,
            })
        pv.profiles = profiles


class ThresholdsPopup(QDialog):
    """Small dialog wrapping :class:`ThresholdsEditor` for one PV, opened from
    the main table's threshold cells so the user picks default vs a conditional
    rule and edits the numbers in place."""

    def __init__(self, win, pv: "PVConfig"):
        super().__init__(win)
        self.setWindowTitle(f"Limits — {pv.display_name}")
        self.resize(900, 600)
        self.setMinimumSize(760, 500)
        self.pv = pv
        lay = QVBoxLayout(self)
        info = QLabel(pv.name)
        info.setStyleSheet("color:#555;")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.editor = ThresholdsEditor(win, pv)
        lay.addWidget(self.editor, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setStyleSheet(_BTN_SUCCESS)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _save(self):
        why = self.editor.order_problem()
        if why:
            QMessageBox.warning(self, "Limits out of order", why)
            return
        self.editor.apply_to(self.pv)
        self.accept()


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------

class PVBrowserDialog(QDialog):
    """Type-to-filter browser over all CPVA channels."""

    def __init__(self, parent, channels: list[str], timeout: float):
        super().__init__(parent)
        self.setWindowTitle("Add PV — browse channels")
        self.resize(560, 560)
        self.selected: list[str] = []
        self._all = channels or []
        self._timeout = timeout

        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Filter — words in any order (e.g. "chl temp")')
        self.search.setToolTip(
            "Type to filter the full CPVA channel list below. Space-separated "
            "words must all match (AND); * matches any run of characters. "
            "Example: 'temp * L3' shows channels containing both 'temp' and 'L3'.")
        # Filtered once typing pauses, not per keystroke: each pass scans the
        # whole channel list and refills up to 2000 rows.
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._apply_filter)
        self.search.textChanged.connect(lambda _t: self._filter_timer.start())
        lay.addWidget(self.search)

        self.list = QListWidget()
        self.list.setToolTip(
            "All archiver channels matching the filter (capped at 2000 shown). "
            "Select one or more (Ctrl/Shift-click) and click 'Add selected', or "
            "double-click a single channel to add it and close.")
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.itemDoubleClicked.connect(lambda *_: self._accept())
        lay.addWidget(self.list, 1)

        self.count = QLabel("")
        lay.addWidget(self.count)

        bb = QDialogButtonBox()
        add = bb.addButton("Add selected", QDialogButtonBox.AcceptRole)
        add.setStyleSheet(_BTN_PRIMARY)
        add.setToolTip("Add every highlighted channel to the monitor list and "
                       "close this browser.")
        bb.addButton("Close", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        if self._all:
            self._apply_filter()
        else:
            self.count.setText("Loading channels…")
        # Asked again on every opening, even with a list in hand: channels added
        # to the archiver while the program is open (SPIDER GDD, TPD and FOG on
        # 2026-10-13) were not offered until a restart. Measured 2026-10-13: the
        # whole list, 9747 names, comes back in ~0.03 s.
        self._load_channels()

    def _load_channels(self):
        sig = _ChannelsSignals(self)
        sig.done.connect(self._on_loaded)
        sig.error.connect(self._on_load_failed)
        self._sig = sig
        QThreadPool.globalInstance().start(_ChannelsWorker(sig, self._timeout))

    def _on_load_failed(self, err: str):
        if not self._all:              # an older list on screen stays usable
            self.count.setText(f"Channel load failed: {err}")

    def _on_loaded(self, channels):
        if not channels and self._all:
            return
        parent = self.parent()
        if channels and parent is not None and hasattr(parent, "_all_channels"):
            parent._all_channels = channels      # the next opening starts from it
        if channels == self._all:
            return                     # nothing new — keep the list and the picks
        picked = {i.text() for i in self.list.selectedItems()}
        self._all = channels
        self._apply_filter()
        for i in range(self.list.count()):
            if self.list.item(i).text() in picked:
                self.list.item(i).setSelected(True)

    def _apply_filter(self):
        # The house PV search (bot_commands): every word must be in the name,
        # in any order, best hits first. An empty box lists every channel.
        tokens = bot_commands.split_query(self.search.text())
        if tokens:
            scored = []
            for i, c in enumerate(self._all):
                s = bot_commands.rank_pv_match(c, c, tokens)
                if s is not None:
                    scored.append((s, i, c))
            scored.sort(key=lambda t: (t[0], t[1]))
            matches = [c for _s, _i, c in scored]
        else:
            matches = list(self._all)
        capped = matches[:2000]
        self.list.clear()
        for c in capped:
            self.list.addItem(QListWidgetItem(c))
        extra = "" if len(matches) <= 2000 else " (showing first 2000)"
        self.count.setText(f"{len(matches)} match / {len(self._all)} total{extra}")

    def _accept(self):
        self.selected = [i.text() for i in self.list.selectedItems()]
        if self.selected:
            self.accept()


class PVEditDialog(QDialog):
    def __init__(self, parent: "MonitorWidget", pv: PVConfig):
        super().__init__(parent)
        self.setWindowTitle(f"Edit PV — {pv.display_name}")
        self.resize(840, 720)
        self.setMinimumSize(720, 600)
        self._win = parent
        self.pv = pv

        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        lay = QVBoxLayout(host)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

        info = QLabel(pv.name)
        info.setStyleSheet("color:#555;")
        info.setWordWrap(True)
        lay.addWidget(info)

        form = QFormLayout()
        self.name_edit = QLineEdit(pv.display_name)
        self.name_edit.setToolTip(
            "Friendly label shown in the monitor table, graph and alert "
            "messages instead of the raw PV name. Does not change the PV itself.")
        form.addRow("Display name", self.name_edit)
        self.units_combo = _NoWheelComboBox()
        self.units_combo.setEditable(True)
        self.units_combo.lineEdit().setPlaceholderText(
            "e.g. DegC — overrides the archiver's units")
        self.units_combo.setToolTip(
            "Unit shown next to values and on plot axes (e.g. DegC, %, mbar). "
            "Pick a unit already used by another PV, or type a new one. "
            "Overrides whatever the archiver reports. Leave blank to use the "
            "archiver's own units.")
        self.units_combo.addItem("")
        for u in sorted({p.units for p in parent.pvs if p.units}):
            self.units_combo.addItem(u)
        self.units_combo.setCurrentText(pv.units)
        form.addRow("Units", self.units_combo)
        self.group_combo = _NoWheelComboBox()
        self.group_combo.setEditable(True)
        self.group_combo.setToolTip(
            "PVs sharing a group name are shown together under a group header. "
            "Leave blank for ungrouped.")
        self.group_combo.addItem("")
        for g in sorted({p.group for p in parent.pvs if p.group}):
            self.group_combo.addItem(g)
        self.group_combo.setCurrentText(pv.group)
        form.addRow("Group", self.group_combo)
        self.subgroup_combo = _NoWheelComboBox()
        self.subgroup_combo.setEditable(True)
        self.subgroup_combo.setToolTip(
            "Optional second grouping level shown as an indented sub-header "
            "inside the group (e.g. 'Chillers' under 'Temperatures'). "
            "Leave blank for none.")
        self.subgroup_combo.addItem("")
        for s in sorted({p.subgroup for p in parent.pvs if p.subgroup}):
            self.subgroup_combo.addItem(s)
        self.subgroup_combo.setCurrentText(pv.subgroup)
        form.addRow("Subgroup", self.subgroup_combo)
        self.enabled_chk = QCheckBox("Enable alerting for this PV")
        self.enabled_chk.setStyleSheet(_CHK_STYLE)
        self.enabled_chk.setToolTip(
            "When on, this PV is evaluated against its thresholds and can raise "
            "Warning/Alarm alerts. When off, it is still polled and plotted but "
            "never triggers a notification.")
        self.enabled_chk.setChecked(pv.enabled)
        form.addRow("", self.enabled_chk)
        self.frozen_chk = QCheckBox(
            "Report this PV as not updating when no new readings arrive")
        self.frozen_chk.setStyleSheet(_CHK_STYLE)
        self.frozen_chk.setToolTip(
            "On (default): if the archiver has no newer reading for this PV, "
            "the State column shows 'not updating' and an alert says the value "
            "shown is old.\n"
            "A value that stays the same is never reported: while new readings "
            "keep arriving the PV is live, however steady the number is (a "
            "regulated chiller sits on one tenth of a degree for two hours).\n"
            "Turn it off for PVs that are archived only now and then on "
            "purpose.")
        self.frozen_chk.setChecked(pv.frozen_check)
        form.addRow("", self.frozen_chk)
        self.setpoint_edit = QLineEdit(pv.setpoint_pv)
        self.setpoint_edit.setPlaceholderText(
            "e.g. L3-UTIL-CHL03-003:TempSP — empty = off")
        self.setpoint_edit.setToolTip(
            "The PV holding this value's set point. When filled in, an early "
            "warning is sent as soon as the value is above its set point by the "
            "amount in Settings AND got there fast (a chiller losing its "
            "cooling) — long before the Alarm limit.\n"
            "A fall never alerts, and nothing is sent while the set point is at "
            "the shutdown value (15 °C, the evening switch-off).")
        form.addRow("Set point PV", self.setpoint_edit)
        # How often an ongoing Warning/Alarm is repeated, for this PV alone.
        rep_row = QHBoxLayout()
        rep_row.setContentsMargins(0, 0, 0, 0)
        self.repeat_combo = _NoWheelComboBox()
        glob_min = float(parent.settings.get("renotify_cooldown_minutes", 60))
        self.repeat_combo.addItem(
            f"Default ({repeat_text(glob_min)})", None)
        for minutes in REPEAT_CHOICES:
            self.repeat_combo.addItem(repeat_text(minutes).capitalize(),
                                      float(minutes))
        if pv.repeat_minutes is not None and \
                self.repeat_combo.findData(float(pv.repeat_minutes)) < 0:
            # A value set elsewhere (an older list, the share) stays choosable.
            self.repeat_combo.addItem(
                repeat_text(pv.repeat_minutes).capitalize(),
                float(pv.repeat_minutes))
        idx = (0 if pv.repeat_minutes is None else
               self.repeat_combo.findData(float(pv.repeat_minutes)))
        self.repeat_combo.setCurrentIndex(max(0, idx))
        self.repeat_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.repeat_combo.setToolTip(
            "While this PV stays in Warning or Alarm, the message is repeated "
            "this often.\n"
            "Default = the 'Re-notify cooldown' in Settings, for every PV that "
            "has no interval of its own.\n"
            "Never = only the first message.\n"
            "The message that the PV is back to OK is sent either way.")
        rep_row.addWidget(self.repeat_combo)
        rep_row.addStretch(1)
        form.addRow("Repeat message", rep_row)
        lay.addLayout(form)

        thr_box = QGroupBox("Alert limits  (Global row + conditional rules)")
        thr_box.setStyleSheet(_GROUP_STYLE)
        tbl = QVBoxLayout(thr_box)
        self.thr_editor = ThresholdsEditor(parent, pv)
        tbl.addWidget(self.thr_editor)
        lay.addWidget(thr_box)

        vrg = QGroupBox("Valid range  (sensor-error filter)")
        vrg.setStyleSheet(_GROUP_STYLE)
        vrl = QVBoxLayout(vrg)
        self.f_valid_min = OptionalDoubleField("Drop readings below <")
        self.f_valid_min.setToolTip(
            "Sensor-error guard: readings below this value are treated as bad and "
            "discarded everywhere (plot, alarms, Learn). Overrides the global "
            "default for this PV. Unticked = use the global default.")
        self.f_valid_max = OptionalDoubleField("Drop readings above >")
        self.f_valid_max.setToolTip(
            "Sensor-error guard: readings above this value are treated as bad and "
            "discarded everywhere (plot, alarms, Learn). Overrides the global "
            "default for this PV. Unticked = use the global default.")
        vrl.addWidget(self.f_valid_min)
        vrl.addWidget(self.f_valid_max)
        self.f_valid_min.set_value(pv.valid_min)
        self.f_valid_max.set_value(pv.valid_max)
        gmin, gmax, row = parent._global_valid_range(pv)
        hint = QLabel(f"Unchecked = use the global range for “{row}” "
                      f"[{_fmt(gmin)} .. {_fmt(gmax)}] (Settings → "
                      "Sensor-error ranges, chosen by group, then unit). "
                      "Out-of-range readings are dropped everywhere "
                      "(plot, alarms, Learn).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#777; font-size:11px;")
        vrl.addWidget(hint)
        lay.addWidget(vrg)

        learn = QGroupBox("Learn from history")
        learn.setStyleSheet(_GROUP_STYLE)
        ll = QHBoxLayout(learn)
        ll.addWidget(QLabel("Days"))
        self.days = _FitSpinBox()
        self.days.setRange(1, 90)
        self.days.setToolTip(
            "How many days of archiver history to sample when learning "
            "thresholds. More days = a more stable baseline but slower to fetch. "
            "Range 1–90.")
        self.days.setValue(int(parent.settings["learn_days_default"]))
        ll.addWidget(self.days)
        ll.addSpacing(10)
        ll.addWidget(QLabel("warn k"))
        self.warn_k = _FitDoubleBox()
        self.warn_k.setDecimals(1)
        self.warn_k.setRange(0.5, 20)
        self.warn_k.setSingleStep(0.5)
        self.warn_k.setToolTip(
            "Warning band width, in spreads (≈ standard deviations) around the "
            "learned centre. Warning thresholds are set at centre ± k×spread. "
            "Smaller k = tighter, more sensitive warnings.")
        self.warn_k.setValue(float(parent.settings["warn_k_default"]))
        ll.addWidget(self.warn_k)
        ll.addSpacing(10)
        ll.addWidget(QLabel("alarm k"))
        self.alarm_k = _FitDoubleBox()
        self.alarm_k.setDecimals(1)
        self.alarm_k.setRange(0.5, 30)
        self.alarm_k.setSingleStep(0.5)
        self.alarm_k.setToolTip(
            "Alarm band width, in spreads around the learned centre "
            "(centre ± k×spread). Set larger than 'warn k' so alarms sit outside "
            "the warning band.")
        self.alarm_k.setValue(float(parent.settings["alarm_k_default"]))
        ll.addWidget(self.alarm_k)
        self.learn_btn = QPushButton("Learn")
        self.learn_btn.setStyleSheet(_BTN_PRIMARY)
        self.learn_btn.setToolTip(
            "Fetch this PV's history for the chosen number of days and compute "
            "Warning/Alarm thresholds from its centre and spread. Results fill "
            "the fields above for review — nothing is saved until you click Save.")
        self.learn_btn.clicked.connect(self._learn)
        ll.addSpacing(10)
        ll.addWidget(self.learn_btn)
        ll.addStretch(1)
        lay.addWidget(learn)

        self.learn_prog = QProgressBar()
        self.learn_prog.setVisible(False)
        self.learn_prog.setFormat("%v / %m chunks")
        lay.addWidget(self.learn_prog)

        self.learn_status = QLabel("")
        self.learn_status.setWordWrap(True)
        self.learn_status.setStyleSheet("color:#555;")
        lay.addWidget(self.learn_status)

        lay.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setStyleSheet(_BTN_SUCCESS)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)

    def _learn(self):
        self.learn_btn.setEnabled(False)
        self.learn_status.setText("Learning…")
        self.learn_prog.setRange(0, 0)   # busy until first chunk completes
        self.learn_prog.setVisible(True)
        sig = _LearnSignals(self)
        sig.done.connect(self._on_learned)
        sig.error.connect(self._on_learn_error)
        sig.log.connect(self.learn_status.setText)
        sig.progress.connect(self._on_progress)
        self._learn_sig = sig
        # Learn honours the same valid range that would be saved for this PV,
        # using the checkbox values live (falling back to the global default).
        glo, ghi, _ = self._win._global_valid_range(
            self.pv, units=(self.units_combo.currentText().strip()
                            or self._win._pv_units_of(self.pv)))
        vmin = self.f_valid_min.value()
        if vmin is None:
            vmin = glo
        vmax = self.f_valid_max.value()
        if vmax is None:
            vmax = ghi
        worker = _LearnWorker(
            sig, self.pv.name, self.days.value(),
            self.warn_k.value(), self.alarm_k.value(),
            float(self._win.settings["http_timeout_s"]), vmin, vmax,
            # Closing the dialog stops the read at its next request.
            cancel_fn=lambda: getattr(self, "_closing", False))
        QThreadPool.globalInstance().start(worker)

    def done(self, r):
        self._closing = True
        super().done(r)

    def _on_progress(self, dt):
        done, total = dt
        if total:
            self.learn_prog.setRange(0, total)
            self.learn_prog.setValue(done)

    def _on_learned(self, r: dict):
        self.learn_btn.setEnabled(True)
        self.learn_prog.setVisible(False)
        self.thr_editor.set_default_thresholds(
            r["warn_low"], r["warn_high"], r["alarm_low"], r["alarm_high"])
        if r.get("units") and not self.units_combo.currentText().strip():
            self.units_combo.setCurrentText(r["units"])
        self._pending_stats = _stats_from_result(r)
        dropped = f", {r['rejected']} dropped" if r.get("rejected") else ""
        window = ""
        if r.get("window_start") and r.get("window_end"):
            window = f"\nData: {r['window_start']} → {r['window_end']}"
        self.learn_status.setText(
            f"Learned from {r['n']} in-range pts / {r['days']} d{dropped} "
            f"({r['method']}, center={r['center']:g}, spread={r['spread']:g}). "
            f"Review and Save.{window}")

    def _on_learn_error(self, msg: str):
        self.learn_btn.setEnabled(True)
        self.learn_prog.setVisible(False)
        self.learn_status.setText(f"⚠ {msg}")

    def _save(self):
        why = self.thr_editor.order_problem()
        if why:
            QMessageBox.warning(self, "Limits out of order", why)
            return
        pv = self.pv
        pv.display_name = self.name_edit.text().strip() or pv.display_name
        pv.units = self.units_combo.currentText().strip()
        pv.group = self.group_combo.currentText().strip()
        pv.subgroup = self.subgroup_combo.currentText().strip()
        pv.enabled = self.enabled_chk.isChecked()
        self.thr_editor.apply_to(pv)   # default limits + gate_pvs + profiles
        pv.valid_min = self.f_valid_min.value()
        pv.valid_max = self.f_valid_max.value()
        pv.frozen_check = self.frozen_chk.isChecked()
        pv.setpoint_pv = self.setpoint_edit.text().strip()
        pv.repeat_minutes = self.repeat_combo.currentData()
        if hasattr(self, "_pending_stats"):
            pv.learned_at = datetime.now(api.TZ_PRAGUE).isoformat(timespec="seconds")
            pv.learn_stats = self._pending_stats
        self.accept()


class GroupsDialog(QDialog):
    """Manage the group / subgroup structure in one place.

    Tree: groups → subgroups → PVs. Double-click a group/subgroup to rename
    it; drag PVs (or whole subgroups) where they belong; buttons add new
    groups/subgroups. On Save the tree order becomes the table order and each
    PV adopts the group/subgroup it sits under.
    """

    _UNGROUPED = "\x00ungrouped"   # marker in item data for the '(Ungrouped)' node

    def __init__(self, parent: "MonitorWidget"):
        super().__init__(parent)
        self.setWindowTitle("Groups")
        self.resize(480, 560)
        lay = QVBoxLayout(self)
        hint = QLabel("Drag PVs (or whole subgroups) to move them between "
                      "groups. Double-click a group or subgroup to rename it. "
                      "Deleting a group/subgroup keeps its PVs (they move up "
                      "one level); empty groups disappear on Save. The "
                      "(Ungrouped) node is automatic — it can't be renamed "
                      "or deleted.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#555;")
        lay.addWidget(hint)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setDefaultDropAction(Qt.MoveAction)
        root = self.tree.invisibleRootItem()
        root.setFlags(root.flags() & ~Qt.ItemIsDropEnabled)
        lay.addWidget(self.tree, 1)

        # Build: groups in first-appearance order; "" group last as (Ungrouped).
        groups: list[str] = []
        for pv in parent.pvs:
            if pv.group not in groups:
                groups.append(pv.group)
        if "" in groups:                      # keep ungrouped at the bottom
            groups.remove("")
            groups.append("")
        for g in groups:
            g_item = self._make_group_item(g)
            subs_seen: dict[str, QTreeWidgetItem] = {}
            for pv in parent.pvs:
                if pv.group != g:
                    continue
                host = g_item
                if pv.subgroup:
                    if pv.subgroup not in subs_seen:
                        subs_seen[pv.subgroup] = self._make_subgroup_item(
                            g_item, pv.subgroup)
                    host = subs_seen[pv.subgroup]
                self._make_pv_item(host, pv)
        self.tree.expandAll()

        btns = QHBoxLayout()
        b_group = QPushButton("New group")
        b_group.setStyleSheet(SECONDARY_STYLE)
        b_group.clicked.connect(self._new_group)
        b_sub = QPushButton("New subgroup")
        b_sub.setStyleSheet(SECONDARY_STYLE)
        b_sub.setToolTip("Adds a subgroup under the selected group.")
        b_sub.clicked.connect(self._new_subgroup)
        b_ren = QPushButton("Rename")
        b_ren.setStyleSheet(SECONDARY_STYLE)
        b_ren.setToolTip("Rename the selected group/subgroup "
                         "(same as double-clicking it).")
        b_ren.clicked.connect(self._rename)
        b_del = QPushButton("Delete")
        b_del.setStyleSheet(SECONDARY_STYLE)
        b_del.setToolTip("Dissolve the selected group/subgroup — its PVs move "
                         "up one level (group → Ungrouped, subgroup → its "
                         "group).")
        b_del.clicked.connect(self._delete)
        btns.addWidget(b_group)
        btns.addWidget(b_sub)
        btns.addWidget(b_ren)
        btns.addWidget(b_del)
        btns.addStretch(1)
        lay.addLayout(btns)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setStyleSheet(_BTN_SUCCESS)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    # --- item factories --------------------------------------------------
    def _make_group_item(self, group: str) -> QTreeWidgetItem:
        it = QTreeWidgetItem(self.tree)
        f = QFont()
        f.setBold(True)
        it.setFont(0, f)
        if group:
            it.setText(0, group)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable
                        | Qt.ItemIsDropEnabled | Qt.ItemIsEditable)
        else:
            it.setText(0, f"({UNGROUPED_LABEL})")
            it.setData(0, Qt.UserRole, self._UNGROUPED)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsDropEnabled)
        return it

    def _make_subgroup_item(self, parent_item, name: str) -> QTreeWidgetItem:
        it = QTreeWidgetItem(parent_item)
        it.setText(0, name)
        f = QFont()
        f.setItalic(True)
        it.setFont(0, f)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable
                    | Qt.ItemIsDragEnabled | Qt.ItemIsDropEnabled)
        return it

    def _make_pv_item(self, parent_item, pv: PVConfig) -> QTreeWidgetItem:
        it = QTreeWidgetItem(parent_item)
        it.setText(0, f"{pv.display_name}   ({pv.name})")
        it.setData(0, Qt.UserRole, pv.name)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
        return it

    # --- buttons ----------------------------------------------------------
    def _new_group(self):
        it = self._make_group_item("New group")
        self.tree.editItem(it, 0)

    def _new_subgroup(self):
        sel = self.tree.currentItem()
        # Walk up to the top-level (group) ancestor of the selection.
        while sel is not None and sel.parent() is not None:
            sel = sel.parent()
        if sel is None or sel.data(0, Qt.UserRole) == self._UNGROUPED:
            QMessageBox.information(
                self, "New subgroup",
                "Select a group first (subgroups live inside a group).")
            return
        it = self._make_subgroup_item(sel, "New subgroup")
        sel.setExpanded(True)
        self.tree.editItem(it, 0)

    def _rename(self):
        it = self.tree.currentItem()
        if it is None or not (it.flags() & Qt.ItemIsEditable):
            QMessageBox.information(
                self, "Rename",
                "Select a group or subgroup to rename. PVs are renamed via "
                "Edit in the main window; (Ungrouped) is automatic.")
            return
        self.tree.editItem(it, 0)

    def _delete(self):
        it = self.tree.currentItem()
        if it is None or it.data(0, Qt.UserRole) is not None:
            # a PV row or the (Ungrouped) node
            QMessageBox.information(
                self, "Delete",
                "Select a group or subgroup to delete. Its PVs are kept — "
                "they move up one level. (PVs themselves are removed via "
                "Remove in the main window.)")
            return
        children = it.takeChildren()
        parent = it.parent()
        if parent is None:                    # group → contents go to (Ungrouped)
            self._ungrouped_item().addChildren(children)
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it))
        else:                                 # subgroup → contents go to group
            parent.addChildren(children)
            parent.removeChild(it)

    def _ungrouped_item(self) -> QTreeWidgetItem:
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            if root.child(i).data(0, Qt.UserRole) == self._UNGROUPED:
                return root.child(i)
        it = self._make_group_item("")        # (re)create it at the bottom
        it.setExpanded(True)
        return it

    # --- result -----------------------------------------------------------
    def result_assignments(self) -> list[tuple]:
        """[(pv_name, group, subgroup)] in tree order after the user's edits."""
        out: list[tuple] = []

        def walk(item, group: str, subgroup: str):
            name = item.data(0, Qt.UserRole)
            if name is not None and name != self._UNGROUPED:
                out.append((name, group, subgroup))
                return
            for i in range(item.childCount()):
                child = item.child(i)
                if child.data(0, Qt.UserRole) is None:   # subgroup node
                    walk(child, group, child.text(0).strip())
                else:
                    walk(child, group, subgroup)

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            top = root.child(i)
            group = "" if top.data(0, Qt.UserRole) == self._UNGROUPED \
                else top.text(0).strip()
            walk(top, group, "")
        return out


class _LearnParamsDialog(QDialog):
    """Ask once for Days / warn k / alarm k before a batch Learn."""

    def __init__(self, parent: "MonitorWidget", n_pvs: int):
        super().__init__(parent)
        self.setWindowTitle("Learn selected")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Learn thresholds for {n_pvs} selected PV(s) "
                             "from archiver history."))
        form = QFormLayout()
        self.days = _FitSpinBox()
        self.days.setRange(1, 90)
        self.days.setToolTip(
            "Days of archiver history to sample for every selected PV. "
            "More days = steadier baseline but slower. Range 1–90.")
        self.days.setValue(int(parent.settings["learn_days_default"]))
        form.addRow("Days", self.days)
        self.warn_k = _FitDoubleBox()
        self.warn_k.setDecimals(1)
        self.warn_k.setRange(0.5, 20)
        self.warn_k.setSingleStep(0.5)
        self.warn_k.setToolTip(
            "Warning band width in spreads (≈ std-devs): thresholds are set at "
            "centre ± k×spread. Smaller k = more sensitive warnings.")
        self.warn_k.setValue(float(parent.settings["warn_k_default"]))
        form.addRow("warn k", self.warn_k)
        self.alarm_k = _FitDoubleBox()
        self.alarm_k.setDecimals(1)
        self.alarm_k.setRange(0.5, 30)
        self.alarm_k.setSingleStep(0.5)
        self.alarm_k.setToolTip(
            "Alarm band width in spreads: centre ± k×spread. Set larger than "
            "'warn k' so alarms sit outside the warning band.")
        self.alarm_k.setValue(float(parent.settings["alarm_k_default"]))
        form.addRow("alarm k", self.alarm_k)
        lay.addLayout(form)
        lay.addWidget(QLabel("Results are written straight to each PV and saved."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self):
        return self.days.value(), self.warn_k.value(), self.alarm_k.value()


class _BatchLearnController(QObject):
    """Runs Learn over several PVs one at a time behind a progress dialog."""

    def __init__(self, win: "MonitorWidget", pvs: list, days: int,
                 warn_k: float, alarm_k: float):
        super().__init__(win)
        self._win = win
        self._pvs = list(pvs)
        self._days = days
        self._warn_k = warn_k
        self._alarm_k = alarm_k
        self._i = 0
        self._ok = 0
        self._fail: list[tuple[str, str]] = []
        self._cancelled = False
        self._sig = None
        self._dlg = QProgressDialog("Learning…", "Cancel", 0, len(self._pvs), win)
        self._dlg.setWindowTitle("Learn selected")
        self._dlg.setWindowModality(Qt.WindowModal)
        self._dlg.setMinimumDuration(0)
        self._dlg.setAutoClose(False)
        self._dlg.setAutoReset(False)
        self._dlg.canceled.connect(self._cancel)

    def start(self):
        if not self._pvs:
            return
        self._dlg.show()
        self._next()

    def _cancel(self):
        self._cancelled = True

    def _next(self):
        if self._cancelled or self._i >= len(self._pvs):
            self._finish()
            return
        pv = self._pvs[self._i]
        self._dlg.setValue(self._i)
        self._dlg.setLabelText(
            f"PV {self._i + 1}/{len(self._pvs)}: {pv.display_name}")
        vmin, vmax = self._win._valid_range(pv)
        sig = _LearnSignals(self)
        sig.done.connect(self._on_done)
        sig.error.connect(self._on_error)
        sig.progress.connect(self._on_progress)
        self._sig = sig
        worker = _LearnWorker(
            sig, pv.name, self._days, self._warn_k, self._alarm_k,
            float(self._win.settings["http_timeout_s"]), vmin, vmax,
            cancel_fn=lambda: self._cancelled)   # Cancel stops mid-PV too
        QThreadPool.globalInstance().start(worker)

    def _on_progress(self, dt):
        done, total = dt
        if total:
            pv = self._pvs[self._i]
            self._dlg.setLabelText(
                f"PV {self._i + 1}/{len(self._pvs)}: {pv.display_name} "
                f"— chunk {done}/{total}")

    def _on_done(self, r: dict):
        pv = self._pvs[self._i]
        _apply_result_to_pv(pv, r)
        self._ok += 1
        self._win._log(
            f"Learned {pv.display_name}: {r['n']} pts / {r['days']} d, "
            f"warn {_fmt(r['warn_low'])}/{_fmt(r['warn_high'])}, "
            f"alarm {_fmt(r['alarm_low'])}/{_fmt(r['alarm_high'])}.")
        self._i += 1
        self._next()

    def _on_error(self, msg: str):
        pv = self._pvs[self._i]
        self._fail.append((pv.display_name, msg))
        self._win._log(f"Learn failed for {pv.display_name}: {msg}")
        self._i += 1
        self._next()

    def _finish(self):
        self._dlg.close()
        if self._ok:
            self._win.model.refresh_all()
            self._win.graph.refresh_combo()
            self._win.persist()
        summary = f"Learned {self._ok} PV(s)."
        if self._fail:
            summary += (f" Failed {len(self._fail)}: "
                        + ", ".join(n for n, _ in self._fail))
        if self._cancelled:
            summary = "Cancelled. " + summary
        self._win._log(summary)
        QMessageBox.information(self._win, "Learn selected", summary)
        self._win._batch = None   # release


class EmailContactsWidget(QWidget):
    """Editable On/Email/Description table — one row per email recipient.

    Only the address is required; Description is a free-text note (e.g. the
    recipient's real name) so the list stays readable.
    """

    COLS = ["On", "Email address", "Description"]

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 32)  # just wide enough for the checkbox
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(110)
        lay.addWidget(self.table)

        row = QHBoxLayout()
        add = QPushButton("Add")
        add.setStyleSheet(SECONDARY_STYLE)
        add.setToolTip("Add a new, empty recipient row and start typing the "
                       "e-mail address.")
        add.clicked.connect(lambda: self._add_row(start_edit=True))
        rm = QPushButton("Remove selected")
        rm.setStyleSheet(SECONDARY_STYLE)
        rm.setToolTip("Delete the currently selected recipient row(s) from the "
                      "list.")
        rm.clicked.connect(self._remove_selected)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)

    def _add_row(self, address: str = "", description: str = "",
                enabled: bool = True, start_edit: bool = False):
        r = self.table.rowCount()
        self.table.insertRow(r)
        chk = QCheckBox()
        chk.setChecked(enabled)
        cell = QWidget()
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setAlignment(Qt.AlignCenter)
        cl.addWidget(chk)
        self.table.setCellWidget(r, 0, cell)
        addr_item = QTableWidgetItem(address)
        self.table.setItem(r, 1, addr_item)
        self.table.setItem(r, 2, QTableWidgetItem(description))
        if start_edit:
            # A freshly-added row is otherwise two blank cells with no visual
            # cue that they're editable — jump straight into typing the address.
            self.table.setCurrentItem(addr_item)
            self.table.editItem(addr_item)

    def _remove_selected(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def set_rows(self, contacts: list[dict]):
        self.table.setRowCount(0)
        for c in contacts:
            self._add_row(c.get("address", ""), c.get("description", ""),
                          bool(c.get("enabled", True)))

    def rows(self) -> list[dict]:
        out = []
        for r in range(self.table.rowCount()):
            cell = self.table.cellWidget(r, 0)
            chk = cell.findChild(QCheckBox) if cell else None
            addr_item = self.table.item(r, 1)
            address = addr_item.text().strip() if addr_item else ""
            if not address:
                continue
            desc_item = self.table.item(r, 2)
            description = desc_item.text().strip() if desc_item else ""
            out.append({"address": address, "description": description,
                       "enabled": chk.isChecked() if chk else True})
        return out

    def enabled_addresses(self) -> list[str]:
        return [c["address"] for c in self.rows() if c["enabled"]]


class ValidRangesWidget(QWidget):
    """Editable sensor-error ranges — one row per kind of PV.

    A row applies to PVs by GROUP (or subgroup) name, or by UNIT; see
    valid_range_for for which row wins. An empty limit cell = no bound on
    that side.
    """

    COLS = ["Name", "Groups", "Units", "Reject below <", "Reject above >"]
    _TIPS = [
        "What this row is about — shown in Edit PV as the range in force.",
        "Group or subgroup names this row applies to, separated by commas "
        "(e.g. Helium). A group match wins over a unit match.",
        "Units this row applies to, separated by commas (e.g. psi, bar). "
        "Used when no row names the PV's group.",
        "Readings below this are dropped as a sensor fault. Empty = no lower "
        "bound.",
        "Readings above this are dropped as a sensor fault. Empty = no upper "
        "bound. Keep it above the PV's alarm limit, or the alarm can never "
        "fire.",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        for c, tip in enumerate(self._TIPS):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        hh = self.table.horizontalHeader()
        for c in range(len(self.COLS)):
            hh.setSectionResizeMode(c, QHeaderView.Stretch)
        # The unit list of the Pressure row is long; it is sized to its text
        # rather than cut to "mba…".
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(130)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        add = QPushButton("Add")
        add.setStyleSheet(SECONDARY_STYLE)
        add.setToolTip("Add a row for a new kind of PV — e.g. Humidity with "
                       "the units %, %RH — then fill in its range.")
        add.clicked.connect(self._add_empty)
        rm = QPushButton("Remove selected")
        rm.setStyleSheet(SECONDARY_STYLE)
        rm.setToolTip("Delete the selected row(s). Their PVs fall back to "
                      "the next matching row, or to 'Everything else'.")
        rm.clicked.connect(self._remove_selected)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)

    def _add_empty(self):
        self._add_row({"name": "", "groups": [], "units": [],
                       "min": None, "max": None})
        r = self.table.rowCount() - 1
        self.table.setCurrentCell(r, 0)
        self.table.editItem(self.table.item(r, 0))

    def _add_row(self, rng: dict):
        r = self.table.rowCount()
        self.table.insertRow(r)
        texts = [rng.get("name", ""), ", ".join(rng.get("groups") or []),
                 ", ".join(rng.get("units") or []),
                 "" if rng.get("min") is None else _fmt_num(rng["min"]),
                 "" if rng.get("max") is None else _fmt_num(rng["max"])]
        for c, t in enumerate(texts):
            item = QTableWidgetItem(t)
            item.setToolTip(self._TIPS[c])
            self.table.setItem(r, c, item)

    def _remove_selected(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()},
                        reverse=True):
            self.table.removeRow(r)

    def set_rows(self, ranges: list):
        self.table.setRowCount(0)
        for rng in ranges or []:
            self._add_row(rng)

    def rows(self) -> tuple:
        """(ranges, problems) — a row that cannot be read is named in
        `problems` instead of being saved half-right."""
        out, problems = [], []
        for r in range(self.table.rowCount()):
            cells = [(self.table.item(r, c).text().strip()
                      if self.table.item(r, c) else "")
                     for c in range(len(self.COLS))]
            name, groups, units, lo_t, hi_t = cells
            if not any(cells):
                continue
            split = (lambda t: [p.strip() for p in t.replace(";", ",")
                                .split(",") if p.strip()])
            g, u = split(groups), split(units)
            lo = _to_float(lo_t) if lo_t else None
            hi = _to_float(hi_t) if hi_t else None
            where = f"Row {r + 1} ({name or 'no name'})"
            if not name:
                problems.append(f"{where}: give it a name.")
            elif not g and not u:
                problems.append(f"{where}: name at least one group or unit, "
                                f"or it applies to nothing.")
            elif (lo_t and lo is None) or (hi_t and hi is None):
                problems.append(f"{where}: the limits must be numbers.")
            elif lo is not None and hi is not None and lo >= hi:
                problems.append(f"{where}: 'below' must be lower than "
                                f"'above'.")
            else:
                out.append({"name": name, "groups": g, "units": u,
                            "min": lo, "max": hi})
        return out, problems


class QuietRulesWidget(QWidget):
    """Editable quiet hours — the same rules the chat's /quiet edits.

    Plain text cells, read back through bot_commands.parse_quiet_rule, so the
    window and the chat accept exactly the same spellings and can never
    disagree about what a rule means.
    """

    COLS = ["On", "Channels", "Days", "Hours", "Hold", "Label"]
    _TIPS = [
        "Untick to keep the rule but stop it applying.",
        "webex, email, teams — or all. Several separated by commas.",
        "mon-fri, sat,sun, weekend, weekdays, daily.",
        "22:00-06:00, all day, or a start and a length: 12:00 for 1h. A "
        "window past midnight belongs to the day it starts on.",
        "all = nothing goes out; warnings = warnings and reminders held, "
        "alarms still go; reminders = only the reminders held.",
        "Optional name, shown in the chat and in /history.",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        for c, tip in enumerate(self._TIPS):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 32)
        for c in range(1, len(self.COLS)):
            hh.setSectionResizeMode(c, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(110)
        lay.addWidget(self.table)

        row = QHBoxLayout()
        add = QPushButton("Add")
        add.setStyleSheet(SECONDARY_STYLE)
        add.setToolTip("Add a rule: e-mail quiet on weeknights, warnings "
                       "held — then edit the cells.")
        add.clicked.connect(self._add_default)
        rm = QPushButton("Remove selected")
        rm.setStyleSheet(SECONDARY_STYLE)
        rm.setToolTip("Delete the selected rule(s).")
        rm.clicked.connect(self._remove_selected)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)

    @staticmethod
    def _hours_text(rule: dict) -> str:
        if rule.get("duration_min"):
            m = int(round(float(rule["duration_min"])))
            length = f"{m // 60}h" if m % 60 == 0 else f"{m}m"
            return f"{rule.get('start', '')} for {length}"
        if rule.get("start") == "00:00" and rule.get("end") in ("24:00",
                                                               "00:00"):
            return "all day"
        return f"{rule.get('start', '')}-{rule.get('end', '')}"

    def _add_default(self):
        self._add_row({"on": True, "channels": ["email"],
                       "days": list(range(5)), "start": "22:00",
                       "end": "06:00", "hold": "warnings", "label": ""})
        self.table.setCurrentCell(self.table.rowCount() - 1, 1)

    def _add_row(self, rule: dict):
        r = self.table.rowCount()
        self.table.insertRow(r)
        chk = QCheckBox()
        chk.setChecked(bool(rule.get("on", True)))
        cell = QWidget()
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setAlignment(Qt.AlignCenter)
        cl.addWidget(chk)
        self.table.setCellWidget(r, 0, cell)
        texts = [", ".join(rule.get("channels") or []),
                 bot_commands.days_text(rule.get("days")),
                 self._hours_text(rule), rule.get("hold", "all"),
                 rule.get("label", "")]
        for c, t in enumerate(texts, 1):
            item = QTableWidgetItem(t)
            item.setToolTip(self._TIPS[c])
            self.table.setItem(r, c, item)

    def _remove_selected(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()},
                        reverse=True):
            self.table.removeRow(r)

    def set_rows(self, rules: list):
        self.table.setRowCount(0)
        for rule in rules or []:
            self._add_row(rule)

    def rows(self) -> tuple:
        """(rules, problems) — every row read back; a row that does not
        parse is named in `problems` instead."""
        rules, problems = [], []
        for r in range(self.table.rowCount()):
            cells = [(self.table.item(r, c).text().strip()
                      if self.table.item(r, c) else "")
                     for c in range(1, len(self.COLS))]
            chans, days, hours, hold, label = cells
            if not any(cells):
                continue
            if not chans:
                problems.append(f"Row {r + 1}: no channel — webex, email, "
                                f"teams or all.")
                continue
            hours_segs = [s.strip() for s in hours.split(" for ")] \
                if " for " in hours else [hours]
            segs = [chans, days] + hours_segs + [hold or "all"]
            if label:
                segs.append(f"label {label}")
            try:
                rule = bot_commands.parse_quiet_rule(segs)
            except bot_commands.CommandError as e:
                problems.append(f"Row {r + 1}: {str(e).replace('`', '')}")
                continue
            cell = self.table.cellWidget(r, 0)
            chk = cell.findChild(QCheckBox) if cell else None
            rule["on"] = chk.isChecked() if chk else True
            rules.append(rule)
        return rules, problems


#  The one thing about the Webex bot nobody can guess, so it is written on screen in
#  both places the Webex settings can appear: the editable group box (a source run) and
#  the read-only summary of the built-in channels (the deployed build). Webex shows a
#  bot ONLY the messages that @mention it as soon as a space has more than two people
#  in it — the API answers 403 for anything else — so a command typed without the tag
#  never reaches the app, and from the room that is indistinguishable from a dead bot.
_WEBEX_MENTION_HINT = (
    "Talking to the bot: in a room with other people in it every command has to "
    "start by tagging the bot — “@Diagnostics /status”. Webex shows a bot only the "
    "messages that mention it, so an untagged command never arrives at all; the bot "
    "is not ignoring you. Pick the name from the list Webex offers while you type "
    "“@” — a name merely typed out does not count as a mention. In a one-to-one chat "
    "with the bot the tag is not needed. Send “/help” in the room for the full list "
    "of commands."
)


def _webex_mention_hint() -> QLabel:
    lbl = QLabel(_WEBEX_MENTION_HINT)
    lbl.setWordWrap(True)
    lbl.setStyleSheet("color:#777; font-size:11px;")
    return lbl


class WebexRoomsWidget(QWidget):
    """Editable On/Name/Room ID/food/Listen table — one bot broadcasting to N rooms.

    Only one row may have "Listen" checked (two-way commands are read from a
    single designated room); checking one unchecks the others. The "/food" box
    of that row decides whether the canteen exists in that room at all
    (okbase_menu.food_in_listen_room).
    """

    COLS = ["On", "Name", "Room ID", "/food", "Listen for commands"]
    FOOD_COL, LISTEN_COL = 3, 4

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 32)   # just wide enough for the checkbox
        hh.setSectionResizeMode(1, QHeaderView.Interactive)
        self.table.setColumnWidth(1, 149)  # ~75% of the old stretched width
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.setColumnWidth(2, 99)   # ~50% of the old stretched width
        hh.setSectionResizeMode(self.FOOD_COL, QHeaderView.Interactive)
        self.table.setColumnWidth(self.FOOD_COL, 48)
        hh.setSectionResizeMode(self.LISTEN_COL, QHeaderView.Stretch)  # takes the freed-up space, so the full label fits
        food_head = self.table.horizontalHeaderItem(self.FOOD_COL)
        if food_head is not None:
            food_head.setToolTip(
                "Ticked: in this room the bot answers /food, posts the morning "
                "lunch reminder and lists /food in /help. Unticked: none of "
                "that — /food only says it is not available here. Counts for "
                "the room that listens for commands.")
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(110)
        lay.addWidget(self.table)

        row = QHBoxLayout()
        add = QPushButton("Add")
        add.setStyleSheet(SECONDARY_STYLE)
        add.setToolTip("Add a new, empty room row and start typing its name.")
        add.clicked.connect(lambda: self._add_row(start_edit=True))
        rm = QPushButton("Remove selected")
        rm.setStyleSheet(SECONDARY_STYLE)
        rm.setToolTip("Delete the currently selected room row(s) from the list.")
        rm.clicked.connect(self._remove_selected)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)

    def _add_row(self, name: str = "", room_id: str = "", enabled: bool = True,
                listen: bool = False, start_edit: bool = False,
                food: bool = True):
        r = self.table.rowCount()
        self.table.insertRow(r)

        on_chk = QCheckBox()
        on_chk.setChecked(enabled)
        on_cell = QWidget()
        ol = QHBoxLayout(on_cell)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setAlignment(Qt.AlignCenter)
        ol.addWidget(on_chk)
        self.table.setCellWidget(r, 0, on_cell)

        name_item = QTableWidgetItem(name)
        self.table.setItem(r, 1, name_item)
        self.table.setItem(r, 2, QTableWidgetItem(room_id))
        if start_edit:
            # A freshly-added row is otherwise blank cells with no visible
            # cue that they're editable — jump straight into typing the name.
            self.table.setCurrentItem(name_item)
            self.table.editItem(name_item)

        food_chk = QCheckBox()
        food_chk.setChecked(food)
        food_cell = QWidget()
        fl = QHBoxLayout(food_cell)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setAlignment(Qt.AlignCenter)
        fl.addWidget(food_chk)
        self.table.setCellWidget(r, self.FOOD_COL, food_cell)

        listen_chk = QCheckBox()
        listen_chk.setChecked(listen)
        listen_chk.toggled.connect(
            lambda checked, cb=listen_chk: self._on_listen_toggled(cb, checked))
        listen_cell = QWidget()
        ll = QHBoxLayout(listen_cell)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setAlignment(Qt.AlignCenter)
        ll.addWidget(listen_chk)
        self.table.setCellWidget(r, self.LISTEN_COL, listen_cell)

    def _on_listen_toggled(self, cb: QCheckBox, checked: bool):
        if not checked:
            return
        for r in range(self.table.rowCount()):
            cell = self.table.cellWidget(r, self.LISTEN_COL)
            other = cell.findChild(QCheckBox) if cell else None
            if other is not None and other is not cb and other.isChecked():
                other.setChecked(False)

    def _remove_selected(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def set_rows(self, rooms: list[dict]):
        self.table.setRowCount(0)
        for r in rooms:
            self._add_row(r.get("name", ""), r.get("room_id", ""),
                          bool(r.get("enabled", True)), bool(r.get("listen", False)),
                          food=bool(r.get("food", True)))

    def rows(self) -> list[dict]:
        out = []
        for r in range(self.table.rowCount()):
            on_cell = self.table.cellWidget(r, 0)
            on_chk = on_cell.findChild(QCheckBox) if on_cell else None
            id_item = self.table.item(r, 2)
            room_id = id_item.text().strip() if id_item else ""
            if not room_id:
                continue
            name_item = self.table.item(r, 1)
            name = (name_item.text().strip() if name_item else "") or room_id
            listen_cell = self.table.cellWidget(r, self.LISTEN_COL)
            listen_chk = listen_cell.findChild(QCheckBox) if listen_cell else None
            food_cell = self.table.cellWidget(r, self.FOOD_COL)
            food_chk = food_cell.findChild(QCheckBox) if food_cell else None
            out.append({
                "name": name, "room_id": room_id,
                "enabled": on_chk.isChecked() if on_chk else True,
                "listen": listen_chk.isChecked() if listen_chk else False,
                "food": food_chk.isChecked() if food_chk else True,
            })
        return out

    def enabled_room_ids(self) -> list[str]:
        return [r["room_id"] for r in self.rows() if r["enabled"]]

    def listen_room_id(self) -> str:
        return next((r["room_id"] for r in self.rows() if r["listen"]), "")


class _TestSendSignals(QObject):
    """Result of a Settings "Send test" button, sent back from its worker."""
    done = Signal(object)


class _OkbaseSignInSignals(QObject):
    """Off-thread canteen work, reported back to the Settings dialog.

    Both jobs it carries wait on something outside this program — a person at a
    Microsoft prompt, or a portal that may be slow — so neither may run on the UI
    thread. The dialog is modal, and a modal window that stops repainting is what
    Windows draws as "Not Responding".
    """
    progress = Signal(str)                  # one sentence, while it works
    signed_in = Signal(object)              # (cookie_line, error)
    verified = Signal(object)               # (cache, error)


def _okbase_signin_job(sig: _OkbaseSignInSignals, page: str, account: str = ""):
    """Open a browser window and wait for the sign-in. Never raises."""
    try:
        import edge_cdp
        line, err = edge_cdp.renew(
            page=page, account=account,
            progress=lambda text: _safe_emit(sig.progress.emit, text))
    except Exception as exc:  # noqa: BLE001 - must never reach the UI thread
        line, err = "", f"the browser sign-in could not run ({exc})"
    _safe_emit(sig.signed_in.emit, (line, err))


def _okbase_verify_job(sig: _OkbaseSignInSignals, settings: dict):
    """Read the menu with the details typed in. Writes NOTHING.

    write=False on purpose: this runs on details the operator may still cancel,
    so it must not overwrite the saved menu, the saved sign-in or the remembered
    request template.
    """
    try:
        cache, err = okbase_menu.refresh(settings, write=False)
    except Exception as exc:  # noqa: BLE001
        cache, err = {}, str(exc)
    _safe_emit(sig.verified.emit, (cache, err))


class SettingsDialog(QDialog):
    def __init__(self, parent: "MonitorWidget"):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        # Wide enough for the widest group, so nothing needs horizontal
        # scrolling to be read or clicked (at 620 the form was ~300 px wider
        # than its viewport and the rightmost buttons were unreachable).
        self.resize(960, 860)
        self._win = parent
        s = parent.settings
        # Channel settings supplied by the build (see notify_provision): they are
        # in `s` and in use, but this dialog must neither show nor save them.
        self._prov = notify_provision.load()

        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        lay = QVBoxLayout(host)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

        # --- Channels ------------------------------------------------------
        ch = QGroupBox("Notification channels")
        ch.setStyleSheet(_GROUP_STYLE)
        cl = QFormLayout(ch)
        self.teams_en = QCheckBox("Teams")
        self.teams_en.setToolTip(
            "Master switch for Microsoft Teams alerts. Must be on AND the Teams "
            "webhook below configured for alerts to reach Teams.")
        self.email_en = QCheckBox("Email")
        self.email_en.setToolTip(
            "Master switch for e-mail alerts. Must be on AND the SMTP section "
            "below configured with at least one enabled recipient.")
        self.webex_en = QCheckBox("Webex")
        self.webex_en.setToolTip(
            "Master switch for Webex alerts. Must be on AND the Webex section "
            "below configured (webhook URL or bot token + rooms).")
        for w, key in ((self.teams_en, "teams_enabled"),
                       (self.email_en, "email_enabled"),
                       (self.webex_en, "webex_enabled")):
            w.setStyleSheet(_CHK_STYLE)
            w.setChecked(bool(s.get(key)))
            cl.addRow("", w)
        self.plot_hours = _FitSpinBox()
        self.plot_hours.setRange(0, 168)
        self.plot_hours.setToolTip(
            "Hours of trend history rendered into the PNG attached to each alert "
            "(e.g. 12 = last 12 h). 0 = send text-only alerts with no plot. "
            "Range 0–168 h (one week).")
        self.plot_hours.setValue(int(s.get("alert_plot_hours", 12)))
        cl.addRow("Alert plot window (h, 0=off)", self.plot_hours)
        self.chart_dpi = _FitSpinBox()
        self.chart_dpi.setRange(bot_commands.DPI_MIN, bot_commands.DPI_MAX)
        self.chart_dpi.setSingleStep(50)
        self.chart_dpi.setToolTip(
            "How sharp every picture sent to the chat is — alert plots and "
            "/plot alike. The picture is 8 × 4 inches, so this is its whole "
            "size: 600 dpi = 4800 × 2400 px and about 300 kB; 110 dpi = "
            "880 × 440 px, which breaks up as soon as it is zoomed into on a "
            "phone; 1200 dpi = 9600 × 4800 px and 720 kB, meant for printing. "
            "Nothing but the pixel count changes — the text and the lines keep "
            f"the same proportions. Range {bot_commands.DPI_MIN}–"
            f"{bot_commands.DPI_MAX}. One picture at a time can be asked for "
            "differently with `; 300dpi` on /plot.")
        self.chart_dpi.setValue(int(s.get("chart_dpi", CHART_DPI)))
        cl.addRow("Picture resolution (dpi)", self.chart_dpi)
        # Morning digest — one Webex message a day (see _digest_tick).
        digest_row = QWidget()
        dr = QHBoxLayout(digest_row)
        dr.setContentsMargins(0, 0, 0, 0)
        dr.setSpacing(6)
        self.digest_en = QCheckBox("Send every day at")
        self.digest_en.setStyleSheet(_CHK_STYLE)
        self.digest_en.setToolTip(
            "Once a day, one message in the Webex rooms: the alerts of the "
            "last 24 hours, the PVs still outside their limits or not "
            "updating, active snoozes and mutes, and alerts that never got "
            "through. /digest in the chat shows the same at any time.")
        self.digest_en.setChecked(bool(s.get("digest_enabled", True)))
        dr.addWidget(self.digest_en)
        self.digest_hour = _FitSpinBox()
        self.digest_hour.setRange(0, 23)
        self.digest_hour.setSuffix(":00")
        self.digest_hour.setValue(int(s.get("digest_hour", 7)))
        self.digest_hour.setToolTip(self.digest_en.toolTip())
        dr.addWidget(self.digest_hour)
        dr.addStretch(1)
        cl.addRow("Morning summary", digest_row)
        # Quiet hours — the same rules the chat edits with /quiet.
        self.quiet_en = QCheckBox("Apply the quiet hours below")
        self.quiet_en.setStyleSheet(_CHK_STYLE)
        self.quiet_en.setToolTip(
            "Master switch for the quiet hours. Off = every rule is suspended "
            "and every alert goes out, but the rules are kept. The chat's "
            "/quiet on and /quiet off flip the same switch.")
        self.quiet_en.setChecked(bool(s.get("quiet_rules_enabled", True)))
        cl.addRow("", self.quiet_en)
        self.quiet_rules = QuietRulesWidget()
        self.quiet_rules.setToolTip(
            "Regular times when a channel keeps quiet — e.g. no warning "
            "e-mails on weeknights while alarms still go. Held alerts are "
            "listed by /history in the chat. Mutes set with /channels in the "
            "chat are separate and end by themselves.")
        self.quiet_rules.set_rows(s.get("quiet_rules") or [])
        cl.addRow("Quiet hours", self.quiet_rules)
        lay.addWidget(ch)

        # --- Teams ---------------------------------------------------------
        teams = QGroupBox("Microsoft Teams")
        teams.setStyleSheet(_GROUP_STYLE)
        tl = QVBoxLayout(teams)
        tl.addWidget(QLabel("Incoming Webhook URL"))
        self.webhook = QLineEdit(s["teams_webhook_url"])
        self.webhook.setPlaceholderText("https://…webhook…")
        self.webhook.setToolTip(
            "Incoming Webhook URL of the Teams channel that should receive "
            "alerts. Create it in the channel's Connectors → Incoming Webhook, "
            "then paste the full https:// URL here.")
        tl.addWidget(self.webhook)
        bt = QPushButton("Send test to Teams")
        bt.setStyleSheet(_BTN_PRIMARY)
        bt.setToolTip("Post a test message to the webhook above right now, to "
                      "confirm the URL works. Does not save the settings.")
        bt.clicked.connect(self._test_teams)
        tl.addWidget(bt)
        lay.addWidget(teams)

        # --- Email ---------------------------------------------------------
        email = QGroupBox("Email (SMTP)")
        email.setStyleSheet(_GROUP_STYLE)
        ef = QFormLayout(email)
        self.smtp_host = QLineEdit(s.get("smtp_host", ""))
        self.smtp_host.setToolTip(
            "Hostname of the outgoing mail (SMTP) server, e.g. "
            "smtp.office365.com or your site's relay.")
        ef.addRow("SMTP host", self.smtp_host)
        self.smtp_port = _FitIntBox()
        self.smtp_port.setRange(1, 65535)
        self.smtp_port.setToolTip(
            "SMTP server port. Typical values: 587 for STARTTLS, 465 for SSL, "
            "25 for an unencrypted relay. Match this to the Security setting.")
        self.smtp_port.setValue(int(s.get("smtp_port", 587)))
        ef.addRow("Port", self.smtp_port)
        self.smtp_sec = _NoWheelComboBox()
        self.smtp_sec.addItems(["none", "starttls", "ssl"])
        self.smtp_sec.setToolTip(
            "Connection encryption: 'starttls' (upgrade on port 587, most "
            "common), 'ssl' (implicit TLS on port 465), or 'none' (unencrypted, "
            "internal relays only).")
        self.smtp_sec.setCurrentText(s.get("smtp_security", "starttls"))
        ef.addRow("Security", self.smtp_sec)
        self.smtp_user = QLineEdit(s.get("smtp_user", ""))
        self.smtp_user.setToolTip(
            "Login name for the SMTP server, if it requires authentication. "
            "Leave blank for an open internal relay that needs no login.")
        ef.addRow("Username (optional)", self.smtp_user)
        self.smtp_pass = QLineEdit(s.get("smtp_password", ""))
        self.smtp_pass.setEchoMode(QLineEdit.Password)
        self.smtp_pass.setToolTip(
            "Encrypted at rest (Windows DPAPI) for your Windows account only — "
            "the saved value is unreadable to others / on other PCs. "
            "Tip: use ${ENV:NAME} to read from an env var instead.")
        ef.addRow("Password", self.smtp_pass)
        self.email_from = QLineEdit(s.get("email_from", ""))
        self.email_from.setToolTip(
            "Address that alert e-mails are sent from (the 'From' header). "
            "Many servers require this to match the authenticated username.")
        ef.addRow("From address", self.email_from)
        recip_lbl = QLabel("Recipients")
        recip_lbl.setToolTip("Tick 'On' for everyone who should get alert e-mails.")
        ef.addRow(recip_lbl)
        self.email_contacts = EmailContactsWidget()
        self.email_contacts.set_rows(s.get("email_contacts", []))
        ef.addRow(self.email_contacts)
        be = QPushButton("Send test email")
        be.setStyleSheet(_BTN_PRIMARY)
        be.setToolTip("Send a test message now using the SMTP settings above to "
                      "every enabled recipient, to confirm delivery works. "
                      "Does not save the settings.")
        be.clicked.connect(self._test_email)
        ef.addRow("", be)
        lay.addWidget(email)

        # --- Webex ---------------------------------------------------------
        webex = QGroupBox("Webex")
        webex.setStyleSheet(_GROUP_STYLE)
        wf = QFormLayout(webex)
        self.webex_mode = _NoWheelComboBox()
        self.webex_mode.addItems(["webhook", "bot"])
        self.webex_mode.setToolTip(
            "'webhook' = one-way alerts to a single space via an Incoming "
            "Webhook URL (simplest). 'bot' = a Webex bot that can broadcast to "
            "several rooms and, optionally, accept two-way commands. Switching "
            "mode enables the relevant fields below.")
        self.webex_mode.setCurrentText(s.get("webex_mode", "webhook"))
        self.webex_mode.currentTextChanged.connect(self._update_webex_fields)
        wf.addRow("Mode", self.webex_mode)
        self.webex_url = QLineEdit(s.get("webex_webhook_url", ""))
        self.webex_url.setPlaceholderText("https://…webex incoming webhook…")
        self.webex_url.setToolTip(
            "Webex Incoming Webhook URL for the target space (webhook mode "
            "only). Create it via the Webex 'Incoming Webhooks' integration.")
        wf.addRow("Webhook URL", self.webex_url)
        self.webex_token = QLineEdit(s.get("webex_bot_token", ""))
        self.webex_token.setEchoMode(QLineEdit.Password)
        self.webex_token.setToolTip(
            "Encrypted at rest (Windows DPAPI) for your Windows account only — "
            "the saved value is unreadable to others / on other PCs. "
            "Tip: use ${ENV:NAME} to read from an env var instead.")
        wf.addRow("Bot token", self.webex_token)
        rooms_lbl = QLabel("Rooms")
        rooms_lbl.setToolTip(
            "Tick 'On' for every room the bot should broadcast alerts to. "
            "Exactly one room can be 'Listen for commands' (two-way chat).")
        wf.addRow(rooms_lbl)
        self.webex_rooms = WebexRoomsWidget()
        self.webex_rooms.set_rows(s.get("webex_rooms", []))
        wf.addRow(self.webex_rooms)
        # Lab Assistant's Pulser night-scan summary: one room only, never the alert
        # room by default (pulser_night.report_room).
        import pulser_night
        self.pulser_room = _RoomPickCombo(
            lambda: [r["name"] for r in self.webex_rooms.rows()],
            str(s.get("pulser_night_room") or pulser_night.DEFAULT_REPORT_ROOM))
        self.pulser_room.setToolTip(
            "The only room Lab Assistant posts the Pulser night-scan summary to. "
            "The alert rooms get PV alerts only.\n"
            "A name no room has: the room that listens for commands.")
        pr_cell = QWidget()
        pr_lay = QHBoxLayout(pr_cell)
        pr_lay.setContentsMargins(0, 0, 0, 0)
        pr_lay.addWidget(self.pulser_room)
        pr_lay.addStretch(1)
        wf.addRow("Pulser night scan goes to", pr_cell)
        bw = QPushButton("Send test to Webex")
        bw.setStyleSheet(_BTN_PRIMARY)
        bw.setToolTip("Send a test message now using the Webex settings above "
                      "(webhook URL, or bot token to every enabled room), to "
                      "confirm it works. Does not save the settings.")
        bw.clicked.connect(self._test_webex)
        wf.addRow("", bw)

        self.webex_cmds = QCheckBox("Accept commands from Webex (bot mode only)")
        self.webex_cmds.setStyleSheet(_CHK_STYLE)
        self.webex_cmds.setToolTip(
            "When on (bot mode only), the bot reads the 'Listen for commands' "
            "room and responds to chat commands such as status/stop. When off, "
            "the bot only sends alerts and never reads messages.\n\n"
            "In a room with other people in it every command must start by "
            "tagging the bot (@Diagnostics /status) — Webex does not show a bot "
            "any other message.")
        self.webex_cmds.setChecked(bool(s.get("webex_commands_enabled", True)))
        wf.addRow("", self.webex_cmds)
        # Not decoration: without the tag the command never reaches the bot at
        # all, and from the room it looks identical to a dead bot.
        wf.addRow("", _webex_mention_hint())
        self.webex_cmd_poll = _FitSpinBox()
        self.webex_cmd_poll.setRange(1, 120)
        self.webex_cmd_poll.setToolTip(
            "How often (seconds) the bot checks the listen room for new "
            "commands. Lower = snappier replies but more API calls; below "
            "~5 s Webex starts rejecting polls with HTTP 429. Range 1–120 s.")
        self.webex_cmd_poll.setValue(int(s.get("webex_command_poll_s", 5)))
        wf.addRow("Command poll (s)", self.webex_cmd_poll)
        self.webex_allow = QLineEdit("; ".join(s.get("webex_command_allowlist", [])))
        self.webex_allow.setPlaceholderText("allowed sender e-mails, empty = anyone in room")
        self.webex_allow.setToolTip(
            "Semicolon-separated list of e-mail addresses allowed to issue "
            "commands to the bot. Leave empty to accept commands from anyone in "
            "the listen room.")
        wf.addRow("Command allowlist", self.webex_allow)

        lay.addWidget(webex)
        self._update_webex_fields(self.webex_mode.currentText())

        # Provisioned build: keep the groups alive (their widgets back _save and
        # the test buttons) but take them off screen and show a summary instead.
        if self._prov:
            for w in (self.teams_en, self.email_en, self.webex_en):
                w.setVisible(False)
            for grp in (teams, email, webex):
                grp.setVisible(False)
            lay.insertWidget(1, self._build_provisioned_box())

        # --- Canteen menu (/food) ------------------------------------------
        # Never provisioned into the build, unlike the channels above: the
        # sign-in belongs to one person on one PC (see SHARE_LOCAL_ONLY_KEYS).
        food = QGroupBox("Canteen menu (/food)")
        food.setStyleSheet(_GROUP_STYLE)
        ff = QFormLayout(food)
        self.okbase_en = QCheckBox("Read the canteen menu from OKbase")
        self.okbase_en.setStyleSheet(_CHK_STYLE)
        self.okbase_en.setToolTip(
            "When on, the menu is read from the OKbase portal once a day and "
            "saved, so the bot can answer /food — also from the always-on "
            "listener, with this program closed. When off, /food only says it "
            "has no menu.")
        self.okbase_en.setChecked(bool(s.get("okbase_enabled", False)))
        ff.addRow("", self.okbase_en)
        self.okbase_user = QLineEdit(s.get("okbase_username", ""))
        self.okbase_user.setPlaceholderText("OKbase user name")
        self.okbase_user.setToolTip(
            "Your OKbase user name, for the sign-in form on the portal itself. "
            "Leave both this and the password empty if you sign in through "
            "Microsoft — use the session below instead.")
        ff.addRow("User name", self.okbase_user)
        self.okbase_pass = QLineEdit(s.get("okbase_password", ""))
        self.okbase_pass.setEchoMode(QLineEdit.Password)
        self.okbase_pass.setToolTip(
            "Encrypted at rest (Windows DPAPI) for your Windows account only — "
            "the saved value is unreadable to others / on other PCs, and it "
            "never travels to the shared folder. "
            "Tip: use ${ENV:NAME} to read from an env var instead.")
        ff.addRow("Password", self.okbase_pass)
        self.okbase_cookie = QLineEdit(s.get("okbase_session_cookie", ""))
        self.okbase_cookie.setEchoMode(QLineEdit.Password)
        self.okbase_cookie.setPlaceholderText("whole Cookie line from the browser")
        self.okbase_cookie.setToolTip(
            "For accounts that sign in through Microsoft with a confirmation in "
            "the authenticator. No program can pass that prompt, so instead it "
            "borrows the sign-in you have already done in the browser.\n\n"
            "Sign in to OKbase, press F12, open Network, click any request to "
            "okbase, and under Request headers copy the WHOLE 'Cookie' line in "
            "here. Copy all of it, not just JSESSIONID: if a 'remember me' "
            "cookie is in there, the portal hands out a new session by itself "
            "and this lasts far longer.\n\n"
            "Stored the same encrypted way as the password. When it does expire "
            "nothing is announced in the chat — /status ends with one line about "
            "it and every /food answer says so; the saved menu keeps answering "
            "meanwhile.\n\n"
            "You should not have to fill this in by hand — use the two buttons "
            "below. It is kept because it is the one route that works no matter "
            "what.")
        ff.addRow("Browser session", self.okbase_cookie)

        # Two ways to fill the field above without a DevTools expedition. The
        # field stays, because a route that always works is worth keeping — but
        # nobody should have to use it.
        signin_row = QWidget()
        signin_row.setAttribute(Qt.WA_StyledBackground, True)
        signin_lay = QHBoxLayout(signin_row)
        signin_lay.setContentsMargins(0, 0, 0, 0)
        signin_lay.setSpacing(6)
        self.btn_okbase_edge = QPushButton("Sign in with Edge")
        self.btn_okbase_edge.setStyleSheet(_BTN_PRIMARY)
        self.btn_okbase_edge.setToolTip(
            "Opens a browser window on the OKbase page. Sign in there as you "
            "normally would — on a work PC that is often just picking your "
            "account — and the sign-in is taken from that window automatically. "
            "No F12, nothing to copy.\n\n"
            "The window is a separate one of its own, so your everyday Edge is "
            "not touched, and it closes itself the moment the sign-in appears.")
        self.btn_okbase_edge.clicked.connect(self._okbase_edge_signin)
        signin_lay.addWidget(self.btn_okbase_edge)
        self.btn_okbase_paste = QPushButton("Paste sign-in from clipboard")
        self.btn_okbase_paste.setStyleSheet(_BTN_PLAIN)
        self.btn_okbase_paste.setToolTip(
            "For when the button beside this one cannot be used. In the browser, "
            "signed in to OKbase: F12 → Network → open Stravování → Objednávka "
            "jídel → right-click the 'nacti-vse' row → Copy → Copy as cURL. Then "
            "press this.\n\n"
            "A plain 'Cookie' line works too. Nothing that could give your "
            "sign-in away is ever shown — only the cookie names and how long "
            "they are.")
        self.btn_okbase_paste.clicked.connect(self._okbase_paste_signin)
        signin_lay.addWidget(self.btn_okbase_paste)
        signin_lay.addStretch(1)
        ff.addRow("", signin_row)
        self.okbase_account = QLineEdit(s.get("okbase_account", ""))
        self.okbase_account.setPlaceholderText("name@company.com")
        self.okbase_account.setToolTip(
            "The work address the canteen portal knows you by. With two work "
            "accounts on one PC, Microsoft always asks which one to use — and "
            "only one of them works here — so the button fills that in for you "
            "and the sign-in finishes without a single click.\n\n"
            "Leave it empty and the window stops on 'Pick an account' and waits "
            "for you.")
        ff.addRow("Work account", self.okbase_account)
        self.okbase_order_emails = QLineEdit(", ".join(
            s.get("okbase_order_emails") or []))
        self.okbase_order_emails.setPlaceholderText(
            "empty — anybody with a valid ordering code")
        self.okbase_order_emails.setToolTip(
            "Optional. Leave it empty and any sender who writes a valid "
            "one-time code may order — the code is the protection, and that is "
            "the point of it: lunch gets ordered from more than one account "
            "(a shared mailbox as well as your own), and a list of addresses "
            "to keep in step with that is a lock that mostly locks its owner "
            "out.\n\n"
            "It costs little: a code is good once, and it only ever appears in "
            "the chat inside the very message that spends it, so there is no "
            "window in which somebody could read one and use it.\n\n"
            "Fill it in — several addresses, comma-separated — only if you do "
            "want ordering pinned to particular senders. A sender turned away "
            "is told which address was seen, so it can be copied in from "
            "there.")
        ff.addRow("Restrict ordering to", self.okbase_order_emails)
        codes_row = QWidget()
        codes_lay = QHBoxLayout(codes_row)
        codes_lay.setContentsMargins(0, 0, 0, 0)
        self.okbase_codes_note = QLabel("")
        self.okbase_codes_note.setStyleSheet("color:#333;")
        self._show_codes_left(okbase_menu.codes_left(s))
        self.btn_okbase_codes = QPushButton("Make a new list of 100 codes")
        self.btn_okbase_codes.setStyleSheet(_BTN_PLAIN)
        self.btn_okbase_codes.setToolTip(
            "Every `/food order` and `/food cancel` has to carry one of these "
            "codes, written on the command as `pin:yourcode`. Each one works "
            "once and is then struck off the list, so the code left behind in "
            "the chat is already spent — which is the point: a chat room keeps "
            "every message for ever, and a fixed password typed into one "
            "protects nothing after its first use.\n\n"
            "Reading the menu never asks for a code.\n\n"
            "The codes are shown once, here, and only their one-way "
            "fingerprints are stored — nothing can turn the saved file back "
            "into them, not even this program. Keep the list where you will "
            "have it when you want lunch, a note on your phone for instance.\n\n"
            "Making a new list REPLACES the old one: every code from it stops "
            "working.")
        self.btn_okbase_codes.clicked.connect(self._okbase_make_codes)
        # Button first, then the count. The other way round the label's own
        # width pushed the button off to the right and the two overlapped —
        # the count is short and the button is the thing being reached for.
        codes_lay.addWidget(self.btn_okbase_codes)
        codes_lay.addWidget(self.okbase_codes_note)
        codes_lay.addStretch(1)
        ff.addRow("Ordering codes", codes_row)
        self.okbase_signin_note = QLabel("")
        self.okbase_signin_note.setWordWrap(True)
        self.okbase_signin_note.setStyleSheet("color:#555;")
        self.okbase_signin_note.setVisible(False)
        ff.addRow("", self.okbase_signin_note)
        self.okbase_hour = _FitSpinBox()
        self.okbase_hour.setRange(0, 23)
        self.okbase_hour.setToolTip(
            "The hour of the day after which the menu is read. It is read at "
            "most once a day; /food refresh reads it again at any time.")
        self.okbase_hour.setValue(int(s.get("okbase_refresh_hour", 6)))
        ff.addRow("Read after (hour)", self.okbase_hour)
        self.okbase_keep = _FitSpinBox()
        self.okbase_keep.setRange(1, 120)
        self.okbase_keep.setToolTip(
            "How often the OKbase sign-in is touched so it stays alive. A web "
            "sign-in expires from not being used, so without this the borrowed "
            "browser session would only last until the portal's own timeout "
            "(often half an hour) and would have to be pasted in again every "
            "day. One tiny request each time. Range 1-120 min.")
        self.okbase_keep.setValue(int(s.get("okbase_keepalive_min", 10)))
        ff.addRow("Keep sign-in alive (min)", self.okbase_keep)
        remind_row = QWidget()
        rr = QHBoxLayout(remind_row)
        rr.setContentsMargins(0, 0, 0, 0)
        self.okbase_remind = QCheckBox("On working days from")
        self.okbase_remind.setToolTip(
            "Once a day: if today has a menu, ordering is still open and you "
            "have nothing ordered, the bot posts a message in the listen room "
            "that mentions you. Nothing on days without a menu or once "
            "ordering has closed.")
        self.okbase_remind.setChecked(bool(s.get("okbase_remind_enabled", True)))
        rr.addWidget(self.okbase_remind)
        self.okbase_remind_hour = _FitSpinBox()
        self.okbase_remind_hour.setRange(0, 23)
        self.okbase_remind_hour.setSuffix(":00")
        self.okbase_remind_hour.setValue(int(s.get(
            "okbase_remind_hour", okbase_menu.REMIND_HOUR_DEFAULT)))
        rr.addWidget(self.okbase_remind_hour)
        rr.addStretch(1)
        ff.addRow("Lunch not ordered", remind_row)
        self.okbase_remind_email = QLineEdit(s.get("okbase_remind_email", ""))
        self.okbase_remind_email.setPlaceholderText("same as Work account")
        self.okbase_remind_email.setToolTip(
            "The Webex address the reminder mentions. Empty = the Work account "
            "above.")
        ff.addRow("Mention", self.okbase_remind_email)
        self.okbase_url = QLineEdit(s.get("okbase_base_url", ""))
        self.okbase_url.setPlaceholderText(okbase_menu.BASE_DEFAULT)
        self.okbase_url.setToolTip(
            "Address of the OKbase interface. Leave empty to use "
            f"{okbase_menu.BASE_DEFAULT}.")
        ff.addRow("OKbase address", self.okbase_url)
        bfood = self.btn_okbase_test = QPushButton("Read the menu now")
        bfood.setStyleSheet(_BTN_PLAIN)
        bfood.setToolTip("Sign in with the details above and read the menu now, "
                         "to confirm they work. Does not save the settings.")
        bfood.clicked.connect(self._test_okbase)
        ff.addRow("", bfood)
        lay.addWidget(food)

        # --- Monitoring ----------------------------------------------------
        form_grp = QGroupBox("Monitoring")
        form_grp.setStyleSheet(_GROUP_STYLE)
        form = QFormLayout(form_grp)
        self.poll = _FitIntBox(); self.poll.setRange(5, 3600)
        self.poll.setToolTip(
            "How often (seconds) every PV is read from the archiver while "
            "monitoring. Lower = faster detection but more load. Range "
            "5–3600 s.")
        self.poll.setValue(int(s["poll_interval_s"]))
        form.addRow("Poll interval (s)", self.poll)
        self.poll_workers = _FitIntBox(); self.poll_workers.setRange(1, 64)
        self.poll_workers.setToolTip(
            "How many PVs are fetched from the archiver at once each poll. The "
            "fetch is network-bound, so a pass takes about "
            "ceil(PV count / this) x per-request time; when that exceeds the "
            "poll interval, ticks are skipped and the table lags. Raise this "
            "when monitoring many PVs. Range 1-64.")
        self.poll_workers.setValue(int(s.get("poll_max_workers", 24)))
        form.addRow("Concurrent fetches", self.poll_workers)
        self.refresh_alarm = _FitDoubleBox()
        self.refresh_alarm.setRange(1.0, 120.0)
        self.refresh_alarm.setDecimals(1)
        self.refresh_alarm.setSingleStep(0.5)
        self.refresh_alarm.setToolTip(
            "How long the program may go without finishing a reading before "
            "everything on screen and every bot reply is marked 'not "
            "refreshed'. This only marks it; the message to the chat has its "
            "own, much longer wait below. A stalled reading is dropped and "
            "retried on its own after five poll intervals, so anything shorter "
            "than that would mark stalls that are already curing themselves — "
            "such a value is raised automatically. Range 1–120 min.")
        self.refresh_alarm.setValue(
            float(s.get("refresh_alarm_minutes", 3.5)))
        form.addRow("Mark as not refreshed after (min)", self.refresh_alarm)
        self.refresh_alert = _FitDoubleBox()
        self.refresh_alert.setRange(0.0, 1440.0)
        self.refresh_alert.setDecimals(0)
        self.refresh_alert.setSingleStep(5.0)
        self.refresh_alert.setToolTip(
            "How long the reading has to have been stopped before it is also "
            "said in the chat. Short stalls cure themselves within a few poll "
            "intervals, and a pair of messages about those woke people for "
            "nothing — but a stall this long is not curing itself, and nobody "
            "would otherwise know the values are frozen. One message when it "
            "passes this, one more when reading resumes. 0 = never say it in "
            "the chat, keep the marking on screen only. Range 0–1440 min.")
        self.refresh_alert.setValue(
            float(s.get("refresh_alert_minutes", 30.0)))
        form.addRow("Say it in the chat after (min, 0=off)", self.refresh_alert)
        self.avg_n = _FitIntBox(); self.avg_n.setRange(1, 500)
        self.avg_n.setToolTip(
            "Each poll averages up to this many recent samples before comparing "
            "to thresholds, smoothing out noise. 1 = use the latest raw sample. "
            "Range 1–500.\n\n"
            "The graph is not affected: it draws every archived reading, "
            "however this is set.")
        self.avg_n.setValue(int(s["avg_last_n"]))
        form.addRow("Average last N samples", self.avg_n)
        self.window_s = _FitIntBox(); self.window_s.setRange(5, 3600)
        self.window_s.setToolTip(
            "Time span (seconds) of archiver data fetched each poll to draw the "
            "'last N samples' from. Should comfortably cover N samples at the "
            "PV's update rate. Range 5–3600 s.\n\n"
            "It is also how far back each poll collects readings for the "
            "graph, so keep it comfortably longer than the poll interval or "
            "the graph will have gaps.")
        self.window_s.setValue(int(s["sample_window_s"]))
        form.addRow("Sample window (s)", self.window_s)
        self.http_timeout = _FitDoubleBox()
        self.http_timeout.setRange(2.0, 120.0)
        self.http_timeout.setDecimals(0)
        self.http_timeout.setSingleStep(1.0)
        self.http_timeout.setToolTip(
            "How long one archive read may wait for the archiver to answer "
            "before it counts as failed. Too short and a busy archiver reads "
            "as an outage; too long and one dead request holds up the whole "
            "poll pass. Range 2–120 s.")
        self.http_timeout.setValue(float(s.get("http_timeout_s", 10.0)))
        form.addRow("Archive timeout (s)", self.http_timeout)
        self.debounce = _FitIntBox(); self.debounce.setRange(1, 20)
        self.debounce.setToolTip(
            "A new state (Warning/Alarm/OK) must persist this many consecutive "
            "polls before an alert is committed, suppressing brief spikes. "
            "1 = alert immediately. Range 1–20 polls.")
        self.debounce.setValue(int(s["debounce_count"]))
        form.addRow("Debounce (polls)", self.debounce)
        self.settle = _FitDoubleBox(); self.settle.setRange(0, 120)
        self.settle.setDecimals(1); self.settle.setSingleStep(0.5)
        self.settle.setToolTip(
            "When a PV first leaves its limits, hold the alert this many "
            "minutes to give the value a chance to settle. After the wait one "
            "message is sent only if the Warning/Alarm is still ongoing; an "
            "excursion that recovered within the window sends nothing. "
            "0 = alert immediately. Range 0–120 min.")
        self.settle.setValue(float(s.get("settle_minutes", 7.0)))
        form.addRow("Settle wait (min, 0=off)", self.settle)
        self.stable = _FitIntBox(); self.stable.setRange(0, 3600)
        self.stable.setToolTip(
            "A state change is only announced once the level has stayed "
            "unchanged for this many seconds; every further change restarts "
            "the clock. A value oscillating across a limit therefore sends "
            "nothing until it settles — and nothing at all if it ends up back "
            "where it started. 0 = announce immediately. Range 0–3600 s.")
        self.stable.setValue(int(s.get("stable_seconds", 120)))
        form.addRow("Stability hold (s, 0=off)", self.stable)
        self.rule_grace = _FitDoubleBox()
        self.rule_grace.setRange(0, 240)
        self.rule_grace.setDecimals(0); self.rule_grace.setSingleStep(5.0)
        self.rule_grace.setToolTip(
            "When a PV's limits change because its dependency PVs moved — the "
            "shot rate drops, high power goes off, the chillers are switched "
            "off at the end of the day while the hall keeps running — the "
            "measured value is still where the old limits left it. Alerting "
            "for that PV is held this long after every such change, so the "
            "switch itself never raises an alarm; a value still outside the "
            "new limits when the wait is over alerts then, as usual. The "
            "'Alarm status' cell shows 'new limits → HH:MM' meanwhile. "
            "0 = alert straight away on the new limits. Range 0–240 min.")
        self.rule_grace.setValue(
            float(s.get("rule_change_grace_minutes", 20.0)))
        form.addRow("Hold after a rule change (min, 0=off)", self.rule_grace)
        self.cooldown = _FitIntBox(); self.cooldown.setRange(0, 1440)
        self.cooldown.setToolTip(
            "Minimum minutes between repeat notifications for a PV that stays in "
            "the same alert state, to avoid spam. 0 = notify only on state "
            "change (no repeats). Range 0–1440 min.\n"
            "A PV with its own 'Repeat message' interval (Edit PV) uses that "
            "one instead.")
        self.cooldown.setValue(int(s["renotify_cooldown_minutes"]))
        form.addRow("Re-notify cooldown (min, 0=off)", self.cooldown)
        self.recovery = QCheckBox("Notify on recovery to OK")
        self.recovery.setStyleSheet(_CHK_STYLE)
        self.recovery.setToolTip(
            "When on, send an 'all clear' notification once a PV returns to OK "
            "after a Warning/Alarm. When off, recoveries are silent.")
        self.recovery.setChecked(bool(s["recovery_notify"]))
        form.addRow("", self.recovery)
        self.trend_adaptive = QCheckBox("Adapt reminder rate to the value trend")
        self.trend_adaptive.setStyleSheet(_CHK_STYLE)
        self.trend_adaptive.setToolTip(
            "For a PV that is already in Warning/Alarm, adjust how often it is "
            "re-notified based on its recent trend: send reminders twice as "
            "fast while the value is drifting further past the limit "
            "(worsening), and twice as slow while it is moving back toward "
            "normal (self-correcting). A steady value keeps the normal "
            "re-notify cooldown. Only affects reminder timing, never the "
            "alarm state itself.")
        self.trend_adaptive.setChecked(bool(s.get("trend_adaptive_enabled", True)))
        form.addRow("", self.trend_adaptive)
        self.trend_lookback = _FitDoubleBox()
        self.trend_lookback.setRange(1, 120)
        self.trend_lookback.setDecimals(1); self.trend_lookback.setSingleStep(1.0)
        self.trend_lookback.setToolTip(
            "How many minutes of recent history the trend check looks at when "
            "deciding whether an alarming value is improving or worsening. "
            "Range 1–120 min.")
        self.trend_lookback.setValue(float(s.get("trend_lookback_minutes", 10.0)))
        form.addRow("Trend look-back (min)", self.trend_lookback)
        self.trend_flat = _FitDoubleBox()
        self.trend_flat.setRange(0.1, 50.0)
        self.trend_flat.setDecimals(1); self.trend_flat.setSingleStep(0.5)
        self.trend_flat.setSuffix(" %")
        self.trend_flat.setToolTip(
            "How much the averaged value must change across the look-back "
            "window to count as a real trend rather than 'steady'. Below this "
            "the reminder rate stays normal. Range 0.1–50 %.")
        self.trend_flat.setValue(float(s.get("trend_flat_frac", 0.02)) * 100.0)
        form.addRow("Trend 'steady' band (%)", self.trend_flat)
        self.hist = _FitIntBox(); self.hist.setRange(10, 10080)
        self.hist.setToolTip(
            "How far back the live graph keeps readings, per PV.\n\n"
            "Every archived reading is kept, not one per poll, so the memory "
            "depends on how fast each PV is written — about 16 bytes a "
            "reading. The PVs monitored today are written ~45 readings a "
            "second between them, which is ~32 MB for 12 hours. The half-"
            "hourly memory line in the log says what it actually comes to.\n\n"
            "Raising this does not fetch the older data; use the graph's "
            "'Load older data from archive' for that. Range 10–10080 min "
            "(one week).")
        self.hist.setValue(int(s["history_minutes"]))
        form.addRow("History kept (min)", self.hist)
        self.graph_win = _FitIntBox(); self.graph_win.setRange(1, 10080)
        self.graph_win.setToolTip(
            "Default visible time span (minutes) on the live graph's X axis. "
            "Can't show more than 'History kept' holds. This is also the span "
            "loaded from the archiver at launch — older data comes only when "
            "asked for (widen this, or right-click the graph → Load older "
            "data). Range 1–10080 min.")
        self.graph_win.setValue(int(s["graph_window_minutes"]))
        form.addRow("Graph window (min)", self.graph_win)
        self.frozen_en = QCheckBox("Flag PVs whose readings stop arriving")
        self.frozen_en.setStyleSheet(_CHK_STYLE)
        self.frozen_en.setToolTip(
            "Watch for PVs whose newest archived sample stops advancing: the "
            "archiver answers, but has nothing newer to give, so the value "
            "shown is old. Its State column then shows 'not updating' and any "
            "limit alert about it says the value is old. A value that simply "
            "stays the same is not reported — new readings arriving is what "
            "counts. Individual PVs can opt out in Edit PV.")
        self.frozen_en.setChecked(bool(s.get("frozen_check_enabled", True)))
        form.addRow("", self.frozen_en)
        self.frozen_alert = QCheckBox("Send an alert when a PV stops updating")
        self.frozen_alert.setStyleSheet(_CHK_STYLE)
        self.frozen_alert.setToolTip(
            "Send one notification when a PV stops updating and one when it "
            "starts arriving again (only for PVs with alerting on). When off, "
            "it is only shown in the table. Never repeats — this is a data "
            "fault, not a value excursion.")
        self.frozen_alert.setChecked(bool(s.get("frozen_alert_enabled", True)))
        form.addRow("", self.frozen_alert)
        self.frozen_alert.setEnabled(self.frozen_en.isChecked())
        self.frozen_en.toggled.connect(self.frozen_alert.setEnabled)
        self.rise_en = QCheckBox("Warn when a value rises fast above its set point")
        self.rise_en.setStyleSheet(_CHK_STYLE)
        self.rise_en.setToolTip(
            "Early warning for PVs with a 'Set point PV' in Edit PV (the "
            "chillers): one alert as soon as the value is above its set point "
            "by the amount below AND rose at least the amount below in the "
            "last 5 minutes — a chiller losing its cooling, long before the "
            "Alarm limit. One short message when the rise is over.\n"
            "A fall never alerts. Nothing is sent while the set point is at "
            "the shutdown value (the evening switch-off sets it first).")
        self.rise_en.setChecked(bool(s.get("rise_alert_enabled", True)))
        form.addRow("", self.rise_en)
        self.rise_above = _FitDoubleBox()
        self.rise_above.setRange(0.1, 20.0)
        self.rise_above.setDecimals(1); self.rise_above.setSingleStep(0.1)
        self.rise_above.setToolTip(
            "How far above its set point the value must be (median of the "
            "last minute). Range 0.1–20 °C.")
        self.rise_above.setValue(float(s.get("rise_above_sp_c", 1.0)))
        form.addRow("Above set point by (°C)", self.rise_above)
        self.rise_rate = _FitDoubleBox()
        self.rise_rate.setRange(0.1, 20.0)
        self.rise_rate.setDecimals(1); self.rise_rate.setSingleStep(0.1)
        self.rise_rate.setToolTip(
            "How much it must have risen in the last 5 minutes. A regulated "
            "chiller drifts ~0.02 °C per 5 min; DA3 losing its cooling on "
            "4 Nov 2026 rose ~1.4 °C per 5 min. Range 0.1–20 °C.")
        self.rise_rate.setValue(float(s.get("rise_per_5min_c", 0.3)))
        form.addRow("Risen in 5 min by (°C)", self.rise_rate)
        self.rise_shutdown = _FitDoubleBox()
        self.rise_shutdown.setRange(-50.0, 100.0)
        self.rise_shutdown.setDecimals(1); self.rise_shutdown.setSingleStep(0.5)
        self.rise_shutdown.setToolTip(
            "The set point used for the evening shutdown. While the set point "
            "is at this value (or higher), the early warning stays silent.")
        self.rise_shutdown.setValue(float(s.get("rise_shutdown_sp_c", 15.0)))
        form.addRow("Shutdown set point (°C)", self.rise_shutdown)
        for w in (self.rise_above, self.rise_rate, self.rise_shutdown):
            w.setEnabled(self.rise_en.isChecked())
            self.rise_en.toggled.connect(w.setEnabled)
        self.valid_ranges = ValidRangesWidget()
        self.valid_ranges.setToolTip(
            "Sensor-error ranges: readings outside a PV's range are treated "
            "as a sensor fault and dropped everywhere (graph, alarms, Learn). "
            "A PV takes the first row naming its group (or subgroup); "
            "failing that, the first row listing its unit; failing that, "
            "'Everything else' below. A PV's own range in Edit PV wins over "
            "all of them.")
        self.valid_ranges.set_rows(s.get("valid_ranges") or [])
        form.addRow("Sensor-error ranges", self.valid_ranges)
        self.valid_min = OptionalDoubleField("enable")
        self.valid_min.setToolTip(
            "Sensor-error floor for every PV that no row above covers: "
            "readings below this are discarded as bad. Unticked = no lower "
            "bound.")
        self.valid_min.set_value(s.get("valid_min_default"))
        form.addRow("Everything else: reject below <", self.valid_min)
        self.valid_max = OptionalDoubleField("enable")
        self.valid_max.setToolTip(
            "Sensor-error ceiling for every PV that no row above covers: "
            "readings above this are discarded as bad. Unticked = no upper "
            "bound.")
        self.valid_max.set_value(s.get("valid_max_default"))
        form.addRow("Everything else: reject above >", self.valid_max)
        self.autostart = QCheckBox("Start monitoring on launch")
        self.autostart.setStyleSheet(_CHK_STYLE)
        self.autostart.setToolTip(
            "When on, the app begins polling and evaluating alerts automatically "
            "as soon as it opens, without clicking 'Start monitoring'.")
        self.autostart.setChecked(bool(s["start_monitoring_on_launch"]))
        form.addRow("", self.autostart)
        lay.addWidget(form_grp)

        # --- Shared PV list -------------------------------------------------
        shg = QGroupBox("Shared PV list and settings (network share)")
        shg.setStyleSheet(_GROUP_STYLE)
        shl = QFormLayout(shg)

        self.shared_en = QCheckBox("Keep the PV list and settings on the network share")
        self.shared_en.setStyleSheet(_CHK_STYLE)
        self.shared_en.setToolTip(
            "When on, every copy of Diagnostic reads the same PV list — with its "
            "limits, rules and valid ranges — plus the shared settings (poll "
            "pacing, debounce, defaults, watchdog, graph windows) from the scratch "
            "Software share at startup, and publishes changes back to it. Nothing "
            "has to be set up twice.\n\n"
            "Not shared: the share location and timeout below (per-PC), and the "
            "notification channels, which come from the build itself. "
            "Off = use only this PC's local list and settings.")
        self.shared_en.setChecked(bool(s.get("shared_pv_list_enabled", True)))
        shl.addRow("", self.shared_en)

        win = self._win
        in_use = win.shared_file if win.shared_ok else None

        prow = QHBoxLayout()
        self.shared_path = QLineEdit(s.get("shared_pv_list_path", ""))
        # The resolved path goes in the placeholder rather than a label: a UNC
        # path is one unbreakable token, so a word-wrapped label reports its full
        # width as its size hint and forces the whole dialog wider than its
        # viewport (which pushed Browse… off-screen). A placeholder does not
        # affect the field's size hint.
        self.shared_path.setPlaceholderText(
            f"autodetected: {in_use}" if in_use
            else "blank = autodetect the scratch share")
        self.shared_path.setToolTip(
            "Folder (or full .json path) holding the shared PV list. Leave blank "
            "to autodetect the scratch Software share. Set it only if "
            "autodetection picks the wrong host. Takes effect after a restart."
            + (f"\n\nCurrently in use: {in_use}" if in_use else ""))
        prow.addWidget(self.shared_path, 1)
        shared_browse = QPushButton("Browse")
        shared_browse.setStyleSheet(SECONDARY_STYLE)
        shared_browse.setToolTip("Pick the folder that holds the shared PV list.")
        shared_browse.clicked.connect(self._browse_shared_path)
        prow.addWidget(shared_browse)
        shl.addRow("Location", prow)

        self.shared_timeout = _FitDoubleBox()
        self.shared_timeout.setRange(0.5, 30.0)
        self.shared_timeout.setDecimals(1)
        self.shared_timeout.setSingleStep(0.5)
        self.shared_timeout.setToolTip(
            "How long startup may spend reaching the share before falling back "
            "to this PC's local list. An unreachable network host can take ~48 s "
            "to time out on its own, so this cap is what keeps launch quick. "
            "Raise it if the share is reachable but slow.")
        self.shared_timeout.setValue(
            float(s.get("shared_pv_list_timeout_s", 3.0)))
        shl.addRow("Startup timeout (s)", self.shared_timeout)

        # Only warn about the abnormal case. When sharing is active the
        # placeholder above already names the file in use, so a confirmation
        # line here would just be noise.
        if win.settings.get("shared_pv_list_enabled", True) and not win.shared_ok:
            warn = QLabel("Read-only this session — the shared list could not be "
                          "read at startup, so PV changes stay on this PC. "
                          "See the Log tab for the reason.")
            warn.setWordWrap(True)
            warn.setStyleSheet(f"color:{WARN_COLOR}; font-weight:600;")
            shl.addRow("", warn)
        lay.addWidget(shg)

        lay.addStretch(1)

        self.test_status = QLabel("")
        self.test_status.setWordWrap(True)
        outer.addWidget(self.test_status)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setStyleSheet(_BTN_SUCCESS)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)

    def _build_provisioned_box(self) -> QGroupBox:
        """Read-only stand-in for the Teams / Email / Webex sections when the
        channels come baked into the build."""
        box = QGroupBox("Notification channels (built into this version)")
        box.setStyleSheet(_GROUP_STYLE)
        v = QVBoxLayout(box)
        head = QLabel("Alert channels and their credentials ship with this "
                      "build, so they cannot be read or changed here. To change "
                      "them, edit them in a source run, re-bake "
                      "(python notify_provision.py bake) and rebuild.")
        head.setWordWrap(True)
        v.addWidget(head)
        for line in notify_provision.describe(self._prov):
            lbl = QLabel("• " + line)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-weight:600;")
            v.addWidget(lbl)
        # The Webex group box is hidden in a provisioned build, so this is the only
        # place a deployed user can read the mention rule.
        if self._prov.get("webex_commands_enabled") or self._prov.get("webex_rooms"):
            v.addWidget(_webex_mention_hint())
        row = QHBoxLayout()
        for text, slot in (("Send test to Teams", self._test_teams),
                           ("Send test email", self._test_email),
                           ("Send test to Webex", self._test_webex)):
            b = QPushButton(text)
            b.setStyleSheet(_BTN_PRIMARY)
            b.setToolTip("Send a test message now with the built-in settings, "
                         "to confirm this PC can reach the service.")
            b.clicked.connect(slot)
            row.addWidget(b)
        v.addLayout(row)
        return box

    def _browse_shared_path(self):
        start = self.shared_path.text().strip()
        d = QFileDialog.getExistingDirectory(
            self, "Select the folder holding the shared PV list", start)
        if d:
            self.shared_path.setText(str(Path(d)))

    def _update_webex_fields(self, mode: str):
        is_bot = (mode == "bot")
        self.webex_url.setEnabled(not is_bot)
        self.webex_token.setEnabled(is_bot)
        self.webex_rooms.setEnabled(is_bot)
        self.pulser_room.setEnabled(is_bot)

    def _show_test(self, ok: bool, name: str, err: str):
        if ok:
            self.test_status.setText(f"✓ {name} test sent.")
            self.test_status.setStyleSheet(f"color:{SUCCESS};")
        else:
            self.test_status.setText(f"✗ {name} failed: {err}")
            self.test_status.setStyleSheet(f"color:{DANGER};")

    def _run_test(self, client, name: str):
        """Send a channel test on a worker thread.

        It used to run here on the UI thread, where an unreachable server held
        the whole dialog for the full timeout (10 s and more for SMTP)."""
        btn = self.sender()
        btn = btn if isinstance(btn, QPushButton) else None
        if btn is not None:
            btn.setEnabled(False)
        self.test_status.setText(f"Sending {name} test…")
        self.test_status.setStyleSheet("color:#333;")
        sig = _TestSendSignals(self)
        sig.done.connect(lambda res, b=btn: self._on_test_done(res, name, b))

        def job():
            try:
                ok, err = bool(client.send_test()), client.last_error
            except Exception as e:  # noqa: BLE001
                ok, err = False, str(e)
            try:
                sig.done.emit((ok, err))
            except RuntimeError:
                pass                # the dialog was closed meanwhile

        threading.Thread(target=job, daemon=True,
                         name=f"test-{name.lower()}").start()

    def _on_test_done(self, result, name: str, btn):
        ok, err = result
        if btn is not None:
            btn.setEnabled(True)
        self._show_test(ok, name, err)

    def _test_teams(self):
        from alerting import TeamsClient
        c = TeamsClient(self.webhook.text().strip(),
                        float(self._win.settings["http_timeout_s"]))
        self._run_test(c, "Teams")

    def _test_email(self):
        from alerting import EmailNotifier
        c = EmailNotifier(
            host=self.smtp_host.text().strip(), port=self.smtp_port.value(),
            security=self.smtp_sec.currentText(),
            username=self.smtp_user.text().strip(), password=self.smtp_pass.text(),
            from_addr=self.email_from.text().strip(),
            recipients=self.email_contacts.enabled_addresses(),
            timeout=float(self._win.settings["http_timeout_s"]))
        self._run_test(c, "Email")

    def _test_webex(self):
        from alerting import WebexNotifier
        c = WebexNotifier(
            mode=self.webex_mode.currentText(),
            webhook_url=self.webex_url.text().strip(),
            bot_token=self.webex_token.text().strip(),
            room_ids=self.webex_rooms.enabled_room_ids(),
            listen_room_id=self.webex_rooms.listen_room_id(),
            timeout=float(self._win.settings["http_timeout_s"]))
        self._run_test(c, "Webex")

    # --- canteen sign-in ----------------------------------------------
    def _okbase_trial(self) -> dict:
        """The canteen settings as they stand in the dialog right now.

        Whatever has just been typed or pasted, not what is saved — the whole
        point of the two buttons is to find out whether it works BEFORE saving.
        """
        return {
            "okbase_base_url": self.okbase_url.text().strip(),
            "okbase_username": self.okbase_user.text().strip(),
            "okbase_password": self.okbase_pass.text(),
            "okbase_session_cookie": self.okbase_cookie.text().strip(),
            "okbase_user_id": getattr(self, "_pasted_user_id", "")
            or self._win.settings.get("okbase_user_id", ""),
            "okbase_canteen_id": getattr(self, "_pasted_canteen_id", "")
            or self._win.settings.get("okbase_canteen_id", ""),
            "okbase_filter": getattr(self, "_pasted_filter", None)
            or self._win.settings.get("okbase_filter", {}),
            "okbase_timeout_s": self._win.settings.get("okbase_timeout_s", 20.0),
        }

    def _okbase_busy(self, busy: bool, note: str = "") -> None:
        """Grey the three canteen buttons while one of them is working."""
        for button in (self.btn_okbase_edge, self.btn_okbase_paste,
                       self.btn_okbase_test):
            button.setEnabled(not busy)
        self._okbase_note(note)

    def _okbase_note(self, text: str) -> None:
        self.okbase_signin_note.setText(text)
        self.okbase_signin_note.setVisible(bool(text))

    def _okbase_edge_signin(self):
        """Borrow the sign-in from a browser window, instead of by hand."""
        page = okbase_menu.MENU_PAGE_DEFAULT
        base = self.okbase_url.text().strip()
        if base:
            # A different instance: land on its own page, not the default one.
            page = base.split("/okbase/", 1)[0] + "/okbase/web-client/web/objednavky-jidel"
        self._okbase_busy(True, "Opening a browser window…")
        sig = _OkbaseSignInSignals(self)
        sig.progress.connect(self._okbase_note)
        sig.signed_in.connect(self._on_okbase_signed_in)
        # A plain daemon thread, not QThreadPool: this one waits minutes on a
        # person, and QThreadPool waits for its runnables when it is destroyed —
        # which would move that wait to closing the program.
        threading.Thread(target=_okbase_signin_job,
                         args=(sig, page, self.okbase_account.text().strip()),
                         daemon=True, name="okbase-signin").start()

    def _on_okbase_signed_in(self, result):
        line, err = result
        if not line:
            self._okbase_busy(False, "")
            QMessageBox.warning(
                self, "Canteen sign-in",
                f"The sign-in did not come through:\n{err}\n\n"
                f"You can still use 'Paste sign-in from clipboard'.")
            return
        self.okbase_cookie.setText(line)
        lines = okbase_menu.describe_cookies(okbase_menu.parse_cookies(line))
        self._okbase_busy(False, "Sign-in taken from the browser. Checking it…")
        if err:
            # Got something, but not the part that makes it last.
            QMessageBox.warning(self, "Canteen sign-in",
                                f"{err}.\n\n" + "\n".join(lines))
        self._verify_okbase("Sign-in taken from the browser. Checking it…")

    def _show_codes_left(self, left: int):
        # Short on purpose: it sits beside the button, and what "none" means is
        # in the button's tooltip and in what the bot answers.
        self.okbase_codes_note.setText(f"{left} unused" if left else "none yet")

    def _okbase_make_codes(self):
        """Make a fresh list of one-time ordering codes and show it once.

        Saved straight away rather than on OK: the codes cannot be shown a
        second time, so a person who copied them down and then closed the
        dialog with Cancel would be holding a list that works — or, worse, a
        list that does not, with no way to tell which.
        """
        left = okbase_menu.codes_left(okbase_menu.load_user_settings())
        if left and QMessageBox.question(
                self, "New list of ordering codes",
                f"There are still {left} unused codes.\n\n"
                "Making a new list replaces them: every code on the old list "
                "stops working. Carry on?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return

        words, blob = okbase_menu.new_order_codes()
        problem = okbase_menu.save_user_settings({"okbase_order_codes": blob})
        if problem:
            QMessageBox.warning(self, "Ordering codes",
                                f"The new list could not be saved: {problem}")
            return
        self._win.settings["okbase_order_codes"] = blob
        self._show_codes_left(len(words))

        dlg = QDialog(self)
        dlg.setWindowTitle("Ordering codes — shown only once")
        # Painted, not inherited. This window is the one place where unreadable
        # text costs real trouble: the codes are shown once and copied down by
        # hand, and this PC is in Windows dark mode, so anything left to the
        # theme comes out light-on-light or black-on-black somewhere.
        dlg.setStyleSheet("QDialog{background:#f3f3f3;} QLabel{color:#111111;}")
        lay = QVBoxLayout(dlg)
        head = QLabel(
            f"{len(words)} codes. Each works once, then it is struck off.\n"
            "Write one on the command as  pin:bakoli\n\n"
            "Keep them where you will have them when you want lunch — a note "
            "on your phone. They cannot be shown again.")
        head.setWordWrap(True)
        lay.addWidget(head)
        box = QPlainTextEdit("\n".join(words))
        box.setReadOnly(True)
        # Explicit ink on explicit paper: this dialog is a child of the app,
        # whose stylesheet is light, but a read-only box left to the theme is
        # where grey-on-grey shows up.
        box.setStyleSheet("background:#ffffff; color:#111111;"
                          "font-family:Consolas,monospace; font-size:11pt;")
        box.setMinimumSize(320, 420)
        lay.addWidget(box, 1)
        row = QHBoxLayout()
        copy = QPushButton("Copy all")
        copy.setStyleSheet(_BTN_PLAIN)
        copy.clicked.connect(
            lambda: QApplication.clipboard().setText("\n".join(words)))
        row.addWidget(copy)
        save = QPushButton("Save to a file")
        save.setStyleSheet(_BTN_PLAIN)
        save.clicked.connect(lambda: self._save_codes_to_file(words))
        row.addWidget(save)
        row.addStretch(1)
        done = QPushButton("Done")
        done.setStyleSheet(_BTN_PLAIN)
        done.clicked.connect(dlg.accept)
        row.addWidget(done)
        lay.addLayout(row)
        dlg.exec()

    def _save_codes_to_file(self, words: list[str]):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the ordering codes",
            str(Path.home() / "ordering codes.txt"), "Text (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text("\n".join(words) + "\n", encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Ordering codes",
                                f"Could not write that file: {exc}")

    def _okbase_paste_signin(self):
        """Read a sign-in off the clipboard — a Cookie line or a copied cURL."""
        text = QApplication.clipboard().text()
        got = okbase_menu.read_paste(text)
        if got.problem:
            self._okbase_note("")
            QMessageBox.warning(self, "Canteen sign-in", got.problem)
            return
        self.okbase_cookie.setText(got.cookies)
        # Kept for _save: a copied cURL also carries who the person is, which
        # canteen, and the one request body the portal accepts. Losing those
        # would make this button a downgrade from okbase_capture.py.
        self._pasted_user_id = got.user_id
        self._pasted_canteen_id = got.canteen_id
        self._pasted_filter = got.filter_body
        found = [f"Read {got.source}."]
        if got.user_id:
            found.append(f"It also carries your OKbase id ({got.user_id}).")
        found.extend(okbase_menu.describe_cookies(got.jar))
        QMessageBox.information(self, "Canteen sign-in", "\n".join(found))
        self._verify_okbase("Sign-in pasted. Checking it…")

    def _test_okbase(self):
        self._verify_okbase("Reading the menu from OKbase…")

    def _verify_okbase(self, note: str):
        """Read the menu with the details typed in, without saving anything.

        On a worker thread. It used to run here on the UI thread, where a portal
        that had gone quiet could hold the whole window for minutes — on the one
        button a person presses while they are already fighting the sign-in.
        """
        self._okbase_busy(True, note)
        sig = _OkbaseSignInSignals(self)
        sig.verified.connect(self._on_okbase_verified)
        threading.Thread(target=_okbase_verify_job,
                         args=(sig, self._okbase_trial()),
                         daemon=True, name="okbase-verify").start()

    def _keep_working_signin(self) -> bool:
        """Save the sign-in that has just been PROVED to work. Returns saved?

        Why this exists. The two sign-in buttons only ever filled the text box,
        and nothing reached the disk until the whole dialog was confirmed with
        Save. That produced the one state nobody can debug: a sign-in that works
        sitting in a text box, the expired one still on disk, and the bot — and
        the always-on listener, which never sees this dialog at all — insisting
        the sign-in has expired while this window says "The sign-in works."

        Only the sign-in and the three things a paste carries with it are
        written. Everything else the operator may have typed still waits for
        Save, which is what `write=False` on the verify job was protecting: a
        cancelled dialog must not rewrite the settings. A working sign-in is not
        in that category — it is a fact the program just established, and there
        is no version of "the operator might not have meant it".
        """
        cookie = self.okbase_cookie.text().strip()
        if not cookie:
            return False
        food = {"okbase_session_cookie": encrypt_secret(cookie)}
        if getattr(self, "_pasted_user_id", ""):
            food["okbase_user_id"] = self._pasted_user_id
        if getattr(self, "_pasted_canteen_id", ""):
            food["okbase_canteen_id"] = self._pasted_canteen_id
        if getattr(self, "_pasted_filter", None):
            food["okbase_filter"] = self._pasted_filter
        problem = okbase_menu.save_user_settings(food)
        if problem:
            QMessageBox.warning(
                self, "Canteen sign-in",
                f"The sign-in works, but saving it failed:\n{problem}\n\n"
                "Press Save to keep it.")
            return False
        self._win.settings.update(food)
        # And tell the running app, so the bot stops repeating a verdict that
        # is no longer true. This is the other half of the same confusion.
        self._win._menu_signin_recovered()
        return True

    def _on_okbase_verified(self, result):
        cache, err = result
        self._okbase_busy(False, "")
        if cache:
            got = okbase_menu.cache_days(cache)
            day = okbase_menu.next_food_day(cache)
            meals = got.get(day.isoformat()) or []
            preview = "\n".join(f"  {m.name} — {m.price}" if m.price
                                else f"  {m.name}" for m in meals)
            kept = self._keep_working_signin()
            self._okbase_note("The sign-in works." + (" Saved." if kept else ""))
            QMessageBox.information(
                self, "Canteen menu",
                f"Read {len(got)} day(s) from OKbase.\n\n"
                + (f"{day:%A %d.%m.}:\n{preview}" if preview
                   else "Nothing on the menu for that day."))
        elif okbase_menu.is_unreachable(err):
            # Not a verdict on what was just typed in — say so, or the operator
            # goes back to the browser for nothing.
            self._okbase_note("The portal did not answer.")
            QMessageBox.warning(
                self, "Canteen menu",
                f"The OKbase portal did not answer, so this says nothing about "
                f"the sign-in:\n{err}\n\nTry again in a minute.")
        elif okbase_menu.is_no_menu(err):
            # The portal answered and accepted the sign-in; the canteen just
            # has nothing entered yet (holidays). Not a failure of anything.
            kept = self._keep_working_signin()
            self._okbase_note("The sign-in works." + (" Saved." if kept else ""))
            QMessageBox.information(
                self, "Canteen menu",
                f"The sign-in works, but {err[0].lower() + err[1:]}.\n\n"
                "There is nothing to read until the canteen enters it.")
        else:
            QMessageBox.warning(self, "Canteen menu",
                                f"Could not read the menu:\n{err}")

    def _save(self):
        s = self._win.settings
        # Quiet hours first: a row that does not read keeps the dialog open,
        # before anything else has been written.
        quiet, problems = self.quiet_rules.rows()
        if problems:
            QMessageBox.warning(
                self, "Quiet hours",
                "These quiet-hour rows cannot be read — fix or remove them:"
                "\n\n" + "\n".join(problems))
            return
        ranges, problems = self.valid_ranges.rows()
        if problems:
            QMessageBox.warning(
                self, "Sensor-error ranges",
                "These sensor-error rows cannot be read — fix or remove "
                "them:\n\n" + "\n".join(problems))
            return
        s["quiet_rules"] = quiet
        s["quiet_rules_enabled"] = self.quiet_en.isChecked()
        s["alert_plot_hours"] = self.plot_hours.value()
        s["chart_dpi"] = self.chart_dpi.value()
        s["digest_enabled"] = self.digest_en.isChecked()
        if int(self.digest_hour.value()) != int(s.get("digest_hour", 7)):
            # A new hour is a new plan for today: let it go out at that hour.
            s["digest_sent_day"] = ""
        s["digest_hour"] = int(self.digest_hour.value())
        # Channels: skipped entirely when they are provisioned by the build —
        # re-saving them would DPAPI-encrypt the baked secrets for this account
        # only and break every other PC running the same build.
        if not self._prov:
            # channels
            s["teams_enabled"] = self.teams_en.isChecked()
            s["email_enabled"] = self.email_en.isChecked()
            s["webex_enabled"] = self.webex_en.isChecked()
            # teams
            s["teams_webhook_url"] = self.webhook.text().strip()
            # email
            s["smtp_host"] = self.smtp_host.text().strip()
            s["smtp_port"] = self.smtp_port.value()
            s["smtp_security"] = self.smtp_sec.currentText()
            s["smtp_user"] = self.smtp_user.text().strip()
            s["smtp_password"] = encrypt_secret(self.smtp_pass.text())
            s["email_from"] = self.email_from.text().strip()
            s["email_contacts"] = self.email_contacts.rows()
            # webex
            s["webex_mode"] = self.webex_mode.currentText()
            s["webex_webhook_url"] = self.webex_url.text().strip()
            s["webex_bot_token"] = encrypt_secret(self.webex_token.text().strip())
            s["webex_rooms"] = self.webex_rooms.rows()
            s["pulser_night_room"] = self.pulser_room.currentText().strip()
            s["webex_commands_enabled"] = self.webex_cmds.isChecked()
            s["webex_command_poll_s"] = self.webex_cmd_poll.value()
            s["webex_command_allowlist"] = _parse_recipients(self.webex_allow.text())
        # Canteen menu — these go to the Windows account's own file, not into
        # monitor_config.json, so every build and the listener share one
        # sign-in (see okbase_menu.OKBASE_KEYS). Kept in `s` as well, so the
        # running app uses them at once.
        food = {
            "okbase_enabled": self.okbase_en.isChecked(),
            "okbase_base_url": self.okbase_url.text().strip(),
            "okbase_username": self.okbase_user.text().strip(),
            "okbase_password": encrypt_secret(self.okbase_pass.text()),
            "okbase_account": self.okbase_account.text().strip(),
            "okbase_order_emails": [
                part.strip().lower() for part in
                self.okbase_order_emails.text().replace(";", ",").split(",")
                if part.strip()],
            # The codes are made by their own button, which saves them at once
            # (they cannot be re-shown, so they must not wait for OK). What is
            # written here is whatever the file holds NOW — read back rather
            # than remembered from when the dialog opened, because a code spent
            # by an order while this window was open has to stay spent.
            "okbase_order_codes": (
                okbase_menu.load_user_settings().get("okbase_order_codes")
                or self._win.settings.get("okbase_order_codes") or {}),
            "okbase_session_cookie": encrypt_secret(
                self.okbase_cookie.text().strip()),
            "okbase_refresh_hour": self.okbase_hour.value(),
            "okbase_keepalive_min": self.okbase_keep.value(),
            "okbase_remind_enabled": self.okbase_remind.isChecked(),
            "okbase_remind_hour": self.okbase_remind_hour.value(),
            "okbase_remind_email": self.okbase_remind_email.text().strip(),
        }
        # What a pasted cURL brought with it: who the person is, which canteen,
        # and the one request body the portal accepts. Only written when a paste
        # actually found them, so re-saving the dialog can never wipe a template
        # a successful fetch had learned (see _on_menu_done).
        if getattr(self, "_pasted_user_id", ""):
            food["okbase_user_id"] = self._pasted_user_id
        if getattr(self, "_pasted_canteen_id", ""):
            food["okbase_canteen_id"] = self._pasted_canteen_id
        if getattr(self, "_pasted_filter", None):
            food["okbase_filter"] = self._pasted_filter
        s.update(food)
        problem = okbase_menu.save_user_settings(food)
        if problem:
            QMessageBox.warning(self, "Canteen menu",
                                f"The canteen settings could not be saved:\n"
                                f"{problem}")
        # monitoring
        s["poll_interval_s"] = self.poll.value()
        s["poll_max_workers"] = self.poll_workers.value()
        s["refresh_alarm_minutes"] = float(self.refresh_alarm.value())
        s["refresh_alert_minutes"] = float(self.refresh_alert.value())
        s["avg_last_n"] = self.avg_n.value()
        s["sample_window_s"] = self.window_s.value()
        s["http_timeout_s"] = float(self.http_timeout.value())
        s["debounce_count"] = self.debounce.value()
        s["settle_minutes"] = self.settle.value()
        s["stable_seconds"] = self.stable.value()
        s["rule_change_grace_minutes"] = float(self.rule_grace.value())
        s["renotify_cooldown_minutes"] = self.cooldown.value()
        s["recovery_notify"] = self.recovery.isChecked()
        s["trend_adaptive_enabled"] = self.trend_adaptive.isChecked()
        s["trend_lookback_minutes"] = self.trend_lookback.value()
        s["trend_flat_frac"] = self.trend_flat.value() / 100.0
        s["history_minutes"] = self.hist.value()
        s["graph_window_minutes"] = self.graph_win.value()
        s["frozen_check_enabled"] = self.frozen_en.isChecked()
        s["frozen_alert_enabled"] = self.frozen_alert.isChecked()
        s["rise_alert_enabled"] = self.rise_en.isChecked()
        s["rise_above_sp_c"] = float(self.rise_above.value())
        s["rise_per_5min_c"] = float(self.rise_rate.value())
        s["rise_shutdown_sp_c"] = float(self.rise_shutdown.value())
        s["valid_min_default"] = self.valid_min.value()
        s["valid_max_default"] = self.valid_max.value()
        s["valid_ranges"] = ranges
        # Older copies of the program still read the one pressure ceiling.
        press = next((r for r in ranges
                      if r["name"].strip().lower() == "pressure"), None)
        if press is not None:
            s["valid_max_pressure_default"] = press["max"]
        s["start_monitoring_on_launch"] = self.autostart.isChecked()
        # shared PV list
        s["shared_pv_list_enabled"] = self.shared_en.isChecked()
        s["shared_pv_list_path"] = self.shared_path.text().strip()
        s["shared_pv_list_timeout_s"] = float(self.shared_timeout.value())
        self.accept()


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

import matplotlib  # noqa: E402
matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import (  # noqa: E402
    FigureCanvasQTAgg as FigureCanvas, NavigationToolbar2QT as NavToolbar,
)
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.colors as mcolors  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.transforms import blended_transform_factory  # noqa: E402


def _fmt_cursor_value(v: float) -> str:
    """A cursor value in fixed-point where possible (as CSS Logger shows it)."""
    if v != v:           # NaN
        return "–"
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e9:   return f"{v:.4e}"
    if a >= 10000: return f"{v:,.0f}"
    if a >= 1000:  return f"{v:.1f}"
    if a >= 100:   return f"{v:.2f}"
    if a >= 10:    return f"{v:.3f}"
    if a >= 1:     return f"{v:.4f}"
    if a >= 0.01:  return f"{v:.5f}"
    if a >= 1e-4:  return f"{v:.6f}"
    return f"{v:.4e}"


MAX_GRAPH_POINTS = 3000
# Columns of the live graph's average line + lowest…highest band, per width
# of the graph's time window: ~2–3 pixels each, so the average reads as a
# smooth line rather than noise. The history can be longer than the window
# (older data, a long "History kept"), so the total grows with it, up to the
# cap, which keeps a two-week read cheap to draw.
GRAPH_BAND_COLUMNS = 500
GRAPH_BAND_MAX_COLUMNS = 8000


class _LightNavToolbar(NavToolbar):
    """Matplotlib nav toolbar with a light background and forced near-black
    icons. The stock toolbar recolors its glyphs from the Qt palette, so with
    Windows in dark mode they come out white — invisible on this app's light
    UI. Recoloring here makes the buttons legible regardless of the OS theme.

    It also reports view changes: after every zoom/pan/back/forward it calls
    ``on_user_view`` so the panel can pin the user's view across the periodic
    redraws, and Home calls ``on_home`` to return to the live rolling window
    instead of matplotlib's stale first-drawn view."""

    def __init__(self, canvas, parent=None, on_user_view=None, on_home=None):
        super().__init__(canvas, parent)
        self._on_user_view = on_user_view
        self._on_home = on_home
        self.setStyleSheet(
            "QToolBar { background: #f2f2f2; border: 1px solid #ccc; }"
            "QToolButton { background: transparent; color: #111; }"
            "QToolButton:hover { background: #e8f0fe; }"
            "QToolButton:checked { background: #bbd4f8; border-radius: 3px; }"
            "QToolButton:checked:hover { background: #a8c6f5; border-radius: 3px; }"
            "QLabel { color: #111; }")

    def _notify_user_view(self):
        if self._on_user_view is not None:
            self._on_user_view()

    def release_zoom(self, event):
        super().release_zoom(event)
        self._notify_user_view()

    def release_pan(self, event):
        super().release_pan(event)
        self._notify_user_view()

    def back(self, *args):
        super().back(*args)
        self._notify_user_view()

    def forward(self, *args):
        super().forward(*args)
        self._notify_user_view()

    def home(self, *args):
        if self._on_home is not None:
            self._on_home()
        else:
            super().home(*args)

    _INK = "#1e2530"
    _INK_DISABLED = "#9aa0a8"

    def _icon(self, name):
        """The stock artwork repainted in dark ink through its own alpha
        (anti-aliased edges kept), with every icon mode spelled out — left
        alone, Qt fades a disabled button to near-invisible."""
        p = Path(matplotlib.get_data_path()) / "images" / name
        large = p.with_name(p.name.replace(".png", "_large.png"))
        src = QPixmap(str(large if large.exists() else p))

        def inked(colour):
            pm = QPixmap(src.size())
            pm.fill(Qt.transparent)
            qp = QPainter(pm)
            qp.drawPixmap(0, 0, src)
            qp.setCompositionMode(QPainter.CompositionMode_SourceIn)
            qp.fillRect(pm.rect(), QColor(colour))
            qp.end()
            pm.setDevicePixelRatio(self.devicePixelRatioF() or 1)
            return pm

        normal, disabled = inked(self._INK), inked(self._INK_DISABLED)
        icon = QIcon()
        for state in (QIcon.Off, QIcon.On):
            for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
                icon.addPixmap(normal, mode, state)
            icon.addPixmap(disabled, QIcon.Disabled, state)
        return icon


@dataclass
class ChartSeries:
    """One curve of a rendered chart: which PV, and how to sanity-filter it."""
    pv_name: str
    display_name: str
    thresholds: Optional[Thresholds] = None   # drawn only on a single-curve chart
    vmin: Optional[float] = None
    vmax: Optional[float] = None


# Matplotlib counts days since year 1, the archiver counts nanoseconds since
# 1970. Converting between the two numbers directly saves building a datetime
# object per reading, which over a long window is most of the work.
_MPL_EPOCH = mdates.date2num(datetime(1970, 1, 1, tzinfo=timezone.utc))


def _ns_to_num(t_ns):
    return _MPL_EPOCH + np.asarray(t_ns, dtype=np.float64) / 86_400e9


def _chart_title(names: list[str], window_label: str = "",
                 width: int = 82, max_lines: int = 3) -> str:
    """The heading of the chart: every channel written out, wrapped as needed.

    A long list used to collapse to "6 PVs", which told nobody which six. The
    names go in the heading now, over up to `max_lines` lines; only a list too
    long even for those is cut short, and then it says how many were left out
    (the legend beside the curves names them anyway).
    """
    tail = f"  ({window_label})" if window_label else ""
    for keep in range(len(names), 0, -1):
        text = ", ".join(names[:keep])
        if keep < len(names):
            text += f", + {len(names) - keep} more"
        lines = textwrap.wrap(text + tail, width=width,
                              break_long_words=False)
        if len(lines) <= max_lines:
            return "\n".join(lines)
    return f"{len(names)} PVs{tail}"


def _text_band_frac(ax, txt):
    """Which slice of the plot's height (0…1) a text box takes up.

    Used to keep the legend out of the red notes' way. Needs a renderer, which
    is why the chart's figure gets its canvas the moment it is made; None comes
    back when there is no text, or no renderer to measure with."""
    if txt is None:
        return None
    try:
        renderer = ax.figure.canvas.get_renderer()
        bb = txt.get_window_extent(renderer).transformed(
            ax.transAxes.inverted())
        return float(bb.y0), float(bb.y1)
    except Exception:
        return None


def _fetch_chart_data(series: list[ChartSeries], start_ns: int, end_ns: int,
                      timeout: float, **kw):
    """Read every PV of the chart. Returns (list of SeriesData, FetchReport).

    All the archiver work lives in chart_history: measuring how densely each
    channel is written so the requests can be sized to match, condensing every
    answer as it arrives instead of piling up millions of readings, and keeping
    one unreadable stretch from costing the whole picture.
    """
    reqs = [chart_history.SeriesRequest(s.pv_name, s.display_name,
                                        s.vmin, s.vmax) for s in series]
    return chart_history.fetch_series_reduced(reqs, start_ns, end_ns,
                                              timeout=timeout, **kw)


# The picture is drawn on a white sheet whatever the desktop theme is. Windows
# here runs in dark mode, so anything left to matplotlib's own defaults risks
# coming out light-on-light in the chat.
CHART_PAPER = "#ffffff"
CHART_INK   = "#111111"
CHART_TICK  = "#222222"
CHART_EDGE  = "#666666"
CHART_GRID  = "#cccccc"

# Above this many curves the min-max bands overlap into mud, so only the
# average lines are drawn. /plot all is a documented command.
CHART_MAX_BANDS = 3

# Curve colours. tab10 first (the look the first ten PVs always had), then
# ten more distinct, dark enough to read on white.
CURVE_PALETTE = (
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
    "#000080", "#b8860b", "#006400", "#8b0000", "#4b0082",
    "#ff1493", "#008080", "#a0522d", "#556b2f", "#ff4500",
)
_PV_COLOUR: dict[str, str] = {}


def pv_colour(name: str, names=()) -> str:
    """The colour of one PV's curve, keyed to the PV itself.

    Once a PV has a colour it keeps it for the whole session, so switching
    another PV's eye, a PV without data or moving a PV to another graph never
    repaints the rest. A new PV takes the palette slot of its place in the
    full PV list `names` when that colour is free, else the first free one.
    The live graph and the chat chart share this map."""
    c = _PV_COLOUR.get(name)
    if c is not None:
        return c
    names = list(names)
    live = set(names)
    taken = {col for n, col in _PV_COLOUR.items() if not live or n in live}
    pref = names.index(name) if name in live else len(_PV_COLOUR)
    c = CURVE_PALETTE[pref % len(CURVE_PALETTE)]
    if c in taken:
        c = next((x for x in CURVE_PALETTE if x not in taken), c)
    _PV_COLOUR[name] = c
    return c

# How sharp the picture sent to the chat is. 8 x 4 inches, so this is the whole
# resolution: 600 dpi is 4800 x 2400 px. It is read on a phone and pinched into,
# and at the old 110 dpi (880 x 440) the thin band edges and the axis text broke
# up as soon as anybody looked closely at a spike.
#
# Only the pixel count changes — every size in the figure is in points, so the
# layout and the text keep the same proportions at any dpi.
#
# Measured (testing/bench_chart_dpi.py, 16 Sep 2026, a 90-day curve):
#     dpi    pixels        PNG      drawing   canvas
#     110     880 x 440     44 kB    0.06 s     1 MB
#     220    1760 x 880     95 kB    0.08 s     6 MB
#     600    4800 x 2400   299 kB    0.25 s    44 MB
#    1200    9600 x 4800   720 kB    0.83 s   176 MB
# 600 is the default because it is already past what any screen shows; it can be
# changed in Settings ("Picture resolution (dpi)") and for one picture at a time
# with the `; 300dpi` option on /plot.
#
# The curve's point count (chart_history.DEFAULT_BINS, 900) is deliberately NOT
# raised with it: 900 points across 4800 px makes a one-off excursion a ~5 px
# step that can be seen, where one point per pixel would make it a hairline.
CHART_DPI = 600


class _TimeTickFormatter(mdates.DateFormatter):
    """One time-axis rule for every graph this program draws — the live graph
    in the window and the pictures sent to the chat.

    Labels are horizontal and read "HH:MM". The date ("dd.mm.") goes on a
    second line under the first tick, the last tick and every tick that starts
    a new day, so a graph over several days says which day each stretch is
    without repeating the date under every tick. When every tick is midnight
    (a window of days), the "00:00" says nothing and the date alone is shown.
    """

    def __init__(self, tz=None):
        super().__init__("%H:%M", tz=tz or api.TZ_PRAGUE)

    def format_ticks(self, values):
        if len(values) == 0:
            return []
        dts = [mdates.num2date(v, tz=self.tz) for v in values]
        if all((d.hour, d.minute, d.second) == (0, 0, 0) for d in dts):
            return [d.strftime("%d.%m.") for d in dts]
        out = []
        last = len(dts) - 1
        for i, d in enumerate(dts):
            new_day = i == 0 or d.date() != dts[i - 1].date()
            if new_day or i == last:
                out.append(d.strftime("%H:%M\n%d.%m."))
            else:
                out.append(d.strftime("%H:%M"))
        return out


def _chart_dpi(dpi: int = 0) -> int:
    """The resolution to draw at: what was asked for, else the default.

    Clamped rather than trusted — the number can come from a chat command or
    from a hand-edited settings file, and a figure of 0 or 20000 dpi is either a
    matplotlib error or a minute of drawing.
    """
    try:
        val = int(dpi) or CHART_DPI
    except (TypeError, ValueError):
        val = CHART_DPI
    return max(bot_commands.DPI_MIN, min(bot_commands.DPI_MAX, val))


def render_chart_png(series: list[ChartSeries], start_ns: int, end_ns: int,
                     timeout: float, window_label: str = "",
                     yaxis: Optional[tuple] = None,
                     stale_after_s: float = 0.0,
                     out_info: Optional[dict] = None,
                     cancel_fn=None, *,
                     max_workers: int = 10,
                     n_bins: int = chart_history.DEFAULT_BINS,
                     budget: int = chart_history.DEFAULT_BUDGET,
                     detail: bool = False,
                     dpi: int = 0,
                     progress_fn=None,
                     plan_fn=None,
                     log_fn=None,
                     datas: Optional[list] = None) -> bytes | None:
    """Render one PNG with a curve per PV over [start_ns, end_ns].

    `datas` (SeriesData list) skips the archive read: the curves are already
    in hand (an alert picture drawn from the readings kept in memory).

    Worker-thread safe: builds its own Figure and uses the non-Qt Agg canvas,
    rendering to in-memory PNG bytes (no temp file, no shared matplotlib state).
    Threshold lines are drawn only for a single-PV chart — on an overlay they
    would belong to no visible curve. Returns None when no PV had any data.

    A window short enough to hold every reading is drawn exactly as it always
    was: one step curve through the readings themselves. A longer one is drawn
    condensed — a line through each point's average with a shaded band from its
    lowest to its highest reading — because a six-month window holds more
    readings than there are pixels, and the band is what keeps a two-second
    excursion visible instead of averaged away.

    `stale_after_s` > 0 asks the picture to say whether it is current: if the
    newest point plotted falls short of the end of the window by more than that
    many seconds, a warning is printed into the corner of the graph. Pass 0 for
    a window that ends in the past, where a curve stopping at the right-hand
    edge is simply what was asked for. `out_info`, if given, is filled with the
    same finding (`stale_s`, `newest_ns`, `note`) so the covering message can
    repeat it in words.

    `cancel_fn` is asked, before and between PVs and inside every chunked
    fetch, whether the picture is still wanted. Once it says no, the work stops
    and None comes back with `out_info["cancelled"]` set, so the caller knows
    the difference between "nothing was archived" and "you took it back".
    """
    def _stopped() -> bool:
        return cancel_fn is not None and cancel_fn()

    if datas is not None:
        report = chart_history.FetchReport(mode="memory", n_pvs=len(datas))
    else:
        datas, report = _fetch_chart_data(
            series, start_ns, end_ns, timeout, max_workers=max_workers,
            n_bins=n_bins, budget=budget, detail=detail,
            progress_fn=progress_fn, plan_fn=plan_fn, cancel_fn=cancel_fn,
            log_fn=log_fn)
    if _stopped():
        if out_info is not None:
            out_info["cancelled"] = True
        return None

    by_name = {s.pv_name: s for s in series}
    fetched = [d for d in datas if d.has_data]
    if out_info is not None:
        out_info["report"] = report
        out_info["datas"] = datas
        body, banner = chart_history.describe_fetch(datas, report, window_label)
        out_info["findings"] = body
        out_info["banner"] = banner
    if not fetched:
        return None

    fig = Figure(figsize=(8, 4), dpi=_chart_dpi(dpi))
    FigureCanvasAgg(fig)       # a renderer from the start: text gets measured
    fig.patch.set_facecolor(CHART_PAPER)
    ax = fig.add_subplot(111)
    ax.set_facecolor(CHART_PAPER)
    all_units = {d.units for d in fetched if d.units}
    single = len(fetched) == 1
    bands = len(fetched) <= CHART_MAX_BANDS
    condensed = False
    for i, d in enumerate(fetched):
        units = d.units
        label = d.request.display_name
        if units and len(all_units) > 1:
            label += f" [{units}]"    # mixed units: say which curve is which
        color = PRIMARY if single else pv_colour(d.request.pv_name)
        if d.is_reduced:
            condensed = True
            seen = np.isfinite(d.bin_mean)
            x = _ns_to_num(d.bin_t_ns)
            if bands:
                ax.fill_between(x, d.bin_min, d.bin_max, where=seen,
                                interpolate=False, color=color, alpha=0.20,
                                linewidth=0, zorder=1)
                # The edges as well as the shading. A one-off excursion lands
                # in a single point, and a single point of pale fill is one
                # invisible pixel — which is exactly the reading somebody is
                # looking for in a six-month plot.
                for edge in (d.bin_min, d.bin_max):
                    ax.plot(np.where(seen, x, np.nan), edge, linewidth=0.8,
                            color=color, alpha=0.75, zorder=1)
            # `where` breaks the band, NaN breaks the line — an unread stretch
            # has to be a hole in both, not a straight line drawn across it.
            ax.plot(np.where(seen, x, np.nan), d.bin_mean, linewidth=1.4,
                    color=color, label=label, zorder=2)
        else:
            # Same unit-family styling as the live graph: temperature solid,
            # pressure dashed.
            ax.plot(_ns_to_num(d.raw_t_ns), d.raw_v, drawstyle="steps-post",
                    linewidth=1.5, linestyle=GraphPanel._unit_linestyle(units),
                    color=color, label=label,
                    # One or two readings draw no visible line at all.
                    marker="." if d.n_samples < 3 else None)
    if single and by_name[fetched[0].request.pv_name].thresholds is not None:
        thr = by_name[fetched[0].request.pv_name].thresholds
        for val, ls, lw in ((thr.warn_low, "--", 1.0), (thr.warn_high, "--", 1.0),
                            (thr.alarm_low, "-.", 1.5), (thr.alarm_high, "-.", 1.5)):
            if val is not None:
                ax.axhline(val, linestyle=ls, linewidth=lw, alpha=0.7,
                           color=ALARM_COLOR if ls == "-." else WARN_COLOR)

    title = _chart_title([d.request.display_name for d in fetched],
                         window_label)
    if condensed:
        title += ("\nline = average, band = lowest…highest" if bands
                  else f"\nline = average (band left out: {len(fetched)} curves)")
    ax.set_title(title, color=CHART_INK, fontsize=10)
    ax.set_ylabel(next(iter(all_units)) if len(all_units) == 1 else "",
                  color=CHART_INK)
    ax.tick_params(colors=CHART_TICK, labelcolor=CHART_TICK)
    for spine in ax.spines.values():
        spine.set_color(CHART_EDGE)
    if yaxis:
        ax.set_ylim(yaxis[0], yaxis[1])
    ax.grid(True, alpha=0.6, color=CHART_GRID)
    # How current is this picture? The curve simply stopping is otherwise
    # indistinguishable from a flat reading, and on a phone-sized image nobody
    # reads the x axis to find out.
    newest_ns = max((d.newest_ns for d in fetched), default=0)
    lag_s = (end_ns - newest_ns) / 1e9 if newest_ns else 0.0
    note_txt = banner_txt = None
    if stale_after_s > 0 and newest_ns and lag_s > stale_after_s:
        note = (f"NOT CURRENT - newest data "
                f"{api.ns_to_prague(newest_ns).strftime('%d.%m. %H:%M')}, "
                f"{fmt_duration(lag_s)} before the end of the window")
        # No emoji: the bundled font has no glyph for one and it would render
        # as an empty box.
        note_txt = ax.text(0.99, 0.02, note, transform=ax.transAxes,
                           ha="right", va="bottom", fontsize=8,
                           color=ALARM_COLOR,
                           bbox=dict(boxstyle="round,pad=0.3",
                                     facecolor=CHART_PAPER,
                                     edgecolor=ALARM_COLOR, alpha=0.85))
        if out_info is not None:
            out_info["note"] = note
    banner = (out_info or {}).get("banner", "")
    if banner:
        banner_txt = ax.text(0.01, 0.98, banner, transform=ax.transAxes,
                             ha="left", va="top", fontsize=8,
                             color=ALARM_COLOR,
                             bbox=dict(boxstyle="round,pad=0.3",
                                       facecolor=CHART_PAPER,
                                       edgecolor=ALARM_COLOR, alpha=0.85))
    # The legend goes in last, and only into the strip the red notes have left
    # free. matplotlib's own "best" placement looks at the curves alone, so on
    # a chart whose readings sit in one corner it lands squarely on top of the
    # "NOT CURRENT" line.
    if not single:
        lo, hi = 0.0, 1.0
        band = _text_band_frac(ax, note_txt)
        if band:
            lo = max(lo, min(0.5, band[1] + 0.02))
        band = _text_band_frac(ax, banner_txt)
        if band:
            hi = min(hi, max(0.5, band[0] - 0.02))
        leg = ax.legend(loc="best", fontsize=8, facecolor=CHART_PAPER,
                        edgecolor=CHART_EDGE,
                        bbox_to_anchor=(0.0, lo, 1.0, hi - lo),
                        bbox_transform=ax.transAxes)
        for t in leg.get_texts():
            t.set_color(CHART_INK)
    if out_info is not None:
        out_info["newest_ns"] = newest_ns
        out_info["stale_s"] = lag_s
    ax.xaxis_date(api.TZ_PRAGUE)
    # Horizontal labels, the same rule as the live graph in the window
    # (_TimeTickFormatter): fewer ticks rather than tilted ones.
    loc = mdates.AutoDateLocator(tz=api.TZ_PRAGUE, minticks=6, maxticks=10)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(_TimeTickFormatter())
    for lbl in ax.get_xticklabels():
        lbl.set_rotation(0)
        lbl.set_ha("center")
    fig.tight_layout()

    buf = BytesIO()
    fig.canvas.print_png(buf)
    return buf.getvalue()


def render_pv_png(pv_name: str, display_name: str, hours: float,
                  thr: Thresholds, timeout: float,
                  vmin=None, vmax=None,
                  stale_after_s: float = 0.0,
                  dpi: int = 0, memory=None) -> bytes | None:
    """Fetch the last `hours` h from CPVA and render a value+threshold PNG.

    This window always ends now, so the plot is marked when its newest point is
    older than `stale_after_s` — an alert whose evidence stops an hour short of
    the present must show that on the picture.

    `memory` = (times_ns, values, units): the readings this program already
    holds for the whole window (see MonitorWidget._alert_memory). Then nothing
    is read from the archive — the 12 h read per alert was the slow part."""
    end = api.now_ns()
    start = end - int(hours * 3600 * 1e9)
    datas = None
    if memory is not None:
        t, v, units = memory
        t = np.asarray(t, dtype=np.int64)
        v = np.asarray(v, dtype=np.float64)
        keep = np.isfinite(v) & (t >= start) & (t <= end)
        if vmin is not None:
            keep &= v >= float(vmin)
        if vmax is not None:
            keep &= v <= float(vmax)
        if keep.any():
            d = chart_history.make_raw_series(
                pv_name, display_name, t[keep], v[keep], start, end,
                units=units or "")
            d.request.vmin, d.request.vmax = vmin, vmax
            datas = [d]
    return render_chart_png(
        [ChartSeries(pv_name, display_name, thr, vmin, vmax)],
        start, end, timeout, window_label=f"last {hours:g} h",
        stale_after_s=stale_after_s, dpi=dpi, datas=datas)


class _AxisRangeDialog(QDialog):
    """Small lo/hi prompt for the graph's axis right-click menu."""

    def __init__(self, parent, title: str, lo: float, hi: float):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        # "22,5" and "22.5" both mean 22.5 here (see _DecimalCommaMixin); the
        # box is as wide as its number, next to its label.
        self.lo = _FitDoubleBox()
        self.hi = _FitDoubleBox()
        for sb in (self.lo, self.hi):
            sb.setRange(-1e12, 1e12)
            sb.setDecimals(4)
        self.lo.setValue(lo)
        self.hi.setValue(hi)
        for label, sb in (("Min", self.lo), ("Max", self.hi)):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(sb)
            row.addStretch(1)
            form.addRow(label, row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self) -> tuple[float, float]:
        return self.lo.value(), self.hi.value()


_DT_FMT = "%Y-%m-%d %H:%M"

# Most graphs the "Graphs" window offers side by side; past this each one is
# too narrow to read on the monitor tab.
GRAPH_MAX = 8


class _GraphLayoutDialog(QDialog):
    """Graphs window: how many graphs, and which PV goes into which.

    Every change is drawn at once, so the operator sees the result while
    choosing; Close only closes. Shown with show(), never exec(): the graph
    beside it has to stay usable (zoom, hover) while the window is open.
    """

    def __init__(self, panel: "GraphPanel"):
        super().__init__(panel)
        self._panel = panel
        self.setWindowTitle("Graphs")
        self.setModal(False)
        self.setObjectName("graphsDlg")
        self.setStyleSheet(
            "QDialog#graphsDlg { background:#f3f3f3; color:#111; }"
            "QLabel { color:#111; }")
        lay = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("Number of graphs"))
        self.count = _FitSpinBox()
        self.count.setRange(1, GRAPH_MAX)
        self.count.setValue(panel._graph_count)
        self.count.valueChanged.connect(self._on_count)
        row.addWidget(self.count)
        row.addStretch(1)
        lay.addLayout(row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["PV", "Unit", "Graph"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setStyleSheet(
            "QTableWidget { background:#ffffff; color:#111; "
            "gridline-color:#d0d0d0; border:1px solid #b0b0b0; }"
            "QHeaderView::section { background:#dde3ea; color:#111; "
            "font-weight:700; padding:4px 6px; border:none; "
            "border-right:1px solid #b8c0ca; border-bottom:1px solid #b8c0ca; }"
            "QComboBox { background:#ffffff; color:#111; "
            "border:1px solid #9a9a9a; padding:1px 4px; }"
            "QComboBox QAbstractItemView { background:#ffffff; color:#111; "
            "selection-background-color:#1565C0; "
            "selection-color:#ffffff; }")
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setStretchLastSection(False)
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close = QPushButton("Close")
        close.setStyleSheet(_BTN_PLAIN)
        close.clicked.connect(self.close)
        btns.addWidget(close)
        lay.addLayout(btns)

        self._combos: dict = {}
        self.refill()

    def refill(self):
        """One row per PV switched on for the graph (Show column)."""
        p = self._panel
        pvs = [pv for pv in p._win.pvs if pv.show_in_graph]
        self.table.setRowCount(len(pvs))
        self._combos = {}
        n = p._graph_count
        for r, pv in enumerate(pvs):
            name = QTableWidgetItem(pv.display_name or pv.name)
            name.setToolTip(pv.name)
            self.table.setItem(r, 0, name)
            self.table.setItem(r, 1, QTableWidgetItem(p._pv_units(pv)))
            cb = _NoWheelComboBox()
            for i in range(1, n + 1):
                cb.addItem(str(i), i)
            cb.setCurrentIndex(p._slot_of(pv.name) - 1)
            cb.currentIndexChanged.connect(
                lambda _i, nm=pv.name, c=cb: p._set_pv_slot(
                    nm, int(c.currentData() or 1)))
            self.table.setCellWidget(r, 2, cb)
            self._combos[pv.name] = cb
        self.table.resizeColumnsToContents()
        # Wide enough for the whole table without a sideways scroll bar.
        w = sum(self.table.columnWidth(c) for c in range(3)) + 40
        self.table.setMinimumWidth(min(max(w, 260), 900))

    def _on_count(self, n: int):
        self._panel._set_graph_count(int(n))
        self.refill()


def _import_daypicker():
    """Load the house calendar (daypicker.py beside this file): the same
    day-and-time picker as Image Tools and CSS Logger.

    The master is `Image Tools/daypicker.py`; this folder keeps a byte-identical
    copy because the builder only bundles .py files from the program's own
    folder. `CSS Logger/testing/test_daypicker_sync.py` fails while the copies
    differ — copy the master over, never patch the copy.

    Loaded by path, not by `import daypicker`: the same module name lives in
    several program folders and the builder's module-home check refuses a
    plain import. build_config.json lists it in hidden_imports, so a built exe
    has it compiled in; beside the exe is the last place looked.
    """
    import importlib
    import importlib.util as _ilu
    import sys
    mod = sys.modules.get("daypicker")
    if mod is not None:
        return mod
    if getattr(sys, "frozen", False):
        try:
            return importlib.import_module("daypicker")   # compiled into the exe
        except ImportError:
            pass
    tried: list = []
    for _d in (os.path.dirname(os.path.abspath(__file__)),
               getattr(sys, "_MEIPASS", ""),
               os.path.dirname(os.path.abspath(sys.executable))):
        if not _d:
            continue
        p = os.path.join(_d, "daypicker.py")
        if p in tried:
            continue
        tried.append(p)
        if not os.path.isfile(p):
            continue
        spec = _ilu.spec_from_file_location("daypicker", p)
        mod = _ilu.module_from_spec(spec)
        sys.modules["daypicker"] = mod     # register BEFORE exec
        try:
            spec.loader.exec_module(mod)
        except Exception:
            sys.modules.pop("daypicker", None)
            raise
        return mod
    return importlib.import_module("daypicker")


def _picker_init(dp, lo_dt: datetime, hi_dt: datetime) -> dict:
    """The calendar's opening state for the window the graph shows now: one
    day with its From/To, or one row per day when the window crosses
    midnight (the first day from its start, the last up to its end)."""
    lo_dt = lo_dt.astimezone(api.TZ_PRAGUE)
    hi_dt = hi_dt.astimezone(api.TZ_PRAGUE)
    last_day = hi_dt.date()
    if (hi_dt.hour, hi_dt.minute) == (0, 0) and last_day > lo_dt.date():
        last_day = (hi_dt - timedelta(minutes=1)).date()
        hi_hm = (23, 59)
    else:
        hi_hm = (hi_dt.hour, hi_dt.minute)
    if last_day == lo_dt.date():
        if (lo_dt.hour, lo_dt.minute) >= hi_hm:
            return {"init_date": last_day}
        return {"init_date": last_day,
                "hour_from_init": lo_dt.hour, "min_from_init": lo_dt.minute,
                "hour_to_init": hi_hm[0], "min_to_init": hi_hm[1]}
    n_days = (last_day - lo_dt.date()).days + 1
    if n_days > 14:
        return {"init_date": last_day}
    segs = []
    for i in range(n_days):
        d = lo_dt.date() + timedelta(days=i)
        hf, mf = (lo_dt.hour, lo_dt.minute) if i == 0 else (0, 0)
        ht, mt = hi_hm if d == last_day else (23, 59)
        if (hf, mf) < (ht, mt):
            segs.append(dp.PickSeg(d, hf, mf, ht, mt))
    if not segs:
        return {"init_date": last_day}
    return {"init_date": segs[-1].date, "init_segments": segs}


class _AxisDateRangeDialog(QDialog):
    """Lo/hi prompt for the X (time) axis, in human-readable local time."""

    def __init__(self, parent, lo_dt: datetime, hi_dt: datetime):
        super().__init__(parent)
        self.setWindowTitle("X range (Europe/Prague)")
        form = QFormLayout(self)
        self.lo = QLineEdit(lo_dt.strftime(_DT_FMT))
        self.hi = QLineEdit(hi_dt.strftime(_DT_FMT))
        form.addRow("From", self.lo)
        form.addRow("To", self.hi)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self) -> tuple[datetime, datetime]:
        return (datetime.strptime(self.lo.text().strip(), _DT_FMT),
                datetime.strptime(self.hi.text().strip(), _DT_FMT))


class _GraphPVList(QListWidget):
    """Scrollable list of the curves the graph is drawing, shown beside it.

    Stands in for the in-plot legend, which matplotlib re-places on every
    redraw. Emits `hovered` with the row's PV name so the graph can highlight
    that curve, and with None over blank space or once the mouse leaves.
    """

    hovered = Signal(object)

    _STYLE = """
    QListWidget {
        background: #ffffff;
        color: #222222;
        border: 1px solid #cccccc;
        font-size: 11px;
    }
    QListWidget::item { padding: 2px 3px; }
    QListWidget::item:hover { background: #d8e8ff; color: #111111; }
    """

    def __init__(self):
        super().__init__()
        self.setStyleSheet(self._STYLE)
        self.setMouseTracking(True)      # required for hover tracking
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        # A name is never cut: the list widens to the longest name (fit_names),
        # and only past FIT_MAX_W does it scroll sideways.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setTextElideMode(Qt.ElideNone)
        self.setMinimumWidth(110)

    FIT_MAX_W = 380

    def fit_names(self) -> None:
        """Widen the list so the longest name shows whole (up to FIT_MAX_W)."""
        self.ensurePolished()     # the style sheet's font size, not the default
        fm = self.fontMetrics()
        widest = 0
        for i in range(self.count()):
            widest = max(widest, fm.horizontalAdvance(self.item(i).text()))
        icon_w = self.iconSize().width() if self.count() else 0
        need = widest + icon_w + 6 + 6 + 2 * self.frameWidth() + \
            self.verticalScrollBar().sizeHint().width() + 4
        self.setMinimumWidth(max(110, min(self.FIT_MAX_W, need)))

    def _pv_at(self, ev):
        pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
        it = self.itemAt(pos)
        return it.data(Qt.UserRole) if it is not None else None

    def mouseMoveEvent(self, ev):
        super().mouseMoveEvent(ev)
        self.hovered.emit(self._pv_at(ev))

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        self.hovered.emit(None)


class GraphPanel(QWidget):
    def __init__(self, win: "MonitorWidget"):
        super().__init__()
        self._win = win
        self._yaxis: Optional[tuple] = None   # (lo, hi) fixed Y range, or None=auto
        # (xlim, ylim) pinned by a toolbar zoom/pan. While set, the periodic
        # redraws keep this view instead of snapping back to the rolling window.
        self._user_view: Optional[tuple] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)

        top = QHBoxLayout()
        top.addWidget(QLabel("Show:"))
        self.combo = _NoWheelComboBox()
        self.combo.setToolTip(
            "Choose what the graph below plots: 'All PVs' overlays every PV "
            "(no threshold lines), or pick a single PV to see it alone with its "
            "Warning/Alarm threshold lines drawn in.")
        self.combo.currentIndexChanged.connect(self._on_combo_changed)
        top.addWidget(self.combo, 1)
        self.btn_reset_zoom = QPushButton("⤺ Reset zoom")
        self.btn_reset_zoom.setStyleSheet(SECONDARY_STYLE)
        self.btn_reset_zoom.setToolTip(
            "Drop the current zoom/pan and return to the live rolling window "
            "(same as the toolbar's Home button). The ◀ toolbar arrow steps "
            "back one zoom at a time.")
        self.btn_reset_zoom.clicked.connect(self.reset_zoom)
        top.addWidget(self.btn_reset_zoom)
        self.btn_refresh = QPushButton("⟳ Refresh")
        self.btn_refresh.setStyleSheet(_BTN_PRIMARY)
        self.btn_refresh.setToolTip(
            "Reload the PV list into the selector and redraw the graph from "
            "scratch with autoscaled axes (clears any fixed Y range and zoom).")
        self.btn_refresh.clicked.connect(self.reset_view)
        top.addWidget(self.btn_refresh)
        lay.addLayout(top)

        # Banner over the graph, hidden while all is well. A curve that simply
        # stops looks exactly like a steady reading, so when this program stops
        # reading, the graph has to say so in words. A plain label rather than
        # text drawn into the figure: it survives every redraw and cannot upset
        # the blitted crosshair.
        self.lbl_stale = QLabel("")
        self.lbl_stale.setWordWrap(True)
        self.lbl_stale.setStyleSheet(
            f"QLabel {{ color: white; background: {ALARM_COLOR}; "
            f"padding: 4px 8px; border-radius: 3px; font-weight: bold; }}")
        self.lbl_stale.hide()
        lay.addWidget(self.lbl_stale)
        # Same place, calmer colours: older data being read for an X range
        # that reaches back past what the graph holds.
        self.lbl_loading = QLabel("")
        self.lbl_loading.setWordWrap(True)
        self.lbl_loading.setStyleSheet(
            "QLabel { color: #0B3D91; background: #DCEBFF; "
            "padding: 4px 8px; border-radius: 3px; font-weight: bold; }")
        self.lbl_loading.hide()
        lay.addWidget(self.lbl_loading)

        self.fig = Figure(figsize=(6, 3), dpi=96)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvas(self.fig)
        self.toolbar = _LightNavToolbar(
            self.canvas, self,
            on_user_view=self._capture_user_view, on_home=self.reset_zoom)
        lay.addWidget(self.toolbar)

        # The plotted-PV list sits left of the plot, in a splitter so long names
        # can be given more room; all the stretch stays with the canvas.
        st = getattr(self._win, "settings", None) or {}
        self._pv_panel_on = bool(st.get("graph_pv_panel", True))
        self.pv_list = _GraphPVList()
        self.pv_list.setToolTip(
            "The PVs currently drawn in the graph, with each one's line colour. "
            "Hover a name to highlight its curve and fade the rest. Right-click "
            "the graph to hide this list and use an in-plot legend instead.")
        self.pv_list.hovered.connect(self._on_pv_hover)
        self.pv_list.setVisible(self._pv_panel_on)
        self._hover_pv = None     # PV name whose curve is highlighted, or None
        self._hover_pending = False   # a highlight repaint is already queued
        self._curve_rows = []     # [(pv_name, display_name, colour, Line2D), …]
        # Same order as _curve_rows: each curve's light lowest…highest band and
        # its two thin edge lines — (band, lo_line, hi_line).
        self._curve_bands: list = []
        self._panel_sig = None   # last list contents, so a redraw that changed
                                  # nothing doesn't rebuild (and drop) the rows
        # Shape of the picture the last full redraw drew (curves, units, axes,
        # placement). refresh_data() compares it: unchanged means the existing
        # lines only need their new samples pushed in, which skips rebuilding
        # axes, legend, side list and layout on every poll.
        self._plot_sig = None
        # Set when new samples arrived while the graph was on a hidden tab, so
        # nothing is drawn until it is actually on screen again.
        self._pending_data = False
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.pv_list)
        split.addWidget(self.canvas)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([170, 830])
        lay.addWidget(split, 1)

        # Crosshair cursor: artists are recreated on every redraw (ax.clear()
        # drops them); animated=True keeps them out of the blit background so
        # moving the mouse never re-renders the whole figure.
        self._cross: list = []
        self._extra_axes: list = []   # twin y-axes, one per extra unit
        # Per-plotted-series snap cache for the cursor value box, rebuilt every
        # redraw: [(times_num_np, values_np, color, display_name), ...].
        self._snap_series: list = []
        # Same order as _snap_series: (lowest, highest) arrays per point, so
        # the value box can give the range behind the average.
        self._snap_range: list = []
        # Reduced curve per PV, keyed on the history's version counter:
        # {pv_name: (version, x_datenums, mean, lo, hi)}. redraw() runs for reasons
        # that have nothing to do with the data — a grid toggle, a resize, the
        # legend moving — and refresh_data() falls back to it whenever the
        # picture's shape changed, which asks for every curve again in the
        # same pass. Deliberately NOT cleared by redraw(): that is the case it
        # is for. A new reading bumps the version and the entry is ignored.
        self._series_cache: dict = {}
        self._snap_ax: list = []      # axis each _snap_series row is drawn on
        self._units = ""
        self._blit_bg = None
        self._mouse_ev = None
        self._mouse_pending = False
        # Fixed Y range per axis other than the first graph's left one, keyed
        # by the axis's unit (see _unit_key). Keyed by unit, not by position:
        # the axes are rebuilt and reordered whenever the units on screen or
        # the graph split change, and a range must stay with its unit.
        # self._yaxis (above) covers the first graph's left axis.
        self._extra_yaxis: dict[str, tuple] = {}
        # The graphs drawn side by side, rebuilt by redraw(): one dict per
        # graph — its left axis, its right-hand twin axes, its unit keys.
        self._graphs: list = [{"ax": self.ax, "extra": [], "units": []}]
        self._axis_unit: dict = {}      # every drawn axis → its unit key
        self._unit_labels: dict = {}    # unit key → axis caption, screen order
        self._snap_gi: list = []        # graph index of each _snap_series row
        self._vlines: list = []         # vertical crosshair line, one per graph
        self._hlines: list = []         # horizontal crosshair line, one per graph
        self._val_anns: list = []       # value box per _snap_series row
        self._x_anns: list = []         # time box under each graph's X axis
        self._y_anns: list = []         # per graph: [(axis, box, spine offset)]
        self._legends: list = []        # in-plot legends drawn now
        self._drag_legend = None        # the legend a left-press landed on
        # Legend placement (right-click menu / drag), remembered across runs.
        s = getattr(self._win, "settings", None) or {}
        # Graphs side by side and grid lines per unit (right-click menu).
        mode = str(s.get("graph_split") or "units")
        self._split = mode == "units"
        # Custom graphs: the operator's own count, each PV in a chosen graph.
        self._custom = mode == "custom"
        try:
            self._graph_count = min(GRAPH_MAX,
                                    max(1, int(s.get("graph_count") or 2)))
        except (TypeError, ValueError):
            self._graph_count = 2
        self._pv_slot: dict = {}
        for k, v in dict(s.get("graph_pv_slot") or {}).items():
            try:
                self._pv_slot[str(k)] = max(1, int(v))
            except (TypeError, ValueError):
                pass
        self._graphs_dlg = None       # the open "Graphs" window, if any
        self._unit_slot: dict = {}
        for k, v in dict(s.get("graph_unit_slot") or {}).items():
            try:
                self._unit_slot[str(k)] = max(1, int(v))
            except (TypeError, ValueError):
                pass
        self._grid_units: dict = {str(k): bool(v) for k, v in
                                  dict(s.get("graph_grid_units") or {}).items()}
        self._legend_loc = str(s.get("graph_legend_loc") or "best")
        anchor = s.get("graph_legend_anchor")
        self._legend_anchor = (float(anchor[0]), float(anchor[1])) \
            if isinstance(anchor, (list, tuple)) and len(anchor) == 2 else None
        self._legend = None       # rebuilt by every redraw()
        self._legend_drag = False  # a left-press landed on the legend
        self._legend_press_at = None   # legend corner (px) when that press began
        self.canvas.mpl_connect("draw_event", self._on_draw)
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("figure_leave_event", self._on_leave)
        self.canvas.mpl_connect("button_press_event", self._on_canvas_click)
        self.canvas.mpl_connect("button_release_event", self._on_canvas_release)

    def _on_combo_changed(self, *_):
        # New selection = different data/scale; a zoom pinned on the previous
        # selection would show a nonsense viewport, so drop it.
        self._user_view = None
        self._hover_pv = None      # the previous view's highlight is meaningless
        self.redraw()

    def _capture_user_view(self):
        """Pin the current axes view (called after a toolbar zoom/pan) so
        periodic redraws stop snapping back to the rolling window. A zoom
        also moves the right-hand axes, so their Y ranges are pinned too —
        otherwise the next poll autoscaled them back under a zoomed left axis."""
        self._user_view = (self.ax.get_xlim(), self.ax.get_ylim(),
                           {k: a.get_ylim()
                            for a, k in self._axis_unit.items()
                            if a is not self.ax})
        self._load_view_data()

    def reset_zoom(self):
        """Unpin the user's zoom/pan and return to the live rolling window."""
        self._user_view = None
        self.toolbar.update()      # flush the toolbar's back/forward history
        self.redraw()

    def reset_view(self):
        """Reload the PV list, drop any fixed Y range and redraw autoscaled."""
        self._yaxis = None
        self._extra_yaxis.clear()
        self._user_view = None
        self.toolbar.update()
        self.refresh_combo()
        self.redraw()

    def set_yaxis(self, lo, hi):
        """Fix the Y range (lo, hi), or pass (None, None) to restore autoscale."""
        self._yaxis = None if lo is None or hi is None else (float(lo), float(hi))
        self._user_view = None    # an explicit Y command overrides a pinned zoom
        self.redraw()

    # --- right-click axis settings menu -----------------------------------

    def _axis_at(self, event):
        """Return ('x', ax) or ('y', ax) for the axis under a click, else None.

        Hit-tests against each axis's rendered tick-label bbox rather than
        guessing pixel offsets, so it works no matter how many twin (unit)
        axes are stacked on the right.
        """
        renderer = self.canvas.get_renderer()
        if renderer is None or event.x is None or event.y is None:
            return None
        for g in self._graphs:
            xb = g["ax"].xaxis.get_tightbbox(renderer)
            if xb is not None and xb.contains(event.x, event.y):
                return ("x", g["ax"])
        for a in self._all_axes():
            yb = a.yaxis.get_tightbbox(renderer)
            if yb is not None and yb.contains(event.x, event.y):
                return ("y", a)
        return None

    def _on_canvas_click(self, event):
        if event.button == 1:
            # Remember a press that landed on the legend, plus where the legend
            # sat, so the matching release can tell a drag from a plain click.
            self._drag_legend = self._hit_legend(event)
            self._legend_drag = self._drag_legend is not None
            self._legend_press_at = self._legend_corner(self._drag_legend) \
                if self._legend_drag else None
            return
        if event.button != 3:   # right-click only
            return
        gui_ev = event.guiEvent
        pos = gui_ev.position().toPoint() if hasattr(gui_ev, "position") \
            else gui_ev.pos()
        global_pos = self.canvas.mapToGlobal(pos)
        hit = self._axis_at(event)
        if hit is None:
            # Right-click inside the plot itself: view options only (there is no
            # axis to configure). Skipped while a toolbar tool is armed, where
            # matplotlib already uses the right button (zoom out / pan).
            mode = str(getattr(self.toolbar, "mode", "") or "")
            if event.inaxes is not None and not mode:
                self._show_plot_menu(global_pos)
            return
        kind, ax = hit
        self._show_axis_menu(kind, ax, global_pos)

    def _show_axis_menu(self, kind: str, ax, global_pos):
        menu = QMenu(self)
        if kind == "x":
            menu.addAction("Set time window", lambda: self._prompt_xrange(ax))
            menu.addAction("Reset X to rolling window", self.reset_zoom)
        else:
            # The actions carry which axis, not the axis object: a poll that
            # lands while the menu is open redraws the graph and replaces every
            # right-hand axis, and the old object then matches nothing.
            key = self._axis_key(ax)
            menu.addAction("Set Y range", lambda: self._prompt_yrange(key))
            menu.addAction("Autoscale this Y axis",
                            lambda: self._clear_yrange(key))
            unit = self._axis_unit.get(ax)
            if unit is not None:
                grid = menu.addAction("Grid lines for this axis")
                grid.setCheckable(True)
                grid.setChecked(self._grid_wanted(ax))
                grid.toggled.connect(
                    lambda on, u=unit: self._set_grid_unit(u, on))
        menu.addSeparator()
        self._add_view_actions(menu)
        menu.exec(global_pos)

    def _show_plot_menu(self, global_pos):
        menu = QMenu(self)
        self._add_view_actions(menu)
        menu.exec(global_pos)

    def _add_view_actions(self, menu: QMenu):
        """PV list + grid + legend items, shared by the axis and plot menus."""
        panel = menu.addAction("PV list beside graph")
        panel.setCheckable(True)
        panel.setChecked(self._pv_panel_on)
        panel.toggled.connect(self._set_pv_panel)
        self._add_legend_menu(menu)
        self._add_graphs_menu(menu)
        self._add_grid_menu(menu)
        menu.addSeparator()
        # Launch only fetches the visible window from the archiver (a wider
        # span costs one request per hour per PV). This is the on-request way
        # to reach further back without changing the window.
        older = menu.addAction("Load older data from archive")
        older.setToolTip("Fetch the full kept history from the archiver so the "
                         "graph can be zoomed or panned further back.")
        older.triggered.connect(lambda: self._win.extend_backfill())
        menu.addSeparator()
        menu.addAction("Copy graph image", self.copy_image)
        menu.addAction("Save graph as PNG", self.save_png)
        menu.addAction("Save shown data as CSV", self.save_csv)

    # --- copy / save ------------------------------------------------------

    def _graph_png(self) -> bytes:
        """The graph exactly as it is on screen, without the crosshair."""
        for a in self._cross:
            try:
                a.set_visible(False)
            except Exception:  # noqa: BLE001
                pass
        buf = BytesIO()
        try:
            self.fig.savefig(buf, format="png", dpi=self.fig.dpi * 2,
                             facecolor=self.fig.get_facecolor())
        finally:
            self.canvas.draw_idle()
        return buf.getvalue()

    def copy_image(self):
        pm = QPixmap()
        pm.loadFromData(self._graph_png(), "PNG")
        QApplication.clipboard().setPixmap(pm)
        self._win._log("Graph image copied to the clipboard.")

    def _save_path(self, caption: str, ext: str, filt: str) -> str:
        stamp = datetime.now(api.TZ_PRAGUE).strftime("%Y%m%d_%H%M")
        start = str(Path.home() / "Desktop" / f"Diagnostic_graph_{stamp}.{ext}")
        path, _ = QFileDialog.getSaveFileName(self, caption, start, filt)
        return path

    def save_png(self):
        path = self._save_path("Save graph as PNG", "png", "PNG image (*.png)")
        if not path:
            return
        try:
            Path(path).write_bytes(self._graph_png())
        except OSError as e:
            QMessageBox.warning(self, "Not saved", f"Could not write {path}:\n{e}")
            return
        self._win._log(f"Graph saved to {path}")

    def csv_text(self) -> str:
        """The curves the graph shows, inside the shown time window, as
        CSV: one block of rows per curve (time, PV, value). The values are
        the ones drawn — over a long window that is the drawn average."""
        lo, hi = self.ax.get_xlim()
        lines = ["time;pv;value"]
        for xs, ys, _colour, label in (getattr(self, "_snap_series", None)
                                       or []):
            xs = np.asarray(xs, dtype=np.float64)
            ys = np.asarray(ys, dtype=np.float64)
            keep = (xs >= lo) & (xs <= hi) & np.isfinite(ys)
            for x, y in zip(xs[keep], ys[keep]):
                t = mdates.num2date(float(x), tz=api.TZ_PRAGUE)
                lines.append(f"{t:%Y-%m-%d %H:%M:%S};{label};{float(y):.10g}")
        return "\r\n".join(lines) + "\r\n"

    def save_csv(self):
        path = self._save_path("Save shown data as CSV", "csv",
                               "CSV file (*.csv)")
        if not path:
            return
        try:
            Path(path).write_text(self.csv_text(), encoding="utf-8-sig")
        except OSError as e:
            QMessageBox.warning(self, "Not saved", f"Could not write {path}:\n{e}")
            return
        self._win._log(f"Graph data saved to {path}")

    # --- graphs side by side ---------------------------------------------

    def _all_axes(self) -> list:
        """Every drawn axis: each graph's left axis, then its twins."""
        out = []
        for g in self._graphs:
            out.append(g["ax"])
            out.extend(g["extra"])
        return out

    def _unit_groups(self, units_order: list) -> list:
        """Split the units on screen into graphs: a list of unit-key lists,
        left graph first. "All in one graph" (or a single unit) keeps them
        together. Otherwise each unit goes to the graph number chosen for it;
        a unit never assigned gets the number of its own place in the axis
        order, i.e. a graph of its own. Empty numbers simply close up."""
        if not self._split or len(units_order) <= 1:
            return [list(units_order)]
        slots: dict = {}
        for i, k in enumerate(units_order):
            slots.setdefault(self._unit_slot.get(k, i + 1), []).append(k)
        return [slots[n] for n in sorted(slots)]

    def _ensure_graphs(self, n: int) -> list:
        """Have the figure hold n graphs side by side; returns their left axes.

        The axes are kept (and cleared) while the count stays the same, as the
        single plot always was; only a different count builds new ones.
        """
        for a in self._extra_axes:
            a.remove()
        self._extra_axes = []
        cur = [g["ax"] for g in self._graphs]
        if len(cur) == n and all(a.figure is self.fig and a in self.fig.axes
                                 for a in cur):
            for a in cur:
                a.clear()
            return cur
        self.fig.clear()
        # One row, shared time axis: a zoom or pan in one graph moves them all.
        axs = list(self.fig.subplots(1, n, sharex=True, squeeze=False)[0])
        self._legends = []
        self._legend = None
        try:
            self.toolbar.update()   # its back/forward history held the old axes
        except Exception:
            pass
        return axs

    def _add_graphs_menu(self, menu: QMenu):
        sub = QMenu("Graphs", menu)
        menu.addMenu(sub)
        one = sub.addAction("All in one graph")
        one.setCheckable(True)
        one.setChecked(not self._split and not self._custom)
        one.triggered.connect(lambda: self._set_split(False))
        sep = sub.addAction("One graph per unit")
        sep.setCheckable(True)
        sep.setChecked(self._split and not self._custom)
        sep.triggered.connect(lambda: self._set_split(True))
        own = sub.addAction("Choose graphs and PVs")
        own.setCheckable(True)
        own.setChecked(self._custom)
        own.setToolTip("Set the number of graphs and put each PV into the "
                       "graph you want.")
        own.triggered.connect(self.open_graphs_window)
        sub.setToolTipsVisible(True)
        if self.combo.currentData() is not None:
            # A single PV has one unit: there is nothing to split.
            sub.setEnabled(False)
            sub.setTitle("Graphs (only with All PVs)")
            return
        units = list(self._unit_labels)
        if self._custom or not self._split or len(units) <= 1:
            return
        sub.addSeparator()
        # Which graph each unit goes to, numbered from the left.
        order = {k: gi + 1 for gi, g in enumerate(self._graphs)
                 for k in g["units"]}
        for k in units:
            row = QMenu(f"{self._unit_labels[k]} in", sub)
            sub.addMenu(row)
            for n in range(1, len(units) + 1):
                act = row.addAction(f"Graph {n}")
                act.setCheckable(True)
                act.setChecked(order.get(k) == n)
                act.triggered.connect(
                    lambda _c=False, u=k, n=n: self._set_unit_slot(u, n))

    def _set_split(self, on: bool):
        self._custom = False
        self._split = bool(on)
        self._persist_legend()
        self.redraw()

    # --- custom graphs: own count, each PV in a chosen graph ----------------

    def _slot_of(self, pv_name: str) -> int:
        """The graph (1-based) a PV is drawn in under custom graphs."""
        return min(self._graph_count, max(1, self._pv_slot.get(pv_name, 1)))

    def _seed_custom(self):
        """First switch to custom graphs: start from the picture on screen,
        so nothing jumps — each PV keeps the graph it is drawn in now."""
        if self._pv_slot:
            return
        gi_of_unit = {k: gi for gi, g in enumerate(self._graphs)
                      for k in g["units"]}
        for pv in self._win.pvs:
            gi = gi_of_unit.get(self._unit_key(self._pv_units(pv)))
            if gi is not None:
                self._pv_slot[pv.name] = gi + 1
        if self._pv_slot:
            self._graph_count = min(GRAPH_MAX, max(1, len(self._graphs)))

    def _set_custom(self):
        if not self._custom:
            self._seed_custom()
        self._custom = True
        self._persist_legend()
        self.redraw()

    def _set_graph_count(self, n: int):
        self._graph_count = min(GRAPH_MAX, max(1, int(n)))
        self._custom = True
        self._persist_legend()
        self.redraw()

    def _set_pv_slot(self, pv_name: str, n: int):
        self._pv_slot[str(pv_name)] = max(1, int(n))
        self._custom = True
        self._persist_legend()
        self.redraw()

    def open_graphs_window(self):
        """Switch to custom graphs and show the Graphs window (one only)."""
        self._set_custom()
        dlg = self._graphs_dlg
        if dlg is None:
            dlg = self._graphs_dlg = _GraphLayoutDialog(self)
            dlg.finished.connect(lambda _r: setattr(self, "_graphs_dlg", None))
            dlg.setAttribute(Qt.WA_DeleteOnClose)
        else:
            dlg.refill()
        dlg.show()

    def _set_unit_slot(self, unit: str, n: int):
        """Put a unit into graph n (numbered from the left as drawn now)."""
        # Store every unit's place as drawn now, then move this one: a unit
        # that was only on its default place must not jump when another unit
        # is given a number.
        for gi, g in enumerate(self._graphs):
            for k in g["units"]:
                self._unit_slot[k] = gi + 1
        self._unit_slot[unit] = int(n)
        self._persist_legend()
        self.redraw()

    # --- grid lines per unit ----------------------------------------------

    def _grid_wanted(self, ax) -> bool:
        """Grid lines on this axis? The unit's own switch, or — never
        touched — on for a graph's left axis, off for a right-hand one."""
        v = self._grid_units.get(self._axis_unit.get(ax))
        if v is None:
            return any(ax is g["ax"] for g in self._graphs)
        return bool(v)

    def _add_grid_menu(self, menu: QMenu):
        sub = QMenu("Grid lines", menu)
        menu.addMenu(sub)
        rows = [(a, k) for a in self._all_axes()
                if (k := self._axis_unit.get(a)) is not None]
        if not rows:
            sub.setEnabled(False)
            return
        for a, k in rows:
            act = sub.addAction(self._unit_labels.get(k)
                                or self._axis_label(k))
            act.setCheckable(True)
            act.setChecked(self._grid_wanted(a))
            act.toggled.connect(lambda on, u=k: self._set_grid_unit(u, on))

    def _apply_grid(self):
        # grid(False, alpha=…) switches the grid ON (matplotlib treats line
        # properties as a request for a grid), so "off" must carry none.
        for a in self._all_axes():
            left = any(a is g["ax"] for g in self._graphs)
            if not self._grid_wanted(a):
                a.grid(False)
            elif left:
                a.grid(True, alpha=0.3)
            else:
                # A right-hand axis draws only its own horizontal lines, dotted
                # so they are told apart from the left axis's solid ones; the
                # time lines belong to the left axis.
                a.grid(True, axis="y", alpha=0.45, linestyle=":")

    def _set_grid_unit(self, unit: str, on: bool):
        """Grid lines change nothing else, so they are switched on the drawn
        figure instead of rebuilding it."""
        self._grid_units[unit] = bool(on)
        self._persist_legend()
        if self._plot_sig is None:
            self.redraw()
            return
        self._apply_grid()
        self._plot_sig = self._layout_sig()
        self._blit_bg = None
        self.canvas.draw_idle()

    # --- legend placement -------------------------------------------------

    # Menu label → placement. "best" is matplotlib's own emptiest-corner
    # search, "outside" parks the legend beside the plot (never over data),
    # "off" hides it; "custom" is not offered here — it comes from a drag.
    _LEGEND_CHOICES = (
        ("Auto (avoid data)", "best"),
        ("Upper left", "upper left"),
        ("Upper right", "upper right"),
        ("Lower left", "lower left"),
        ("Lower right", "lower right"),
        ("Center right", "center right"),
        ("Outside, right of plot", "outside"),
        ("Hidden", "off"),
    )

    def _add_legend_menu(self, menu: QMenu):
        # Parented to `menu` (rather than menu.addMenu("Legend")) so the submenu
        # is owned on the C++ side and can't be garbage-collected before exec().
        sub = QMenu("Legend", menu)
        menu.addMenu(sub)
        sub.setToolTipsVisible(True)
        for label, loc in self._LEGEND_CHOICES:
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._legend_loc == loc)
            act.triggered.connect(lambda _c=False, l=loc: self._set_legend_loc(l))
        sub.addSeparator()
        dragged = sub.addAction("Dragged position")
        dragged.setCheckable(True)
        dragged.setChecked(self._legend_loc == "custom")
        dragged.setEnabled(self._legend_anchor is not None)
        dragged.setToolTip("Drag the legend with the left mouse button to set this.")
        dragged.triggered.connect(lambda: self._set_legend_loc("custom"))

    def _set_legend_loc(self, loc: str):
        self._legend_loc = loc
        # Asking for a legend inside the plot means asking for it instead of the
        # side list; "Hidden" only means no legend, so it leaves the list alone.
        if loc != "off":
            self._pv_panel_on = False
            self.pv_list.setVisible(False)
        self._persist_legend()
        self.redraw()

    # --- PV list beside the plot ------------------------------------------

    def _set_pv_panel(self, on: bool):
        self._pv_panel_on = bool(on)
        self.pv_list.setVisible(self._pv_panel_on)
        if not self._pv_panel_on:
            self._hover_pv = None      # nothing left to un-highlight from
        self._persist_legend()
        self.redraw()

    def _on_pv_hover(self, pv_name):
        if pv_name == self._hover_pv:
            return                     # every mouse move fires; ignore repeats
        self._hover_pv = pv_name
        # Repaint once, shortly after the pointer settles: dragging it down the
        # list crosses every row, and one full canvas redraw per row is what
        # made the highlight feel sticky.
        if not self._hover_pending:
            self._hover_pending = True
            QTimer.singleShot(40, self._apply_hover)

    def _apply_hover(self):
        self._hover_pending = False
        self._apply_highlight()

    def _pointer_on_list(self) -> bool:
        """Is the mouse really over the side list right now?

        Checked against the live cursor position rather than the last hover
        event: Qt does not always deliver a leave event (a redraw or a tooltip
        under the pointer can swallow it), and a hover state that outlives the
        pointer would keep every curve faded.
        """
        if not self.pv_list.isVisible():
            return False
        try:
            return self.pv_list.rect().contains(
                self.pv_list.mapFromGlobal(QCursor.pos()))
        except Exception:
            return True

    def _apply_highlight(self):
        """Fade every curve except the hovered one (all plain when none)."""
        if not self._curve_rows:
            return
        target = self._hover_pv
        # Only fade for a pointer that is still on the list and a PV that is
        # still drawn. Without this, a missed leave event or a PV that dropped
        # out of the plot leaves every curve faded — an apparently empty graph.
        if target is not None and (not self._pointer_on_list()
                                   or all(n != target
                                          for n, *_ in self._curve_rows)):
            target = self._hover_pv = None
        bands = getattr(self, "_curve_bands", [])
        for i, (name, _label, _color, line) in enumerate(self._curve_rows):
            hot = target is not None and name == target
            line.set_alpha(1.0 if target is None or hot else self._FADED_ALPHA)
            line.set_linewidth(self._CURVE_LW * (2.0 if hot else 1.0))
            line.set_zorder(8 if hot else 2)
            if i < len(bands) and bands[i] is not None:
                self._style_band(bands[i], faded=not (target is None or hot),
                                 hot=hot)
        # Curve properties changed, so the blitted crosshair background is stale.
        self._blit_bg = None
        self.canvas.draw_idle()

    @staticmethod
    def _swatch_icon(color, dashed: bool) -> QIcon:
        """A short line sample in the curve's colour and dash pattern."""
        pm = QPixmap(22, 12)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        pen = QPen(QColor(mcolors.to_hex(color)))
        pen.setWidth(3)
        if dashed:
            pen.setDashPattern([2.0, 1.5])
        p.setPen(pen)
        p.drawLine(1, 6, 21, 6)
        p.end()
        return QIcon(pm)

    def _sync_pv_list(self):
        """Refill the side list from the curves the redraw just drew."""
        if not self._pv_panel_on:
            return
        sig = [(n, lbl, mcolors.to_hex(c), str(ln.get_linestyle()))
               for n, lbl, c, ln in self._curve_rows]
        if sig == self._panel_sig:
            return    # same curves as before: leave the rows (and hover) alone
        self._panel_sig = sig
        self.pv_list.clear()
        if not self._curve_rows:
            empty = QListWidgetItem("No data to plot")
            empty.setFlags(Qt.NoItemFlags)
            self.pv_list.addItem(empty)
            return
        for name, label, color, line in self._curve_rows:
            dashed = str(line.get_linestyle()) not in ("-", "solid")
            it = QListWidgetItem(self._swatch_icon(color, dashed), label)
            it.setData(Qt.UserRole, name)
            it.setToolTip(f"{label}\n{name}")
            self.pv_list.addItem(it)
        self.pv_list.fit_names()

    def _persist_legend(self):
        s = getattr(self._win, "settings", None)
        if s is None:
            return
        s["graph_pv_panel"] = self._pv_panel_on
        s["graph_legend_loc"] = self._legend_loc
        s["graph_legend_anchor"] = list(self._legend_anchor) \
            if self._legend_anchor else []
        s["graph_split"] = "custom" if self._custom \
            else ("units" if self._split else "one")
        s["graph_count"] = int(self._graph_count)
        s["graph_pv_slot"] = dict(self._pv_slot)
        s["graph_unit_slot"] = dict(self._unit_slot)
        s["graph_grid_units"] = dict(self._grid_units)
        try:
            self._win.persist()
        except Exception as e:  # noqa: BLE001
            # A view preference is never worth an error dialog, but a save that
            # keeps failing must leave a trace somewhere.
            _write_log_file(f"graph layout could not be saved: "
                            f"{type(e).__name__}: {e}")

    def _draw_legends(self):
        """One in-plot legend per graph (its own curves), or one combined
        legend beside the plot for "outside". Sets self._legends/_legend."""
        self._legends = []
        groups = []
        for g in self._graphs:
            h, l = [], []
            for a in [g["ax"]] + g["extra"]:
                hh, ll = a.get_legend_handles_labels()
                h += hh
                l += ll
            # Hosted on the graph's topmost axis: a right-hand axis is drawn
            # after the left one, so a legend on the left axis would sit
            # under that axis's curves. All of them cover the same rectangle.
            groups.append((g["extra"][-1] if g["extra"] else g["ax"], h, l))
        if self._legend_loc == "outside" and len(groups) > 1:
            # There is room for one legend beside the plot, not one per graph.
            groups = [(groups[0][0], [x for _a, h, _l in groups for x in h],
                       [x for _a, _h, l in groups for x in l])]
        for ax, h, l in groups:
            leg = self._draw_legend(h, l, ax)
            if leg is not None:
                self._legends.append(leg)
        self._legend = self._legends[0] if self._legends else None

    def _draw_legend(self, handles, labels, ax=None):
        """Build one legend per the current placement; None if hidden."""
        ax = ax if ax is not None else self.ax
        if self._pv_panel_on:
            return None      # the side list is showing the same information
        if not handles or self._legend_loc == "off":
            return None
        # Solid white frame: where the legend does land on a trace, it hides it
        # cleanly instead of blending into unreadable mush.
        kw = dict(fontsize=8, framealpha=1.0, facecolor="white",
                  edgecolor="#999999")
        if self._legend_loc == "outside":
            # Anchored in figure coords, with room carved out below, so the
            # outward-shifted twin axes can't push it back over the data.
            leg = ax.legend(handles, labels, loc="upper right",
                            bbox_to_anchor=(0.995, 0.98),
                            bbox_transform=self.fig.transFigure, **kw)
        elif self._legend_loc == "custom" and self._legend_anchor:
            # borderaxespad=0 makes the anchor the drawn top-left corner exactly,
            # so storing a dragged position and redrawing it is loss-free (the
            # default pad would nudge the legend a little further on every drag).
            # With several graphs the same fraction is used in each of them.
            leg = ax.legend(handles, labels, loc="upper left",
                            bbox_to_anchor=self._legend_anchor,
                            bbox_transform=ax.transAxes,
                            borderaxespad=0.0, **kw)
        else:
            loc = self._legend_loc if self._legend_loc != "custom" else "best"
            leg = ax.legend(handles, labels, loc=loc, **kw)
        # Above the traces but below the cursor value box (zorder 10), which
        # must stay readable wherever the legend sits.
        leg.set_zorder(9)
        # The right margin is reserved by hand further down in redraw(); letting
        # tight_layout() see the legend as well would fight that.
        leg.set_in_layout(False)
        leg.set_draggable(True, use_blit=False)
        return leg

    def _hit_legend(self, event):
        """The in-plot legend under a mouse press, or None."""
        if event.x is None:
            return None
        for leg in self._legends:
            try:
                if leg.get_window_extent().contains(event.x, event.y):
                    return leg
            except Exception:
                pass
        return None

    def _legend_corner(self, leg=None):
        """Pixel (x, y) of a legend's top-left corner, or None."""
        leg = leg if leg is not None else self._legend
        if leg is None:
            return None
        try:
            bb = leg.get_window_extent()
            return (float(bb.x0), float(bb.y1))
        except Exception:
            return None

    def _on_canvas_release(self, event):
        if not self._legend_drag:
            return
        self._legend_drag = False
        leg, self._drag_legend = self._drag_legend, None
        was, now = self._legend_press_at, self._legend_corner(leg)
        self._legend_press_at = None
        # A plain click on the legend must not silently switch the placement to
        # "dragged" — only a real move (> 2 px) counts.
        if was is None or now is None or max(abs(now[0] - was[0]),
                                             abs(now[1] - was[1])) <= 2:
            return
        # Every redraw builds a fresh legend, so a dragged one only keeps its
        # spot if we store it — as an axes fraction, which survives resizes.
        host = getattr(leg, "axes", None) or self.ax
        try:
            x, y = host.transAxes.inverted().transform(now)
        except Exception:
            return
        self._legend_anchor = (float(x), float(y))
        self._legend_loc = "custom"
        self._persist_legend()

    def _twins_px(self, g) -> float:
        """Pixels a graph's right-hand axes take beside it (0 without any):
        measured off the drawn tick numbers and caption, so a wide one such
        as "0.0020" plus "Pressure [Torr]" is not cut at the figure edge."""
        n = len(g["extra"])
        if not n:
            return 0.0
        guess = self._EXTRA_AXIS_SPACING * (n - 1) + 70
        try:
            renderer = self.canvas.get_renderer()
            edge = g["ax"].bbox.x1
            reach = max(tw.get_tightbbox(renderer).x1 for tw in g["extra"])
            return max(guess, reach - edge + 6)
        except Exception:
            return guess

    def _fit_layout(self):
        """Room for what tight_layout() does not see: right-hand axes pushed
        outward (set_position(("outward", …))), and an 'outside' legend.

        With several graphs side by side the gap between two of them also has
        to hold the left graph's right-hand axes, or their numbers would run
        into the next graph's.
        """
        fig_w_px = max(self.fig.get_size_inches()[0] * self.fig.dpi, 1.0)
        right_px = self._twins_px(self._graphs[-1])
        if self._legend_loc == "outside" and self._legend is not None:
            renderer = self.canvas.get_renderer()
            try:
                right_px += self._legend.get_window_extent(renderer).width + 14
            except Exception:
                pass
        right = None
        if right_px:
            floor = 0.35 if self._legend_loc == "outside" else 0.5
            right = max(floor, min(0.95, 1.0 - right_px / fig_w_px))
        n = len(self._graphs)
        if n <= 1:
            if right is not None:
                self.fig.subplots_adjust(right=right)
            return
        # Each gap is sized for what really sits in it — the left graph's own
        # right-hand axes plus the next graph's Y numbers and caption — so a
        # graph without twins is not pushed away by another graph's twins.
        # (One shared wspace made every gap as wide as the widest one.)
        renderer = self.canvas.get_renderer()

        def left_px(g):
            try:
                tb = g["ax"].yaxis.get_tightbbox(renderer)
                return max(0.0, g["ax"].bbox.x0 - tb.x0) + 12
            except Exception:
                return 60.0

        gaps = [self._twins_px(self._graphs[i]) + left_px(self._graphs[i + 1])
                for i in range(n - 1)]
        left = self.fig.subplotpars.left
        right = right if right is not None else self.fig.subplotpars.right
        avail = (right - left) * fig_w_px
        w = max(40.0, (avail - sum(gaps)) / n)
        p0 = self._graphs[0]["ax"].get_position()
        x = left * fig_w_px
        for i, g in enumerate(self._graphs):
            # set_position moves the graph's right-hand twins with it.
            g["ax"].set_position([x / fig_w_px, p0.y0, w / fig_w_px,
                                  p0.height])
            x += w + (gaps[i] if i < n - 1 else 0.0)
        self._fit_time_ticks(w)

    def _fit_time_ticks(self, w_px: float):
        """No more time labels than fit under a graph this wide: narrow
        graphs side by side ran "16:10 16:20 …" into one unreadable smear.
        The graphs share the time axis, so one locator serves them all."""
        chars = 6       # "HH:MM" (the date sits on a second line, not beside)
        size_pt = float(matplotlib.rcParams.get("font.size", 10))
        # One label's width in pixels (≈0.62 em per digit) plus a clear gap.
        per = chars * 0.62 * size_pt * self.fig.dpi / 72.0 + 24.0
        # A tick every 5–10 % of the width at most: never more than 11.
        maxticks = max(2, min(11, int(w_px / per)))
        # minticks decides between days and hours: with 2, a two-day window
        # on a narrow graph got only its two midnights. Asking for at least
        # half of what fits makes it step down to hours (12 h, 6 h, …).
        loc = mdates.AutoDateLocator(tz=api.TZ_PRAGUE,
                                     minticks=max(2, maxticks // 2),
                                     maxticks=maxticks)
        # Longer steps for very narrow graphs; without them the locator runs
        # out of choices ("Defaulting to 30") and picks an odd step.
        loc.intervald[mdates.MINUTELY] = [1, 2, 5, 10, 15, 20, 30, 60, 120,
                                          180, 240, 360, 720]
        loc.intervald[mdates.SECONDLY] = [1, 2, 5, 10, 15, 30, 60, 120, 300,
                                          600, 1800, 3600]
        self.ax.xaxis.set_major_locator(loc)

    QUICK_WINDOWS = (("1 h", 1), ("8 h", 8), ("24 h", 24), ("7 days", 168))

    def _prompt_xrange(self, ax):
        """The time window, picked on the house calendar (daypicker.py, the
        same one as Image Tools), with quick "last 1 h / 8 h / 24 h / 7 days"
        buttons. Opened with open(), not exec(): the graph keeps drawing
        while it is up. Falls back to the plain From/To boxes if the
        calendar cannot be loaded."""
        old = getattr(self, "_range_dlg", None)
        if old is not None:
            try:
                if old.isVisible():
                    return
            except RuntimeError:
                pass
        lo, hi = ax.get_xlim()
        lo_dt = mdates.num2date(lo, tz=api.TZ_PRAGUE)
        hi_dt = mdates.num2date(hi, tz=api.TZ_PRAGUE)
        try:
            dp = _import_daypicker()
        except Exception as e:  # noqa: BLE001
            _write_log_file(f"Calendar could not be loaded ({e}); plain "
                            f"From/To boxes used instead.")
            self._prompt_xrange_plain(lo_dt, hi_dt)
            return
        dlg = dp.DayTimePicker(self, title="Graph time window",
                               **_picker_init(dp, lo_dt, hi_dt))
        dlg._quick_hours = None
        row = QHBoxLayout()
        lbl = QLabel("Last:")
        lbl.setStyleSheet("color:#111;")
        row.addWidget(lbl)
        for text, hours in self.QUICK_WINDOWS:
            b = QPushButton(text)
            b.setStyleSheet(dp.BUTTON_STYLE)
            b.setToolTip(f"Show the last {text}, up to now.")

            def pick(_=False, h=hours):
                dlg._quick_hours = h
                dlg.done(QDialog.Accepted)
            b.clicked.connect(pick)
            row.addWidget(b)
        row.addStretch(1)
        dlg.layout().insertLayout(0, row)

        def finished(result):
            self._range_dlg = None
            if result != QDialog.Accepted:
                return
            if dlg._quick_hours:
                hi_ns = api.now_ns()
                lo_ns = hi_ns - int(dlg._quick_hours * 3600 * 10**9)
            else:
                lo_ns, hi_ns = dlg.selected_axis()
            self._apply_xrange(float(_ns_to_num(lo_ns)),
                               float(_ns_to_num(hi_ns)))
        dlg.finished.connect(finished)
        self._range_dlg = dlg
        dlg.open()

    def _prompt_xrange_plain(self, lo_dt, hi_dt):
        dlg = _AxisDateRangeDialog(self, lo_dt, hi_dt)

        def finished(result):
            if result != QDialog.Accepted:
                return
            try:
                new_lo, new_hi = dlg.values()
            except ValueError:
                QMessageBox.warning(self, "Invalid date",
                                    f"Use the format {_DT_FMT}.")
                return
            self._apply_xrange(
                mdates.date2num(new_lo.replace(tzinfo=api.TZ_PRAGUE)),
                mdates.date2num(new_hi.replace(tzinfo=api.TZ_PRAGUE)))
        dlg.finished.connect(finished)
        dlg.open()

    def _apply_xrange(self, lo_num: float, hi_num: float):
        if not hi_num > lo_num:
            return
        extra = self._user_view[2] if self._user_view is not None else {}
        # The Y part of a pinned view is the first graph's left axis, whichever
        # graph's time axis was right-clicked.
        self._user_view = ((lo_num, hi_num), self.ax.get_ylim(), extra)
        self.redraw()
        self._load_view_data()

    def _load_view_data(self):
        """Have the window read whatever the pinned X range shows that the
        graph does not hold yet (older than its kept history)."""
        if self._user_view is None:
            return
        lo = self._user_view[0][0]
        lo_ns = int((float(lo) - _MPL_EPOCH) * 86_400e9)
        ensure = getattr(self._win, "ensure_view_loaded", None)
        if ensure is not None:
            ensure(lo_ns)

    def _axis_key(self, ax):
        """"main" for the first graph's left axis, else the axis's unit key."""
        return "main" if ax is self.ax else self._axis_unit.get(ax, "")

    def _axis_of_key(self, key):
        """The axis drawn now for a key from _axis_key, or None if gone."""
        if key == "main":
            return self.ax
        for a, k in self._axis_unit.items():
            if k == key and a is not self.ax:
                return a
        return None

    def _prompt_yrange(self, key):
        ax = self._axis_of_key(key)
        if ax is None:
            return
        lo, hi = ax.get_ylim()
        dlg = _AxisRangeDialog(self, "Y range", lo, hi)

        # open(), not exec(): exec() would stop the live graph while it is up.
        def finished(result):
            if result != QDialog.Accepted:
                return
            new_lo, new_hi = dlg.values()
            if key == "main":
                self.set_yaxis(new_lo, new_hi)
            else:
                self._extra_yaxis[key] = (new_lo, new_hi)
                self._drop_pinned_extra(key)
                self.redraw()
        dlg.finished.connect(finished)
        dlg.open()

    def _clear_yrange(self, key):
        if key == "main":
            self.set_yaxis(None, None)
        else:
            self._extra_yaxis.pop(key, None)
            self._drop_pinned_extra(key)
            self.redraw()

    def _drop_pinned_extra(self, unit: str):
        """Forget a zoom pinned on one unit's axis (the rest stay)."""
        if self._user_view is not None:
            self._user_view[2].pop(unit, None)

    def select_pv(self, name_or_all: Optional[str]):
        """Set the combo to a PV name (or None for 'All PVs'). Returns True if found."""
        if name_or_all is None:
            self.combo.setCurrentIndex(0)
            return True
        idx = self.combo.findData(name_or_all)
        if idx >= 0:
            self.combo.setCurrentIndex(idx)
            return True
        return False

    def refresh_combo(self):
        # Restored by the archiver name, not the text shown: a PV renamed
        # (from the chat or the window) must stay selected under its new name.
        cur = self.combo.currentData()
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("All PVs")
        for pv in self._win.pvs:
            self.combo.addItem(pv.display_name, pv.name)
        idx = self.combo.findData(cur) if cur else -1
        self.combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo.blockSignals(False)
        # The PV list just changed, so drop reduced curves for PVs that are no
        # longer there. Everything else keeps its entry: the cache is keyed on
        # the history's version and is meant to survive redraws.
        live = {pv.name for pv in self._win.pvs}
        for gone in [n for n in self._series_cache if n not in live]:
            del self._series_cache[gone]

    def _plot_one(self, pv: PVConfig, color, with_thresholds: bool, ax=None,
                  gi: int = 0):
        ax = ax if ax is not None else self.ax
        xs, ys, lo, hi = self._series_bands(pv)
        if xs.size == 0:
            return
        lines = ax.plot(xs, ys, drawstyle="steps-post", color=color,
                        linestyle=self._unit_linestyle(self._pv_units(pv)),
                        label=pv.display_name, linewidth=self._CURVE_LW)
        # Keep the drawn line so the side list can highlight it on hover.
        self._curve_rows.append((pv.name, pv.display_name, color, lines[0]))
        self._curve_bands.append(self._draw_band(ax, xs, lo, hi, color))
        # Cache the plotted (thinned) series so the cursor value box can snap to
        # each PV's value at the hovered time — reuses the exact drawn data and
        # its curve colour for both the single-PV and All-PVs views.
        self._snap_series.append((xs, ys, color, pv.display_name))
        self._snap_range.append((lo, hi))
        self._snap_gi.append(gi)        # which graph the value box shows it in
        self._snap_ax.append(ax)        # whose units its value box is in
        if with_thresholds:
            for val, ls, lw in ((pv.warn_low, "--", 1.0), (pv.warn_high, "--", 1.0),
                                (pv.alarm_low, "-.", 1.6), (pv.alarm_high, "-.", 1.6)):
                if val is not None:
                    ax.axhline(val, color=color, linestyle=ls,
                               linewidth=lw, alpha=0.6)

    def _series(self, pv: PVConfig):
        """The PV's plotted line as (x_datenums, values): each column's
        average. See _series_bands for the band drawn behind it."""
        x, mean, _lo, _hi = GraphPanel._series_bands(self, pv)
        return x, mean

    def _series_bands(self, pv: PVConfig):
        """The PV's plottable history as (x_datenums, mean, lo, hi) arrays.

        Reduced with _envelope_bands, not by keeping every n-th reading: the
        history holds every archived reading, and even thinning would throw
        the short excursions away again at the last moment (see the note above
        _SampleHistory for the dips that went missing that way). The line is
        the average; lo/hi are each column's extremes, drawn as the band, so a
        one-sample spike still reaches the band's edge.

        x comes back as matplotlib date numbers straight from the nanoseconds.
        Building a datetime per point was the most expensive thing the graph
        did — 3000 of them per curve on every poll.
        """
        rt = self._win.runtime.get(pv.name)
        if not rt or not rt.history:
            return _EMPTY_V, _EMPTY_V, _EMPTY_V, _EMPTY_V
        ver = getattr(rt.history, "version", None)
        older = (getattr(self._win, "_older_preview", None) or {}).get(pv.name)
        if older is None:
            older = getattr(self._win, "_older", {}).get(pv.name)
        try:
            win_ns = float((getattr(self._win, "settings", None) or {})
                           .get("graph_window_minutes", 0)) * 60e9
        except (TypeError, ValueError):
            win_ns = 0.0
        if ver is not None:
            ver = (ver, getattr(self._win, "_older_ver", 0), win_ns)
            hit = self._series_cache.get(pv.name)
            if hit is not None and hit[0] == ver and len(hit) == 5:
                return hit[1], hit[2], hit[3], hit[4]
        t, v = _history_arrays(rt.history)
        k = 0
        if older is not None and t.size:
            k = int(np.searchsorted(older[0], t[0], side="left"))
        # Columns: GRAPH_BAND_COLUMNS across the window, more for a history
        # reaching further back than the window shows.
        first = older[0][0] if k else (t[0] if t.size else 0)
        span = float(t[-1] - first) if t.size else 0.0
        cols = GRAPH_BAND_COLUMNS
        if win_ns > 0 and span > win_ns:
            cols = int(min(GRAPH_BAND_MAX_COLUMNS,
                           GRAPH_BAND_COLUMNS * span / win_ns))
        if k:
            # Data read for a far-back X range goes in front of the live
            # history — only the part older than it, so nothing is doubled.
            # The column budget is shared by time, not by count: the live part
            # holds every reading and would otherwise take nearly all of it,
            # leaving days of older data drawn too coarsely to show a gap.
            ot, ov = older[0][:k], older[1][:k]
            span_old = float(t[0] - ot[0])
            span_all = float(max(1, t[-1] - ot[0]))
            n_old = max(100, int(cols * span_old / span_all))
            n_new = max(100, cols - n_old)
            ot, om, olo, ohi = _envelope_bands(ot, ov, n_old)
            t, m, lo, hi = _envelope_bands(t, v, n_new)
            t = np.concatenate((ot, t))
            m = np.concatenate((om, m))
            lo = np.concatenate((olo, lo))
            hi = np.concatenate((ohi, hi))
        else:
            t, m, lo, hi = _envelope_bands(t, v, cols)
        x = _ns_to_num(t)
        if ver is not None:
            self._series_cache[pv.name] = (ver, x, m, lo, hi)
        return x, m, lo, hi

    # Band behind each curve: light fill, thin edges. The edges are what keep
    # a one-column spike visible — a single column of pale fill is a pixel.
    _BAND_ALPHA = 0.22
    _BAND_EDGE_ALPHA = 0.45
    _BAND_EDGE_LW = 0.6

    @staticmethod
    def _has_spread(lo, hi) -> bool:
        return (lo is not hi and np.size(lo) > 0
                and bool(np.any(np.asarray(hi) > np.asarray(lo))))

    def _draw_band(self, ax, xs, lo, hi, color):
        """The light lowest…highest band under a curve, with thin edge lines.
        Hidden when the curve has no spread (raw readings: lo == hi)."""
        band = ax.fill_between(xs, lo, hi, step="post", facecolor=color,
                               edgecolor="none", linewidth=0,
                               alpha=self._BAND_ALPHA, zorder=1)
        # The edges are ordinary lines: autoscale (relim) ignores a filled
        # area, so without them a spike outside the average would be cut off.
        edges = [ax.plot(xs, e, drawstyle="steps-post", color=color,
                         linewidth=self._BAND_EDGE_LW,
                         alpha=self._BAND_EDGE_ALPHA, zorder=1,
                         label="_nolegend_")[0] for e in (lo, hi)]
        trio = (band, edges[0], edges[1])
        spread = self._has_spread(lo, hi)
        for a in trio:
            a.set_visible(spread)
        return trio

    def _style_band(self, trio, faded: bool, hot: bool = False):
        band, e_lo, e_hi = trio
        f = self._FADED_ALPHA if faded else 1.0
        band.set_alpha(self._BAND_ALPHA * f)
        band.set_zorder(7 if hot else 1)
        for e in (e_lo, e_hi):
            e.set_alpha(self._BAND_EDGE_ALPHA * f)
            e.set_zorder(7 if hot else 1)

    def _update_band(self, i, xs, lo, hi, color):
        """Give curve i's band new data in place (re-created when the
        installed matplotlib cannot re-shape a filled area)."""
        old = self._curve_bands[i] if i < len(self._curve_bands) else None
        if old is None:
            return
        band, e_lo, e_hi = old
        e_lo.set_data(xs, lo)
        e_hi.set_data(xs, hi)
        spread = self._has_spread(lo, hi)
        try:
            band.set_data(xs, lo, hi)          # matplotlib 3.10+
        except Exception:
            ax = band.axes
            alpha, z = band.get_alpha(), band.get_zorder()
            band.remove()
            band = ax.fill_between(xs, lo, hi, step="post", facecolor=color,
                                   edgecolor="none", linewidth=0,
                                   alpha=alpha, zorder=z)
            self._curve_bands[i] = (band, e_lo, e_hi)
        for a in self._curve_bands[i]:
            a.set_visible(spread)

    def _pv_units(self, pv: PVConfig) -> str:
        rt = self._win.runtime.get(pv.name)
        return (rt.current_units if rt and rt.current_units else pv.units) or ""

    # Units differing only in spelling/case ("DegC" vs "degC") share one axis.
    @staticmethod
    def _unit_key(unit: str) -> str:
        return (unit or "").strip().lower()

    _UNIT_LABELS = {
        "degc": "Temperature [°C]", "°c": "Temperature [°C]",
        "c": "Temperature [°C]", "k": "Temperature [K]",
        "degf": "Temperature [°F]",
        "pa": "Pressure [Pa]", "kpa": "Pressure [kPa]",
        "mpa": "Pressure [MPa]", "bar": "Pressure [bar]",
        "mbar": "Pressure [mbar]",
        "l/min": "Flow [l/min]", "lpm": "Flow [l/min]",
        "torr": "Pressure [Torr]", "mtorr": "Pressure [mTorr]",
        # The helium compressors report PSI. Without these the PV counted as
        # a temperature, and the temperature sensor-error ceiling (80) threw
        # every reading of a few hundred PSI away as a sensor fault.
        "psi": "Pressure [psi]", "psig": "Pressure [psi]",
        "psia": "Pressure [psi]",
    }

    # Units that count as temperature — kept on the familiar left axis.
    _TEMP_UNIT_KEYS = ("degc", "°c", "c", "k", "degf")

    # Curve line style per unit family, so a temperature and a pressure curve
    # stay apart even where their colours are close: temperature is drawn
    # solid, pressure dashed. Anything else keeps the solid default.
    _UNIT_LINESTYLES = {"pressure": (0, (5, 3))}

    # Outward spacing (points) between consecutive right-hand (twin) axes.
    _EXTRA_AXIS_SPACING = 55

    # Normal curve width; a curve hovered in the side list is drawn twice this.
    _CURVE_LW = 1.6

    # Alpha of the curves that are *not* hovered. Faint enough to push the
    # hovered one forward, but still clearly drawn, so a highlight that gets
    # stuck can never look like a graph with no data in it.
    _FADED_ALPHA = 0.35

    @classmethod
    def _unit_family(cls, unit: str) -> str:
        """"degC" -> "temperature", "mbar" -> "pressure", … .

        Read straight off the axis-label table, so a unit added there for its
        axis caption is styled too — there is no second list to keep in sync.
        """
        label = cls._UNIT_LABELS.get(cls._unit_key(unit), "")
        return label.split("[")[0].strip().lower()

    @classmethod
    def _unit_linestyle(cls, unit: str):
        return cls._UNIT_LINESTYLES.get(cls._unit_family(unit), "-")

    @classmethod
    def _axis_label(cls, unit: str) -> str:
        return cls._UNIT_LABELS.get(cls._unit_key(unit),
                                    (unit or "").strip() or "value")

    def redraw(self):
        self._snap_series = []
        self._snap_range = []
        self._snap_gi = []
        self._snap_ax = []
        self._curve_rows = []
        self._curve_bands = []
        sel = self.combo.currentData()
        win_min = float(self._win.settings["graph_window_minutes"])

        pv = None
        if sel is None:  # "All PVs" — everything with its eye switched on
            visible = [p for p in self._win.pvs if p.show_in_graph]
            # Only PVs that actually have data get plotted — and only their
            # units get an axis, so a unit-less PV with no samples yet can't
            # spawn an empty 'value' axis.
            plottable = [p for p in visible
                         if (rt := self._win.runtime.get(p.name))
                         and rt.history]
            # One y-axis per distinct (normalized) unit: the first unit owns
            # the main axis, each further unit gets a twin axis on the right.
            units_order: list[str] = []
            unit_text: dict[str, str] = {}
            for p in plottable:
                k = self._unit_key(self._pv_units(p))
                if k not in units_order:
                    units_order.append(k)
                    unit_text[k] = self._pv_units(p)
            # Temperature owns the left (main) axis regardless of PV order;
            # real units (pressure, flow, …) go to twin axes on the right, and
            # the generic unit-less "value" axis is pushed outermost of all.
            def _axis_rank(k):
                if k in self._TEMP_UNIT_KEYS:
                    return 0
                return 2 if k == "" else 1
            units_order.sort(key=_axis_rank)
            if self._custom:
                self._redraw_custom(plottable, units_order, unit_text)
                return self._finish_redraw(win_min)
            # Units → graphs side by side (one graph unless split is chosen).
            groups = self._unit_groups(units_order)
            axs = self._ensure_graphs(len(groups))
            self.ax = axs[0]
            self._graphs = []
            ax_of_unit, gi_of_unit = {}, {}
            for gi, (gax, units) in enumerate(zip(axs, groups)):
                extra = []
                for j, k in enumerate(units):
                    gi_of_unit[k] = gi
                    if j == 0:
                        ax_of_unit[k] = gax
                        continue
                    tw = gax.twinx()
                    # Step every right axis outward by its own index so two or
                    # more of them (e.g. pressure + value) never render on top
                    # of each other; the first sits at the axes edge (offset 0).
                    tw.spines["right"].set_position(
                        ("outward", self._EXTRA_AXIS_SPACING * (j - 1)))
                    extra.append(tw)
                    ax_of_unit[k] = tw
                self._graphs.append({"ax": gax, "extra": extra,
                                     "units": list(units)})
                self._extra_axes.extend(extra)
            self._axis_unit = {a: k for k, a in ax_of_unit.items()}
            self._unit_labels = {k: self._axis_label(unit_text[k])
                                 for k in units_order}
            for p in plottable:
                k = self._unit_key(self._pv_units(p))
                self._plot_one(p, self._pv_colour(p), with_thresholds=False,
                               ax=ax_of_unit[k], gi=gi_of_unit[k])
            for k, a in ax_of_unit.items():
                a.set_ylabel(self._unit_labels[k])
            self._units = unit_text[units_order[0]] if len(units_order) == 1 \
                else ""
        else:
            # A single PV: always one graph, whatever the split setting.
            self.ax = self._ensure_graphs(1)[0]
            pv = next((p for p in self._win.pvs if p.name == sel), None)
            if pv:
                self._plot_one(pv, PRIMARY, with_thresholds=True)
            self._units = self._pv_units(pv) if pv else ""
            k = self._unit_key(self._units)
            self._graphs = [{"ax": self.ax, "extra": [], "units": [k]}]
            self._axis_unit = {self.ax: k}
            self._unit_labels = {k: self._axis_label(self._units)}
            self.ax.set_ylabel(self._unit_labels[k])
        self._finish_redraw(win_min)

    def _pv_colour(self, p) -> str:
        """This PV's own curve colour (see pv_colour)."""
        return pv_colour(p.name, [q.name for q in self._win.pvs])

    def _redraw_custom(self, plottable, units_order, unit_text):
        """Custom graphs: exactly the chosen number of graphs, each PV in the
        graph picked for it. Inside a graph the first unit owns the left axis
        and each further unit gets a right-hand axis, as in one graph.

        Axes are keyed "<graph>:<unit>" here, because the same unit can sit
        in two graphs — a Y range or grid switch then belongs to that graph's
        axis only. A graph with no PV in it is drawn empty with a note."""
        n = self._graph_count
        axs = self._ensure_graphs(n)
        self.ax = axs[0]
        self._graphs = []
        ax_of_key, labels = {}, {}
        key_of_pv = {}
        for gi, gax in enumerate(axs):
            mine = [p for p in plottable if self._slot_of(p.name) == gi + 1]
            units = [k for k in units_order
                     if any(self._unit_key(self._pv_units(p)) == k
                            for p in mine)]
            extra, keys = [], []
            for j, u in enumerate(units):
                key = f"{gi + 1}:{u}"
                keys.append(key)
                if j == 0:
                    ax_of_key[key] = gax
                else:
                    tw = gax.twinx()
                    tw.spines["right"].set_position(
                        ("outward", self._EXTRA_AXIS_SPACING * (j - 1)))
                    extra.append(tw)
                    ax_of_key[key] = tw
                cap = self._axis_label(unit_text[u])
                labels[key] = f"Graph {gi + 1}: {cap}" if n > 1 else cap
                ax_of_key[key].set_ylabel(cap)
            for p in mine:
                key_of_pv[p.name] = f"{gi + 1}:" \
                    f"{self._unit_key(self._pv_units(p))}"
            if not mine:
                gax.text(0.5, 0.5, f"Graph {gi + 1}\nno PV chosen",
                         transform=gax.transAxes, ha="center", va="center",
                         color="#555555", fontsize=10)
                gax.set_yticks([])      # no made-up ±0.04 scale on nothing
            self._graphs.append({"ax": gax, "extra": extra, "units": keys})
            self._extra_axes.extend(extra)
        self._axis_unit = {a: k for k, a in ax_of_key.items()}
        self._unit_labels = labels
        for p in plottable:
            key = key_of_pv[p.name]
            self._plot_one(p, self._pv_colour(p), with_thresholds=False,
                           ax=ax_of_key[key],
                           gi=int(key.split(":", 1)[0]) - 1)
        self._units = ""

    def _finish_redraw(self, win_min: float):
        self._draw_legends()
        self._apply_grid()
        for g in self._graphs:
            gax = g["ax"]
            # _series hands over plain floats now, so matplotlib no longer
            # infers a date axis from the data and would label the ticks as
            # bare numbers. _ns_to_num is anchored on the same epoch date2num
            # uses, so saying so explicitly gives exactly the ticks the
            # datetimes used to.
            gax.xaxis_date(api.TZ_PRAGUE)

        self._apply_limits(win_min)
        self._set_time_format()
        self._draw_state_strips()
        for g in self._graphs:
            for lbl in g["ax"].get_xticklabels():
                lbl.set_rotation(0)
                lbl.set_ha("center")
        # Many graphs in a narrow window can be more than tight_layout fits;
        # _fit_layout places them itself then, so its warning is just noise.
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Tight layout not applied")
            self.fig.tight_layout()
        self._fit_layout()

        self._plot_sig = self._layout_sig()
        self._sync_pv_list()
        # A PV hovered in the list keeps its highlight across the periodic
        # redraws, which replaced the Line2D objects it was applied to.
        if self._hover_pv is not None:
            self._apply_highlight()
        self._make_cursor_artists()
        self._blit_bg = None
        self.canvas.draw_idle()

    def _layout_sig(self):
        """Everything the drawn picture depends on except the sample values.

        Two equal signatures mean the same curves, on the same axes, in the
        same colours and with the same placement — so the figure can be reused.
        """
        sel = self.combo.currentData()
        rows = []
        for p in self._win.pvs:
            if sel is None:
                if not p.show_in_graph:
                    continue
            elif p.name != sel:
                continue
            rt = self._win.runtime.get(p.name)
            if not rt or not rt.history:
                continue        # PVs without data aren't drawn and get no axis
            rows.append((p.name, p.display_name,
                         self._unit_key(self._pv_units(p)),
                         None if sel is None else (p.warn_low, p.warn_high,
                                                   p.alarm_low, p.alarm_high)))
        return (sel, tuple(rows), self._pv_panel_on, self._legend_loc,
                tuple(sorted(self._grid_units.items())),
                self._split, tuple(sorted(self._unit_slot.items())),
                self._custom, self._graph_count,
                tuple(sorted(self._pv_slot.items())),
                tuple(sorted(self._extra_yaxis.items())),
                self._yaxis, self._user_view is not None)

    def _apply_limits(self, win_min: float):
        """Autoscale y, then put the axes back on the window the user wants."""
        axes = self._all_axes()
        for a in axes:
            a.relim()
            a.autoscale_view(scalex=False)
        # Any fixed range pinned via an axis's context menu wins over
        # autoscale (the first graph's left axis is applied further below).
        for a in axes:
            k = self._axis_unit.get(a)
            if a is not self.ax and k in self._extra_yaxis:
                a.set_ylim(*self._extra_yaxis[k])
        # A view the user zoomed/panned to is pinned and always wins over the
        # rolling window, so periodic redraws never yank the zoom away.
        if self._user_view is not None:
            self.ax.set_xlim(self._user_view[0])
            self.ax.set_ylim(self._user_view[1])
            for a in axes:
                k = self._axis_unit.get(a)
                if a is not self.ax and k in self._user_view[2]:
                    a.set_ylim(self._user_view[2][k])
            return
        # Limit x to the configured window if we have data. orig=False gives
        # the unit-converted float date numbers (the original data are
        # datetimes, which can't take a float offset). Every graph and twin
        # shares x, so clamping the main axis clamps them all.
        all_x = [ln.get_xdata(orig=False)
                 for a in axes for ln in a.get_lines()]
        if any(len(x) for x in all_x):
            try:
                xmax = max(x[-1] for x in all_x if len(x))
                xmin = xmax - (win_min / (24 * 60))
                self.ax.set_xlim(xmin, xmax)
            except Exception:
                pass
        if self._yaxis is not None:
            self.ax.set_ylim(*self._yaxis)

    STRIP_COLOURS = {"alarm": ALARM_COLOR, "warn": WARN_COLOR,
                     "frozen": FROZEN_COLOR}
    STRIP_HEIGHT = 0.035      # of the graph's height, along its bottom edge

    def _draw_state_strips(self):
        """A thin band along the bottom of each graph: red while any of its
        curves was in Alarm, orange in Warning, teal while not updating.
        Built from the state changes the window has seen since it started
        (MonitorWidget.state_spans), so it starts empty.

        Added with autolim=False and drawn in axes units vertically: the band
        never widens the time axis or moves the Y range (axvspan did both —
        see the date-tick blow-up it caused elsewhere)."""
        from matplotlib.collections import PolyCollection
        spans_of = getattr(self._win, "state_spans", None)
        for g in self._graphs:
            old = g.pop("strip", None)
            if old is not None:
                try:
                    old.remove()
                except Exception:  # noqa: BLE001
                    pass
            if spans_of is None:
                continue
            gax = g["ax"]
            mine = {gax, *g.get("extra", [])}
            names = [n for n, _l, _c, ln in self._curve_rows
                     if getattr(ln, "axes", None) in mine]
            if not names:
                continue
            lo, hi = gax.get_xlim()
            lo_ns = int((lo - _MPL_EPOCH) * 86_400e9)
            hi_ns = min(int((hi - _MPL_EPOCH) * 86_400e9), api.now_ns())
            spans = spans_of(names, lo_ns, hi_ns)
            if not spans:
                continue
            h = self.STRIP_HEIGHT
            verts, colours = [], []
            for s, e, st in spans:
                x0, x1 = float(_ns_to_num(s)), float(_ns_to_num(e))
                verts.append([(x0, 0), (x1, 0), (x1, h), (x0, h)])
                colours.append(self.STRIP_COLOURS.get(st, NODATA_COLOR))
            col = PolyCollection(
                verts, facecolors=colours, edgecolors="none", alpha=0.85,
                transform=blended_transform_factory(gax.transData,
                                                    gax.transAxes),
                zorder=5)
            gax.add_collection(col, autolim=False)
            g["strip"] = col

    def _set_time_format(self):
        """Ticks read "HH:MM", with the date under the first and last tick
        and under every day start (_TimeTickFormatter, shared with the chat
        pictures)."""
        for g in self._graphs:
            g["ax"].xaxis.set_major_formatter(_TimeTickFormatter())

    def set_stale_note(self, text: str):
        """Show (or clear) the red banner above the graph. `text` is the reason
        the picture is out of date; empty hides it."""
        if text:
            self.lbl_stale.setText(f"⚠ {NOT_REFRESHED_LABEL.upper()} — {text}")
            self.lbl_stale.show()
        else:
            self.lbl_stale.clear()
            self.lbl_stale.hide()

    def set_loading_note(self, text: str):
        """Show (or clear, with "") the note that older data is being read."""
        self.lbl_loading.setText(text)
        self.lbl_loading.setVisible(bool(text))

    def refresh_data(self):
        """Show the samples of the poll that just finished.

        Reuses the drawn figure whenever the picture's shape is unchanged:
        only the curves' data is replaced. A full redraw() rebuilds the axes,
        the legend, the side list and the layout, which is what made the graph
        hitch on every poll — it is kept for the cases that need it (a curve
        appeared or vanished, units changed, the selection changed, …).
        """
        if not self.isVisible():
            self._pending_data = True   # nothing to draw for a hidden tab
            return
        self._pending_data = False
        if self._plot_sig is None or self._layout_sig() != self._plot_sig:
            self.redraw()
            return
        snap, rng = [], []
        by_name = {p.name: p for p in self._win.pvs}
        prev = self._snap_series
        changed = len(prev) != len(self._curve_rows)
        for i, (name, label, color, line) in enumerate(self._curve_rows):
            pv = by_name.get(name)
            if pv is None:
                xs = ys = lo = hi = _EMPTY_V
            else:
                xs, ys, lo, hi = self._series_bands(pv)
            if xs.size == 0:
                self.redraw()      # curve lost its data: shape changed after all
                return
            # _series_bands hands back the very same arrays while a PV's
            # history is unchanged, so identity says whether it has anything new.
            if changed or prev[i][0] is not xs or prev[i][1] is not ys:
                changed = True
                line.set_data(xs, ys)
                self._update_band(i, xs, lo, hi, color)
            snap.append((xs, ys, color, label))
            rng.append((lo, hi))
        if not changed:
            return                 # no new samples: the picture is already right
        # The cursor value box reads this cache, and its text artists are keyed
        # by position in it — same curves in the same order, so they still fit.
        self._snap_series = snap
        self._snap_range = rng
        self._apply_limits(float(self._win.settings["graph_window_minutes"]))
        self._set_time_format()
        self._draw_state_strips()
        if self._hover_pv is not None:
            self._apply_highlight()
        self._blit_bg = None
        self.canvas.draw_idle()

    def showEvent(self, ev):
        super().showEvent(ev)
        if self._pending_data:
            self.refresh_data()

    # --- crosshair cursor ------------------------------------------------
    # The same cursor as CSS Logger's graph: a vertical and a horizontal
    # line through the mouse; a value box where the vertical line crosses
    # each curve (that PV's value at that moment); the exact time in a box on
    # the X axis; and on every Y axis a box saying where the mouse is in that
    # axis's units. The curve nearest the mouse has its boxes drawn bigger
    # and bold, the others a little smaller.
    _CURSOR_FS = 8.0              # cursor box font size (points)
    CURSOR_FOCUS_SCALE = 1.3      # size of the focused boxes vs the rest
    CURSOR_UNFOCUS_PX = 2.0       # the other boxes' font this many px smaller

    def _cursor_text(self, ax, color, transform, zorder=10):
        t = ax.text(0, 0, "", ha="left", va="center", fontsize=self._CURSOR_FS,
                    color=color, zorder=zorder, visible=False, animated=True,
                    transform=transform, clip_on=False,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec=color,
                              alpha=0.9, linewidth=0.6))
        t.set_in_layout(False)
        t._cursor_base_fs = self._CURSOR_FS
        return t

    def _make_cursor_artists(self):
        # Park the (hidden) vertical line mid-view: axvline takes part in
        # autoscale even when invisible, so the default x=0 would drag a date
        # axis all the way back to 1970. The horizontal line is in axes
        # fractions, so it never touches the Y autoscale.
        # One pair of lines per graph (they all follow the same time); the
        # boxes are shown only in the graph under the mouse.
        self._vlines, self._hlines = [], []
        self._x_anns, self._y_anns = [], []
        for g in self._graphs:
            ax = g["ax"]
            x_mid = sum(ax.get_xlim()) / 2
            self._vlines.append(ax.axvline(
                x_mid, color="#888", linewidth=0.8, linestyle="--",
                visible=False, animated=True))
            hl = Line2D([0, 1], [0.5, 0.5], color="#888", linewidth=0.8,
                        linestyle="--", transform=ax.transAxes,
                        visible=False, animated=True, zorder=9)
            ax.add_line(hl)
            self._hlines.append(hl)
            # Time box on the X axis, just under the plot.
            xa = self._cursor_text(ax, "#333", ax.get_xaxis_transform(), 11)
            xa.set_va("top")
            xa.get_bbox_patch().set_edgecolor("#888")
            self._x_anns.append(xa)
            # A Y-axis box per axis, at its own spine, in the colour of the
            # first curve drawn on that axis (dark grey when it has several).
            ys = []
            for j, yax in enumerate([ax] + list(g["extra"])):
                cols = [s[2] for s, sa in zip(self._snap_series, self._snap_ax)
                        if sa is yax]
                col = cols[0] if len(cols) == 1 else "#333"
                off_pts = 0.0 if j == 0 else self._EXTRA_AXIS_SPACING * (j - 1)
                ya = self._cursor_text(
                    yax, col,
                    blended_transform_factory(yax.transAxes, yax.transData), 11)
                ys.append((yax, ya, j > 0, off_pts))
            self._y_anns.append(ys)
        # A value box per curve, on the curve's own axis.
        self._val_anns = [self._cursor_text(sa, s[2], sa.transData)
                          for s, sa in zip(self._snap_series, self._snap_ax)]
        self._cross = (self._vlines + self._hlines + self._x_anns
                       + [a for ys in self._y_anns for _x, a, _r, _o in ys]
                       + self._val_anns)

    def _on_draw(self, *_):
        # Fresh blit background: hide the animated overlay so it isn't baked in.
        for a in self._cross:
            a.set_visible(False)
        self._blit_bg = self.canvas.copy_from_bbox(self.fig.bbox)
        # A periodic redraw just wiped the crosshair; if the mouse is still
        # over the canvas, repaint it at its last position once this draw is
        # done (the cursor only uses pixel coords, so a stale event is fine).
        if self._mouse_ev is not None and self.canvas.underMouse():
            QTimer.singleShot(0, self._process_mouse)

    def _on_mouse_move(self, event):
        self._mouse_ev = event
        if not self._mouse_pending:
            self._mouse_pending = True
            QTimer.singleShot(16, self._process_mouse)   # ~60 fps cap

    def _process_mouse(self):
        self._mouse_pending = False
        ev = self._mouse_ev
        if ev is None or not self._cross or self._legend_drag:
            return   # a legend drag repaints the figure; don't blit over it
        if self._hover_pv is not None:
            self._hover_pv = None      # pointer is on the plot, not on the list
            self._apply_highlight()
        try:
            self._draw_cursor(ev)
        except Exception:
            pass   # replot may tear the figure down mid-hover — harmless

    def _on_leave(self, _e):
        self._mouse_ev = None    # stop the redraw hook resurrecting the cursor
        self._hide_cursor()

    def _hide_cursor(self):
        if not self._cross:
            return
        for a in self._cross:
            a.set_visible(False)
        if self._blit_bg is not None:
            self.canvas.restore_region(self._blit_bg)
            self.canvas.blit(self.fig.bbox)

    @staticmethod
    def _snap_index(arr, x_f: float):
        """Index of the step drawn at time x_f — the last point at or before
        it, as "steps-post" draws it (the first point left of the data), or
        None for an empty series."""
        if arr is None or len(arr) == 0:
            return None
        return max(0, int(np.searchsorted(arr, x_f, side="right")) - 1)

    @staticmethod
    def _nearest_index(arr, x_f: float):
        """Index of the sample nearest to time x_f, or None for an empty series."""
        if arr is None or len(arr) == 0:
            return None
        pos = int(np.searchsorted(arr, x_f))
        if pos <= 0:
            return 0
        if pos >= len(arr):
            return len(arr) - 1
        return pos if (arr[pos] - x_f) < (x_f - arr[pos - 1]) else pos - 1

    @staticmethod
    def _snap_at(arr, vals, x_f: float):
        """Value of the sample nearest to time x_f, or None for an empty series."""
        idx = GraphPanel._nearest_index(arr, x_f)
        return None if idx is None else float(vals[idx])

    def _draw_cursor(self, ev):
        # Work from pixel coordinates against the graph's left axis: with twin
        # y-axes present, ev.inaxes/ev.ydata belong to the topmost twin.
        gi = None
        if ev.x is not None and ev.y is not None:
            gi = next((i for i, g in enumerate(self._graphs)
                       if g["ax"].bbox.contains(ev.x, ev.y)), None)
        if (self._blit_bg is None or gi is None
                or gi >= len(self._x_anns) or gi >= len(self._hlines)):
            self._hide_cursor()
            return
        for a in self._cross:
            a.set_visible(False)
        ax = self._graphs[gi]["ax"]
        x = float(ax.transData.inverted().transform((ev.x, ev.y))[0])
        y_frac = float(ax.transAxes.inverted().transform((ev.x, ev.y))[1])
        for vl in self._vlines:
            vl.set_xdata([x, x])
            vl.set_visible(True)
        hl = self._hlines[gi]
        hl.set_ydata([y_frac, y_frac])
        hl.set_visible(True)
        shown = list(self._vlines) + [hl]

        # A value box where the cursor line crosses each curve of this graph.
        ranges = self._snap_range if len(self._snap_range) == \
            len(self._snap_series) else [None] * len(self._snap_series)
        boxes = []                 # (axis, box, data Y it wants, curve px Y)
        for i, (s, r, sg) in enumerate(zip(self._snap_series, ranges,
                                           self._snap_gi)):
            if sg != gi or i >= len(self._val_anns):
                continue
            ann = self._val_anns[i]
            sax = ann.axes
            arr, vals = s[0], s[1]
            idx = self._snap_index(arr, x)
            v = float(vals[idx]) if idx is not None else float("nan")
            if np.isfinite(v):
                txt = _fmt_cursor_value(v)
                if r is not None and r[0] is not r[1]:
                    lo, hi = float(r[0][idx]), float(r[1][idx])
                    if hi > lo:
                        # The range behind the average at this moment.
                        txt += (f"  (min {_fmt_cursor_value(lo)}"
                                f" · max {_fmt_cursor_value(hi)})")
                y_want = v
                y_px = float(sax.transData.transform((x, v))[1])
            else:
                # No sample under the cursor: park the box on the mouse row.
                txt = "–"
                y_want = float(sax.transData.inverted().transform(
                    (ev.x, ev.y))[1])
                y_px = None
            ann.set_text(txt)
            boxes.append((sax, ann, y_want, y_px))

        # The curve nearest the mouse (measured on screen, so curves on very
        # different scales compete fairly): its boxes bigger and bold.
        cand = [(abs(ev.y - b[3]), k) for k, b in enumerate(boxes)
                if b[3] is not None and np.isfinite(b[3])]
        focus = boxes[min(cand)[1]] if cand else None
        focus_ann = focus[1] if focus else None
        focus_ax = focus[0] if focus else None
        try:
            shrink_pt = self.CURSOR_UNFOCUS_PX * 72.0 / float(self.fig.dpi)
        except Exception:
            shrink_pt = 0.0

        def _style(a, on):
            base = getattr(a, "_cursor_base_fs", self._CURSOR_FS)
            if on:
                fs = base * self.CURSOR_FOCUS_SCALE
            elif focus is not None:
                fs = max(4.0, base - shrink_pt)
            else:
                fs = base
            a.set_fontsize(fs)
            a.set_fontweight("bold" if on else "normal")

        for _sax, ann, _yw, _yp in boxes:
            _style(ann, ann is focus_ann)
        shown += self._place_value_boxes(
            [(b[0], b[1], b[2]) for b in boxes], x)

        # The exact time on the X axis. A view longer than a day, or one
        # crossing midnight, gets the date too.
        xa = self._x_anns[gi]
        try:
            dt = mdates.num2date(x, tz=api.TZ_PRAGUE)
            xlo, xhi = ax.get_xlim()
            fmt = ("%d.%m.%Y %H:%M:%S"
                   if int(min(xlo, xhi)) != int(max(xlo, xhi))
                   or abs(xhi - xlo) >= 1.0 else "%H:%M:%S")
            xa.set_text(dt.strftime(fmt))
            xa.set_position((x, -0.01))
            xa.set_ha(self._edge_align(xa, x))
            shown.append(xa)
        except Exception:
            pass

        # Each Y axis: where the mouse is, in that axis's own units.
        ys = self._y_anns[gi] if gi < len(self._y_anns) else []
        for yax, ya, _r, _o in ys:
            _style(ya, focus_ax is not None and yax is focus_ax)
        shown += self._place_y_axis_boxes(ys, ev.x, ev.y)

        for a in shown:
            a.set_visible(True)
        self.canvas.restore_region(self._blit_bg)
        for a in shown:
            a.axes.draw_artist(a)
        self.canvas.blit(self.fig.bbox)

    def _cursor_box_width(self, ann) -> float:
        """Roughly how wide a cursor box is, in pixels — from the text length
        and font size, so no renderer is needed on every mouse move."""
        fs_px = ann.get_fontsize() * self.fig.dpi / 72.0
        per_char = 0.68 if ann.get_fontweight() in ("bold", 700) else 0.62
        return (len(ann.get_text()) + 1) * fs_px * per_char + 8.0

    def _edge_align(self, ann, x_f) -> str:
        """Centred under the cursor, but tucked in against the edge of the
        graph it would otherwise hang over."""
        try:
            bb = ann.axes.get_window_extent()
            x_px = float(ann.axes.transData.transform((x_f, 0.0))[0])
        except Exception:
            return "center"
        head = self._cursor_box_width(ann) / 2.0
        if x_px + head > bb.x1:
            return "right"
        if x_px - head < bb.x0:
            return "left"
        return "center"

    def _place_value_boxes(self, boxes, x_f) -> list:
        """Put every value box where the cursor line crosses its curve, and
        keep boxes from covering each other: only boxes that would overlap
        are stacked, centred on the average height they asked for. The whole
        set flips to the left of the line near the right edge. Returns the
        boxes to show."""
        items = []
        for ax, ann, y_data in boxes:
            try:
                y_px = float(ax.transData.transform((0.0, y_data))[1])
            except Exception:
                continue
            if not np.isfinite(y_px):
                continue
            fs_px = ann.get_fontsize() * self.fig.dpi / 72.0
            items.append((ax, ann, y_px, fs_px * 1.5 + 2.0))
        if not items:
            return []
        items.sort(key=lambda it: it[2])
        stacks = []   # [bottom px, total height px, sum of wanted px, members]
        for it in items:
            stacks.append([it[2] - it[3] / 2.0, it[3], it[2], [it]])
            while len(stacks) > 1 and stacks[-2][0] + stacks[-2][1] > stacks[-1][0]:
                top = stacks.pop()
                low = stacks[-1]
                low[1] += top[1]
                low[2] += top[2]
                low[3] += top[3]
                low[0] = low[2] / len(low[3]) - low[1] / 2.0
        bb = items[0][0].get_window_extent()
        lo_px, hi_px = float(bb.y0), float(bb.y1)
        side = "left"
        try:
            x_px = float(items[0][0].transData.transform((x_f, 0.0))[0])
            widest = max(self._cursor_box_width(a) for _x, a, _y, _h in items)
            if x_px + widest > bb.x1 and x_px - widest >= bb.x0:
                side = "right"        # the text ends at the cursor line
        except Exception:
            pass
        out = []
        for st in stacks:
            if hi_px - lo_px > st[1]:
                st[0] = min(max(st[0], lo_px), hi_px - st[1])
            y = st[0]
            for ax, ann, _w, h in st[3]:
                try:
                    y_data = float(ax.transData.inverted().transform(
                        (0.0, y + h / 2.0))[1])
                except Exception:
                    y += h
                    continue
                y += h
                txt = ann.get_text().strip()
                ann.set_text(f" {txt}" if side == "left" else f"{txt} ")
                ann.set_ha(side)
                ann.set_position((x_f, y_data))
                out.append(ann)
        return out

    def _place_y_axis_boxes(self, ys, disp_x, disp_y) -> list:
        """The mouse height in every Y axis's own units, each box starting at
        its own spine, on the mouse row. Walking the axes left to right, a box
        that would run into one already placed takes the next free row (one
        above, one below, two above, …), always inside the plot's height.
        Returns the boxes to show."""
        if not ys:
            return []
        fs_px = max(a.get_fontsize() for _x, a, _r, _o in ys) * self.fig.dpi / 72.0
        h = fs_px * 1.5 + 2.0
        bb = ys[0][0].get_window_extent()
        lo_px, hi_px = float(bb.y0), float(bb.y1)
        fig_x1 = float(self.fig.bbox.x1)
        items = []
        for yax, ann, right, off_pts in ys:
            try:
                y_val = float(yax.transData.inverted().transform(
                    (disp_x, disp_y))[1])
            except Exception:
                continue
            if not np.isfinite(y_val):
                continue
            ann.set_text(f" {_fmt_cursor_value(y_val)}")
            ann.set_ha("left")
            # The spine: left edge for the left axis; right edge plus its
            # outward offset for a right-hand one.
            x0 = (float(bb.x1) + off_pts * self.fig.dpi / 72.0 if right
                  else float(bb.x0))
            w = self._cursor_box_width(ann)
            x0 = min(x0, fig_x1 - w)      # never off the window's right edge
            items.append((x0, w, yax, ann))
        items.sort(key=lambda it: it[0])

        def _clamped(y):
            if hi_px - lo_px <= h:
                return y
            return min(max(y, lo_px + h / 2.0), hi_px - h / 2.0)

        placed, out = [], []                  # (x0, x1, y centre px)
        for x0, w, yax, ann in items:
            x1 = x0 + w
            y = _clamped(disp_y)
            for k in range(2 * len(items) + 1):
                step = (k + 1) // 2 * (1 if k % 2 else -1)
                y = _clamped(disp_y + step * h)
                if not any(a < x1 and x0 < b and abs(yc - y) < h - 0.5
                           for a, b, yc in placed):
                    break
            placed.append((x0, x1, y))
            try:
                ax_bb = yax.get_window_extent()
                frac = (x0 - float(ax_bb.x0)) / max(1.0, float(ax_bb.width))
                y_data = float(yax.transData.inverted().transform((disp_x, y))[1])
            except Exception:
                continue
            ann.set_position((frac, y_data))
            out.append(ann)
        return out


# ---------------------------------------------------------------------------
# Alert dispatch worker (plot render + fan-out, off the UI thread)
# ---------------------------------------------------------------------------

class _AlertSignals(QObject):
    done = Signal(object)   # (tag, {channel: error}, had_png)


_ALERT_PLOT_LOCK = threading.Lock()


class _AlertWorker(QRunnable):
    def __init__(self, sig: _AlertSignals, hub: NotificationHub,
                 payload: AlertPayload, thr: Thresholds, hours: float,
                 timeout: float, tag: str, vmin=None, vmax=None,
                 stale_after_s: float = 0.0, dpi: int = 0, only=None,
                 png: Optional[bytes] = None, webex_rooms=None, tries: int = 0,
                 memory=None):
        super().__init__()
        self._memory = memory    # readings in hand for the picture, or None
        self._tries = tries      # 0 = first send, n = n-th resend
        self._sig = sig
        self._hub = hub
        self._only = only        # channels left after mutes; None = all
        # A resend carries the picture of the first try and the Webex rooms
        # that missed it, so the rooms that did get it are not sent it twice.
        self._png = png
        self._webex_rooms = webex_rooms
        self._payload = payload
        self._thr = thr
        self._hours = hours
        self._timeout = timeout
        self._tag = tag
        self._vmin = vmin
        self._vmax = vmax
        self._stale_after_s = stale_after_s
        self._dpi = dpi

    def run(self):
        png = self._png
        plot_err = ""
        if png is None and self._hours > 0:
            # One picture at a time: when the chillers are switched off
            # several PVs alert together, and each picture is a 12 h archive
            # read plus a 600 dpi render — side by side they pushed the poll
            # pass past its interval and starved the window of CPU.
            with _ALERT_PLOT_LOCK:
                try:
                    png = render_pv_png(self._payload.pv_name,
                                        self._payload.display_name,
                                        self._hours, self._thr, self._timeout,
                                        self._vmin, self._vmax,
                                        self._stale_after_s, dpi=self._dpi,
                                        memory=self._memory)
                except Exception as e:  # noqa: BLE001 - alert still goes out as text
                    png = None
                    plot_err = f"{type(e).__name__}: {e}"
        failed_rooms: list = []
        try:
            errors = self._hub.dispatch(self._payload, png, only=self._only,
                                        webex_rooms=self._webex_rooms,
                                        failed_rooms_out=failed_rooms)
        except Exception as e:  # noqa: BLE001 - the window must hear back
            errors = {ch: f"{type(e).__name__}: {e}"
                      for ch in (self._only or ["all"])}
        _safe_emit(self._sig.done.emit,
                   (self._tag, errors, png is not None, plot_err,
                    {"payload": self._payload, "png": png, "only": self._only,
                     "failed_rooms": failed_rooms, "tries": self._tries}))


class _TestSignals(QObject):
    done = Signal(object)   # (channels tried, {channel: error})


class _TestWorker(QRunnable):
    """/test — one test message per channel, off the UI thread (an SMTP
    server that does not answer would otherwise freeze the window)."""

    def __init__(self, sig: _TestSignals, hub: NotificationHub, only):
        super().__init__()
        self._sig = sig
        self._hub = hub
        self._only = only

    def run(self):
        try:
            errors = self._hub.send_all_tests(only=self._only)
        except Exception as e:  # noqa: BLE001 - the chat must still hear back
            errors = {ch: str(e) for ch in self._only}
        _safe_emit(self._sig.done.emit, (list(self._only), errors))


class _CancelToken:
    """A "never mind" switch shared between the chat and a running job.

    A year-long /plot is hundreds of archiver requests and minutes of waiting;
    without this, a window typed by mistake had to be sat out before the right
    one could be asked for. Set from the UI thread, read from the worker — a
    plain bool assignment, which is atomic, so no lock is needed.
    """

    def __init__(self, label: str = ""):
        self.label = label          # what to call the job in the chat
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def __call__(self) -> bool:     # usable directly as a cancel_fn
        return self.cancelled or _APP_CLOSING.is_set()


class _ChartSignals(QObject):
    done = Signal(object)   # (token, {channel: error}, had_png, cancelled)
    progress = Signal(str)  # a line for the asking room while a long read runs


class _ChartWorker(QRunnable):
    """Render a multi-PV chart and fan it out to every channel, off the UI
    thread. Used by the bot's /plot, which can ask for several PVs and an
    arbitrary time window (the alert path always renders one PV, last N h)."""

    def __init__(self, sig: _ChartSignals, hub: NotificationHub,
                 series: list[ChartSeries], start_ns: int, end_ns: int,
                 timeout: float, title: str, window_label: str,
                 body_md: str, yaxis=None, stale_after_s: float = 0.0,
                 token: "_CancelToken" = None, detail: bool = False,
                 max_workers: int = 10, budget: int = 600, n_bins: int = 900,
                 dpi: int = 0, log_fn=None):
        super().__init__()
        self._sig = sig
        self._token = token
        self._hub = hub
        self._series = series
        self._start_ns = start_ns
        self._end_ns = end_ns
        self._timeout = timeout
        self._title = title
        self._window_label = window_label
        self._body_md = body_md
        self._yaxis = yaxis
        self._stale_after_s = stale_after_s
        self._detail = detail
        self._max_workers = max_workers
        self._budget = budget
        self._n_bins = n_bins
        self._dpi = dpi
        self._log_fn = log_fn
        self._last_progress = 0.0
        self._progress_sent = 0

    def _plan(self, mode: str, n_requests: int, est_s: float,
              coverage: float) -> None:
        """Say what the read is going to cost, once it is known.

        A long plot used to be a silent wait of unknown length, which is what
        makes people ask for it twice.
        """
        if n_requests < 60 and est_s < 20:
            return
        how = f"{n_requests} requests"
        if est_s >= 20:
            how += f", roughly {fmt_duration(est_s)}"
        if mode == "sampled":
            how += (f" — reading {coverage * 100:.0f} % of the window; "
                    f"add `; detail` to read all of it")
        _safe_emit(self._sig.progress.emit, f"_{how}._")
        self._last_progress = time.monotonic()

    def _progress(self, done: int, total: int) -> None:
        """Say how far along a long read is — sparingly.

        Only into the room the command came from, never through the alert hub:
        that one also writes to Teams and e-mail, and nobody wants five progress
        e-mails. Webex answers 429 to a chatty bot, hence the throttle.
        """
        if total < 60 or self._progress_sent >= 4:
            return
        now = time.monotonic()
        if done < total and now - self._last_progress < 30.0:
            return
        if done >= total:
            return
        self._last_progress = now
        self._progress_sent += 1
        _safe_emit(self._sig.progress.emit,
                   f"_Reading… {done * 100 // total} % ({done}/{total} "
                   f"requests)._")

    def run(self):
        png = None
        info: dict = {}
        crash = ""
        try:
            png = render_chart_png(self._series, self._start_ns, self._end_ns,
                                   self._timeout, self._window_label,
                                   self._yaxis, self._stale_after_s, info,
                                   self._token, detail=self._detail,
                                   max_workers=self._max_workers,
                                   budget=self._budget, n_bins=self._n_bins,
                                   dpi=self._dpi,
                                   progress_fn=self._progress,
                                   plan_fn=self._plan,
                                   log_fn=self._log_fn)
        except chart_history.PlotTooBig as e:
            crash = f"⚠ {e}"
        except Exception as e:  # noqa: BLE001 - the reply must still go out
            # Per-request and per-PV failures are handled inside chart_history,
            # so anything landing here is a fault in this program, not in the
            # archive. Saying "no archived data" would send the operator hunting
            # for a problem that is not theirs.
            crash = (f"⚠ I hit an internal error while drawing this "
                     f"({e.__class__.__name__}: {e}).")
            if self._log_fn:
                self._log_fn(f"  chart render failed: {e!r}")
        if self._token is not None and self._token.cancelled:
            # Taken back while it was running: send nothing at all. A picture
            # arriving after "cancelled" would be worse than the wait.
            _safe_emit(self._sig.done.emit, (self._token, {}, False, True))
            return
        body = self._body_md
        findings = info.get("findings", "")
        if crash:
            body += f"\n\n**{crash}**"
        elif findings:
            body += f"\n\n{findings}"
        elif png is None:
            body += "\n\n_No archived data in that window — text only._"
        if png is not None and info.get("note"):
            # Said in the message as well as on the picture: a chat client may
            # show the text before the image has loaded, and the warning is the
            # part that must not be missed.
            body += f"\n\n**⚠ {info['note']}**"
        elif png is not None and info.get("newest_ns"):
            body += (f"\n\n_Newest data point: "
                     f"{api.ns_to_prague(info['newest_ns']).strftime('%d.%m. %H:%M:%S')}._")
        text = re.sub(r"[*`_]", "", body)
        errors = self._hub.dispatch_chart(self._title, text, body, png)
        _safe_emit(self._sig.done.emit,
                   (self._token, errors, png is not None, False))


# ---------------------------------------------------------------------------
# Webex two-way command workers (bot mode only)
# ---------------------------------------------------------------------------

class _MeIdSignals(QObject):
    done = Signal(object)   # bot_person_id_or_None


class _MeIdWorker(QRunnable):
    """Resolve the bot's own personId (blocking HTTP call) off the UI thread."""

    def __init__(self, sig: _MeIdSignals, webex):
        super().__init__()
        self._sig = sig
        self._webex = webex

    def run(self):
        bot_id = self._webex.get_me_id()
        _safe_emit(self._sig.done.emit, bot_id)


class _CmdPollSignals(QObject):
    done = Signal(object)   # (new_items_oldest_first, newest_id_or_None)


class _CmdPollWorker(QRunnable):
    """Fetch room messages and return only those newer than last_id (oldest-first)."""

    def __init__(self, sig: _CmdPollSignals, webex, last_id):
        super().__init__()
        self._sig = sig
        self._webex = webex
        self._last_id = last_id

    def run(self):
        items = self._webex.fetch_messages(20)   # newest first
        newest_id = items[0]["id"] if items else None
        new = []
        for it in items:
            if it.get("id") == self._last_id:
                break
            new.append(it)
        new.reverse()   # oldest-first execution order
        _safe_emit(self._sig.done.emit, (new, newest_id))


class _TextReplyWorker(QRunnable):
    """Fire-and-forget markdown reply into the Webex room."""

    def __init__(self, webex, markdown: str):
        super().__init__()
        self._webex = webex
        self._markdown = markdown

    def run(self):
        self._webex.post_text(self._markdown)


# ---------------------------------------------------------------------------
# /change — an open question and the one step back
#
# Every other command is one self-contained line; this is the only one that
# prints a numbered list and then waits for an answer. The state that makes
# that possible is kept deliberately small: no timer, no thread, nothing on
# disk. A question is forgotten when it is answered, when /cancel drops it,
# when a later /change replaces it, and when it goes stale. Deliberately NOT
# when the same person types something else — looking the value up with
# /status before answering is the normal thing to do.
# ---------------------------------------------------------------------------

# How long a printed listing stays answerable. Long enough to walk to the
# machine and look at it, short enough that a number typed into the room
# tomorrow cannot land on a limit.
CHANGE_SESSION_TTL_S = 900


@dataclass
class _ChangeSession:
    """A question the bot asked one person and is waiting on.

    Three kinds, all answered the same way — a bare line in a one-to-one
    chat, or the line after a tag in a room:
      "limits"  a /change listing; `rows` are the numbered LimitRows
      "add"     /add found several archive names; `choices` are those names
      "remove"  /remove asks for `ano` before a PV goes
    """
    pv_name: str
    rows: list          # bot_commands.LimitRow, exactly as they were numbered
    asked_ns: int
    kind: str = "limits"
    choices: list = field(default_factory=list)

    def stale(self, now_ns: int) -> bool:
        return (now_ns - self.asked_ns) > CHANGE_SESSION_TTL_S * 1_000_000_000


# How many bot changes /undo can walk back through.
UNDO_DEPTH = 20

# The PVConfig fields each kind of chat change touches — what is snapshotted
# for /undo. The rule fields carry gate_pvs, which is also how undo tells a
# rule edit (rebuild the dependency dropdown) from a plain limit change.
_LIMIT_KEYS = ("alarm_low", "warn_low", "warn_high", "alarm_high", "profiles")
_RULE_KEYS = ("gate_pvs", "profiles")


@dataclass
class _UndoStep:
    """One change made from the chat, and what it takes to put it back.

    Only what the change touched is kept, so undoing a limit change does not
    also roll back an unrelated edit made in the window since.
      pv_fields  {pv name: {field: value BEFORE}} — PVConfig fields
      settings   {key: value BEFORE}
      added      PV names the change added (undo removes them)
      removed    [(index, pv dict)] the change removed (undo puts them back)
    """
    what: str           # the same wording the change itself was announced with
    email: str
    at_ns: int
    pv_fields: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    added: list = field(default_factory=list)
    removed: list = field(default_factory=list)


# Every alert sent (or held) and every change made from the chat, newest last.
# Local to this PC like the Log tab, but on disk, so /history still answers
# after a restart. Trimmed to HISTORY_KEEP lines when it grows past
# HISTORY_TRIM_AT.
HISTORY_FILE = api.APP_DIR / "bot_history.jsonl"
_HISTFILE_WARNED: list = []     # non-empty once a failed write was logged
HISTORY_KEEP = 2000
HISTORY_TRIM_AT = 2500


# ---------------------------------------------------------------------------
# Canteen menu (/food)
# ---------------------------------------------------------------------------

class _MenuSignals(QObject):
    done = Signal(object)   # (mode, cache_or_empty_dict, cookies, error_text)


def _menu_job(sig: _MenuSignals, settings: dict, mode: str):
    """The canteen menu off the UI thread. `mode` is one of:

        "load"   read the saved copy from disk (no portal, no credentials)
        "fetch"  sign in and read the portal, then write the copy
        "ask"    "fetch" for somebody asking in the chat: an expired sign-in is
                 renewed on the spot (edge_cdp.quiet_renew) and the read tried
                 again; what that did comes back as a fifth item
        "ping"   touch the portal so a borrowed session does not idle out
        "remind" read this week live and decide the morning lunch reminder;
                 the verdict comes back as {"lunch": verdict} in the cache slot

    A plain daemon thread rather than the thread pool, on purpose: this both
    talks to the portal and writes the scratch share, and QThreadPool waits for
    its runnables in its destructor — a job stuck on a dead share host would
    move the 48 s stall to app SHUTDOWN (see the shared_pvs module docstring).
    """
    cache, cookies, err, note = {}, "", "", ""
    try:
        if mode == "fetch":
            out: dict = {}
            cache, err = okbase_menu.refresh(settings, session_out=out)
            cookies = out.get("cookies", "")
        elif mode == "ask":
            import edge_cdp
            out = {}
            cache, err, note = edge_cdp.retry_signed_in(
                settings,
                lambda s: okbase_menu.refresh(s, session_out=out))
            cookies = out.get("cookies", "")
        elif mode == "ping":
            cookies, err = okbase_menu.keepalive(settings)
        elif mode == "remind":
            out = {}
            verdict, err = okbase_menu.check_lunch_today(settings, session_out=out)
            cookies = out.get("cookies", "")
            cache = {"lunch": verdict} if verdict else {}
        else:
            cache = okbase_menu.load_cache(settings)
    except Exception as e:  # noqa: BLE001 - must never reach the UI thread
        err = str(e)
    _safe_emit(sig.done.emit, (mode, cache, cookies, err, note))


class _OrderSignals(QObject):
    done = Signal(object)   # (outcome, cancelled, lang, cookies)


def _order_job(sig: "_OrderSignals", settings: dict, day, picks, clear: bool,
               lang: str, code: str = ""):
    """Signing up for lunch, or off it, away from the UI thread.

    Three portal requests back to back (read the week, save it, read it back),
    so it can take seconds. Same daemon thread as _menu_job and for the same
    reason: nothing here may be able to stall app shutdown.

    The one-time code is struck off through change_order's `authorise` hook, so
    it is spent only when the save is actually about to happen — a day the
    portal turns out to have closed costs no code.
    """
    out: dict = {}

    def attempt(s):
        o = okbase_menu.change_order(
            s, day, picks, clear, session_out=out,
            authorise=lambda: okbase_menu.spend_order_code(s, code))
        return o, o.error

    try:
        # An expired sign-in is renewed on the spot and the order tried once
        # more. No code is spent by the failed first try: it is struck off
        # only at the save, which an expired sign-in never reaches.
        import edge_cdp
        outcome, _err, note = edge_cdp.retry_signed_in(settings, attempt)
        if note and note != edge_cdp.SIGNED_IN_AGAIN and outcome.error:
            outcome.error = (f"{outcome.error} — signing in by itself did not "
                             f"work either: {note}")
    except Exception as e:  # noqa: BLE001 - must never reach the UI thread
        outcome = okbase_menu.OrderOutcome(day=day.isoformat(), error=str(e))
    _safe_emit(sig.done.emit,
               (outcome, clear, lang, out.get("cookies", "")))


# ---------------------------------------------------------------------------
# Monitor tab widget
# ---------------------------------------------------------------------------

class MonitorWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        cfg = load_config()
        self.settings = cfg["settings"]

        # --- shared PV list ------------------------------------------------
        # Resolved here, before _init_runtime() and PVTableModel(self.pvs, …),
        # so __init__ stays linear: no async list swap can race the optional
        # start-monitoring-on-launch below.
        self._shared_backed_up = False
        self._shared_write_fails = 0
        self._shared_timer = QTimer(self)
        self._shared_timer.setSingleShot(True)
        self._shared_timer.timeout.connect(self._flush_shared_write)
        self._local_timer = QTimer(self)
        self._local_timer.setSingleShot(True)
        self._local_timer.timeout.connect(self._flush_local_write)
        self._shared_sig = _SharedWriteSignals()
        self._shared_sig.done.connect(self._on_shared_write_done)

        if self.settings.get("shared_pv_list_enabled", True):
            choice = load_shared_pv_list(self.settings, cfg["pvs"])
        else:
            choice = PVListChoice(
                cfg["pvs"], False, None,
                ["Shared PV list is switched off in Settings — using this PC's "
                 "local list only."])
        self.shared_ok = choice.shared_ok        # write guard, see _schedule_shared_write
        self.shared_file: Optional[Path] = choice.path
        self._shared_mtime = choice.mtime
        self._shared_dirty = choice.seed_needed
        self._shared_log = choice.logs   # _log() needs self.log from _build_ui

        # Precedence, lowest to highest: DEFAULT_SETTINGS -> this PC's config ->
        # the share -> the build's channels. The share carries the group's
        # limits and pacing so they survive a fresh PC; the build's channels
        # must stay on top (they are the only usable credentials).
        if choice.settings:
            self.settings.update(choice.settings)
            self.settings.update(notify_provision.load())
        # The sensor-error table, built from the old two ceilings the first
        # time — after the share, so it carries the group's values.
        _seed_valid_ranges(self.settings)

        self.pvs: list[PVConfig] = [PVConfig.from_dict(d) for d in choice.pv_dicts]
        self.runtime: dict[str, PVRuntime] = {}
        self._all_channels: list[str] = []
        # Per-PV "Depends on" dropdowns (recreated on every model reset).
        self._dep_combos: dict[str, QComboBox] = {}
        # Clipboard for the right-click "Copy settings / Paste settings" feature.
        self._copied_settings: Optional[dict] = None
        self._copied_from: str = ""
        self._copied_desc: str = "settings"
        # Newest reading of every gate PV (monitored or not), held forward —
        # see _note_gate — so state-dependent thresholds can switch.
        self._gate_values: dict[str, Optional[float]] = {}
        # The graph-window pre-fill runs once per session, and only after the
        # first poll pass has landed: started alongside it, its ~4 requests
        # per PV queued in front of the poll and the table waited for them.
        self._history_seeded = False
        self._backfill_after_poll = False
        # Last known value of every set point PV (see _note_setpoint), held
        # forward: a set point is archived only when it changes.
        self._setpoint_values: dict[str, float] = {}
        self._poll_gen = 0
        self._poll_inflight = False
        self._poll_started_ns = 0   # when the in-flight pass was dispatched
        self._poll_zombies = 0      # passes written off by the watchdog
        self._gap_logged: set = set()   # PVs whose graph gap was already said
        self._history_warned = False    # the 'history is large' line, said once
        # Oldest archive timestamp the graph backfill has already fetched (0 =
        # nothing fetched yet). Launch only covers the visible graph window;
        # anything older is fetched on request, and this marks where that
        # on-request fetch has to start so nothing is downloaded twice.
        self._backfill_start_ns = 0
        self._backfill_inflight = False
        self._backfill_started_ns = 0   # when the in-flight fetch was dispatched
        # Data older than the kept history, read for a far-back X range (see
        # OLDER_MAX_POINTS). {name: (times_ns, values)}, covering
        # [_older_from_ns, _older_to_ns); _older_ver bumps on every change so
        # the graph's curve cache notices.
        self._older: dict = {}
        self._older_from_ns = 0
        self._older_to_ns = 0
        self._older_ver = 0
        # While a read runs: _older plus what that read has brought so far,
        # drawn in place of _older so the graph fills as the pieces arrive.
        # Emptied when the read lands; never counted as covered.
        self._older_preview: dict = {}
        self._older_inflight = False
        self._older_started_ns = 0
        self._older_want_ns = 0          # left edge of the latest X range set
        self._older_sig = None
        # Extra minutes to fetch once the first (visible-window) pass is drawn.
        self._backfill_followup_min = 0.0
        self._monitoring = False
        self._sim_timer: Optional[QTimer] = None
        self._resume_timer: Optional[QTimer] = None   # auto-resume after /stop <h>
        self._resume_at_ns = 0
        self._cmd_timer: Optional[QTimer] = None
        self._cmd_last_id = None
        self._cmd_primed = False
        self._cmd_handled_ids: deque = deque(maxlen=500)  # answered msg ids
        self._cmd_last_logged_error = ""
        self._cmd_bot_id = None
        self._cmd_poll_inflight = False
        self._cmd_poll_started_ns = 0   # when the in-flight poll was dispatched
        self._cmd_bot_id_inflight = False
        self._cmd_gen = 0
        self._cmd_backoff_until_ns = 0   # honour Webex 429 Retry-After
        # Plots still being fetched, newest last — what /cancel takes back.
        self._chart_jobs: list[_CancelToken] = []
        self._watchdog_fail_streak = 0   # consecutive fully-failed polls
        self._watchdog_bad = False       # True once the "no data" alert fired
        self._watchdog_since_ns = 0      # when the open episode's ALARM fired
        self._watchdog_last_alarm_ns = 0  # last ALARM or reminder sent
        self._watchdog_ok_since_ns = 0   # data flowing again since (0 = failing)
        self._watchdog_fail_since_ns = 0  # first fully-failed poll of the streak
        self._watchdog_last_ok_ns = 0    # when the last OK went out
        self._watchdog_quiet_logged = False  # quiet-window outage already logged
        self._watchdog_cause = ""            # why the current outage fails
        self._sys_alerts_ready = False   # system_alerts.json checked for once
        # Refresh watchdog — the program's own heartbeat, as opposed to the
        # data watchdog above (which is about the archiver answering). A poll
        # that never comes back leaves every number on screen, in the table and
        # in every /status reply exactly as it was, with nothing saying so.
        # These three fields are what turns that into something the operator
        # and the bot can both see.
        self._last_poll_ok_ns = 0        # when a pass last landed
        self._refresh_bad = False        # True once the marking went on
        self._refresh_bad_since_ns = 0   # when it was first noticed
        self._refresh_alert_sent = False  # …and once the chat was told as well
        # Memory watch (see MEM_LOG_INTERVAL_MS). The launch reading is the
        # baseline every later one is compared against, so growth over days is
        # a number and not an impression.
        self._mem_timer: Optional[QTimer] = None
        self._mem_start = memstats.read()
        self._mem_start_ns = api.now_ns()
        self._mem_warned_ns = 0
        # Canteen menu (/food). Kept in memory so answering costs nothing on the
        # UI thread — the file on the share exists for the standalone listener,
        # which is what answers while this app is closed.
        self._menu_cache: dict = {}
        self._menu_busy = False
        self._menu_started: Optional[datetime] = None   # when the running job began
        self._menu_refreshed_day = ""    # ISO date of the last successful fetch
        # Day the lunch reminder was decided — a backstop for okbase.json, so a
        # failed write cannot turn into a message every ten minutes.
        self._lunch_checked_day = ""
        self._menu_error = ""            # why the last attempt failed, for the chat
        self._menu_reply_pending = False  # a /food is waiting for the read
        self._menu_reply_args = ""
        self._menu_reply_suffix = ""     # e.g. the "pick with…" line under a list
        # When the running lunch-order job started, 0 = none. A stamp rather
        # than a busy flag so a job that dies silently cannot refuse every
        # later order until the app is restarted.
        self._order_job_ns = 0
        self._menu_doing = ""            # "fetch" / "ping" / "load" while running
        self._menu_last_check: Optional[datetime] = None
        self._menu_last_ok = False       # did the last contact with OKbase work
        # The last contact that actually SETTLED the question. None = never yet.
        # An unreachable portal leaves this alone: it is the difference between
        # "your sign-in is dead" and "I could not tell", and conflating them is
        # what sent a person off to re-paste a sign-in that was working.
        self._menu_last_decisive: Optional[bool] = None
        self._menu_timer: Optional[QTimer] = None
        # /change — the only command that asks a question and waits. One open
        # question per sender (keyed by e-mail), so two people can be changing
        # different PVs at once and a bare number can only ever answer the
        # question its own sender asked.
        self._change_pending: dict = {}
        # Bot changes, newest last — what /undo walks back through.
        self._undo_stack: list = []
        # /history: alerts and bot changes, mirrored from HISTORY_FILE.
        self._history: deque = deque(maxlen=HISTORY_KEEP)
        self._history_load()
        # Trips: every Warning/Alarm episode, kept on disk (trips.py), shown
        # in the Trips tab. Armed or not — the record is about the value.
        self._trips_init()

        self.hub = NotificationHub.from_settings(self.settings)
        self.evaluator = AlertEvaluator(self._eval_config())
        self._init_runtime()

        self._build_ui()
        self._prefetch_channels()
        self._start_cmd_listener()
        self._start_menu_watch()
        # Publish only a genuine seed (first run against a share with no list
        # yet). Republishing an unchanged list on every launch would bump the
        # mtime for everyone and trip a phantom conflict warning elsewhere.
        if self._shared_dirty:
            self._schedule_shared_write()

        # The environment variable is how remote_launcher.py asks for monitoring
        # on THIS launch only, without touching the saved setting — so a Webex
        # "/run" comes up armed while opening the app by hand still behaves the
        # way the Settings checkbox says.
        if (self.settings.get("start_monitoring_on_launch")
                or os.environ.get("DIAGNOSTIC_START_MONITORING") == "1"):
            self.toggle_monitoring(True)
        # Reading PVs is independent of the monitoring switch, so the poll loop
        # runs from launch (after the autostart above, which does its own first
        # poll, so the launch never fires two overlapping passes).
        self._start_polling()

    # --- setup ---------------------------------------------------------
    def _eval_config(self) -> EvalConfig:
        s = self.settings
        return EvalConfig(
            debounce_count=int(s["debounce_count"]),
            renotify_cooldown_minutes=float(s["renotify_cooldown_minutes"]),
            recovery_notify=bool(s["recovery_notify"]),
            settle_minutes=float(s.get("settle_minutes", 7.0)),
            stable_seconds=float(s.get("stable_seconds", 120)),
        )

    def _history_span_ns(self) -> int:
        """How far back the graph keeps readings, from the 'History kept' setting.

        This is the bound that matters. The old one was a sample count derived
        from the poll interval, which only made sense while the graph held one
        averaged point per poll; now that every archived reading is kept, the
        count depends on how fast each PV happens to be written and only the
        clock is the same for all of them.
        """
        return int(float(self.settings["history_minutes"]) * 60e9)

    def _history_cap(self) -> int:
        """Per-PV sample ceiling: the memory backstop behind the time bound.

        Only bites for a PV written far faster than anything measured here
        (HISTORY_ASSUMED_MAX_HZ is 5 Hz against a fastest-measured 1.9 Hz), and
        then it shortens that one PV's history rather than letting it grow
        without limit.
        """
        return min(HISTORY_HARD_CAP,
                   max(4096, int(float(self.settings["history_minutes"]) * 60
                                 * HISTORY_ASSUMED_MAX_HZ)))

    def _new_history(self) -> "_SampleHistory":
        return _SampleHistory(self._history_span_ns(), self._history_cap())

    def _warn_if_history_large(self) -> None:
        """Say it once when the kept readings stop being a rounding error.

        Not a failure — 12 h of the PVs monitored today is ~32 MB — but this
        app has run a PC out of memory before, so the number belongs where
        somebody will see it rather than only in a developer's head.
        """
        if self._history_warned:
            return
        total = self._history_bytes()
        if total >= HISTORY_TOTAL_WARN_BYTES:
            self._history_warned = True
            self._log(f"Graph history now holds {total / 1e6:.0f} MB of "
                      f"readings. Lower 'History kept (min)' in Settings if "
                      f"that is more than you need.")

    def _history_bytes(self) -> int:
        """What every PV's kept readings add up to, for the memory heartbeat."""
        return sum(getattr(rt.history, "nbytes", 0)
                   for rt in self.runtime.values())

    def _init_runtime(self):
        for pv in self.pvs:
            self.runtime[pv.name] = PVRuntime(history=self._new_history())

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        btn_row = QHBoxLayout()
        self.btn_monitor = _btn("▶ Start monitoring")
        self.btn_monitor.setCheckable(True)
        self.btn_monitor.setToolTip(
            "Arm/disarm alerting. PVs are polled and displayed at the "
            "configured interval either way; while armed, each reading is also "
            "evaluated against its thresholds and alerts are sent on committed "
            "state changes.")
        self.btn_monitor.clicked.connect(self.toggle_monitoring)
        btn_row.addWidget(self.btn_monitor)
        btn_row.addSpacing(8)

        tips = {
            "Add PV": "Browse the CPVA archiver channel list and add one or "
                      "more channels to monitor.",
            "Edit": "Open the selected PV to edit its name, units, group, "
                    "thresholds and valid range (same as double-clicking it).",
            "Learn selected": "Auto-compute Warning/Alarm thresholds for the "
                              "selected PV(s) from archiver history.",
            "Remove": "Delete the selected PV(s) from the monitor list. Does "
                      "not affect the archiver.",
            "Poll now": "Read every PV once immediately, without waiting for the "
                        "next scheduled poll. Works even while stopped.",
            "Simulate alert": "Inject a fake alarm for the selected PV to test "
                              "that notification channels are wired up "
                              "correctly. No real data is changed.",
            "Groups": "Organize PVs into groups and subgroups: rename, create "
                      "and drag PVs between them in one tree view.",
        }
        for label, slot in (("Add PV", self.add_pv),
                            ("Edit", self.edit_pv),
                            ("Groups", self.manage_groups),
                            ("Learn selected", self.learn_selected),
                            ("Remove", self.remove_pv),
                            ("Poll now", self.poll_now),
                            ("Simulate alert", self.simulate_alert)):
            b = _btn(label, SECONDARY_STYLE)
            b.setToolTip(tips[label])
            b.clicked.connect(slot)
            btn_row.addWidget(b)

        self.btn_sendplot = _btn("Send plot now", SECONDARY_STYLE)
        self.btn_sendplot.setToolTip(
            "Render a trend plot of the selected PV (or all PVs) right now and "
            "push it to the enabled notification channels, independently of any "
            "alert.")
        self.btn_sendplot.clicked.connect(self.send_plot_now)
        btn_row.addWidget(self.btn_sendplot)

        self.btn_settings = _btn("Settings", SECONDARY_STYLE)
        self.btn_settings.setToolTip(
            "Open Settings: notification channels (Teams/Email/Webex), polling "
            "and alert timing, and global valid-range defaults.")
        self.btn_settings.clicked.connect(self.open_settings)
        btn_row.addWidget(self.btn_settings)

        btn_row.addStretch()
        self._status_lbl = QLabel("")
        self._status_lbl.setStyleSheet("color:#555;")
        btn_row.addWidget(self._status_lbl)
        root.addLayout(btn_row)

        splitter = QSplitter(Qt.Vertical)

        # Filter over the PV table: hides rows, changes nothing.
        filt = QWidget()
        fl = QHBoxLayout(filt)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(6)
        fl.addWidget(QLabel("Filter"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("name, PV or group")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setFixedWidth(
            self.filter_edit.fontMetrics().horizontalAdvance(
                "name, PV or group") + 44)
        self.filter_edit.setToolTip(
            "Show only the rows whose display name, PV name or group contains "
            "this text (any case). Nothing is changed or stopped — the hidden "
            "PVs are still read and still alert.")
        fl.addWidget(self.filter_edit)
        self.filter_alarms = QCheckBox("Warning / Alarm only")
        self.filter_alarms.setStyleSheet(_CHK_STYLE)
        self.filter_alarms.setToolTip(
            "Show only the PVs that are in Warning or Alarm right now.")
        fl.addWidget(self.filter_alarms)
        self.filter_stale = QCheckBox("Not updating only")
        self.filter_stale.setStyleSheet(_CHK_STYLE)
        self.filter_stale.setToolTip(
            "Show only the PVs whose value has stopped updating, or that "
            "could not be read.")
        fl.addWidget(self.filter_stale)
        self.filter_count = QLabel("")
        self.filter_count.setStyleSheet("color:#555;")
        fl.addWidget(self.filter_count)
        fl.addStretch(1)
        table_box = QWidget()
        tbl = QVBoxLayout(table_box)
        tbl.setContentsMargins(0, 0, 0, 0)
        tbl.setSpacing(4)
        tbl.addWidget(filt)

        self.model = PVTableModel(self.pvs, self.runtime, self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.clicked.connect(self._on_table_clicked)
        self.table.doubleClicked.connect(self._on_table_double_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.verticalHeader().setVisible(False)
        self._keep_colour = _KeepColourWhenSelected(self.table)
        for c in (COL_STATE, COL_ALARM_STATUS):
            self.table.setItemDelegateForColumn(c, self._keep_colour)
        # Drag a row to reorder; the drop indicator's top edge decides where it
        # lands (drop into another group's block reassigns that group).
        self.table.setDragEnabled(True)
        self.table.setAcceptDrops(True)
        self.table.setDragDropMode(QAbstractItemView.InternalMove)
        self.table.setDefaultDropAction(Qt.MoveAction)
        self.table.setDragDropOverwriteMode(False)
        self.table.setDropIndicatorShown(True)
        hh = self.table.horizontalHeader()
        # Every column sizes to its longest value (incl. Display name and PV
        # name) so nothing is elided. "Depends on" hosts the rule dropdowns,
        # which ResizeToContents can't measure — its width is set explicitly
        # in _install_dep_combos from the widest dropdown.
        for c in range(len(COLS)):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(DEP_COL, QHeaderView.Interactive)
        # No empty grey strip at the right edge: the width the columns leave
        # over goes to "Depends on" (its dropdowns widen with it). Re-fitted
        # when the window changes size and when the filter hides rows (the
        # other columns then fit fewer, shorter names).
        self._dep_base_w = 0
        self._fill_timer = QTimer(self)
        self._fill_timer.setSingleShot(True)
        self._fill_timer.setInterval(0)
        self._fill_timer.timeout.connect(self._fill_table_width)
        self._fill_watch = _OnResize(self.table.viewport(),
                                     self._fill_timer.start)
        hh.sectionResized.connect(
            lambda c, _o, _n: c != DEP_COL and self._fill_timer.start())
        self.model.modelReset.connect(self._apply_group_spans)
        self.model.modelReset.connect(self._install_dep_combos)
        self._apply_group_spans()
        self._install_dep_combos()
        tbl.addWidget(self.table, 1)
        splitter.addWidget(table_box)
        # Re-applied after every poll too (dataChanged): a PV that leaves
        # Alarm drops out of "Warning / Alarm only" by itself.
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(0)
        self._filter_timer.timeout.connect(self._apply_table_filter)
        self.filter_edit.textChanged.connect(self._filter_timer.start)
        self.filter_alarms.toggled.connect(self._filter_timer.start)
        self.filter_stale.toggled.connect(self._filter_timer.start)
        self.model.modelReset.connect(self._filter_timer.start)
        self.model.dataChanged.connect(self._on_model_data_changed)

        self.graph = GraphPanel(self)
        self.graph.refresh_combo()
        splitter.addWidget(self.graph)
        splitter.setSizes([300, 360])
        root.addWidget(splitter, 1)

        # The message log lives in its own top-level "Log" tab (added in
        # main.py). It is still owned/written by this widget via _log(); we
        # just don't place it in the monitor layout. Qt reparents it when
        # main.py adds it to the tab bar.
        self.log = LogWidget()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._start_poll)

        self._mem_timer = QTimer(self)
        self._mem_timer.timeout.connect(self._log_memory)
        self._mem_timer.start(MEM_LOG_INTERVAL_MS)

        # Alerts that failed to go out, tried again a few times (see
        # _queue_resend). Checked every 20 s; the waits are minutes.
        self._resend_queue: list = []
        # PV name → [(t_ns, state)], state changes for the graph's alarm strip.
        self._state_log: dict = {}
        self._resend_timer = QTimer(self)
        self._resend_timer.timeout.connect(self._resend_due)
        self._resend_timer.start(20_000)

        # Morning digest: checked once a minute, sent once a day.
        self._digest_timer = QTimer(self)
        self._digest_timer.timeout.connect(self._digest_tick)
        self._digest_timer.start(60_000)

        self._update_status()
        for line in self._shared_log:
            self._log(line)
        self._shared_log.clear()
        if self.shared_ok and self.shared_file:
            self._log(f"Loaded {len(self.pvs)} PV(s) — SHARED list: "
                      f"{self.shared_file}")
        else:
            self._log(f"Loaded {len(self.pvs)} PV(s) — LOCAL list: {CONFIG_FILE}. "
                      f"PV changes will NOT be shared this session.")
        self._log(f"Local settings: {CONFIG_FILE}")
        self._log_memory()   # the baseline every later reading is compared to

    # --- helpers -------------------------------------------------------
    def _log(self, msg: str):
        now = datetime.now(api.TZ_PRAGUE)
        self.log.append_line(f"[{now.strftime('%H:%M:%S')}] {msg}")
        _write_log_file(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] {msg}")

    # --- /history: alerts sent or held, and changes made from the chat -----
    def _history_load(self):
        """Fill the in-memory history from HISTORY_FILE. A missing or damaged
        file is an empty history, never a failed launch."""
        self._history_disk_lines = 0
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except OSError:
            return
        self._history_disk_lines = len(lines)
        for ln in lines[-HISTORY_KEEP:]:
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            if isinstance(row, dict) and "t" in row:
                self._history.append(row)

    def _history_add(self, kind: str, text: str, pv: str = "",
                     who: str = ""):
        """One /history row: kind is alert | held | failed | change | test."""
        row = {"t": api.now_ns(), "kind": kind, "pv": pv, "text": text}
        if who:
            row["who"] = who
        self._history.append(row)
        # The write itself goes to the file-writer thread: the file sits
        # beside the exe, which can be on the share. /history answers from
        # memory either way; only a restart would miss a row that failed.
        path = HISTORY_FILE
        if self._history_disk_lines >= HISTORY_TRIM_AT:
            # Rewrite from memory, which already holds the newest
            # HISTORY_KEEP rows. Atomic, like the config.
            text = "".join(json.dumps(r, ensure_ascii=False) + "\n"
                           for r in self._history)
            self._history_disk_lines = len(self._history)

            def job():
                tmp = path.with_suffix(".tmp")
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, path)
        else:
            line = json.dumps(row, ensure_ascii=False) + "\n"
            self._history_disk_lines += 1

            def job():
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line)

        def guarded():
            try:
                job()
            except OSError as e:
                if not _HISTFILE_WARNED:
                    _HISTFILE_WARNED.append(True)
                    _write_log_file(f"History file could not be written: {e}")
        _io_submit(guarded)

    def _channel_summary(self) -> str:
        chans = []
        if self.hub.teams_enabled and self.hub.teams.is_configured():
            chans.append("Teams")
        if self.hub.email_enabled and self.hub.email.is_configured():
            chans.append("Email")
        if self.hub.webex_enabled and self.hub.webex.is_configured():
            chans.append("Webex")
        return ", ".join(chans) if chans else "no channels"

    def _update_status(self):
        state = "MONITORING" if self._monitoring else "stopped (reading only)"
        # The share state stays visible, not just logged once at launch: while
        # it reads LOCAL ONLY every PV edit is silently kept off the share.
        if not self.settings.get("shared_pv_list_enabled", True):
            share = "local list"
        elif self.shared_ok:
            share = "shared"
        else:
            share = "LOCAL ONLY (not sharing)"
        # Data faults belong in the always-visible line, not only in the table:
        # a PV that stopped updating is easy to scroll past.
        n_frozen = sum(1 for pv in self.pvs
                       if (rt := self.runtime.get(pv.name)) is not None
                       and rt.frozen)
        frozen = f"  ·  ⚠ {n_frozen} {FROZEN_LABEL}" if n_frozen else ""
        # The program having stopped reading outranks everything else on this
        # line — while it is true, none of the other figures mean anything.
        if self._refresh_bad:
            when = (api.ns_to_prague(self._last_poll_ok_ns).strftime("%H:%M:%S")
                    if self._last_poll_ok_ns else "never")
            frozen = (f"  ·  ⚠ {NOT_REFRESHED_LABEL.upper()} "
                      f"(last read {when})") + frozen
        # Memory belongs in the always-visible line for the same reason as the
        # frozen count: on a program left running for weeks it is the figure
        # nobody thinks to check until the PC will not start anything.
        snap = memstats.read()
        mem = f"  ·  {memstats.short_line(snap)}" if snap is not None else ""
        if snap is not None and snap.sys_commit_pct >= MEM_WARN_PCT:
            mem += "  ⚠"
        self._status_lbl.setText(
            f"{state}  ·  {len(self.pvs)} PV(s)  ·  every "
            f"{self.settings['poll_interval_s']}s  ·  {self._channel_summary()}"
            f"  ·  {share}{frozen}{mem}")
        self._status_lbl.setToolTip(
            "mem — memory this program has been promised by Windows (its "
            "commit size), with the part actually held in RAM in brackets.\n"
            "PC — how much of the whole computer's commit limit (RAM + page "
            "file) is promised to all programs together. When this reaches "
            "100 % nothing new can start on the PC, even if RAM looks free.\n"
            "The Log tab records both every half hour, with the growth since "
            "this program started.")

    def _log_memory(self):
        """Write the memory figures to the log, with the growth since launch.

        Doubles as this program's heartbeat: a line every half hour is proof it
        is still running through a quiet spell with no alerts, and the series
        of lines is the only record that says whether its memory use settles
        (normal) or keeps climbing (a leak worth chasing).
        """
        snap = memstats.read()
        if snap is None:
            return
        since = self._mem_start.proc_commit if self._mem_start else None
        up = fmt_duration((api.now_ns() - self._mem_start_ns) / 1e9)
        # Name the graph history's share separately. It is the one part that
        # grows with how long the program has been open, so in the series of
        # these lines it is what tells "settling in" from "climbing".
        kept = sum(len(rt.history) for rt in self.runtime.values())
        hist = (f" Graph history {self._history_bytes() / 1e6:.0f} MB "
                f"({kept:,} readings).")
        self._log(f"{memstats.long_line(snap, since)} Running for {up}.{hist}")
        self._warn_if_history_large()
        if snap.sys_commit_pct >= MEM_WARN_PCT:
            now = api.now_ns()
            if now - self._mem_warned_ns >= MEM_WARN_REPEAT_NS:
                self._mem_warned_ns = now
                self._log(
                    f"⚠ This PC has promised {snap.sys_commit_pct:.0f}% of its "
                    f"memory limit ({memstats.fmt(snap.sys_commit_limit)}). "
                    "Close what is not needed or restart the PC — near 100 % "
                    "Windows can no longer start new programs.")
        self._update_status()

    def persist(self):
        """Save locally (debounced briefly) and publish to the share
        (debounced longer)."""
        timer = getattr(self, "_local_timer", None)
        if timer is None:
            self._flush_local_write()
        else:
            timer.start(LOCAL_WRITE_DEBOUNCE_MS)
        self._schedule_shared_write()

    def _flush_local_write(self):
        """Write the local config now (the snapshot is taken here, so the
        newest state always wins)."""
        timer = getattr(self, "_local_timer", None)
        if timer is not None:
            timer.stop()
        # Snapshot here, write on the file-writer thread (_io_submit).
        data = copy.deepcopy({
            "version": 1,
            "settings": self.settings,
            "pvs": [pv.to_dict() for pv in self.pvs],
        })
        _io_submit(lambda: save_config(data))

    # --- shared PV list publishing --------------------------------------
    def _schedule_shared_write(self):
        """Mark the shared list dirty and (re)arm the trailing debounce."""
        if not (self.shared_ok and self.shared_file):
            return          # THE WRITE GUARD — see load_shared_pv_list
        self._shared_dirty = True
        self._shared_timer.start(SHARED_WRITE_DEBOUNCE_MS)

    def _flush_shared_write(self, blocking: bool = False):
        """Publish the current list to the share on a background thread."""
        if not (self.shared_ok and self.shared_file and self._shared_dirty):
            return
        # Snapshot on the UI thread so the worker never walks a list that the
        # user is editing underneath it.
        payload = [pv.to_dict() for pv in self.pvs]
        settings = shared_settings_subset(self.settings)
        path, expect = self.shared_file, self._shared_mtime
        self._shared_dirty = False
        need_backup = not self._shared_backed_up
        self._shared_backed_up = True
        sig, host = self._shared_sig, socket.gethostname()

        def run():
            # The one-time backup is a share read + write too: on this thread,
            # not the window's, and always before the write it protects from.
            if need_backup:
                try:
                    shared_pvs.backup_once(path)
                except Exception as e:  # noqa: BLE001
                    _write_log_file(f"Shared PV list backup failed: {e!r}")
            _shared_write_job(sig, path, payload, settings, host, expect)
        t = threading.Thread(target=run, daemon=True, name="shared-pv-write")
        t.start()
        if blocking:
            # Bounded, and the thread is a daemon: a share that has gone away
            # cannot hold the app open.
            t.join(5.0)

    def _on_shared_write_done(self, result):
        ok, mtime, was_stale, err = result
        if ok:
            self._shared_mtime = mtime
            self._shared_write_fails = 0
            if was_stale:
                self._log("Shared PV list had been changed by another PC since "
                          "this copy read it — your version won (last writer "
                          "wins). The previous version is in "
                          f"{shared_pvs.BACKUP_FILENAME}.")
            return
        self._shared_dirty = True       # retry on the next change
        self._shared_write_fails += 1
        self._log(f"Could not publish the shared PV list: {err}")
        if self._shared_write_fails >= 3:
            # Typically a permissions problem or a vanished share; stop retrying
            # rather than logging this every couple of seconds.
            self.shared_ok = False
            self._shared_dirty = False
            self._log("Giving up on the shared PV list for this session — PV "
                      "changes stay local. Check the share and restart.")
            self._update_status()

    def shutdown(self):
        """Called by the main window on close; state is also saved per-change."""
        _APP_CLOSING.set()      # running archive reads stop at their next request
        self.timer.stop()
        if self._mem_timer is not None:
            self._mem_timer.stop()
        # Every other timer too: one of them firing during the blocking final
        # save below would start new work in a window that is going away.
        for name in ("_resume_timer", "_menu_timer", "_sim_timer",
                     "_resend_timer", "_digest_timer"):
            t = getattr(self, name, None)
            if t is not None:
                try:
                    t.stop()
                except RuntimeError:
                    pass        # already deleted with its parent
        self._stop_cmd_listener()
        self._trips_save(force=True)    # open trips go on after a restart
        self.persist()
        self._flush_local_write()       # the debounced local save, now
        _io_drain(5.0)                  # …and every queued file write with it
        self._shared_timer.stop()       # don't let the debounce race the close
        self._flush_shared_write(blocking=True)

    # --- table filter ---------------------------------------------------
    def _filter_active(self) -> bool:
        return bool(self.filter_edit.text().strip()
                    or self.filter_alarms.isChecked()
                    or self.filter_stale.isChecked())

    def _on_model_data_changed(self, *_a):
        if self._filter_active():
            self._filter_timer.start()

    def _row_passes(self, pv) -> bool:
        text = self.filter_edit.text().strip().lower()
        if text:
            hay = " ".join(str(x or "") for x in (
                pv.display_name, pv.name, getattr(pv, "group", ""),
                getattr(pv, "subgroup", ""))).lower()
            if text not in hay:
                return False
        rt = self.runtime.get(pv.name)
        if self.filter_alarms.isChecked():
            level = rt.display_level(True) if rt else None
            if level not in (AlertLevel.WARNING, AlertLevel.ALARM):
                return False
        if self.filter_stale.isChecked():
            not_updating = bool(rt and (rt.frozen or rt.last_error
                                        or rt.bad_data)) or rt is None \
                or self.model.stale
            if not not_updating:
                return False
        return True

    def _apply_table_filter(self):
        """Hide the rows the filter leaves out; a (sub)group header stays
        only while one of its PVs is shown."""
        disp = self.model._display
        active = self._filter_active()
        shown = [True] * len(disp)
        if active:
            for r, (kind, ref) in enumerate(disp):
                if kind == "pv":
                    shown[r] = self._row_passes(ref)
            # Headers: shown when a PV row below them (up to the next header
            # of the same or a higher level) is shown.
            for r, (kind, _ref) in enumerate(disp):
                if kind not in ("header", "subheader"):
                    continue
                any_pv, any_row = False, False
                for r2 in range(r + 1, len(disp)):
                    k2 = disp[r2][0]
                    if k2 == "header" or (kind == "subheader"
                                          and k2 == "subheader"):
                        break
                    if k2 == "pv":
                        any_row = True
                        any_pv = any_pv or shown[r2]
                # A collapsed group has no PV rows under it: judge it by its
                # PVs in the list itself.
                if not any_row:
                    any_pv = self._collapsed_group_passes(kind, _ref)
                shown[r] = any_pv
        for r, ok in enumerate(shown):
            if self.table.isRowHidden(r) == ok:
                self.table.setRowHidden(r, not ok)
        n_pv = sum(1 for k, _ in disp if k == "pv")
        n_shown = sum(1 for (k, _), ok in zip(disp, shown) if k == "pv" and ok)
        self.filter_count.setText(
            f"{n_shown} of {n_pv} shown" if active else "")

    def _collapsed_group_passes(self, kind, ref) -> bool:
        if kind == "header":
            pvs = [p for p in self.pvs if (p.group or "") == ref]
        else:
            g, sg = ref
            pvs = [p for p in self.pvs if (p.group or "") == g
                   and (getattr(p, "subgroup", "") or "") == sg]
        return any(self._row_passes(p) for p in pvs)

    def _apply_group_spans(self):
        """Make each (sub)group-header row span the table width from the name
        column on — the On/Show cells stay separate so the header's group-wide
        Show checkbox remains clickable."""
        self.table.clearSpans()
        for r, (kind, _ref) in enumerate(self.model._display):
            if kind in ("header", "subheader"):
                self.table.setSpan(r, COL_NAME, 1, len(COLS) - COL_NAME)

    # --- "Depends on" rule dropdowns ------------------------------------
    def _install_dep_combos(self):
        """(Re)create the per-row rule dropdown in the 'Depends on' column.

        Every PV with dependency rules gets one. 'Automatic (…)' follows
        whichever rule currently matches the dependency values and shows its
        name; picking a rule (or 'Global') pins that threshold set until the
        user changes it again. Model resets destroy index widgets, so this is
        reconnected to modelReset."""
        self._dep_combos = {}
        for r, (kind, ref) in enumerate(self.model._display):
            if kind != "pv" or not (ref.gate_pvs and ref.profiles):
                continue
            self._make_dep_combo(ref, r)
        self._refresh_dep_combos()
        self._fit_dep_column()

    def _make_dep_combo(self, pv: PVConfig, row: int):
        """Build one PV's rule dropdown and put it in its table cell."""
        rt = self.runtime.get(pv.name)
        if rt is not None and rt.dep_view is not None and not (
                -1 <= rt.dep_view < len(pv.profiles)):
            rt.dep_view = None    # rules changed under a stale pin
        combo = _NoWheelComboBox()
        combo.addItem("")         # 'Automatic (…)' — text kept fresh below
        combo.addItem("Global")
        for i, prof in enumerate(pv.profiles):
            combo.addItem(_profile_item_text(pv, i, prof))
        view = rt.dep_view if rt is not None else None
        combo.setCurrentIndex(
            0 if view is None else (1 if view == -1 else view + 2))
        combo.setToolTip(
            "Threshold set in force for this PV.\n"
            "Automatic — the first rule whose dependency conditions match "
            "wins; otherwise the Global limits.\n"
            "Pick a rule to pin its limits unconditionally, or pick "
            "Global to force the global limits. Your choice sticks until "
            "you change it.")
        combo.currentIndexChanged.connect(
            lambda idx, name=pv.name: self._on_dep_combo_changed(name, idx))
        self.table.setIndexWidget(self.model.index(row, DEP_COL), combo)
        self._dep_combos[pv.name] = combo
        return combo

    def _rebuild_dep_combo(self, pv: PVConfig):
        """Re-create (or remove) just this PV's rule dropdown after its rules
        were edited — the other rows keep theirs."""
        row = next((r for r, (kind, ref) in enumerate(self.model._display)
                    if kind == "pv" and ref is pv), None)
        old = self._dep_combos.pop(pv.name, None)
        if row is None:
            return
        idx = self.model.index(row, DEP_COL)
        if old is not None:
            self.table.setIndexWidget(idx, None)   # deletes the old widget
        if pv.gate_pvs and pv.profiles:
            self._make_dep_combo(pv, row)
            self._refresh_dep_combos([pv])
        self._fit_dep_column()

    def _fit_dep_column(self):
        # Width: widest dropdown, but never narrower than the plain-text rows
        # (PVs with a dependency PV but no rules still render text there).
        w = max([c.sizeHint().width() for c in self._dep_combos.values()]
                or [0])
        w = max(w, self.table.sizeHintForColumn(DEP_COL))
        if w:
            self._dep_base_w = w + 8
            self.table.setColumnWidth(DEP_COL, w + 8)
            if hasattr(self, "_fill_timer"):
                self._fill_timer.start()
        if self._dep_combos:
            h = max(c.sizeHint().height() for c in self._dep_combos.values())
            vh = self.table.verticalHeader()
            if vh.defaultSectionSize() < h:
                vh.setDefaultSectionSize(h)

    def _fill_table_width(self):
        """Give the width left over by the other columns to "Depends on",
        never less than its own contents (a narrow window scrolls)."""
        hh = self.table.horizontalHeader()
        base = self._dep_base_w or hh.sectionSize(DEP_COL)
        others = sum(hh.sectionSize(c) for c in range(len(COLS))
                     if c != DEP_COL and not hh.isSectionHidden(c))
        want = max(base, self.table.viewport().width() - others)
        if hh.sectionSize(DEP_COL) != want:
            self.table.setColumnWidth(DEP_COL, want)

    def _active_limits_label(self, pv: PVConfig, rt: Optional[PVRuntime]) -> str:
        """Short name of the threshold set in force, for the 'Automatic (…)'
        item."""
        active = rt.active_profile if rt else None
        if active is None:
            return "Global"
        return ((active.get("label") or "").strip()
                or _profile_rule_text(pv, active) or "rule")

    def _refresh_dep_combos(self, pvs=None):
        """Keep the dropdowns' 'Automatic (…)' text and styling in sync with
        the rule currently in force (called after each poll and on pin
        changes). Only what actually changed is touched: a stylesheet set on
        every poll restyled every dropdown in the table for nothing."""
        for pv in (self.pvs if pvs is None else pvs):
            combo = self._dep_combos.get(pv.name)
            if combo is None:
                continue
            rt = self.runtime.get(pv.name)
            text = f"Automatic ({self._active_limits_label(pv, rt)})"
            if combo.itemText(0) != text:
                combo.setItemText(0, text)
            view = rt.dep_view if rt is not None else None
            pinned = view is not None
            if combo.property("_dep_pinned") is pinned:
                continue
            combo.setProperty("_dep_pinned", pinned)
            color = " color:#0D47A1;" if pinned else ""
            weight = " font-weight:600;" if pinned else ""
            combo.setStyleSheet(
                "QComboBox { padding:1px 6px;" + color + weight + " }")

    def _on_dep_combo_changed(self, name: str, idx: int):
        rt = self.runtime.get(name)
        pv = next((p for p in self.pvs if p.name == name), None)
        if rt is None or pv is None:
            return
        rt.dep_view = None if idx == 0 else (-1 if idx == 1 else idx - 2)
        self._reevaluate_pv(pv, rt)   # State shows the pinned limits at once
        self._refresh_dep_combos([pv])
        self.model.refresh_pv(pv)
        self.graph.refresh_data()
        if rt.dep_view is None:
            self._log(f"{pv.display_name}: limits follow the active rule "
                      "(Default).")
        elif rt.dep_view == -1:
            self._log(f"{pv.display_name}: limits pinned to Global.")
        else:
            self._log(f"{pv.display_name}: limits pinned to "
                      f"'{_profile_item_text(pv, rt.dep_view, pv.profiles[rt.dep_view])}'.")

    def _selected_pv(self) -> Optional[PVConfig]:
        rows = self.table.selectionModel().selectedRows()
        for idx in rows:
            pv = self.model.pv_at_row(idx.row())
            if pv is not None:
                return pv
        return None

    def _selected_pvs(self) -> list[PVConfig]:
        rows = sorted(self.table.selectionModel().selectedRows(),
                      key=lambda x: x.row())
        out = [self.model.pv_at_row(i.row()) for i in rows]
        return [pv for pv in out if pv is not None]

    def _valid_range(self, pv: PVConfig):
        """Effective (min, max) sanity range: the PV's own override, side by
        side, else the Settings row it falls under."""
        glo, ghi, _ = self._global_valid_range(pv)
        lo = pv.valid_min if pv.valid_min is not None else glo
        hi = pv.valid_max if pv.valid_max is not None else ghi
        return lo, hi

    def _global_valid_range(self, pv: PVConfig, units: Optional[str] = None,
                            group: Optional[str] = None) -> tuple:
        """(min, max, row name) from Settings → Sensor-error ranges.
        `units` / `group` stand in for values still being typed in Edit PV."""
        return valid_range_for(
            self.settings, pv.group if group is None else group,
            pv.subgroup, self._pv_units_of(pv) if units is None else units)

    def _pv_units_of(self, pv: PVConfig) -> str:
        """The PV's unit: what the archiver reports, else the configured one."""
        rt = self.runtime.get(pv.name)
        return (rt.current_units if rt and rt.current_units else pv.units) or ""

    def _gate_pv_names(self) -> set[str]:
        """Every dependency PV referenced by a monitored PV (may or may not
        itself be in the monitored list)."""
        names: set[str] = set()
        for pv in self.pvs:
            names.update(g for g in pv.gate_pvs if g)
            if pv.setpoint_pv:
                names.add(pv.setpoint_pv)
        return names

    def _gate_value(self, name: str) -> Optional[float]:
        """Value in force of a gate PV: its newest reading, held forward
        (see `_note_gate`); a monitored PV's average only before the first
        pass has been seen."""
        val = self._gate_values.get(name)
        if val is not None:
            return val
        rt = self.runtime.get(name)
        return rt.current_value if rt is not None else None

    def _note_gate(self, name: str, res) -> None:
        """Keep the value in force of a dependency PV from this pass's answer.

        HighPowerStatus, LowPowerStatus, PumpON are archived only when they
        change, so the poll window usually holds no reading of them: the
        averaged value is None while the archiver's sample from before the
        window sits in the graph pairs. Until 18 Nov 2026 the average was
        used, every rule on such a PV failed to match and the Global limits
        were in force nearly all the time. Same rule as `_note_setpoint`: the
        newest reading wins (not an average — while the shot rate changes, an
        average of two rates matches neither rule), and a pass that brings
        nothing keeps the last known value."""
        if res is None:
            return
        val, pairs = res[0], res[6]
        times, values = pairs
        if len(values):
            val = float(values[int(np.argmax(times))])
        if val is not None:
            self._gate_values[name] = float(val)

    def _match_profile(self, pv: PVConfig) -> Optional[dict]:
        """The conditional profile in force for this PV right now, or None if
        the global thresholds apply.

        Automatic (nothing pinned): the first rule whose conditions match wins.
        A rule pinned in the 'Depends on' dropdown applies unconditionally —
        its thresholds are in force regardless of the dependency values.
        Pinning 'Global' forces the global thresholds regardless of the
        rules."""
        if not pv.gate_pvs or not pv.profiles:
            return None
        rt = self.runtime.get(pv.name)
        view = rt.dep_view if rt is not None else None
        if view is not None:
            if 0 <= view < len(pv.profiles):
                prof = pv.profiles[view]
                if PVConfig.profile_thresholds(prof).is_active():
                    return prof
            return None      # Global pinned (or pinned rule has no limits set)
        gate_values = [self._gate_value(g) for g in pv.gate_pvs]
        return pv.match_profile(gate_values)

    def _active_thresholds(self, pv: PVConfig) -> Thresholds:
        """The threshold set in force for this PV right now: the first matching
        conditional profile's set, else the default set."""
        prof = self._match_profile(pv)
        return pv.profile_thresholds(prof) if prof is not None else pv.thresholds()

    @staticmethod
    def _limits_label(pv: PVConfig, prof: Optional[dict]) -> str:
        """Human name of a threshold set, for the log and the table."""
        if prof is None:
            return "Global"
        return ((prof.get("label") or "").strip()
                or _profile_rule_text(pv, prof) or "rule")

    @staticmethod
    def _limits_key(pv: PVConfig, prof: Optional[dict]) -> str:
        """Comparable identity of the threshold set in force, so a change
        between two polls can be spotted. Keyed on the numbers, not on the
        rule's position in the list: editing an unrelated rule then must not
        read as a switch, while an edit that really moves a limit does."""
        thr = pv.profile_thresholds(prof) if prof is not None else pv.thresholds()
        return "|".join("" if b is None else f"{b:g}" for b in
                        (thr.alarm_low, thr.warn_low, thr.warn_high,
                         thr.alarm_high))

    def _check_limits_change(self, pv: PVConfig, rt: PVRuntime,
                             now: int) -> None:
        """Open the alerting grace when a PV's limits in force have changed.

        A conditional rule swaps the whole band the instant its dependency PVs
        move — the shot rate drops, high power goes off, the chillers are being
        switched off at the end of the day while the hall keeps running. The
        measured value is still where the old band left it, so without this the
        switch itself raises an alarm (and a recovery a few minutes later, when
        the next dependency change hands out yet another band). Neither message
        says anything about the machine.

        So: no alerting for `rule_change_grace_minutes` after every change, and
        if nothing had been announced yet the alert state starts clean, so the
        wait cannot be followed by an 'all clear' for an alarm nobody ever saw.
        A value that still misses the new band when the wait is over alerts
        then, in the ordinary way.
        """
        key = self._limits_key(pv, rt.active_profile)
        if rt.grace_until_ns and not rt.in_grace(now):
            rt.grace_until_ns = 0           # the wait is over — arm again
            rt.grace_reason = ""
        if not rt.limits_key:
            rt.limits_key = key             # first pass: nothing to compare to
            return
        if key == rt.limits_key:
            return
        was = rt.limits_key
        rt.limits_key = key
        try:
            grace_s = float(self.settings.get(
                "rule_change_grace_minutes", 20.0)) * 60.0
        except (TypeError, ValueError):
            grace_s = 1200.0
        label = self._limits_label(pv, rt.active_profile)
        if grace_s <= 0:
            self._log(f"{pv.display_name}: limits changed to {label} "
                      f"({was} → {key}).")
            return
        rt.grace_until_ns = now + int(grace_s * 1e9)
        rt.grace_reason = f"now {label}"
        if rt.alert.first_notified_ns == 0:
            # Nothing was ever sent about the old limits, so there is no
            # episode to keep open — and no recovery owed for it either.
            rt.alert = AlertState()
            rt.notify_status = ""
            rt.notify_error = ""
        self._log(f"{pv.display_name}: limits changed to {label} — alerting "
                  f"held until "
                  f"{api.ns_to_prague(rt.grace_until_ns).strftime('%H:%M:%S')} "
                  f"while the value follows.")

    def learn_selected(self):
        pvs = self._selected_pvs()
        if not pvs:
            QMessageBox.information(self, "Learn selected",
                                    "Select one or more PVs first.")
            return
        params = _LearnParamsDialog(self, len(pvs))
        if params.exec() != QDialog.Accepted:
            return
        days, warn_k, alarm_k = params.values()
        self._log(f"Batch learn: {len(pvs)} PV(s), {days} d.")
        self._batch = _BatchLearnController(self, pvs, days, warn_k, alarm_k)
        self._batch.start()

    def _prefetch_channels(self):
        sig = _ChannelsSignals(self)
        sig.done.connect(self._on_channels)
        sig.error.connect(lambda e: self._log(f"Channel prefetch failed: {e}"))
        self._chan_sig = sig
        QThreadPool.globalInstance().start(
            _ChannelsWorker(sig, float(self.settings["http_timeout_s"])))

    def _on_channels(self, channels):
        self._all_channels = channels
        self._log(f"Channel list loaded ({len(channels)} channels).")

    # --- PV management -------------------------------------------------
    def add_pv(self):
        dlg = PVBrowserDialog(self, self._all_channels,
                              float(self.settings["http_timeout_s"]))
        if not self._all_channels and dlg._all:
            self._all_channels = dlg._all
        if dlg.exec() == QDialog.Accepted:
            existing = {p.name for p in self.pvs}
            added = 0
            for name in dlg.selected:
                if name in existing:
                    continue
                pv = PVConfig(name=name)        # disabled until learned/set
                self.pvs.append(pv)
                self.runtime[pv.name] = PVRuntime(history=self._new_history())
                added += 1
            if added:
                self._recluster()
                self.model.reset()
                self.graph.refresh_combo()
                self.persist()
                self._update_status()
                self._log(f"Added {added} PV(s). Edit to set/learn thresholds, "
                          "then tick 'On'.")

    def edit_pv(self):
        pv = self._selected_pv()
        if not pv:
            QMessageBox.information(self, "Edit PV", "Select a PV first.")
            return
        before = (pv.name, pv.display_name, pv.group, pv.subgroup)
        dlg = PVEditDialog(self, pv)
        if dlg.exec() == QDialog.Accepted:
            if (pv.name, pv.display_name, pv.group, pv.subgroup) != before:
                # Its place in the table or its name changed: rebuild the rows.
                self._recluster()
                self.model.reset()
                self.graph.refresh_combo()
                self.graph.refresh_data()
            else:
                self._apply_pv_edit(pv)   # same row: update it in place
            self.persist()
            self._log(f"Updated {pv.display_name}.")

    def _on_table_clicked(self, index):
        """Single click: the eye column toggles graph visibility; clicking a
        group/subgroup header row folds/unfolds it."""
        if not index.isValid():
            return
        if index.column() == COL_SHOW:
            self.model.toggle_show(index.row())
            return
        kind = self.model._display[index.row()][0]
        if kind in ("header", "subheader"):
            self.model.toggle_collapse(index.row())

    def _on_table_double_clicked(self, index):
        """Double-click a threshold cell to edit limits in a popup; any other
        PV cell opens the full PV editor."""
        kind = self.model._display[index.row()][0] if index.isValid() else None
        if kind != "pv" or index.column() == COL_SHOW:
            return   # header rows fold on single click; the eye just toggles
        if index.column() in THR_COLS:
            self.edit_thresholds(self.model.pv_at_row(index.row()))
        else:
            self.edit_pv()

    def edit_thresholds(self, pv: Optional[PVConfig]):
        """Popup limits editor (default set + conditional rules) for one PV.

        Same underlying data as the full PV editor, so edits made here also show
        up there. The new limits are judged against the current reading at
        once; a new dependency PV's value arrives with the next poll."""
        if pv is None:
            return
        dlg = ThresholdsPopup(self, pv)
        if dlg.exec() == QDialog.Accepted:
            self._apply_pv_edit(pv)
            self.persist()
            self._log(f"Updated limits for {pv.display_name}.")

    # --- copy / paste settings ----------------------------------------
    # Fields carried by a full copy/paste: limits, dependency gating and valid
    # range. Identity (name/display_name/group), the enabled flag and
    # learned-history stats stay with each target PV. Partial copies (submenu)
    # carry only a subset of these keys, or a single conditional rule.
    # _GATING_KEYS also includes the Global row (warn/alarm) so pasting
    # dependencies+rules doesn't leave the target's fallback limits stale.
    _COPY_KEYS = ("units", "warn_low", "warn_high", "alarm_low", "alarm_high",
                  "gate_pvs", "profiles", "valid_min", "valid_max")
    _GLOBAL_KEYS = ("warn_low", "warn_high", "alarm_low", "alarm_high")
    _VALID_KEYS = ("valid_min", "valid_max")
    _GATING_KEYS = ("gate_pvs", "profiles", "warn_low", "warn_high",
                    "alarm_low", "alarm_high")

    def _show_context_menu(self, pos):
        idx = self.table.indexAt(pos)
        pv = self.model.pv_at_row(idx.row()) if idx.isValid() else None
        targets = self._selected_pvs()
        menu = QMenu(self)

        act_edit = menu.addAction("Edit")
        act_edit.setEnabled(pv is not None)
        menu.addSeparator()

        copy_menu = menu.addMenu("Copy settings")
        copy_menu.setEnabled(pv is not None)
        copy_actions = {}   # QAction -> (keys, profile_index)
        if pv is not None:
            copy_actions[copy_menu.addAction("All settings")] = \
                (self._COPY_KEYS, None)
            copy_menu.addSeparator()
            copy_actions[copy_menu.addAction("Global limits (warn/alarm)")] = \
                (self._GLOBAL_KEYS, None)
            copy_actions[copy_menu.addAction("Valid range")] = \
                (self._VALID_KEYS, None)
            act = copy_menu.addAction("Dependencies && all rules (incl. values)")
            act.setEnabled(bool(pv.gate_pvs or pv.profiles))
            copy_actions[act] = (self._GATING_KEYS, None)
            if pv.profiles:
                copy_menu.addSeparator()
                for i, prof in enumerate(pv.profiles):
                    act = copy_menu.addAction(
                        f"Rule: {_profile_item_text(pv, i, prof)}")
                    copy_actions[act] = (None, i)

        paste_label = "Paste settings"
        if self._copied_settings is not None:
            paste_label = (f"Paste {self._copied_desc} from "
                           f"{self._copied_from} → {len(targets)} PV(s)")
        act_paste = menu.addAction(paste_label)
        act_paste.setEnabled(self._copied_settings is not None and bool(targets))
        menu.addSeparator()
        act_remove = menu.addAction("Remove")
        act_remove.setEnabled(bool(targets))

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == act_edit and pv is not None:
            dlg = PVEditDialog(self, pv)
            if dlg.exec() == QDialog.Accepted:
                self._recluster()
                self.model.reset()
                self.graph.refresh_combo()
                self.persist()
                self._log(f"Updated {pv.display_name}.")
        elif chosen in copy_actions and pv is not None:
            keys, prof_idx = copy_actions[chosen]
            self._copy_pv_settings(pv, keys=keys, profile_index=prof_idx)
        elif chosen == act_paste:
            self._paste_pv_settings(targets)
        elif chosen == act_remove:
            self.remove_pv()

    def _copy_pv_settings(self, pv: PVConfig, keys=None, profile_index=None):
        """Fill the clipboard from ``pv``. Either a set of plain attribute
        ``keys``, or one conditional rule (``profile_index``) together with the
        dependency PVs its conditions are aligned to."""
        d = pv.to_dict()
        if profile_index is not None:
            prof = d["profiles"][profile_index]
            self._copied_settings = {
                "gate_pvs": copy.deepcopy(d["gate_pvs"]),
                "_profile": copy.deepcopy(prof),
            }
            self._copied_desc = (f"rule '{_profile_item_text(pv, profile_index, prof)}'")
        else:
            keys = tuple(keys or self._COPY_KEYS)
            self._copied_settings = {k: copy.deepcopy(d[k]) for k in keys}
            self._copied_desc = {
                self._COPY_KEYS: "all settings",
                self._GLOBAL_KEYS: "global limits",
                self._VALID_KEYS: "valid range",
                self._GATING_KEYS: "dependencies, rules & global values",
            }.get(keys, "settings")
        self._copied_from = pv.display_name
        self._log(f"Copied {self._copied_desc} from {pv.display_name}.")

    def _paste_pv_settings(self, targets: list[PVConfig]):
        if not self._copied_settings or not targets:
            return
        prof = self._copied_settings.get("_profile")
        names = ", ".join(pv.display_name for pv in targets)
        detail = ""
        if prof is not None:
            detail = ("\n\nThe rule is merged into each PV's rule list "
                      "(replacing a same-label rule if present) and the "
                      "dependency PVs are set to the copied ones.")
        if QMessageBox.question(
                self, "Paste settings",
                f"Apply {self._copied_desc} copied from {self._copied_from} "
                f"to {len(targets)} PV(s)?{detail}\n\n{names}") \
                != QMessageBox.Yes:
            return
        for pv in targets:
            for k, v in self._copied_settings.items():
                if k != "_profile":
                    setattr(pv, k, copy.deepcopy(v))
            if prof is not None:
                self._merge_profile(pv, copy.deepcopy(prof))
        self._recluster()
        self.model.reset()
        self.graph.refresh_combo()
        self.persist()
        self._log(f"Pasted {self._copied_desc} from {self._copied_from} onto "
                  f"{len(targets)} PV(s).")

    @staticmethod
    def _merge_profile(pv: PVConfig, prof: dict):
        """Insert one conditional rule: replace the target's rule with the same
        label (if any), otherwise append it."""
        label = (prof.get("label") or "").strip()
        for i, existing in enumerate(pv.profiles):
            if label and (existing.get("label") or "").strip() == label:
                pv.profiles[i] = prof
                return
        pv.profiles.append(prof)

    def remove_pv(self):
        pv = self._selected_pv()
        if not pv:
            return
        if QMessageBox.question(self, "Remove PV",
                                f"Remove {pv.display_name}?") != QMessageBox.Yes:
            return
        self.pvs.remove(pv)
        self.runtime.pop(pv.name, None)
        self.trip_rec.stop(pv.name, api.now_ns(), "PV removed")
        self._trips_save()
        self.model.reset()
        self.graph.refresh_combo()
        self.persist()
        self._update_status()
        self._log(f"Removed {pv.display_name}.")

    def _recluster(self):
        """Reorder self.pvs so each group's PVs are contiguous, and within a
        group each subgroup's PVs are contiguous too.

        Group/subgroup order follows first appearance; order inside a subgroup
        is preserved. This keeps the header view coherent after edits/drops.
        """
        buckets: dict[str, dict[str, list]] = {}
        order: list[str] = []
        for pv in self.pvs:
            if pv.group not in buckets:
                buckets[pv.group] = {}
                order.append(pv.group)
            sub = buckets[pv.group]
            sub.setdefault(pv.subgroup, []).append(pv)
        self.pvs[:] = [pv for g in order
                       for pvs in buckets[g].values() for pv in pvs]

    def drop_pvs(self, names: list[str], target_disp: int):
        """Move dragged PVs (by name) to a display row; adopt that spot's group.

        target_disp is an index into the model's display rows (the drop
        indicator sits *above* that row). Landing on/above a group header puts
        the PVs at that group's top; landing just below a group's last row keeps
        them in that group.
        """
        moving_names = set(names)
        moving = [p for p in self.pvs if p.name in moving_names]  # original order
        if not moving:
            return
        disp = self.model._display
        n = len(disp)
        cur = disp[target_disp] if 0 <= target_disp < n else None

        anchor = None          # insert immediately before this PV
        after = None           # ...or immediately after this PV
        if cur is None:                                   # dropped past the end
            group = self.pvs[-1].group if self.pvs else ""
            subgroup = self.pvs[-1].subgroup if self.pvs else ""
        elif cur[0] == "pv":                              # before a PV row
            anchor = cur[1]
            group, subgroup = anchor.group, anchor.subgroup
        elif cur[0] == "subheader":                       # top of that subgroup
            group, subgroup = cur[1]
            nxt = disp[target_disp + 1] if target_disp + 1 < n else None
            anchor = nxt[1] if nxt and nxt[0] == "pv" else None
        else:                                             # on a group header
            prev = disp[target_disp - 1] if target_disp - 1 >= 0 else None
            if prev is None or prev[0] != "pv":           # top of the first group
                group, subgroup = cur[1], ""
                nxt = disp[target_disp + 1] if target_disp + 1 < n else None
                anchor = nxt[1] if nxt and nxt[0] == "pv" else None
            else:                                         # end of the prior group
                after = prev[1]
                group, subgroup = after.group, after.subgroup

        reduced = [p for p in self.pvs if p.name not in moving_names]
        for p in moving:
            p.group = group
            p.subgroup = subgroup

        if anchor is not None and anchor.name not in moving_names:
            idx = reduced.index(anchor)
        elif after is not None and after.name not in moving_names:
            idx = reduced.index(after) + 1
        else:                                             # end of the target group
            idxs = [i for i, p in enumerate(reduced)
                    if p.group == group and p.subgroup == subgroup] \
                or [i for i, p in enumerate(reduced) if p.group == group]
            idx = (idxs[-1] + 1) if idxs else len(reduced)

        reduced[idx:idx] = moving
        self.pvs[:] = reduced
        self._recluster()
        self.model.reset()
        self.graph.refresh_combo()
        self.persist()

    _CMD_KEYS = ("webex_enabled", "webex_mode", "webex_bot_token", "webex_rooms",
                 "webex_commands_enabled", "webex_command_poll_s",
                 "webex_command_allowlist")

    _MENU_KEYS = ("okbase_enabled", "okbase_base_url", "okbase_username",
                  "okbase_password", "okbase_session_cookie",
                  "okbase_canteen_id", "okbase_refresh_hour",
                  "okbase_keepalive_min")

    def _cmd_settings_snapshot(self) -> str:
        return json.dumps({k: self.settings.get(k) for k in self._CMD_KEYS},
                          sort_keys=True, default=str)

    def _menu_settings_snapshot(self) -> str:
        return json.dumps({k: self.settings.get(k) for k in self._MENU_KEYS},
                          sort_keys=True, default=str)

    def _share_settings_snapshot(self) -> tuple:
        return (str(self.settings.get("shared_pv_list_path", "")),
                bool(self.settings.get("shared_pv_list_enabled", True)))

    def open_settings(self):
        before = self._cmd_settings_snapshot()
        menu_before = self._menu_settings_snapshot()
        share_before = self._share_settings_snapshot()
        dlg = SettingsDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.hub = NotificationHub.from_settings(self.settings)
            self.evaluator = AlertEvaluator(self._eval_config())
            span, cap = self._history_span_ns(), self._history_cap()
            for rt in self.runtime.values():
                rt.history = _history_retune(rt.history, span, cap)
            self.timer.setInterval(int(self.settings["poll_interval_s"] * 1000))
            # A widened graph window asks for data further back than launch
            # fetched, so top the history up now.
            self.ensure_window_backfilled()
            # Only restart the Webex command listener when its own settings
            # changed (or it isn't running) — a needless restart re-primes and
            # briefly drops commands for no reason.
            if self._cmd_settings_snapshot() != before or self._cmd_timer is None:
                self._start_cmd_listener()
            # New canteen credentials are worth trying at once: the operator has
            # just typed them in and wants to know whether they work.
            if self._menu_settings_snapshot() != menu_before:
                self._menu_refreshed_day = ""
                # The old verdict was about the old sign-in. Leaving it standing
                # is what made a freshly pasted session look dead: /food kept
                # printing "the sign-in has expired" under a menu that could by
                # then be read perfectly well.
                self._menu_error = ""
                # Arm the clock, then fetch NOW. Not _start_menu_watch(): that
                # takes the single job slot with a "load" and the fetch — the
                # whole point of having just typed the credentials in — would be
                # dropped, leaving the operator to wait 30 s to learn nothing.
                self._arm_menu_timer()
                self._menu_tick()
            self.persist()
            if self._share_settings_snapshot() != share_before:
                # Re-pointing must not publish this copy's in-memory list into a
                # file it has never read — that is exactly the clobber the write
                # guard exists to prevent. Swapping self.pvs live would also race
                # the runtime/model/graph while a poll may be mid-pass, so the
                # new location is picked up on the next launch.
                self.settings["_shared_pv_root_cache"] = ""
                self._shared_timer.stop()
                self._shared_dirty = False
                self.shared_ok = False
                self._log("Shared PV list location changed. Restart Diagnostic "
                          "to load from the new location — until then this copy "
                          "will not publish any PV-list changes.")
            self._update_status()
            self._log("Settings saved.")

    # --- monitoring loop ----------------------------------------------
    def _start_polling(self):
        """Start the always-on poll loop.

        Polling is not part of the monitoring switch: the table and the graph
        show live values whether or not alerting is armed. Only threshold
        evaluation, alert dispatch and the data watchdog follow the switch.
        """
        self.timer.setInterval(int(self.settings["poll_interval_s"] * 1000))
        self.timer.start()
        if not self._monitoring:      # armed launches already did both
            self._request_backfill()
            self._start_poll()

    def _request_backfill(self):
        """Pre-fill the graph window once per session, right after the next
        poll pass lands (see _history_seeded)."""
        if not self._history_seeded:
            self._history_seeded = True
            self._backfill_after_poll = True

    def toggle_monitoring(self, on: bool):
        # Any explicit start/stop cancels a pending timed auto-resume.
        self._cancel_resume()
        self._monitoring = on
        self.model.monitoring = on
        self.btn_monitor.setChecked(on)
        self.btn_monitor.setText("⏹ Stop monitoring" if on else "▶ Start monitoring")
        self.btn_monitor.setStyleSheet(STOP_BUTTON_STYLE if on else BUTTON_STYLE)
        # Polling itself never stops (see _start_polling): the table keeps
        # showing live values either way. This switch only controls threshold
        # evaluation and alert dispatch.
        if on:
            self._log("Monitoring started — thresholds are now evaluated and "
                      "alerts will be sent.")
            # Pressing Stop then Start is what anyone tries first when the
            # values look stuck, so let it actually cure a wedged pass instead
            # of waiting out the watchdog in _start_poll. A pass that really is
            # still running is discarded by the generation check, so at worst
            # this costs one duplicate fetch. The graph history is already
            # there after the first start; fetching it again was thrown away.
            self._poll_inflight = False
            self._request_backfill()
            self._start_poll()
        else:
            # Drop any half-finished alert episode so a later start doesn't
            # resume from a state that was never re-evaluated meanwhile.
            for rt in self.runtime.values():
                rt.alert = AlertState()
                rt.notify_status = ""
                rt.notify_error = ""
            self._watchdog_fail_streak = 0
            self._watchdog_bad = False
            self._watchdog_since_ns = 0
            self._watchdog_last_alarm_ns = 0
            self._watchdog_ok_since_ns = 0
            self._watchdog_fail_since_ns = 0
            self._watchdog_last_ok_ns = 0
            self._watchdog_quiet_logged = False
            self._watchdog_cause = ""
            self._log("Monitoring stopped — values keep updating, but no "
                      "thresholds are evaluated and no alerts are sent.")
        self.model.refresh_all()
        self._update_status()
        # Tell anyone outside this process — remote_launcher.py waits on exactly
        # this before it answers "running and tracking". Every route into the
        # switch passes through here (button, autostart, /start, auto-resume),
        # so there is one writer and it cannot report a state that is not real.
        write_run_status(monitoring=on)

    def _cancel_resume(self):
        if self._resume_timer is not None:
            self._resume_timer.stop()
            self._resume_timer = None
        self._resume_at_ns = 0

    def pause_monitoring(self, hours: float):
        """Stop monitoring and auto-resume after `hours` (used by /stop <h>)."""
        self.toggle_monitoring(False)     # this clears any previous resume timer
        ms = max(1, int(hours * 3600 * 1000))
        self._resume_at_ns = api.now_ns() + int(hours * 3600 * 1e9)
        self._resume_timer = QTimer(self)
        self._resume_timer.setSingleShot(True)
        self._resume_timer.timeout.connect(self._auto_resume)
        self._resume_timer.start(ms)
        until = api.ns_to_prague(self._resume_at_ns).strftime("%Y-%m-%d %H:%M")
        self._log(f"Monitoring paused for {hours:g} h (auto-resume {until}).")

    def _auto_resume(self):
        self._resume_timer = None
        self._resume_at_ns = 0
        self._log("Auto-resume timer fired.")
        self.toggle_monitoring(True)
        if self.hub.webex.can_listen():
            self._reply("▶ Monitoring auto-resumed (scheduled /stop elapsed).")

    def manage_groups(self):
        dlg = GroupsDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        assignments = dlg.result_assignments()
        by_name = {p.name: p for p in self.pvs}
        new_order: list[PVConfig] = []
        for name, group, subgroup in assignments:
            pv = by_name.pop(name, None)
            if pv is None:
                continue
            pv.group = group
            pv.subgroup = subgroup
            new_order.append(pv)
        new_order += list(by_name.values())   # safety net: never lose a PV
        self.pvs[:] = new_order
        self._recluster()
        self.model.reset()
        self.graph.refresh_combo()
        self.persist()
        self._log("Groups updated.")

    def poll_now(self):
        self._log("Manual poll.")
        self._poll_inflight = False   # an explicit poll must never be skipped
        self._start_poll()

    # --- graph history backfill ----------------------------------------
    def _backfill_history(self):
        """Pre-fill each PV's history with archive data covering the *visible*
        graph window, so the plot shows that window right away instead of only
        samples collected since monitoring started.

        Deliberately only the visible window: the archiver serves at most one
        hour per request, so a wider span means one request per hour per PV and
        the graph stayed empty for tens of seconds on every launch. Older data
        is fetched only when asked for -- see extend_backfill().
        """
        self._run_backfill(float(self.settings["graph_window_minutes"]),
                           "Fetching archive history for the graph window…")
        # Nothing needs history beyond the visible window any more: the
        # "not updating" check only looks at the newest sample's timestamp.
        # (It used to fetch frozen_after_minutes of extra history to arm the
        # value-unchanged half of the check, which is gone.)
        self._backfill_followup_min = 0.0

    def extend_backfill(self, minutes: Optional[float] = None):
        """Fetch archive data older than what the graph already holds.

        Called when the user asks to see further back (widening the graph
        window, or the graph's own "Load older data" item). Only the span that
        is not covered yet is fetched, so nothing is downloaded twice.
        """
        if minutes is None:
            minutes = float(self.settings["history_minutes"])
        self._run_backfill(minutes,
                           f"Fetching {minutes / 60.0:g} h of older archive "
                           f"data for the graph…", extend=True)

    def ensure_window_backfilled(self):
        """Fetch older data if the visible window now reaches further back than
        what has been fetched so far (the user widened the graph window)."""
        mins = float(self.settings["graph_window_minutes"])
        need = api.now_ns() - int(mins * 60e9)
        if self._backfill_start_ns and need < self._backfill_start_ns:
            self.extend_backfill(mins)
        if mins > float(self.settings["history_minutes"]):
            # Past what the history keeps: read the rest as older data.
            self.ensure_view_loaded(need)

    # --- data older than the kept history, for a far-back X range ----------
    def _held_from_ns(self) -> int:
        """Where the live history starts: the latest of the PVs' oldest
        readings, so every PV is covered from here on (now, if none has
        any)."""
        oldest = [rt.history.oldest_ns for rt in self.runtime.values()
                  if rt.history]
        return max(oldest) if oldest else api.now_ns()

    def ensure_view_loaded(self, lo_ns: int):
        """Read from the archive whatever part of [lo_ns, now] neither the
        live history nor the older data already holds — called when the
        graph's X axis is set or zoomed out to reach further back.

        Not bounded by "History kept": that setting is what the program keeps
        for itself, and a range the user asks to see is read regardless. One
        missing stretch is read at a time; when it lands this is called again
        for the same range, so a second stretch (the gap that opens as the live
        history moves on) follows by itself."""
        if not self.pvs:
            return
        now = api.now_ns()
        lo_ns = max(int(lo_ns), now - int(OLDER_MAX_DAYS * 86_400e9))
        self._older_want_ns = lo_ns
        if self._older_inflight:
            if now - self._older_started_ns < OLDER_STALL_NS:
                return          # picked up again when the running read lands
            self._log("⚠ Reading older data stalled — starting a fresh one.")
            self._older_inflight = False
        held = self._held_from_ns()
        slack = int(60e9)
        if lo_ns >= held - slack:
            return
        if not self._older_to_ns:
            piece = (lo_ns, held)
        elif lo_ns < self._older_from_ns - slack:
            piece = (lo_ns, self._older_from_ns)
        elif held - self._older_to_ns > 2 * slack:
            piece = (self._older_to_ns, held)
        else:
            return
        self._start_older_read(*piece)

    def _start_older_read(self, start: int, end: int):
        names = [pv.name for pv in self.pvs]
        ranges = {pv.name: self._valid_range(pv) for pv in self.pvs}
        sig = _BackfillSignals(self)
        sig.log.connect(self._log)
        sig.progress.connect(self._on_older_progress)
        sig.partial.connect(lambda snap, s=sig: self._on_older_partial(snap, s))
        sig.done.connect(sig.deleteLater)   # see _start_poll
        sig.done.connect(lambda res, s=start, e=end, g=sig:
                         self._on_older(res, s, e, g))
        self._older_sig = sig
        self._older_inflight = True
        self._older_started_ns = api.now_ns()
        span = (f"{api.ns_to_prague(start).strftime('%d.%m. %H:%M')} – "
                f"{api.ns_to_prague(end).strftime('%d.%m. %H:%M')}")
        self._older_span_text = span
        self.graph.set_loading_note(
            f"Loading older data from the archive ({span})…")
        self._log(f"Reading older data for the graph: {span}, "
                  f"{len(names)} PV(s).")
        QThreadPool.globalInstance().start(_BackfillWorker(
            sig, names, start, end, float(self.settings["http_timeout_s"]),
            ranges, OLDER_MAX_POINTS, self._archive_read_workers(),
            full=True, label="Older data", preview_s=OLDER_PREVIEW_S))

    # Long archive reads (graph history, older data) get their own, smaller cap
    # than the poll: 24 parallel answers of up to 32 MB each were gigabytes in
    # flight and made the window stutter, and the measured throughput is best
    # at about 10–16 parallel requests anyway (chart_history).
    ARCHIVE_READ_WORKERS = 10

    def _archive_read_workers(self) -> int:
        return max(1, min(self.ARCHIVE_READ_WORKERS,
                          int(self.settings.get("poll_max_workers", 24))))

    @staticmethod
    def _merge_older(old, t, v):
        """Older data already held + newly read readings, sorted and reduced."""
        if old is not None:
            t = np.concatenate((old[0], t))
            v = np.concatenate((old[1], v))
            order = np.argsort(t, kind="stable")
            t, v = t[order], v[order]
        if t.size > OLDER_MAX_POINTS:
            t, v = _envelope(t, v, OLDER_MAX_POINTS)
        return t, v

    def _on_older_partial(self, snap: dict, sig=None):
        """Draw what the running older-data read has brought so far."""
        if not self._older_inflight or (sig is not None
                                        and sig is not self._older_sig):
            return      # a read that was replaced or has already landed
        preview = {}
        for name, pairs in snap.items():
            if pairs is None or not len(pairs[0]):
                continue
            preview[name] = self._merge_older(self._older.get(name), *pairs)
        if not preview:
            return
        self._older_preview = preview
        self._older_ver += 1
        # The curves' data only: refresh_data falls back to a full redraw when
        # the picture's shape changed. A full redraw every few seconds for the
        # whole length of a multi-day read was the graph's worst stutter.
        self.graph.refresh_data()

    def _on_older_progress(self, seen: int, total: int):
        if not self._older_inflight:
            return
        pct = seen * 100 // max(1, total)
        self.graph.set_loading_note(
            f"Loading older data from the archive "
            f"({getattr(self, '_older_span_text', '')}) — {pct} %")

    def _on_older(self, results: dict, start: int, end: int, sig=None):
        if sig is not None and sig is not self._older_sig:
            # A read written off as stalled, landing late: its flag was already
            # handed to the read that replaced it, and clearing it here would
            # let a duplicate start while that one runs.
            return
        self._older_inflight = False
        self.graph.set_loading_note("")
        if self._older_preview:
            # The final result replaces the snapshots exactly.
            self._older_preview = {}
            self._older_ver += 1
            if not results:
                self.graph.redraw()
        if not results:
            # Not marked as covered, so setting the range again retries it —
            # but not by itself, or an archiver that is down would be asked
            # over and over.
            self._log("Older data: nothing could be read from the archive for "
                      "that range. Set the X range again to retry.")
            return
        for name, pairs in results.items():
            if pairs is None or not len(pairs[0]):
                continue
            self._older[name] = self._merge_older(self._older.get(name),
                                                  *pairs)
        self._older_from_ns = min(start, self._older_from_ns or start)
        self._older_to_ns = max(end, self._older_to_ns)
        self._older_ver += 1
        mb = sum(t.nbytes + v.nbytes for t, v in self._older.values()) / 1e6
        self._log(f"Older data loaded for {len(results)} PV(s) "
                  f"({mb:.0f} MB held).")
        self.graph.redraw()
        # The range may still have a missing stretch (or was moved further
        # back while this one was being read).
        QTimer.singleShot(0, lambda: self.ensure_view_loaded(
            self._older_want_ns))

    def _run_backfill(self, minutes: float, message: str, extend: bool = False):
        names = [pv.name for pv in self.pvs]
        if not names:
            return
        if self._backfill_inflight:
            # Same watchdog as _start_poll: a fetch that never reports back
            # would wedge this flag True forever, and from then on the graph
            # could never load history again — every attempt would only repeat
            # the line below. A full history fetch is chunked by the hour and
            # can legitimately run for minutes, so the cut-off is generous.
            if api.now_ns() - self._backfill_started_ns < int(600e9):
                self._log("Archive history is still being fetched — wait for "
                          "it to finish.")
                return
            self._log("⚠ Archive history fetch stalled — starting a fresh one.")
            self._backfill_inflight = False
        # Never keep more than the history buffer can hold.
        minutes = min(float(minutes), float(self.settings["history_minutes"]))
        end = api.now_ns()
        start = end - int(minutes * 60e9)
        if extend:
            # Only the still-missing older part: the newer part is already in
            # memory, and re-fetching it would cost the same as the first pass.
            end = self._backfill_start_ns or end
            if start >= end:
                self._log("The graph already holds that much history.")
                return
        ranges = {pv.name: self._valid_range(pv) for pv in self.pvs}
        sig = _BackfillSignals(self)
        sig.log.connect(self._log)
        sig.done.connect(sig.deleteLater)   # see _start_poll
        sig.done.connect(lambda res, g=sig: self._on_backfill(res, g))
        self._backfill_sig = sig           # keep signals alive while running
        self._backfill_inflight = True
        self._backfill_started_ns = api.now_ns()
        self._backfill_start_ns = min(start, self._backfill_start_ns or start)
        QThreadPool.globalInstance().start(_BackfillWorker(
            sig, names, start, end, float(self.settings["http_timeout_s"]),
            ranges, self._history_cap(), self._archive_read_workers()))
        self._log(message)

    def _on_backfill(self, results: dict, sig=None):
        if sig is not None and sig is not self._backfill_sig:
            return      # a stalled fetch landing late — see _on_older
        self._backfill_inflight = False
        filled = 0
        for name, pairs in results.items():
            rt = self.runtime.get(name)
            if rt is None or pairs is None:
                continue
            t, v = pairs
            if not len(t):
                continue
            # Everything older than what live polling already holds goes in
            # front of it. The buffer drops the overlap, keeps the order, and
            # if the two together overrun the cap it is this older block that
            # gets reduced — never the live tail.
            if rt.history.prepend_samples(t, v):
                filled += 1
        if filled:
            self._log(f"Backfilled graph history for {filled} PV(s) "
                      f"({self._history_bytes() / 1e6:.0f} MB of readings held).")
            self.graph.redraw()
        self._warn_if_history_large()
        # Arm the frozen check right after the graph is up (see
        # _backfill_history). Deferred by a tick so this pass is fully settled.
        if self._backfill_followup_min:
            mins = self._backfill_followup_min
            self._backfill_followup_min = 0.0
            QTimer.singleShot(0, lambda: self.extend_backfill(mins))

    def _start_poll(self):
        # Runs on every tick, including the ones that give up below: this is the
        # heartbeat that notices the values have stopped moving.
        self._check_refresh_health()
        monitored = {pv.name for pv in self.pvs}
        names = [pv.name for pv in self.pvs]
        if not names:
            return
        # If the previous pass is still fetching, let it finish instead of
        # invalidating it — otherwise a pass slower than the poll interval
        # means no result ever lands and the table stays on "no data".
        if self._poll_inflight:
            # Watchdog — same failure and the same cure as the Webex command
            # listener (see _poll_commands). A pass that never reports back
            # (thread-pool starvation, a network stall over a screen lock or
            # a sleeping WiFi link) wedges this flag True forever: every tick
            # from then on only logs the skip below, the table and the graph
            # stay on the last good pass, and /status keeps repeating those
            # stale numbers. Stop/Start monitoring does not clear the flag, so
            # without this there is no way back short of restarting the app.
            # Once the in-flight pass has outlived any plausible completion
            # time, write it off and start a fresh one; the generation bump a
            # few lines down discards the lost pass if it ever does land.
            timeout = float(self.settings.get("http_timeout_s", 10.0))
            poll_s = max(1, int(self.settings.get("poll_interval_s", 30)))
            max_wait_ns = int(max(poll_s * 5, timeout * 3 + 15) * 1e9)
            waited_s = (api.now_ns() - self._poll_started_ns) / 1e9
            if api.now_ns() - self._poll_started_ns < max_wait_ns:
                self._log("Previous poll still fetching — skipping this tick "
                          "(raise Concurrent fetches or the poll interval).")
                return
            self._poll_zombies += 1
            self._log(f"⚠ PV poll stalled for {waited_s:.0f}s — starting a "
                      f"fresh one (self-healing; {self._poll_zombies} pass(es) "
                      f"lost since launch). If this keeps repeating, the "
                      f"archiver or the network is not answering.")
            self._poll_inflight = False
        # Also fetch any gate PV that isn't already monitored, so its value is
        # available this pass to switch state-dependent thresholds.
        names += [g for g in sorted(self._gate_pv_names()) if g not in monitored]
        ranges = {pv.name: self._valid_range(pv) for pv in self.pvs}
        # Where each PV's graph history currently ends, so a pass that follows
        # a skipped one can reach back and close the gap instead of leaving a
        # hole nothing will ever fill (see POLL_GAP_MAX_WINDOWS).
        newest = {n: getattr(rt.history, "newest_ns", 0)
                  for n, rt in self.runtime.items()}
        self._poll_gen += 1
        gen = self._poll_gen
        self._poll_inflight = True
        self._poll_started_ns = api.now_ns()
        sig = _PollSignals(self)
        # Every poll makes one of these, and a poll happens for as long as the
        # app is open. Parented to the widget they would ALL still be alive a
        # week later (tens of thousands of them, plus the connection each one
        # holds) — a slow, invisible climb in the app's memory. deleteLater is
        # connected first so it is queued before the result handler runs; Qt
        # only performs the delete once the current event is finished, so the
        # handler below still gets its data.
        sig.done.connect(sig.deleteLater)
        sig.done.connect(lambda res, g=gen: self._poll_done(res, g))
        self._poll_sig = sig   # stale after the delete; only kept as a handle
        QThreadPool.globalInstance().start(
            _PollWorker(sig, names, dict(self.settings), ranges, newest))

    def _poll_done(self, results: dict, gen: int):
        if gen != self._poll_gen:
            # Stale results (stop/restart, written-off pass) are dropped — and
            # must not clear the flag: it belongs to the pass still running,
            # which would otherwise be thrown away in turn by the next tick.
            return
        self._poll_inflight = False
        self._on_poll(results)

    def _store_readings(self, pv: PVConfig, rt: PVRuntime, pairs, val, now: int):
        """Put this pass's archive readings into the PV's graph history.

        Everything the archiver returned in range, not the average: a dip that
        lasts one reading is exactly what the average hides. The overlap
        between consecutive passes is dropped inside the buffer.

        A PV that answered with no usable timestamps still gets its one
        averaged point, so a channel the archiver reports oddly keeps a curve
        instead of a blank graph.
        """
        t, v = pairs if pairs is not None else (_EMPTY_T, _EMPTY_V)
        if t.size == 0:
            if val is not None:
                rt.history.append((rt.last_update_ns, val))
            return
        before = getattr(rt.history, "newest_ns", 0)
        rt.history.append_samples(t, v)
        # A pass is skipped when the previous one is still fetching, and the
        # fetch only reaches back POLL_GAP_MAX_WINDOWS. Past that the readings
        # are gone for good, so say so once rather than leaving an unexplained
        # hole in the curve.
        if before:
            gap_s = (int(t[0]) - before) / 1e9
            limit = 2.0 * float(self.settings["sample_window_s"])
            if gap_s > limit and pv.name not in self._gap_logged:
                self._gap_logged.add(pv.name)
                self._log(f"Graph gap on {pv.display_name}: "
                          f"{fmt_duration(gap_s)} with no readings kept — a "
                          f"poll pass was skipped. Use 'Load older data from "
                          f"archive' to fill it in.")

    def _reevaluate_pv(self, pv: PVConfig, rt: Optional[PVRuntime] = None,
                       now: Optional[int] = None):
        """Work out which limits are in force for ``pv`` and how its current
        reading sits against them; returns those limits.

        The poll runs this for every PV. An edit runs it straight away for the
        one PV it touched, so the State column shows the new verdict at once
        instead of up to a poll interval later. Never raises an alert itself."""
        if rt is None:
            rt = self.runtime.get(pv.name)
            if rt is None:
                return pv.thresholds()
        if now is None:
            now = api.now_ns()
        val = rt.current_value
        prev_prof = rt.active_profile
        if (rt.limits_key and rt.dep_view is None and pv.profiles
                and any(self._gate_value(g) is None for g in pv.gate_pvs)
                and (prev_prof is None
                     or any(p is prev_prof for p in pv.profiles))):
            # A dependency PV has not been read yet (or its read failed):
            # "unknown" is not a new state of the machine, so the rule in
            # force stays — switching to Global here would also open the
            # rule-change hold and pause alerting for nothing.
            pass
        else:
            rt.active_profile = self._match_profile(pv)
        thr = (pv.profile_thresholds(rt.active_profile)
               if rt.active_profile is not None else pv.thresholds())
        # A different threshold set than last pass? Hold alerting for a
        # while — the value cannot be in the new band yet.
        self._check_limits_change(pv, rt, now)
        # Plain severity of this reading, kept up to date even while
        # monitoring is off so the State column stays truthful.
        rt.live_level = (_raw_severity(val, thr)
                         if val is not None and thr.is_active() else
                         AlertLevel.OK if val is not None else None)
        return thr

    def _apply_pv_edit(self, pv: PVConfig):
        """Show an edit of one PV's settings at once, touching only that PV:
        its verdict, its table row, its rule dropdown and the graph lines."""
        self._reevaluate_pv(pv)
        self._rebuild_dep_combo(pv)
        self.model.refresh_pv(pv)
        self._update_status()
        self.graph.refresh_data()

    def _on_poll(self, results: dict):
        now = api.now_ns()
        # A pass came back: this is the one place that proves the program is
        # still reading. Everything the refresh watchdog says is measured from
        # here.
        self._last_poll_ok_ns = now
        # Refresh gate-PV values first so threshold switching below sees this
        # pass's data (a gate PV may not itself be in the monitored list) —
        # including a monitored gate PV listed after the PV it gates.
        for g in self._gate_pv_names():
            self._note_gate(g, results.get(g))
        for pv in self.pvs:
            if pv.setpoint_pv:
                self._note_setpoint(pv.setpoint_pv, results.get(pv.setpoint_pv))
        for pv in self.pvs:
            res = results.get(pv.name)
            if res is None:
                continue
            val, units, last_ts, err, rejected, raw_val, raw_pts = res
            rt = self.runtime[pv.name]
            prev_rej = rt.rejected_count
            rt.current_value = val
            rt.raw_value = raw_val
            rt.current_units = units or rt.current_units
            rt.last_update_ns = last_ts or now
            rt.data_ts_ns = last_ts
            rt.last_error = err
            rt.rejected_count = rejected
            rt.bad_data = (val is None and rejected > 0)
            if rejected and not prev_rej:
                self._log(f"{pv.display_name}: {err} — treating as sensor error.")
            elif prev_rej and not rejected:
                self._log(f"{pv.display_name}: readings back within valid range.")
            # Every reading the archiver returned goes to the graph, not the
            # one averaged number the thresholds use. `val` above is untouched.
            self._store_readings(pv, rt, raw_pts, val, now)
            # Before any threshold work: decide whether this reading is still
            # live at all, so an alert raised below can say if it is not.
            self._update_frozen(pv, rt, now)
            thr = self._reevaluate_pv(pv, rt, now)
            # Trips are a record of the value, kept whether alerting is armed
            # or not (the Start button gates messages, never the record).
            self._note_trip(pv, rt, thr, now)
            self._expire_snooze(pv, rt, now)
            if not self._monitoring:
                continue
            if pv.enabled and thr.is_active() and not rt.in_grace(now):
                if pv.repeat_minutes is None:
                    scale, worsening = self._trend_cooldown_scale(rt, thr, now)
                else:
                    # An interval chosen for this PV is kept exactly.
                    scale, worsening = 1.0, False
                note = self.evaluator.evaluate(
                    rt.alert, val, thr, now, cooldown_scale=scale,
                    cooldown_minutes=pv.repeat_minutes)
                # An acknowledgement covers one level only: the moment the
                # state moves (worse, better, or back to OK) it is spent.
                if rt.acked_level is not None \
                        and rt.alert.level != rt.acked_level:
                    rt.acked_level, rt.acked_by = None, ""
                if note is not None:
                    if worsening and note.kind == "reminder":
                        note.reason += " — worsening"
                    held = self._pv_hold_reason(pv, rt, note, now)
                    if held:
                        self._hold_alert(pv, rt, note, held)
                    else:
                        self._dispatch_alert(pv, rt, note)
                else:
                    self._settle_snooze(pv, rt, val, now)
            if rt.alert.level == AlertLevel.OK:
                rt.notify_status = ""      # episode over — clear the status cell
                rt.notify_error = ""
        self._trips_tick(now)
        self._check_data_watchdog(results)
        self._check_refresh_health()   # clears (and announces) a stall that ended
        self._check_frozen_alerts()
        self._check_fast_rise(now)
        self._note_states(now)
        self.model.refresh_all()
        self._refresh_dep_combos()
        self._update_status()
        self.graph.refresh_data()
        if getattr(self, "_backfill_after_poll", False):
            self._backfill_after_poll = False
            self._backfill_history()

    # --- trips (Trips tab) ------------------------------------------------
    TRIPS_OPEN_SAVE_NS = int(300e9)   # open trips re-saved at least this often

    def _trips_init(self) -> None:
        """Load the trip record and take back the trips that were going when
        the program last stopped. A missing or damaged file is an empty
        record, never a failed launch."""
        self.trip_store = trip_log.TripStore(api.APP_DIR, _io_submit)
        self.trip_rec = trip_log.TripRecorder(
            debounce=int(self.settings.get("debounce_count", 2)))
        try:
            self.trips_done: list = self.trip_store.load_done()
        except Exception as e:  # noqa: BLE001 - never stop the launch
            self.trips_done = []
            _write_log_file(f"trips: could not read the record: {e}")
        try:
            self.trip_rec.restore(self.trip_store.load_open(), api.now_ns())
        except Exception as e:  # noqa: BLE001
            _write_log_file(f"trips: could not read the open trips: {e}")
        self._trips_saved_ns = 0
        self._trips_version = 0         # bumped on every change, for the tab
        self._trips_save(force=True)

    def all_trips(self) -> list:
        """Every trip: the finished ones from the record and those still
        going (or just ended), oldest first."""
        return self.trips_done + sorted(self.trip_rec.open.values(),
                                        key=lambda t: t.start_ns)

    def _note_trip(self, pv: PVConfig, rt: PVRuntime, thr: Thresholds,
                   now: int) -> None:
        """Fold this poll's verdict for one PV into its trip."""
        self.trip_rec.debounce = max(
            1, int(self.settings.get("debounce_count", 2)))
        if not pv.enabled or not thr.is_active():
            if pv.name in self.trip_rec.open:
                self.trip_rec.stop(pv.name, now,
                                   "alerting off for this PV" if not pv.enabled
                                   else "limits removed")
            return
        if rt.frozen or rt.in_grace(now):
            # An old reading, or limits that just changed: nothing new to say.
            return
        prof = rt.active_profile
        self.trip_rec.update(
            pv.name, rt.live_level, rt.current_value, thr, now,
            name=pv.display_name, group=pv.group,
            units=pv.units or rt.current_units,
            rule=((prof.get("label") or "rule").strip() if prof else ""))

    def _trips_tick(self, now: int) -> None:
        self.trip_rec.tick(now)
        self._trips_save(now=now)

    def _trips_save(self, force: bool = False, now: int = 0) -> None:
        """Write the finished trips to the record and the open ones to
        trips_open.jsonl — when something changed, or every few minutes so
        a restart knows how far an open trip got."""
        now = now or api.now_ns()
        rec = self.trip_rec
        if rec.finished:
            done, rec.finished = rec.finished, []
            self.trips_done.extend(done)
            self.trip_store.append(done)
            # At launch the Log tab does not exist yet: the file only then.
            say = self._log if hasattr(self, "log") else _write_log_file
            for t in done:
                say(f"Trip over: {t.name} — "
                    f"{trip_log.LEVEL_NAME.get(t.level, '?')}, "
                    f"{trip_log.fmt_span(t.duration_ns(now))}"
                    + (f" ({t.note})" if t.note else ""))
        stale = now - self._trips_saved_ns >= self.TRIPS_OPEN_SAVE_NS
        if rec.dirty or force or (rec.open and stale):
            if rec.dirty:
                self._trips_version += 1
            rec.dirty = False
            self._trips_saved_ns = now
            self.trip_store.write_open(rec.snapshot())

    # --- alarm history strip under the graph ---------------------------
    STATE_LOG_MAX = 5000      # changes kept per PV (memory stays bounded)
    _STATE_RANK = {"alarm": 3, "frozen": 2, "warn": 1}

    def _note_states(self, now: int) -> None:
        """Remember when each PV's state changed (Warning, Alarm, not
        updating, or none of them), for the strip under the graph. In memory
        only: it starts empty with the program."""
        log = self._state_log
        for pv in self.pvs:
            rt = self.runtime.get(pv.name)
            if rt is None or not pv.enabled:
                st = None
            elif rt.frozen:
                st = "frozen"
            else:
                lv = rt.display_level(True)
                st = ("alarm" if lv == AlertLevel.ALARM
                      else "warn" if lv == AlertLevel.WARNING else None)
            seq = log.setdefault(pv.name, [])
            if not seq or seq[-1][1] != st:
                seq.append((now, st))
                if len(seq) > self.STATE_LOG_MAX:
                    del seq[:len(seq) - self.STATE_LOG_MAX]

    def state_spans(self, names, lo_ns: int, hi_ns: int) -> list:
        """[(start_ns, end_ns, state)] inside lo…hi — the worst state of any
        of `names` at each moment (Alarm over not updating over Warning).
        Stretches where all were fine are left out."""
        import bisect
        log = getattr(self, "_state_log", {})
        seqs = [log.get(n) or [] for n in names]
        seqs = [s for s in seqs if s]
        if not seqs or hi_ns <= lo_ns:
            return []
        times_of = [[t for t, _ in s] for s in seqs]
        cuts = sorted({t for ts in times_of for t in ts if lo_ns < t < hi_ns}
                      | {lo_ns})
        out = []
        for i, t in enumerate(cuts):
            end = cuts[i + 1] if i + 1 < len(cuts) else hi_ns
            worst, rank = None, 0
            for s, ts in zip(seqs, times_of):
                k = bisect.bisect_right(ts, t) - 1
                if k < 0:
                    continue
                st = s[k][1]
                r = self._STATE_RANK.get(st, 0)
                if r > rank:
                    worst, rank = st, r
            if worst is None:
                continue
            if out and out[-1][2] == worst and out[-1][1] == t:
                out[-1] = (out[-1][0], end, worst)
            else:
                out.append((t, end, worst))
        return out

    # --- "not updating" check ------------------------------------------
    def _frozen_check_on(self, pv: PVConfig) -> bool:
        """Whether the frozen-value check applies to this PV (global switch
        AND the PV's own opt-out)."""
        return bool(self.settings.get("frozen_check_enabled", True)) \
            and pv.frozen_check

    def _sample_age_limit_s(self) -> float:
        """How old the newest archive sample may get before the PV counts as not
        updating. Derived from the poll pacing rather than being a setting of
        its own: two sample windows or three poll intervals, whichever is
        longer, and never under 5 minutes — enough slack for the archiver's
        ~1 s publish lag and for this PC's clock running ahead of the facility.
        """
        return max(2.0 * float(self.settings["sample_window_s"]),
                   3.0 * float(self.settings["poll_interval_s"]),
                   300.0)

    def _update_frozen(self, pv: PVConfig, rt: PVRuntime, now: int) -> None:
        """Refresh this PV's 'not updating' verdict: is a NEW reading arriving?

        The one thing that counts is the timestamp of the newest sample. While
        new samples keep landing, the PV is updating and the value on screen is
        live — whatever number it carries.

        A repeating number used to be taken as a second symptom ("a dead sensor
        repeats the last digit exactly"), and it was wrong: measured on
        L3-UTIL-CHL03-001 (DA1 Chiller) on 13 Sep 2026, a sample arrives every
        ~0.7 s, the sensor reports whole tenths of a degree, and a regulated
        chiller stays on one tenth for 40–125 min. That produced "PV NOT
        UPDATING — value unchanged for 2 h" on a perfectly healthy chiller,
        followed by a "value is changing again" recovery once it drifted a
        tenth. A steady value is now simply a steady value.

        A PV with no reading at all this pass is NOT flagged here: that is the
        ordinary 'no data' state, which the State column already reports.
        """
        def _clear():
            rt.frozen = False
            rt.frozen_reason = ""

        if not self._frozen_check_on(pv) or rt.current_value is None:
            _clear()
            return

        age_s = (now - rt.data_ts_ns) / 1e9 if rt.data_ts_ns else 0.0
        if age_s > self._sample_age_limit_s():
            rt.frozen = True
            rt.frozen_reason = (f"no new reading for {fmt_duration(age_s)} — "
                                f"newest archive sample is from "
                                f"{api.ns_to_prague(rt.data_ts_ns).strftime('%H:%M:%S')}")
        else:
            _clear()

    def _check_frozen_alerts(self):
        """Send one alert when a PV stops updating and one when it moves again.

        Deliberately outside the threshold state machine: a frozen PV is a data
        fault, not a value excursion, so it neither debounces nor repeats.
        """
        for pv in self.pvs:
            rt = self.runtime.get(pv.name)
            if rt is None:
                continue
            armed = (self._monitoring and pv.enabled
                     and self._frozen_check_on(pv)
                     and bool(self.settings.get("frozen_alert_enabled", True)))
            if not armed:
                # Not armed (or no longer armed): forget the episode instead of
                # firing a recovery for something never announced.
                rt.frozen_notified = False
                continue
            if rt.frozen and not rt.frozen_notified:
                rt.frozen_notified = True
                self._send_frozen_alert(pv, rt, AlertLevel.WARNING)
            elif not rt.frozen and rt.frozen_notified \
                    and rt.current_value is not None:
                # Only call it recovered on a live reading: losing the data
                # altogether clears `frozen` too, and that is not good news.
                rt.frozen_notified = False
                self._send_frozen_alert(pv, rt, AlertLevel.OK)

    def _send_frozen_alert(self, pv: PVConfig, rt: PVRuntime,
                           level: AlertLevel):
        if bot_commands.mute_live(pv.snoozed_until, api.now_ns()):
            # Snoozed means nothing about this PV goes out — its data faults
            # included. Said in the log and kept for /history all the same.
            what = ("updating again" if level == AlertLevel.OK
                    else "NOT UPDATING")
            self._log(f"Held (snoozed): {pv.display_name} {what}.")
            self._history_add("held", f"{what} — snoozed", pv.display_name)
            return
        value = rt.current_value if rt.current_value is not None else 0.0
        units = (rt.current_units or pv.units) or ""
        if level == AlertLevel.OK:
            reason = "New readings are arriving again — the PV is updating."
            prev = AlertLevel.WARNING
        else:
            shown = f"{_fmt(value)} {units}".strip()
            reason = (f"PV NOT UPDATING — {rt.frozen_reason}. The reading "
                      f"shown ({shown}) is not live, so any limit check on it "
                      f"is meaningless.")
            prev = AlertLevel.OK
        self._log(f"NOT UPDATING {pv.display_name}: {reason}")
        payload = AlertPayload(
            level=level, prev_level=prev,
            pv_name=pv.name, display_name=pv.display_name,
            value=value, units=units, reason=reason,
            timestamp_str=api.ns_to_prague_str(api.now_ns()),
            kind="transition")
        # Tagged apart from the PV name so the result never overwrites this
        # PV's "Alarm status" cell, which tracks its threshold alerts.
        self._launch_alert_worker(payload, self._active_thresholds(pv),
                                  tag=f"frozen:{pv.name}",
                                  valid_range=self._valid_range(pv))

    # --- "rising fast above set point" early warning ----------------------
    def _note_setpoint(self, name: str, res) -> None:
        """Keep the value in force of a set point PV from this pass's answer.

        A set point is archived only when it changes, so the poll window
        usually holds no reading of it at all. The archiver still sends the
        last sample from before the window (see the note on CPVA's window
        overshoot), which lands in the graph pairs but not in the averaged
        value — so the newest of the pairs is the answer. Nothing at all this
        pass keeps the last known value: no sample is not 'no set point'."""
        if res is None:
            return
        val, pairs = res[0], res[6]
        times, values = pairs
        if len(values):
            val = float(values[int(np.argmax(times))])
        if val is not None:
            self._setpoint_values[name] = float(val)

    def _check_fast_rise(self, now: int) -> None:
        """One alert when a PV with a set point PV rises fast above it, one
        short message when the rise is over.

        Built on DA3 Chiller, 4 Nov 2026: it left its 11.6 °C set point at
        ~12:25 and climbed ~1.4 °C per 5 min to 25 °C; the limits only spoke
        at 25 °C. The rule (alerting.fast_rise_check) fires at ~12:29.

        Silent while the set point sits at the shutdown value: the evening
        switch-off always sets it to 15 °C first, and the warm-up after that
        is wanted. A set point change never fires on its own — the value
        moves TOWARD the set point, never above it. Like 'not updating', this
        sits outside the limit state machine: no settle, no stable hold (speed
        is the point), no repeats.
        """
        s = self.settings
        armed = self._monitoring and bool(s.get("rise_alert_enabled", True))
        above = float(s.get("rise_above_sp_c", 1.0))
        rise_c = float(s.get("rise_per_5min_c", 0.3))
        shutdown_sp = float(s.get("rise_shutdown_sp_c", 15.0))
        span_ns = int((max(RISE_WINDOW_S + RISE_AVG_S, RISE_COOLING_S) + 5)
                      * 1e9)
        for pv in self.pvs:
            rt = self.runtime.get(pv.name)
            if rt is None:
                continue
            if not (armed and pv.enabled and pv.setpoint_pv):
                # Not armed: forget the episode instead of later announcing
                # the end of something never announced.
                rt.rise_pending, rt.rise_notified = 0, False
                rt.rise_quiet_since_ns = 0
                continue
            sp = self._setpoint_values.get(pv.setpoint_pv)
            if sp is not None:
                if (rt.rise_sp_seen is not None
                        and abs(sp - rt.rise_sp_seen) > RISE_SP_CHANGE_TOL):
                    rt.rise_sp_changed_ns = now
                rt.rise_sp_seen = sp
            sp_settled = (not rt.rise_sp_changed_ns
                          or now - rt.rise_sp_changed_ns
                          >= int((RISE_WINDOW_S + RISE_AVG_S) * 1e9))
            firing, now_med, rise = False, None, None
            if (sp is not None and sp_settled
                    and sp < shutdown_sp - RISE_SHUTDOWN_TOL):
                firing, now_med, rise = fast_rise_check(
                    _history_since(rt.history, now - span_ns), now, sp,
                    above, rise_c, RISE_WINDOW_S, RISE_AVG_S, RISE_COOLING_S)
            if not rt.rise_notified:
                rt.rise_pending = rt.rise_pending + 1 if firing else 0
                if rt.rise_pending >= RISE_CONFIRM_POLLS:
                    rt.rise_pending, rt.rise_notified = 0, True
                    rt.rise_quiet_since_ns = 0
                    self._send_rise_alert(pv, rt, AlertLevel.WARNING, sp,
                                          now_med, rise)
                continue
            if firing:
                rt.rise_quiet_since_ns = 0
            elif rt.current_value is None:
                pass        # no live reading is not "the rise is over"
            elif not rt.rise_quiet_since_ns:
                rt.rise_quiet_since_ns = now
            elif now - rt.rise_quiet_since_ns >= int(RISE_QUIET_S * 1e9):
                rt.rise_notified, rt.rise_quiet_since_ns = False, 0
                self._send_rise_alert(pv, rt, AlertLevel.OK, sp,
                                      rt.current_value, None)

    def _send_rise_alert(self, pv: PVConfig, rt: PVRuntime, level: AlertLevel,
                         sp: Optional[float], value: Optional[float],
                         rise: Optional[float]) -> None:
        if value is None:
            value = rt.current_value if rt.current_value is not None else 0.0
        units = (rt.current_units or pv.units) or ""
        u = f" {units}" if units else ""
        if level == AlertLevel.OK:
            sp_txt = f" (set point {_fmt(sp)}{u})" if sp is not None else ""
            reason = f"Rise stopped — now {_fmt(value)}{u}{sp_txt}."
            prev, what = AlertLevel.WARNING, "rise stopped"
        else:
            reason = (f"RISING FAST — {_fmt(value)}{u} is "
                      f"{value - sp:.1f}{u} above the set point {_fmt(sp)}{u} "
                      f"and rose {rise:.1f}{u} in the last "
                      f"{RISE_WINDOW_S / 60:g} min. Cooling may be lost.")
            hi = self._active_thresholds(pv).alarm_high
            if hi is not None:
                reason += f" Alarm limit: {_fmt(hi)}{u}."
            prev, what = AlertLevel.OK, "RISING FAST"
        if bot_commands.mute_live(pv.snoozed_until, api.now_ns()):
            self._log(f"Held (snoozed): {pv.display_name} {what}.")
            self._history_add("held", f"{what} — snoozed", pv.display_name)
            return
        self._log(f"{what.upper()} {pv.display_name}: {reason}")
        payload = AlertPayload(
            level=level, prev_level=prev,
            pv_name=pv.name, display_name=pv.display_name,
            value=value, units=units, reason=reason,
            timestamp_str=api.ns_to_prague_str(api.now_ns()),
            kind="transition")
        # Tagged apart from the PV name so the result never overwrites this
        # PV's "Alarm status" cell, which tracks its threshold alerts.
        self._launch_alert_worker(payload, self._active_thresholds(pv),
                                  tag=f"rise:{pv.name}",
                                  valid_range=self._valid_range(pv))

    # --- "the program itself stopped refreshing" check -------------------
    def _refresh_limit_s(self) -> float:
        """How long the program may go without completing a read before what it
        shows counts as out of date.

        Settings owns the figure ("Mark as not refreshed after (min)"), so
        whoever is on call can decide how patient the marking is. What Settings
        cannot do is ask for a limit the polling rhythm itself could never meet:
        the wedge watchdog in _start_poll writes a lost pass off after five
        intervals and immediately starts a fresh one, so a limit shorter than
        that would flag every stall that is already curing itself. Hence the
        floor below — the chosen value is used whenever it is the longer of the
        two, and quietly raised when it is not.
        """
        poll_s = max(1, int(self.settings.get("poll_interval_s", 30)))
        timeout = float(self.settings.get("http_timeout_s", 10.0))
        floor = max(5.0 * poll_s + 30.0, 3.0 * timeout + 30.0, 90.0)
        try:
            chosen = float(self.settings.get("refresh_alarm_minutes", 3.5)) * 60.0
        except (TypeError, ValueError):
            chosen = 210.0
        return max(chosen, floor)

    def _refresh_age_s(self) -> float:
        """Seconds since the last completed read of every PV. Before the first
        one ever completes, measured from launch — a program that has been open
        for ten minutes and never read anything is just as broken as one that
        stopped."""
        ref = self._last_poll_ok_ns or self._mem_start_ns
        return max(0.0, (api.now_ns() - ref) / 1e9)

    def _refresh_fault(self) -> str:
        """Empty while values are being refreshed, otherwise one plain sentence
        saying they are not — written to be pasted straight into a chat reply,
        the status line or the log."""
        if not self.pvs:
            return ""
        age = self._refresh_age_s()
        if age <= self._refresh_limit_s():
            return ""
        poll_s = max(1, int(self.settings.get("poll_interval_s", 30)))
        if self._last_poll_ok_ns:
            what = (f"nothing has been read for {fmt_duration(age)} "
                    f"(a reading is due every {poll_s} s); the newest values I "
                    f"have are the ones from "
                    f"{api.ns_to_prague(self._last_poll_ok_ns).strftime('%H:%M:%S')}")
        else:
            what = (f"no reading has completed since this program started "
                    f"{fmt_duration(age)} ago")
        if self._poll_inflight and self._poll_started_ns:
            waited = (api.now_ns() - self._poll_started_ns) / 1e9
            what += (f"; the read that began {fmt_duration(waited)} ago has "
                     f"not come back")
        return what

    def _refresh_alert_limit_s(self) -> float:
        """How long nothing may be read before the chat is told, not just the
        screen. 0 = never tell the chat. Always at least the marking limit —
        the chat cannot hear about a stall the program does not consider one."""
        try:
            mins = float(self.settings.get("refresh_alert_minutes", 30.0))
        except (TypeError, ValueError):
            mins = 30.0
        if mins <= 0:
            return 0.0
        return max(mins * 60.0, self._refresh_limit_s())

    def _check_refresh_health(self):
        """Mark it — on screen and in every chat reply — while the program is
        not refreshing, take the marking off when it starts again, and tell the
        chat about a stall that lasts.

        The marking goes on early (`refresh_alarm_minutes`) because its whole
        job is to stop an out-of-date value being reported as `ok`. The message
        waits far longer (`refresh_alert_minutes`): most stalls are cured by the
        wedge watchdog seconds later, and a pair of chat messages about those
        told nobody anything. One that has lasted half an hour is not curing
        itself, and then nobody would otherwise know the numbers are frozen —
        so one message goes out, and one more when reading resumes.

        Called from the poll tick and from the Webex listener tick, so whichever
        clock is still running catches the other one being stuck. Deliberately
        separate from the data watchdog: that one fires when the archiver stops
        answering, this one notices when this program stops asking.
        """
        if not hasattr(self, "graph"):
            return   # called before the window is built (nothing to show on yet)
        fault = self._refresh_fault()
        if fault and not self._refresh_bad:
            self._refresh_bad = True
            self._refresh_bad_since_ns = api.now_ns()
            self._log(f"⚠ {NOT_REFRESHED_LABEL.upper()} — {fault}")
            self._mark_stale_ui(fault)
        elif not fault and self._refresh_bad:
            age_s = (api.now_ns() - self._refresh_bad_since_ns) / 1e9
            gap = fmt_duration(age_s)
            self._refresh_bad = False
            self._refresh_bad_since_ns = 0
            self._log(f"Values are refreshing again (stopped for {gap}).")
            self._mark_stale_ui("")
            if self._refresh_alert_sent:
                self._refresh_alert_sent = False
                self._send_refresh_alert(
                    AlertLevel.OK,
                    system_alerts.render("values_not_refreshing", "ok_text",
                                         log=self._log, gap=gap, fault=""))
        # A stall that is not curing itself: say it in the chat, once.
        if self._refresh_bad and not self._refresh_alert_sent \
                and self._monitoring:
            limit = self._refresh_alert_limit_s()
            if limit > 0 and self._refresh_age_s() >= limit:
                self._refresh_alert_sent = True
                self._send_refresh_alert(
                    AlertLevel.ALARM,
                    system_alerts.render(
                        "values_not_refreshing", "alarm_text", log=self._log,
                        fault=fault,
                        gap=fmt_duration(self._refresh_age_s())))

    def _send_refresh_alert(self, level: AlertLevel, reason: str):
        """One message about the program's own reading having stopped (or come
        back). No plot: the picture would be exactly as out of date as the
        numbers are, which is the thing being reported."""
        self._send_system_alert("values_not_refreshing", level, reason,
                                "refresh")

    def _mark_stale_ui(self, fault: str):
        """Put the 'not refreshed' marking on (or take it off) the status line,
        the table's State column and the banner above the graph."""
        self.model.stale = bool(fault)
        self.model.stale_since = (
            api.ns_to_prague(self._last_poll_ok_ns).strftime("%H:%M:%S")
            if self._last_poll_ok_ns else "")
        self.model.refresh_all()
        self.graph.set_stale_note(fault)
        self._update_status()

    def _pv_stale_note(self, pv: PVConfig, rt: Optional[PVRuntime]) -> str:
        """Empty when this PV's reading is as fresh as it should be, otherwise
        why it is not — worked out at the moment of asking, not at the last poll.

        That timing is the whole point: when a poll wedges, every verdict stored
        on the PV (including its 'not updating' flag) is itself frozen at the
        last good pass, so only a check made now can tell the truth.

        Kept to a few words: it is repeated on every line of a status list, and
        the full explanation belongs in that list's header instead.
        """
        if self._refresh_bad:
            age = self._refresh_age_s()
            return f"nothing read for {fmt_duration(age)}"
        if rt is None or not self._frozen_check_on(pv):
            return ""
        if not rt.data_ts_ns:
            return ""
        age = (api.now_ns() - rt.data_ts_ns) / 1e9
        if age <= self._sample_age_limit_s():
            return ""
        return (f"newest reading is from "
                f"{api.ns_to_prague(rt.data_ts_ns).strftime('%H:%M:%S')}, "
                f"{fmt_duration(age)} ago")

    def _check_data_watchdog(self, results: dict):
        """Alert once when every monitored PV stops getting data (fetch errors
        across the board — an archiver/network outage), and once more when it
        recovers. Distinct from a single PV's own no-data/threshold alerts.

        Timings and texts come from system_alerts.json ("data_connection"),
        re-read when it changes. The ALARM needs `alarm_after_minutes` of
        unbroken failure (and at least `fail_polls` polls), so a blip of a
        minute or two says nothing. Outages close together are one episode:
        while it lasts, a reminder goes out only every `remind_hours`, and the
        OK only after `ok_after_minutes` with no fully-failed poll. A failure
        inside that wait restarts it quietly — no new ALARM, no OK. For
        `quiet_after_ok_hours` after an OK, a new outage is only logged; one
        still going when that time is up alarms as usual."""
        if not self._monitoring or not self.pvs \
                or not self.settings.get("data_watchdog_enabled", True):
            return
        if not self._sys_alerts_ready:
            self._sys_alerts_ready = True
            # The numbers used to live in monitor_config.json: carry this PC's
            # values over into the new file the first time it is written.
            old = {"fail_polls": "data_watchdog_fail_polls",
                   "remind_hours": "data_watchdog_remind_hours",
                   "ok_after_minutes": "data_watchdog_ok_after_minutes",
                   "alarm_after_minutes": "data_watchdog_alarm_after_minutes",
                   "quiet_after_ok_hours": "data_watchdog_quiet_after_ok_hours"}
            system_alerts.ensure_file(
                {new: self.settings[k] for new, k in old.items()
                 if k in self.settings}, log=self._log)
        cfg = system_alerts.current(self._log)["data_connection"]
        now = api.now_ns()
        remind_ns = int(cfg["remind_hours"] * 3600e9)
        ok_after_ns = int(cfg["ok_after_minutes"] * 60e9)
        alarm_after_ns = int(cfg["alarm_after_minutes"] * 60e9)
        quiet_ns = int(cfg["quiet_after_ok_hours"] * 3600e9)

        def _text(key: str, until_ns: int = 0) -> str:
            text = system_alerts.render(
                "data_connection", key, log=self._log,
                since=self._fmt_ts(self._watchdog_since_ns, cfg["time_format"]),
                until=self._fmt_ts(until_ns, cfg["until_format"]),
                down_for=fmt_duration(
                    ((until_ns or now) - self._watchdog_since_ns) / 1e9
                    if self._watchdog_since_ns else 0.0))
            # Why reading fails goes with every ALARM and reminder, whatever
            # the file's text says: it is what tells whose side to look at.
            cause = getattr(self, "_watchdog_cause", "")
            if key != "ok_text" and cause:
                text = f"{text} {cause}"
            return text

        all_failed = all(_is_conn_failure(results.get(pv.name)) for pv in self.pvs)
        if all_failed:
            kinds = getattr(results, "kinds", {}) or {}
            probe = getattr(results, "probe", None)
            cause = _describe_cause(kinds, probe)
            # Logged when the kinds or who answers change, not on every
            # poll of an outage (the counts alone move all the time).
            key = (tuple(sorted(kinds)), tuple(probe or ()))
            if cause and key != getattr(self, "_watchdog_cause_key", None):
                self._log(f"WATCHDOG: no PV could be read. {cause}")
            self._watchdog_cause_key = key
            self._watchdog_cause = cause
            if not self._watchdog_fail_streak:
                self._watchdog_fail_since_ns = now
            self._watchdog_fail_streak += 1
            self._watchdog_ok_since_ns = 0
            threshold = cfg["fail_polls"]
            down_ns = now - self._watchdog_fail_since_ns
            if not self._watchdog_bad:
                if self._watchdog_fail_streak >= threshold \
                        and down_ns >= alarm_after_ns:
                    if self._watchdog_last_ok_ns \
                            and now - self._watchdog_last_ok_ns < quiet_ns:
                        if not self._watchdog_quiet_logged:
                            self._watchdog_quiet_logged = True
                            self._log(
                                "WATCHDOG: no data from any monitored PV for "
                                f"{fmt_duration(down_ns / 1e9)} — not sent, "
                                "within the quiet time after the last OK.")
                        return
                    self._watchdog_bad = True
                    self._watchdog_since_ns = self._watchdog_fail_since_ns
                    self._watchdog_last_alarm_ns = now
                    self._send_watchdog_alert(AlertLevel.ALARM,
                                              _text("alarm_text"))
            elif remind_ns and now - self._watchdog_last_alarm_ns >= remind_ns:
                self._watchdog_last_alarm_ns = now
                self._send_watchdog_alert(AlertLevel.ALARM,
                                          _text("reminder_text"),
                                          prev=AlertLevel.ALARM)
        else:
            self._watchdog_fail_streak = 0
            self._watchdog_fail_since_ns = 0
            self._watchdog_quiet_logged = False
            self._watchdog_cause = ""
            self._watchdog_cause_key = None
            if self._watchdog_bad:
                if not self._watchdog_ok_since_ns:
                    self._watchdog_ok_since_ns = now
                if now - self._watchdog_ok_since_ns >= ok_after_ns:
                    text = _text("ok_text", self._watchdog_ok_since_ns)
                    self._watchdog_bad = False
                    self._watchdog_since_ns = 0
                    self._watchdog_last_alarm_ns = 0
                    self._watchdog_ok_since_ns = 0
                    self._watchdog_last_ok_ns = now
                    self._send_watchdog_alert(AlertLevel.OK, text)

    @staticmethod
    def _fmt_ts(ts_ns: int, fmt: str) -> str:
        """A time in Prague in the user's format from system_alerts.json; the
        default format if that one is not a valid strftime pattern."""
        if not ts_ns:
            return "?"
        try:
            return api.ns_to_prague(ts_ns).strftime(fmt)
        except ValueError:
            return api.ns_to_prague(ts_ns).strftime("%d.%m. %H:%M")

    def _send_system_alert(self, section: str, level: AlertLevel, reason: str,
                           tag: str, prev: AlertLevel | None = None):
        """One message about the program itself, titled and shaped by
        system_alerts.json. An OK the file says not to send is only logged."""
        if prev is None:
            prev = AlertLevel.ALARM if level == AlertLevel.OK else AlertLevel.OK
        sa = system_alerts.current(self._log)
        cfg = sa[section]
        if level == AlertLevel.OK and not cfg["send_ok"]:
            self._log(f"{tag.upper()}: {reason} (not sent: send_ok is off)")
            return
        self._log(f"{tag.upper()}: {reason}")
        payload = AlertPayload(
            level=level, prev_level=prev,
            pv_name="System", display_name=cfg["title"],
            value=0.0, units="", reason=reason,
            timestamp_str=api.ns_to_prague_str(api.now_ns()), kind="transition",
            brief=not sa["show_details"])
        self._launch_alert_worker(payload, Thresholds(), tag=tag,
                                  render_plot=False)

    def _send_watchdog_alert(self, level: AlertLevel, reason: str,
                             prev: AlertLevel | None = None):
        self._send_system_alert("data_connection", level, reason, "watchdog",
                                prev)

    def _trend_cooldown_scale(self, rt: PVRuntime, thr: Thresholds,
                              now: int) -> tuple[float, bool]:
        """Adaptive re-notify pacing for an already-alarming PV, from its recent
        value trend. Returns (cooldown_scale, worsening).

          - improving (value moving back toward the crossed bound) -> slow the
            reminders down (scale = slowdown_factor).
          - worsening (value drifting further past the bound)      -> speed them
            up (scale = 1 / speedup_factor) and flag worsening=True.
          - flat / feature off / not yet alarming                  -> scale 1.0.

        Trend direction is mapped to improving/worsening by which side alarmed:
        a high-side alarm improves as the value falls, a low-side alarm improves
        as it rises.
        """
        s = self.settings
        if not s.get("trend_adaptive_enabled", True) \
                or rt.alert.level == AlertLevel.OK:
            return 1.0, False

        # Hand over only the stretch classify_trend would keep anyway. It
        # filters by lookback itself, so the verdict is the same; without this
        # it would walk the whole 12 h of raw readings on every poll of every
        # alarming PV.
        lookback_s = float(s.get("trend_lookback_minutes", 10.0)) * 60.0
        trend = classify_trend(
            _history_since(rt.history, now - int(lookback_s * 1e9)), now,
            lookback_s, 5, float(s.get("trend_flat_frac", 0.02)))
        if trend == Trend.FLAT:
            return 1.0, False

        high_side = thr.warn_high is not None or thr.alarm_high is not None
        low_side = thr.warn_low is not None or thr.alarm_low is not None
        # If both sides are configured, decide by which bound the value is past.
        if high_side and low_side:
            val = rt.current_value
            hi = thr.alarm_high if thr.alarm_high is not None else thr.warn_high
            high_side = val is not None and hi is not None and val >= hi
            low_side = not high_side

        if high_side:
            improving = trend == Trend.FALLING
        elif low_side:
            improving = trend == Trend.RISING
        else:
            return 1.0, False

        if improving:
            return float(s.get("trend_slowdown_factor", 2.0)), False
        speedup = float(s.get("trend_speedup_factor", 2.0))
        return (1.0 / speedup if speedup > 0 else 1.0), True

    def _dispatch_alert(self, pv: PVConfig, rt: PVRuntime, note):
        self._drop_resends(pv.name)
        self._log(f"ALERT {pv.display_name}: {note.prev_level.label}→"
                  f"{note.level.label} ({note.reason})")
        reason = note.reason
        if rt.frozen:
            # The limits tripped on a reading that is no longer live — say so in
            # the message instead of letting it read as a fresh measurement.
            reason += f" — ⚠ but this PV is NOT UPDATING ({rt.frozen_reason})"
        payload = AlertPayload(
            level=note.level, prev_level=note.prev_level,
            pv_name=pv.name, display_name=pv.display_name,
            value=note.value, units=rt.current_units or pv.units,
            reason=reason,
            timestamp_str=api.ns_to_prague_str(rt.last_update_ns or api.now_ns()),
            kind=note.kind)
        # Tag the worker with the PV name so its result updates this PV's
        # "Alarm status" cell (recoveries to OK aren't tracked there).
        if note.level != AlertLevel.OK:
            rt.notify_status = "sending"
            rt.notify_error = ""
        started = self._launch_alert_worker(
            payload, self._active_thresholds(pv), tag=pv.name,
            valid_range=self._valid_range(pv))
        if not started and note.level != AlertLevel.OK:
            rt.notify_status = "failed"
            rt.notify_error = "no notification channel configured"

    # --- snooze, acknowledge, quiet hours --------------------------------
    def _pv_hold_reason(self, pv: PVConfig, rt: PVRuntime, note,
                        now: int) -> str:
        """'' when this PV's alert may go out, else why it is held back."""
        if bot_commands.mute_live(pv.snoozed_until, now):
            return "snoozed " + bot_commands.until_text(pv.snoozed_until, now)
        if (note.kind == "reminder" and rt.acked_level is not None
                and rt.acked_level == note.level):
            return f"acknowledged by {rt.acked_by or 'someone'}"
        return ""

    def _hold_alert(self, pv: PVConfig, rt: PVRuntime, note, why: str):
        """An alert the evaluator wanted to send, kept back — logged and put
        in /history, so 'why did nobody hear about it' has an answer."""
        self._log(f"Held ({why}): {pv.display_name} "
                  f"{note.prev_level.label}→{note.level.label}")
        self._history_add(
            "held", f"{note.prev_level.label}→{note.level.label} "
                    f"({note.kind}) — {why}", pv.display_name)
        if why.startswith("snoozed"):
            # Still bad when the snooze ends = one alert then. A recovery
            # that happened under the snooze pays the debt off instead.
            rt.snooze_owed = note.level != AlertLevel.OK

    def _expire_snooze(self, pv: PVConfig, rt: PVRuntime, now: int):
        """Clear a snooze whose time is up, once, with a log line."""
        if pv.snoozed_until in (None, "", 0):
            return
        if bot_commands.mute_live(pv.snoozed_until, now):
            return
        pv.snoozed_until, pv.snoozed_by = None, ""
        self._log(f"Snooze over: {pv.display_name}.")
        self._history_add("change", "snooze over", pv.display_name)
        self.persist()

    def _settle_snooze(self, pv: PVConfig, rt: PVRuntime, val, now: int):
        """After a snooze: one alert if the PV is still not OK, otherwise the
        debt is simply dropped."""
        if not rt.snooze_owed or bot_commands.mute_live(pv.snoozed_until, now):
            return
        rt.snooze_owed = False
        if rt.alert.level == AlertLevel.OK or val is None:
            return
        rt.alert.last_notified_ns = now       # reminders count from here
        if not rt.alert.first_notified_ns:
            rt.alert.first_notified_ns = now
        self._dispatch_alert(pv, rt, Notification(
            level=rt.alert.level, prev_level=AlertLevel.OK, value=val,
            reason=f"Snooze over — still {rt.alert.level.label.lower()}",
            kind="transition"))

    def _channel_plan(self, payload: AlertPayload) -> tuple:
        """(channels to send to, {channel: why held}) for one alert, after the
        manual mutes and the quiet rules."""
        send, held = [], {}
        now = api.now_ns()
        for ch in self.hub.active_channels():
            why = bot_commands.channel_hold_reason(
                self.settings, ch, int(payload.level),
                int(payload.prev_level), payload.kind, now)
            if why:
                held[ch] = why
            else:
                send.append(ch)
        return send, held

    def _launch_alert_worker(self, payload: AlertPayload, thr: Thresholds, tag: str,
                             valid_range=(None, None), render_plot: bool = True) -> bool:
        """Start the render+dispatch worker. Returns True if a worker was
        launched, False if there is nothing to send it to."""
        if not self.hub.is_any_configured():
            self._log("  No notification channel configured (see Settings).")
            if tag == "manual":
                self.btn_sendplot.setEnabled(True)
            return False
        only = None
        if tag != "manual":
            # A plot somebody asked for in the window is not an alert; the
            # mutes and quiet hours only hold back what the monitor raises.
            only, held = self._channel_plan(payload)
            what = (f"{payload.prev_level.label}→{payload.level.label} "
                    f"({payload.kind})")
            if held:
                self._log(f"  Held for {payload.display_name}: "
                          + "; ".join(f"{c} — {w}" for c, w in held.items()))
            if not only:
                self._history_add("held", f"{what} — "
                                  + "; ".join(sorted(set(held.values()))),
                                  payload.display_name)
                rt = self.runtime.get(tag)
                if rt is not None and payload.level != AlertLevel.OK:
                    rt.notify_status = "held"
                    rt.notify_error = "; ".join(sorted(set(held.values())))
                return True
            self._history_add(
                "alert", f"{what} → {', '.join(only)}"
                + (f" (held: {', '.join(held)})" if held else ""),
                payload.display_name)
            # A message is going out: count it on the PV's trip (the tag of
            # a PV alert is its name; a program alert has no trip).
            self.trip_rec.note_message(tag)
        hours = float(self.settings.get("alert_plot_hours", 12)) if render_plot else 0.0
        timeout = float(self.settings["http_timeout_s"])
        vmin, vmax = valid_range
        sig = _AlertSignals(self)
        sig.done.connect(sig.deleteLater)   # see _start_poll
        sig.done.connect(self._on_alert_result)
        # Each dispatch keeps its own signals object alive via the worker, so
        # concurrent alerts (several PVs tripping at once) don't clobber one
        # another; this attribute is just a convenience handle to the latest.
        self._alert_sig = sig
        QThreadPool.globalInstance().start(
            _AlertWorker(sig, self.hub, payload, thr, hours, timeout, tag,
                         vmin, vmax, self._sample_age_limit_s(),
                         dpi=int(self.settings.get("chart_dpi", CHART_DPI)),
                         only=only,
                         memory=self._alert_memory(payload.pv_name, hours)))
        return True

    def _alert_memory(self, pv_name: str, hours: float):
        """(times, values, units) for the alert picture when the readings
        kept in memory cover the whole window with no hole in it; else None,
        and the picture is read from the archive as before.

        A hole means this program was not reading for a while (a stall, the
        PC asleep) — the archive has that stretch and memory does not, so the
        archive draws it. "A hole" is a gap over twice the age at which a PV
        counts as not updating, which a live PV never shows."""
        if hours <= 0:
            return None
        rt = self.runtime.get(pv_name)
        hist = getattr(rt, "history", None) if rt is not None else None
        if not hist or not hasattr(hist, "arrays"):
            return None
        try:
            t, v = hist.arrays()
            if not len(t):
                return None
            now = api.now_ns()
            start = now - int(hours * 3600 * 1e9)
            slack = int(max(2.0 * float(self.settings["poll_interval_s"]),
                            120.0) * 1e9)
            if int(t[0]) > start + slack:
                return None                      # memory starts too late
            i = int(np.searchsorted(t, start, side="left"))
            ts, vs = t[i:].copy(), v[i:].copy()
            if len(ts) < 2:
                return None
            max_gap = int(2.0 * self._sample_age_limit_s() * 1e9)
            edges = np.concatenate(([start], ts, [now]))
            if int(np.max(np.diff(edges))) > max_gap:
                return None
            units = (rt.current_units or "") if rt is not None else ""
            return ts, vs, units
        except Exception:  # noqa: BLE001 - the archive path still works
            return None

    def _on_alert_result(self, result):
        tag, errors, had_png = result[:3]
        plot_err = result[3] if len(result) > 3 else ""
        extra = result[4] if len(result) > 4 and isinstance(result[4], dict) else {}
        tries = int(extra.get("tries") or 0)
        if plot_err:
            self._log(f"  Plot for {tag} could not be drawn ({plot_err}) — "
                      f"sent as text only.")
        for ch, err in errors.items():
            self._log(f"  {ch} send failed: {err}")
        retry_at = None
        if errors and tag != "manual":
            pv = next((p for p in self.pvs if p.name == tag), None)
            name = pv.display_name if pv else tag
            retry_at = self._queue_resend(tag, errors, extra, tries)
            what = "; ".join(f"{c}: {e}" for c, e in errors.items())
            if retry_at is None:
                self._history_add("gave_up", f"not sent after {tries + 1} "
                                  f"tries — {what}", name)
            else:
                self._history_add("failed", what, name)
        elif tries and tag != "manual":
            pv = next((p for p in self.pvs if p.name == tag), None)
            p = extra.get("payload")
            self._log(f"  Resend {tries} for {tag} went out.")
            self._history_add(
                "alert", (f"{p.prev_level.label}→{p.level.label} ({p.kind}) — "
                          if p is not None else "") + f"sent on try {tries + 1}",
                pv.display_name if pv else tag)
        if tag == "manual":
            self.btn_sendplot.setEnabled(True)
            if not errors:
                extra = "" if had_png else " (no data for plot — text only)"
                self._log(f"Plot sent.{extra}")
            return
        # Auto alert: tag is the PV name — update its "Alarm status" cell.
        rt = self.runtime.get(tag)
        if rt is not None and rt.alert.level != AlertLevel.OK:
            if errors:
                rt.notify_status = "failed"
                rt.notify_error = "; ".join(f"{c}: {e}" for c, e in errors.items())
                if retry_at is not None:
                    rt.notify_error += " — trying again at " + \
                        api.ns_to_prague(retry_at).strftime("%H:%M")
            else:
                rt.notify_status = "sent"
                rt.notify_error = ""
            self.model.refresh_all()

    # --- failed alerts: tried again --------------------------------------
    # Waits before the 2nd, 3rd and 4th try. A Webex or mail server that is
    # down for a quarter of an hour still gets the message through; one that is
    # down for longer is reported by /failed and the morning digest instead.
    RESEND_DELAYS_S = (60, 300, 900)

    def _queue_resend(self, tag: str, errors: dict, extra: dict,
                      tries: int) -> Optional[int]:
        """Put a failed alert back in line. Returns when it will be tried, or
        None when it has had all its tries (or cannot be resent)."""
        payload = extra.get("payload")
        if payload is None or tries >= len(self.RESEND_DELAYS_S):
            return None
        due = api.now_ns() + int(self.RESEND_DELAYS_S[tries] * 1e9)
        rooms = list(extra.get("failed_rooms") or []) if "webex" in errors else []
        self._resend_queue.append({
            "tag": tag, "payload": payload, "png": extra.get("png"),
            "channels": list(errors.keys()), "rooms": rooms or None,
            "tries": tries + 1, "due": due,
            "first_t": extra.get("first_t") or api.now_ns(),
            "error": "; ".join(f"{c}: {e}" for c, e in errors.items()),
        })
        self._log(f"  Will try {tag} again at "
                  f"{api.ns_to_prague(due).strftime('%H:%M')}.")
        return due

    def _drop_resends(self, tag: str) -> None:
        """A newer alert about the same PV replaces any older one still
        waiting to be resent — the room needs the current state, not both."""
        before = len(self._resend_queue)
        self._resend_queue = [e for e in self._resend_queue if e["tag"] != tag]
        if len(self._resend_queue) != before:
            self._log(f"  Older unsent alert for {tag} dropped — a newer one "
                      f"replaces it.")

    def _resend_due(self) -> None:
        if not self._resend_queue:
            return
        now = api.now_ns()
        due = [e for e in self._resend_queue if e["due"] <= now]
        if not due:
            return
        self._resend_queue = [e for e in self._resend_queue if e["due"] > now]
        for e in due:
            # Mutes and quiet hours made since still count.
            allowed, _held = self._channel_plan(e["payload"])
            chans = [c for c in e["channels"] if c in allowed]
            if not chans:
                self._log(f"Resend for {e['tag']} skipped — its channels are "
                          f"muted now.")
                continue
            self._log(f"Trying {e['tag']} again (try {e['tries'] + 1}): "
                      f"{', '.join(chans)}.")
            sig = _AlertSignals(self)
            sig.done.connect(sig.deleteLater)
            sig.done.connect(self._on_alert_result)
            self._alert_sig = sig
            QThreadPool.globalInstance().start(
                _AlertWorker(sig, self.hub, e["payload"], Thresholds(), 0.0,
                             float(self.settings["http_timeout_s"]), e["tag"],
                             only=chans, png=e["png"],
                             webex_rooms=e["rooms"] if "webex" in chans else None,
                             tries=e["tries"]))

    def _failed_sends(self, since_ns: int) -> tuple[list, list]:
        """(waiting to be resent, given up since `since_ns`) for /failed and
        the morning digest."""
        waiting = sorted(self._resend_queue, key=lambda e: e["due"])
        gave_up = [r for r in self._history
                   if r.get("kind") == "gave_up" and r["t"] >= since_ns]
        return waiting, gave_up

    def _cmd_failed(self, pc, email: str):
        now = api.now_ns()
        waiting, gave_up = self._failed_sends(now - 24 * 3600 * 10**9)
        if not waiting and not gave_up:
            self._reply("✅ Every alert of the last 24 h went out.")
            return
        out = ["**Alerts that did not go out**"]
        if waiting:
            out.append("")
            out.append("_Waiting to be tried again:_")
            for e in waiting:
                p = e["payload"]
                out.append(
                    f"- **{p.display_name}** {p.prev_level.label}→"
                    f"{p.level.label} — try {e['tries'] + 1} at "
                    f"{api.ns_to_prague(e['due']).strftime('%H:%M')} "
                    f"({', '.join(e['channels'])})")
        if gave_up:
            out.append("")
            out.append("_Given up (last 24 h):_")
            for r in gave_up[-15:]:
                t = api.ns_to_prague(r["t"]).strftime("%d.%m. %H:%M")
                out.append(f"- `{t}` **{r.get('pv', '')}** {r.get('text', '')}")
        self._reply("\n".join(out))

    # --- morning digest -------------------------------------------------
    def _digest_tick(self) -> None:
        """Once a day, at the set hour, post the digest to the listen room."""
        if not self.settings.get("digest_enabled", True):
            return
        if not self.hub.webex.can_listen():
            return
        now = datetime.now(api.TZ_PRAGUE)
        day = now.date().isoformat()
        if self.settings.get("digest_sent_day") == day:
            return
        if now.hour < int(self.settings.get("digest_hour", 7) or 0):
            return
        # Not on a start-up late in the day: a digest at 15:00 summarises
        # nothing anybody is still waiting for. Mark the day and stay quiet.
        if now.hour > int(self.settings.get("digest_hour", 7) or 0) + 3:
            self.settings["digest_sent_day"] = day
            return
        self.settings["digest_sent_day"] = day
        self.persist()
        self._reply(self._digest_text(api.now_ns()))

    def _digest_text(self, now: int) -> str:
        since = now - 24 * 3600 * 10**9

        out = [f"**☀️ Diagnostic — summary of the last 24 h** "
               f"({'tracking' if self._monitoring else '⏹ NOT tracking'})"]

        # The alerts of the last 24 h are no longer listed (15 Dec 2026): a list of
        # OK→ALARM→OK transitions that are over is noise here; /history has them.

        # Still out of limits now.
        bad = []
        for p in self.pvs:
            rt = self.runtime.get(p.name)
            if not p.enabled or rt is None:
                continue
            if rt.alert.level != AlertLevel.OK or self._pv_stale_note(p, rt) \
                    or rt.frozen:
                bad.append(self._status_line(p))
        out.append("")
        if bad:
            out.append(f"_Not OK right now ({len(bad)}):_")
            out.extend(bad[:15])
            if len(bad) > 15:
                out.append(f"- _…and {len(bad) - 15} more — `/alarms`_")
        else:
            out.append("_Every PV is OK right now._")

        # Mutes in force.
        muted = []
        for p in self.pvs:
            if bot_commands.mute_live(p.snoozed_until, now):
                muted.append(f"- **{p.display_name}** snoozed "
                             f"{bot_commands.until_text(p.snoozed_until, now)}")
        muted += [ln for ln in self._channel_lines(now)
                  if "🔇" in ln or "🌙" in ln]
        if muted:
            out.append("")
            out.append("_Muted:_")
            out.extend(muted)

        # Sends that failed.
        waiting, gave_up = self._failed_sends(since)
        if waiting or gave_up:
            out.append("")
            out.append(f"_⚠ Not sent: {len(gave_up)} given up, "
                       f"{len(waiting)} waiting — `/failed`._")
        return "\n".join(out)

    # --- send plot now -------------------------------------------------
    def _send_plot_for(self, pv: PVConfig, tag: str):
        rt = self.runtime.get(pv.name)
        value = rt.current_value if rt and rt.current_value is not None else 0.0
        units = (rt.current_units if rt and rt.current_units else pv.units) or ""
        level = rt.alert.level if rt else AlertLevel.OK
        payload = AlertPayload(
            level=level, prev_level=level, pv_name=pv.name,
            display_name=pv.display_name, value=value, units=units,
            reason="Manual plot request",
            timestamp_str=api.ns_to_prague_str(api.now_ns()), kind="manual")
        self._launch_alert_worker(payload, self._active_thresholds(pv), tag=tag,
                                  valid_range=self._valid_range(pv))

    def send_plot_now(self):
        pvs = self._selected_pvs()
        if not pvs:
            QMessageBox.information(self, "Send plot", "Select a PV first.")
            return
        self.btn_sendplot.setEnabled(False)
        names = ", ".join(pv.display_name for pv in pvs)
        self._log(f"Sending plot for {names}…")
        # One worker per selected PV so every selection is sent (not just the
        # first). The button re-enables when the first worker reports back.
        for pv in pvs:
            self._send_plot_for(pv, tag="manual")

    # --- canteen menu (/food) -----------------------------------------
    def _start_menu_watch(self):
        """Load the saved menu, then keep both it and the sign-in alive.

        Two jobs on one clock, because they have nothing else in common:

        * the menu itself is fetched at most **once a calendar day**, past the
          configured hour — it does not change more often than that;
        * the borrowed browser session is touched **every tick**, because a web
          session dies of being unused. Without that the pasted sign-in would
          only be good until the next server-side timeout, and the operator
          would be refilling it every morning.

        Answering /food never waits for any of this: the reply is rendered from
        whatever is already in memory.
        """
        self._arm_menu_timer()
        self._start_menu_job("load")     # show the saved menu right away

    def _arm_menu_timer(self, first_ms: int = MENU_FIRST_LOOK_MS):
        """(Re)start the one clock both menu jobs hang off.

        Split out of _start_menu_watch so that saving new credentials can
        re-arm the clock WITHOUT also queueing a "load" — a load would take the
        single job slot and the fetch that is the whole point of saving would be
        dropped (see _start_menu_job).
        """
        if self._menu_timer is not None:
            self._menu_timer.stop()
            self._menu_timer = None
        if not self.settings.get("okbase_enabled"):
            return
        self._menu_timer = QTimer(self)
        self._menu_timer.timeout.connect(self._menu_tick)
        # First look shortly after launch, then settle into the keepalive rhythm
        # in _menu_tick. One parented timer rather than a bare singleShot: an
        # unparented 30 s singleShot outlives the widget and would fire into a
        # deleted object if the tab is closed in the meantime.
        self._menu_timer.setInterval(first_ms)
        self._menu_timer.start()

    def _menu_keepalive_ms(self) -> int:
        mins = float(self.settings.get("okbase_keepalive_min")
                     or okbase_menu.KEEPALIVE_MINUTES_DEFAULT)
        return int(max(1.0, mins) * 60_000)

    def _reload_okbase_sign_in(self):
        """Pick up a sign-in re-pasted from outside, without a restart.

        The session cookie lives in the Windows account's own file, and
        okbase_capture.py (or a second copy of the program) can write a fresh
        one there while this app is running. This app kept its own copy in
        memory from launch, so a new paste used to be invisible until the app
        was closed and opened again. Re-reading the file before each keepalive
        closes that gap: a fresh paste heals the running app on the next tick.
        """
        disk = okbase_menu.load_user_settings()
        if not disk:
            return
        new_cookie = disk.get("okbase_session_cookie") or ""
        old_cookie = self.settings.get("okbase_session_cookie") or ""
        changed = new_cookie and new_cookie != old_cookie
        # Adopt every canteen field from disk — the file is the source of truth
        # for these — but only announce and re-arm when the sign-in itself moved.
        for key in okbase_menu.OKBASE_KEYS:
            if key in disk:
                self.settings[key] = disk[key]
        if changed:
            self._menu_error = ""      # the old verdict is not the new sign-in's
            self._log("Canteen menu: picked up a renewed OKbase sign-in.")

    def _menu_signin_recovered(self):
        """A sign-in was just proved to work — forget the "expired" verdict.

        Called by the Settings dialog the moment its own test succeeds, because
        the operator has then already done the thing the message asked for and
        must not be told to do it again. Every field that quotes the verdict is
        cleared together: `_menu_error` is what `/food` appends, and
        `_menu_last_*` is what `/food status` and the status line read. Leaving
        any of them behind is what made this look like it had not worked.
        """
        self._menu_error = ""
        self._menu_last_check = datetime.now()
        self._menu_last_ok = True
        self._menu_last_decisive = True
        self._log("Canteen menu: the sign-in works and has been saved.")
        # Read the week again so the saved menu and the orders in it catch up
        # with a sign-in that has just come back.
        self._start_menu_job("fetch")

    def _menu_tick(self):
        """Fetch today's menu if it is due, otherwise just keep the sign-in warm."""
        self._reload_okbase_sign_in()
        target = self._menu_keepalive_ms()
        if self._menu_timer is not None and self._menu_timer.interval() != target:
            self._menu_timer.setInterval(target)
        if not self.settings.get("okbase_enabled"):
            return
        now = datetime.now()
        due = (now.date().isoformat() != self._menu_refreshed_day
               and now.hour >= int(self.settings.get("okbase_refresh_hour", 6) or 0))
        # A fetch is a keepalive too — it is a request on the same session — so
        # the two never both run on one tick. The lunch reminder goes first: it
        # is the one with a deadline, and the menu fetch takes the next tick.
        if (self._lunch_checked_day != now.date().isoformat()
                and okbase_menu.lunch_reminder_due(self.settings, now)):
            self._start_menu_job("remind")
            return
        self._start_menu_job("fetch" if due else "ping")

    def _start_menu_job(self, mode: str):
        """Run one menu job on a daemon thread. Returns False if one is running."""
        if self._menu_busy:
            # …unless the one "running" has stopped answering. The thread cannot
            # be cancelled, but after MENU_JOB_WEDGE_S it is dead to us, and the
            # flag would otherwise silence the menu for the rest of the run: a
            # re-pasted sign-in would never be tried and /food would keep saying
            # the old sign-in had expired.
            started = self._menu_started
            waited = (datetime.now() - started).total_seconds() if started else 0.0
            if started is None or waited < MENU_JOB_WEDGE_S:
                return False
            self._log(f"Canteen menu: the previous job has not answered in "
                      f"{waited / 60:.0f} min — starting a new one.")
        self._menu_busy = True
        self._menu_started = datetime.now()
        self._menu_doing = mode
        # Only a fetch is worth announcing every time. A keepalive runs every
        # few minutes, so saying so each time would bury the log — it reports
        # only when its outcome CHANGES (see _on_menu_done).
        if mode in ("fetch", "ask"):
            self._log("Canteen menu: reading it from OKbase…")
        sig = _MenuSignals(self)
        # deleteLater FIRST — see _start_poll: a queued delete still lets the
        # handler below receive its payload, and without it every job leaks its
        # signals object for the lifetime of the tab.
        sig.done.connect(sig.deleteLater)
        sig.done.connect(self._on_menu_done)
        threading.Thread(target=_menu_job, args=(sig, dict(self.settings), mode),
                         daemon=True, name="okbase-menu").start()
        return True

    def _remember_session(self, cookies: str):
        """Save a rotated session back, so the next keepalive touches the live one.

        The portal hands out a new session id when it rotates one, and a
        remember-me renewal creates a brand new session altogether. Keeping the
        first paste for ever would mean pinging a session that no longer exists.

        What arrives here has already been through okbase_menu.merged_cookie_header,
        so it can never be SHORTER than what is stored. That matters: a jar that
        had lost `_shibsession_` used to be written straight over the stored line
        and took the single sign-on with it.
        """
        if not cookies:
            return
        stored = self.settings.get("okbase_session_cookie") or ""
        try:
            from secrets_util import resolve_secret
            if resolve_secret(stored) == cookies:
                return
        except Exception:  # noqa: BLE001
            return
        encrypted = encrypt_secret(cookies)
        self.settings["okbase_session_cookie"] = encrypted
        okbase_menu.save_user_settings({"okbase_session_cookie": encrypted})

    def _on_menu_done(self, result):
        self._menu_busy = False
        self._menu_started = None
        self._menu_doing = ""
        mode, cache, cookies, err = result[:4]
        note = result[4] if len(result) > 4 else ""
        if mode == "ask":
            # A chat question's read; past the sign-in it is a plain fetch.
            mode = "fetch"
            if note:
                import edge_cdp
                self._log(f"Canteen menu: the sign-in had expired — signing in "
                          f"by itself: {note}.")
                self._menu_reply_note = edge_cdp.renewal_note(note)
        was_refresh = mode == "fetch"
        self._remember_session(cookies)
        if mode == "remind":
            self._on_lunch_verdict((cache or {}).get("lunch", ""), err)
            cache = {}
        if cache:
            self._menu_cache = cache
            if was_refresh:
                self._menu_refreshed_day = datetime.now().date().isoformat()
                days = len(cache.get("days") or {})
                self._log(f"Canteen menu: read {days} day(s) from OKbase.")
                # The portal's filter is not documented; once a body has worked,
                # remember it so later refreshes ask the right question first.
                used = cache.get("filter_used")
                if isinstance(used, dict) and used != self.settings.get("okbase_filter"):
                    self.settings["okbase_filter"] = used
                    okbase_menu.save_user_settings({"okbase_filter": used})
        elif mode == "load":
            self._log("Canteen menu: nothing saved yet.")

        if mode in ("fetch", "ping", "remind"):
            # What the last contact with the portal did, so /food status and the
            # Settings dialog can both say it rather than guessing.
            self._menu_error = err
            self._menu_last_check = datetime.now()
            # "Could not reach the portal" is not a verdict on the sign-in, so it
            # must not become one. The last DECISIVE answer is what /food and the
            # status line quote; an unreachable tick only records that it could
            # not tell. Without this, one hiccup made the app announce a dead
            # sign-in and a person went and pasted a live one back in.
            unreachable = okbase_menu.is_unreachable(err)
            no_menu = okbase_menu.is_no_menu(err)
            was_ok = self._menu_last_decisive
            if not unreachable:
                # "No menu published" is an answer from a signed-in portal.
                self._menu_last_ok = no_menu or not err
                self._menu_last_decisive = no_menu or not err
            if no_menu:
                if was_refresh:
                    # Asked and answered for today; reading again every tick
                    # cannot make the canteen publish sooner.
                    self._menu_refreshed_day = datetime.now().date().isoformat()
                    self._log(f"Canteen menu: {err}.")
            elif unreachable:
                if was_ok is not False:
                    self._log(f"Canteen menu: could not reach OKbase — {err}. "
                              f"The sign-in itself is probably fine.")
            elif err and was_refresh:
                self._log(f"Canteen menu: reading it failed — {err}")
            elif mode == "ping" and self._menu_last_decisive != was_ok:
                # A keepalive runs every few minutes; only a CHANGE is news.
                self._log("Canteen menu: the OKbase sign-in works again."
                          if self._menu_last_decisive
                          else f"Canteen menu: the OKbase sign-in stopped "
                               f"working — {err}")

        # An expired browser session is NOT announced in the chat. The canteen
        # menu is a convenience, and an unprompted "the sign-in has expired" is
        # noise about something nobody is waiting for. It is recorded here, and
        # said only when somebody asks: /status carries one line, /food says it
        # under the menu, /food status explains it in full.
        if self._menu_reply_pending:
            self._menu_reply_pending = False
            suffix = self._menu_reply_suffix
            self._menu_reply_suffix = ""
            self._reply(self._food_reply(self._menu_reply_args) + suffix)
        self._menu_reply_note = ""

    def _on_lunch_verdict(self, verdict: str, err: str):
        """Post the morning reminder if today has nothing ordered.

        A failed read decides nothing: the day is not marked, so the next tick
        asks again.
        """
        if not verdict:
            self._log(f"Canteen menu: could not check today's order — {err}")
            return
        now = datetime.now()
        self._lunch_checked_day = now.date().isoformat()
        problem = okbase_menu.mark_lunch_reminded(now)
        if problem:
            self._log(f"Canteen menu: could not record the lunch check — {problem}")
        if verdict == okbase_menu.REMIND_SEND:
            self._reply(okbase_menu.lunch_reminder_text(self.settings, now))
        else:
            self._log(f"Canteen menu: lunch check for today — {verdict}.")

    def _food_status(self) -> str:
        """What the canteen menu is doing, what worked and what did not."""
        lines = ["**🍽 Canteen menu — what I know**"]
        if not self.settings.get("okbase_enabled"):
            lines.append("- **Switched off** in Settings → Canteen menu.")
        days = okbase_menu.cache_days(self._menu_cache)
        if days:
            keys = sorted(days)
            meals = sum(len(v) for v in days.values())
            lines.append(f"- **Saved menu:** {len(days)} day(s), {meals} meal(s), "
                         f"{keys[0]} to {keys[-1]}")
            age = okbase_menu.cache_age_hours(self._menu_cache)
            if age is not None:
                stamp = str(self._menu_cache.get("fetched", ""))[:16].replace("T", " ")
                lines.append(f"- **Read from OKbase:** {stamp} "
                             f"({age:.0f} h ago)")
        else:
            lines.append("- **Saved menu:** none yet")
        if self._menu_doing:
            doing = {"fetch": "reading the menu from OKbase",
                     "ask": "reading the menu from OKbase (signing in "
                            "again if it has expired)",
                     "ping": "checking the OKbase sign-in",
                     "load": "reading the saved menu"}.get(self._menu_doing, self._menu_doing)
            lines.append(f"- **Doing right now:** {doing}")
        if self._menu_last_check is not None:
            if okbase_menu.is_unreachable(self._menu_error):
                outcome = f"the portal did not answer — {self._menu_error}"
            elif okbase_menu.is_no_menu(self._menu_error):
                outcome = f"worked — {self._menu_error}"
            elif self._menu_error:
                outcome = f"failed — {self._menu_error}"
            else:
                outcome = "worked"
            lines.append(f"- **Last contact with OKbase:** "
                         f"{self._menu_last_check:%Y-%m-%d %H:%M} — {outcome}")
        else:
            lines.append("- **Last contact with OKbase:** not tried yet "
                         "in this run")
        # The verdict on the SIGN-IN, which is a different question from the
        # last contact: a portal that did not answer settles nothing, and this
        # line is what stops a person pasting on the strength of a hiccup.
        if self._menu_last_decisive is None:
            lines.append("- **The sign-in itself:** not yet established in this "
                         "run")
        elif self._menu_last_decisive:
            lines.append("- **The sign-in itself:** works — nothing to paste")
        else:
            lines.append("- **The sign-in itself:** refused by the portal — this "
                         "one does need renewing in Settings → Canteen menu")
        mins = float(self.settings.get("okbase_keepalive_min")
                     or okbase_menu.KEEPALIVE_MINUTES_DEFAULT)
        lines.append(f"- **Sign-in kept warm:** every {mins:g} min, so the "
                     f"borrowed browser session does not time out")
        nxt = ("already read today" if self._menu_refreshed_day
               == datetime.now().date().isoformat()
               else f"due after "
                    f"{int(self.settings.get('okbase_refresh_hour', 6) or 0):02d}:00")
        lines.append(f"- **Next read of the menu:** {nxt}")
        return "\n".join(lines)

    def _food_reply(self, args: str) -> str:
        """The /food answer for `args`, from the menu already in memory."""
        text = okbase_menu.answer_food(args, self._menu_cache)
        err = getattr(self, "_menu_error", "")
        note = getattr(self, "_menu_reply_note", "")
        if note and (okbase_menu.is_expired(err) or not err):
            # The program just tried signing in by itself; that line says how
            # it went and, when it failed, what a person has to do.
            text += "\n\n" + note
        elif okbase_menu.is_expired(err):
            # Says WHY the menu is old, next to the menu itself — a plain "read
            # 3 days ago" leaves the reader guessing whether it is broken.
            text += ("\n\n_The OKbase sign-in has expired, so this cannot get "
                     "any newer until it is renewed in Settings._")
        elif okbase_menu.is_no_menu(err):
            text += f"\n\n_{err}._"
        elif okbase_menu.is_unreachable(err):
            # Deliberately a different sentence: this one asks nobody to do
            # anything. Printing the expiry line here is what had a live sign-in
            # pasted in again and again.
            text += ("\n\n_The OKbase portal did not answer just now, so this "
                     "may not be the newest. The sign-in itself looks fine._")
        elif err and not self._menu_cache:
            text += f"\n\n_Last attempt: {err}_"
        return text

    def _freshen_then_reply(self, args: str, suffix: str = "") -> bool:
        """Read the portal, then answer `/food args` from whatever came back.

        True when a read was started and WILL answer; False when it could not
        be started — switched off, or a job already running — and the caller
        must answer from the saved copy itself.

        A read that fails needs no branch here: `_on_menu_done` leaves the
        saved copy in place when nothing came back, so the answer is that copy,
        carrying its own note about how old it is and why it could not get
        newer. That is the fallback, and it says so rather than passing an old
        menu off as today's.
        """
        if not self.settings.get("okbase_enabled"):
            return False
        self._reload_okbase_sign_in()    # a paste done just now, no restart
        if not self._start_menu_job("ask"):
            # One reader is already waiting; a second would overwrite its
            # question. The saved copy is a second or two old at worst here.
            return False
        self._menu_reply_pending = True
        self._menu_reply_args = args
        self._menu_reply_suffix = suffix
        return True

    def _cmd_food(self, pc: "bot_commands.ParsedCommand", email: str = ""):
        req = okbase_menu.parse_food_args(pc.args)
        if req.mode == "skip":
            # `/food skip [N|off]`: no lunch reminder for N days. Saved in the
            # account's okbase.json; the copy held here follows it, or the
            # app's next save would write the old value back.
            if req.error:
                self._reply(f"⚠ {req.error}")
                return
            self._reply(okbase_menu.answer_food_skip(req))
            try:
                self.settings["okbase_remind_skip_until"] = str(
                    okbase_menu.load_user_settings().get(
                        "okbase_remind_skip_until") or "")
            except Exception:  # noqa: BLE001
                pass
            return
        if req.mode == "status":
            # The app knows more than the saved file does — what it is doing
            # right now, and whether the sign-in still works.
            self._reply(self._food_status())
            return
        if req.mode in ("order", "cancel"):
            self._cmd_food_order(req, email)
            return
        if req.mode != "refresh":
            # Every reading command asks OKbase first. The menu changes during
            # the morning and the day closes for orders at no fixed time, so an
            # answer from a copy made hours ago is the wrong answer — and the
            # read costs a second or two. If it cannot be done, the saved copy
            # answers, as it always did.
            if not self._freshen_then_reply(pc.args):
                self._reply(self._food_reply(pc.args))
            return
        if not self.settings.get("okbase_enabled"):
            self._reply("⚠ The canteen menu is switched off in Settings, so I "
                        "cannot read it from OKbase.")
            return
        self._reload_okbase_sign_in()    # a paste done just now, no restart
        if not self._start_menu_job("ask"):
            self._reply("⏳ Already reading the menu from OKbase — one moment.")
            return
        self._menu_reply_pending = True
        self._menu_reply_args = ""       # answer with today's menu when it lands
        self._reply("⏳ Reading the menu from OKbase…")

    # --- signing up for lunch, and off it ------------------------------
    #
    # The only Webex command that WRITES to somebody's HR portal, so it is the
    # only one with a sender check. The sign-in is one person's: an order placed
    # with it is that person's lunch and that person's money, and a Webex room
    # is a shared place where anybody can type.

    ORDER_JOB_MAX_S = 180        # after this a job is assumed dead, not busy

    def _cmd_food_order(self, req, email: str):
        if req.error:
            self._reply(f"⚠ {req.error}")
            return

        day = req.day
        if day is None:
            day = okbase_menu.next_food_day(self._menu_cache)
        if req.mode == "order" and not req.picks:
            # A day with no meal named. The menu for that day IS the answer —
            # and it changes nothing, so it is answered BEFORE the sender and
            # password checks. Asking for a password to look at a menu that
            # `/food friday` already shows anybody would be theatre.
            #
            # Read live like every other menu reply, and here it matters most:
            # the number typed back is resolved against the portal's list, so a
            # list from hours ago would have somebody order by a number that no
            # longer points at the meal they read.
            suffix = ("\n\nPick with `/food order "
                      + day.strftime("%d.%m.") + " 1 pin:yourword` (main "
                      "course 1), or `… soup 2 main 1 pin:yourword`.")
            if not self._freshen_then_reply(day.isoformat(), suffix):
                self._reply(self._food_reply(day.isoformat()) + suffix)
            return

        allowed, why = okbase_menu.may_order(self.settings, email,
                                             req.password)
        if not allowed:
            self._reply(f"⛔ {why}.")
            return
        if not self.settings.get("okbase_enabled"):
            self._reply("⚠ The canteen menu is switched off in Settings, so I "
                        "cannot order anything.")
            return

        # Never a plain boolean: a job that dies without answering would leave
        # the command refused for ever (see the in-flight flag that wedged the
        # PV panel). A stamp expires on its own.
        now_ns = time.monotonic_ns()
        if now_ns - self._order_job_ns < self.ORDER_JOB_MAX_S * 1_000_000_000:
            self._reply("⏳ Still working on the last lunch change — one moment.")
            return
        self._order_job_ns = now_ns

        self._reload_okbase_sign_in()    # a paste done just now, no restart
        self._reply("⏳ " + ("Cancelling" if req.mode == "cancel"
                            else "Ordering") + " lunch…")
        sig = _OrderSignals(self)
        # deleteLater first — same reason as _start_menu_job.
        sig.done.connect(sig.deleteLater)
        sig.done.connect(self._on_order_done)
        threading.Thread(
            target=_order_job,
            args=(sig, dict(self.settings), day, req.picks,
                  req.mode == "cancel", req.lang, req.password),
            daemon=True, name="okbase-order").start()

    def _on_order_done(self, payload):
        outcome, cancelled, lang, cookies = payload
        self._order_job_ns = 0
        if cookies:
            self._remember_session(cookies)
        # The worker struck a code off the file; this copy must be told, or the
        # count in Settings and the "codes left" note would both be stale.
        self._reload_okbase_sign_in()
        if outcome.already:
            # Nothing was changed and no code was spent. What a person wants
            # next is the list they were choosing from, so it goes underneath.
            self._reply(okbase_menu.render_already_ordered(outcome, lang)
                        + "\n\n" + self._food_reply(outcome.day))
            return
        reply = okbase_menu.render_order_outcome(outcome, cancelled, lang)
        if not outcome.error:
            left = okbase_menu.codes_left(self.settings)
            if left <= okbase_menu.CODES_LOW_AT:
                reply += (f"\n\n_{left} ordering code(s) left — make a new "
                          "list in Settings → Canteen menu._")
        self._reply(reply)
        if outcome.error:
            self._log(f"Canteen order failed: {outcome.error}")
            return
        what = "cancelled" if cancelled else "ordered"
        self._log(f"Canteen: {outcome.day} {what}.")
        # Read the week again so `/food orders` and the saved copy agree with
        # what was just done, here and for the always-on listener.
        self._start_menu_job("fetch")

    # --- Webex two-way command listener -------------------------------
    def _start_cmd_listener(self):
        self._stop_cmd_listener()
        if not (self.settings.get("webex_commands_enabled")
                and self.hub.webex.can_listen()):
            return
        self._cmd_primed = False
        self._cmd_last_id = None
        self._cmd_bot_id = None
        self._cmd_poll_inflight = False
        self._cmd_backoff_until_ns = 0
        self._resolve_bot_id()
        poll_s = max(1, int(self.settings.get("webex_command_poll_s", 5)))
        self._cmd_timer = QTimer(self)
        self._cmd_timer.timeout.connect(self._poll_commands)
        self._cmd_timer.setInterval(poll_s * 1000)
        self._cmd_timer.start()
        self._poll_commands()
        self._log(f"Webex command listener on (every {poll_s}s).")

    def _stop_cmd_listener(self):
        if self._cmd_timer is not None:
            self._cmd_timer.stop()
            self._cmd_timer = None
        self._cmd_bot_id = None
        self._cmd_poll_inflight = False
        self._cmd_bot_id_inflight = False
        # Bump so any response from a poll/resolve dispatched before this
        # stop (still in flight in the thread pool, uncancellable) is
        # recognized as stale and discarded instead of being processed as
        # a fresh command — see _on_commands / _on_bot_id.
        self._cmd_gen += 1

    def _resolve_bot_id(self):
        """Fetch the bot's own personId off the UI thread (blocking HTTP call)."""
        if self._cmd_bot_id_inflight:
            return
        self._cmd_bot_id_inflight = True
        gen = self._cmd_gen
        sig = _MeIdSignals(self)
        sig.done.connect(sig.deleteLater)   # see _start_poll
        sig.done.connect(lambda bot_id, g=gen: self._on_bot_id(bot_id, g))
        self._me_id_sig = sig
        QThreadPool.globalInstance().start(_MeIdWorker(sig, self.hub.webex))

    def _on_bot_id(self, bot_id, gen):
        # Released before the staleness check on purpose. The command-poll
        # watchdog bumps _cmd_gen while a resolve may still be in flight; if
        # the flag were only cleared on the fresh-generation path, that resolve
        # would leave it True forever and _resolve_bot_id would return
        # immediately from then on — the bot id would never resolve again.
        self._cmd_bot_id_inflight = False
        if gen != self._cmd_gen:
            return   # listener was restarted/stopped since this request was sent
        self._cmd_bot_id = bot_id
        if not bot_id:
            self._log("⚠ Failed to get bot's personId; will retry on next poll. "
                      "(Own-message IDs are still filtered as a backstop.)")

    def _poll_commands(self):
        # Second heartbeat for the refresh watchdog: this timer and the poll
        # timer are independent, so if the reading loop stops ticking at all
        # (not just stops finishing), the listener still notices and can say so.
        self._check_refresh_health()
        if not self.hub.webex.can_listen():
            return
        if api.now_ns() < self._cmd_backoff_until_ns:
            return   # rate-limited (HTTP 429) — waiting out Retry-After
        if self._cmd_poll_inflight:
            # Watchdog: a poll worker that never reports back (dropped queued
            # signal, thread-pool starvation, or a network stall around a
            # screen lock / WiFi power-save) would wedge this flag True forever
            # and silently kill the command listener — while alerts, which use
            # a generation counter instead of this flag, keep working. That is
            # exactly the "notifies but ignores /list, /stop" failure. If the
            # in-flight poll has outlived any plausible completion time, treat
            # it as lost, discard its result (bump gen), and let a fresh poll
            # proceed so the listener self-heals without an app restart.
            timeout = float(self.settings.get("http_timeout_s", 10.0))
            poll_s = max(1, int(self.settings.get("webex_command_poll_s", 5)))
            max_wait_ns = int(max(poll_s * 5, timeout * 2 + 5) * 1e9)
            if api.now_ns() - self._cmd_poll_started_ns < max_wait_ns:
                return   # previous poll still plausibly running — never overlap
            self._log("⚠ Webex command poll stalled — restarting it "
                      "(listener self-healing).")
            self._cmd_gen += 1   # discard the zombie poll's result when it lands
        if not self._cmd_bot_id:
            self._resolve_bot_id()   # keep retrying until it resolves, off the UI thread
        self._cmd_poll_inflight = True
        self._cmd_poll_started_ns = api.now_ns()
        gen = self._cmd_gen
        sig = _CmdPollSignals(self)
        sig.done.connect(sig.deleteLater)   # see _start_poll: one per poll, forever
        sig.done.connect(lambda result, g=gen: self._on_commands(result, g))
        self._cmd_sig = sig
        QThreadPool.globalInstance().start(
            _CmdPollWorker(sig, self.hub.webex, self._cmd_last_id))

    def _on_commands(self, result, gen):
        if gen != self._cmd_gen:
            return   # listener was restarted/stopped since this poll was sent — discard
        self._cmd_poll_inflight = False
        new_items, newest_id = result
        # Surface poll failures (bad token, bot not in room, network, 403…)
        # in the Log tab — but only when the error changes, to avoid spamming
        # one line every poll interval.
        err = self.hub.webex.last_error
        if err and err != self._cmd_last_logged_error:
            self._log(f"⚠ Webex command poll failed: {err}")
            self._cmd_last_logged_error = err
        elif not err:
            self._cmd_last_logged_error = ""
        # Said once, the first time Webex admits this is a group space: from then on
        # the bot can only see messages that tag it. Worth a line, because "the bot
        # answers nothing" otherwise looks like a broken token and the fix — type
        # the bot's name first — is not something anybody guesses.
        if getattr(self.hub.webex, "mention_only_notice", False):
            self.hub.webex.mention_only_notice = False
            self._log(f"Webex: this room has other people in it, so I only see "
                      f"messages that tag me. Start commands with "
                      f"“{self.hub.webex.mention_name()} /status”.")
        ra = getattr(self.hub.webex, "retry_after_s", 0.0)
        if ra:
            self._cmd_backoff_until_ns = api.now_ns() + int(ra * 1e9)
            self.hub.webex.retry_after_s = 0.0
        if not self._cmd_primed:
            # Establish a baseline WITHOUT processing backlog. Only prime on a
            # *successful* poll: priming on a failed one (newest_id=None) would
            # leave last_id=None, so the next poll would treat the whole fetched
            # backlog as "new" and re-answer every old command — this is what
            # produced the duplicate command-list messages after a restart.
            if err:
                return   # retry priming on the next poll; no baseline yet
            self._cmd_last_id = newest_id
            self._cmd_primed = True
            return
        if newest_id:
            self._cmd_last_id = newest_id
        allow = [e.lower() for e in self.settings.get("webex_command_allowlist", [])]
        for it in new_items:
            mid = it.get("id")
            # Belt-and-braces: never act on a message id twice, even if a
            # listener restart (e.g. after a Settings save, which rebuilds the
            # hub and clears its own-message dedup) makes it reappear.
            if mid:
                if mid in self._cmd_handled_ids:
                    continue
                self._cmd_handled_ids.append(mid)
            if self._cmd_bot_id and it.get("personId") == self._cmd_bot_id:
                continue
            if self.hub.webex.is_own_message(it.get("id")):
                continue
            text = (it.get("text") or "").strip()
            # The sender is settled before the message is: a line with no slash
            # may still be an answer to a question WE asked this person, and
            # who may command the bot is the same rule either way.
            email = (it.get("personEmail") or "").lower()
            if "/" in text:
                if not text.startswith("/"):
                    text = text[text.index("/"):]   # strip a leading @mention
            else:
                bare = self._strip_mention(text)
                low = bare.lower()
                # Be forgiving: a bare "help"/"?"/"commands" (no slash) is
                # treated as /help. Anything else without a slash is ignored
                # so the bot stays quiet during normal conversation.
                if low in ("help", "?", "commands") or low.endswith(" help"):
                    # "plot help" asks about /plot; "please help" does not, so
                    # only a real topic is carried over.
                    asked = low[:-5].strip() if low.endswith(" help") else ""
                    topic = bot_commands.help_topic(asked)
                    text = f"/help {topic}" if topic else "/help"
                elif self._is_change_answer(bare, email):
                    if allow and email not in allow:
                        self._reply(f"⛔ Sorry, {email} is not allowed to "
                                    f"command me.")
                        continue
                    self._answer_change(bare, email)
                    continue
                else:
                    continue
            if allow and email not in allow:
                self._reply(f"⛔ Sorry, {email} is not allowed to command me.")
                continue
            self._handle_command(text, email)

    def _strip_mention(self, text: str) -> str:
        """Drop a leading mention of us from a line that holds no slash.

        Webex delivers the tag as plain text ("Diagnostics 6 15"), and every
        other path finds the command by slicing at the first `/`. An answer to
        a /change listing has no slash to slice at, and in a room with other
        people it MUST carry the tag or it never arrives at all.
        """
        out = (text or "").strip()
        name = (getattr(self.hub.webex, "bot_name", "") or "").strip()
        for cand in ([name] if name else []) + ["Diagnostics", "Diagnostic"]:
            for form in (f"@{cand}", cand):
                if form and out.lower().startswith(form.lower()):
                    rest = out[len(form):]
                    if not rest or rest[:1] in (" ", ",", ":", "\t"):
                        return rest.lstrip(" ,:\t")
        return out

    def _reply(self, markdown: str):
        first = markdown.splitlines()[0] if markdown else ""
        self._log(f"→ Webex: {first}")
        if self.hub.webex.can_listen():
            QThreadPool.globalInstance().start(
                _TextReplyWorker(self.hub.webex, markdown))

    def _find_pvs(self, query: str) -> list:
        """Every PV matching `query`, best first (empty list when none do).

        An exact name wins on its own; otherwise the family-wide PV search rules
        apply — words are tokens, AND-matched anywhere in the name, ranked.
        """
        q = query.strip().lower()
        if not q:
            return []
        exact = [p for p in self.pvs
                 if p.display_name.lower() == q or p.name.lower() == q]
        if exact:
            return exact[:1]
        return bot_commands.search_pvs(self.pvs, q)

    def _find_pv(self, query: str):
        """Return (pv, '') on a unique match, else (None, reason).

        For the commands that really can only take one PV — the live graph.
        """
        if not query.strip():
            return None, "missing PV name"
        matches = self._find_pvs(query)
        if len(matches) == 1:
            return matches[0], ""
        if not matches:
            return None, f"no PV matches '{query}'"
        names = ", ".join(p.display_name for p in matches[:8])
        more = f" (+{len(matches) - 8} more)" if len(matches) > 8 else ""
        return None, f"'{query}' matches several PVs: {names}{more}"

    def _resolve_pvs(self, items: list[str], expand: bool = True):
        """Resolve a comma-separated item list to PVs, keeping the order and
        dropping duplicates. Returns (pvs, errors); 'all' means every PV.

        With `expand` (the default) a fragment that hits several PVs brings all
        of them in — typing `plfe` is how somebody asks for the PLFE group, and
        answering "ambiguous" to that was just an obstacle. Only a fragment that
        hits NOTHING is an error.
        """
        if len(items) == 1 and items[0].strip().lower() == "all":
            return list(self.pvs), []
        pvs, errors, seen = [], [], set()
        for it in items:
            if expand:
                matches = self._find_pvs(it)
                if not matches:
                    errors.append(f"no PV matches '{it}'"
                                  if it.strip() else "missing PV name")
                for pv in matches:
                    if pv.name not in seen:
                        seen.add(pv.name)
                        pvs.append(pv)
                continue
            pv, err = self._find_pv(it)
            if pv is None:
                errors.append(err)
            elif pv.name not in seen:
                seen.add(pv.name)
                pvs.append(pv)
        return pvs, errors

    def _handle_command(self, text: str, email: str):
        pc = bot_commands.parse_command(text)
        cmd = pc.cmd
        args = pc.args.split()       # positional args (numbers, on|off)
        self._log(f"Webex cmd from {email}: {text}")
        try:
            if cmd in ("/help", "/?"):
                # "/help plot" is a question about one command, not a request
                # for the whole cheat sheet again.
                self._reply(self._cmd_help_topic(pc.args) if pc.args.strip()
                            else self._cmd_help())
            elif cmd == "/list":
                self._reply(self._cmd_list(pc.items))
            elif cmd == "/status":
                self._reply(self._cmd_status(pc.items))
            elif cmd == "/alarms":
                self._reply(self._cmd_alarms(pc.items))
            elif cmd in ("/cancel", "/abort", "/nevermind"):
                self._cmd_cancel(email)
            elif cmd in ("/change", "/limit", "/limits"):
                self._cmd_change(pc, email)
            elif cmd == "/undo":
                self._cmd_undo(email)
            elif cmd == "/start":
                self.toggle_monitoring(True)
                self._reply("▶ Monitoring started.")
            elif cmd == "/stop":
                # /stop has always meant "stop alerting", so it keeps that
                # meaning — but a plot left running is exactly what somebody
                # typing /stop may have meant, so say how to drop it.
                busy = [t.label for t in self._chart_jobs if not t.cancelled]
                tail = (f" A plot is still being fetched ({'; '.join(busy)}) — "
                        f"send `/cancel` to drop it.") if busy else ""
                if args:
                    hours = float(args[0])
                    if hours <= 0:
                        raise ValueError("hours must be > 0")
                    self.pause_monitoring(hours)
                    until = api.ns_to_prague(self._resume_at_ns).strftime(
                        "%Y-%m-%d %H:%M")
                    self._reply(f"⏸ Monitoring paused for {hours:g} h — "
                                f"auto-resume at {until}. Send /start to "
                                f"resume now.{tail}")
                else:
                    self.toggle_monitoring(False)
                    self._reply(f"⏹ Monitoring stopped (no auto-resume).{tail}")
            elif cmd == "/window":
                mins = int(float(args[0]))
                self.settings["graph_window_minutes"] = mins
                self.ensure_window_backfilled()
                self.graph.redraw()
                self.persist()
                self._reply(f"Graph window set to {mins} min.")
            elif cmd == "/yaxis":
                # Accepts "/yaxis auto", "/yaxis 10 30" and "/yaxis 10-30".
                rng = bot_commands.parse_yaxis_spec(f"y {pc.args}")
                if rng is None:
                    self.graph.set_yaxis(None, None)
                    self._reply("Y axis: autoscale.")
                else:
                    self.graph.set_yaxis(rng[0], rng[1])
                    self._reply(f"Y axis set to [{rng[0]:g}, {rng[1]:g}].")
            elif cmd == "/graph":
                if not pc.items or pc.first.lower() == "all":
                    self.graph.select_pv(None)
                    self._reply("Graph: all PVs.")
                elif len(pc.items) > 1:
                    self._reply("⚠ The live graph shows one PV or all of them — "
                                "name a single PV, or use `/graph all`. Several "
                                "PVs at once work with `/plot`.")
                else:
                    pv, err = self._find_pv(pc.first)
                    if not pv:
                        self._reply(f"⚠ {err}")
                    else:
                        self.graph.select_pv(pv.name)
                        self._reply(f"Graph: {pv.display_name}.")
            elif cmd == "/plot":
                self._cmd_plot(pc)
            elif cmd in ("/food", "/menu", "/lunch"):
                if okbase_menu.food_in_listen_room(self.settings):
                    self._cmd_food(pc, email)
                else:
                    self._reply(okbase_menu.FOOD_OFF_HERE)
            elif cmd == "/datawatchdog":
                if args and args[0].lower() in ("on", "off"):
                    enabled = args[0].lower() == "on"
                    self.settings["data_watchdog_enabled"] = enabled
                    self.persist()
                    self._reply(f"Data watchdog {'enabled' if enabled else 'disabled'}.")
                else:
                    state = "on" if self.settings.get(
                        "data_watchdog_enabled", True) else "off"
                    self._reply(f"Data watchdog is {state}. "
                                "Use `/datawatchdog on|off` to change.")
            elif cmd in ("/enable", "/disable"):
                self._cmd_enable(pc, email, cmd == "/enable")
            elif cmd in ("/add", "/addpv"):
                self._cmd_add(pc, email)
            elif cmd in ("/remove", "/removepv", "/delete"):
                self._cmd_remove(pc, email)
            elif cmd == "/rename":
                self._cmd_rename(pc, email)
            elif cmd == "/rules":
                self._cmd_rules(pc, email)
            elif cmd == "/rule":
                self._cmd_rule(pc, email)
            elif cmd in ("/snooze", "/mute"):
                self._cmd_snooze(pc, email)
            elif cmd in ("/unsnooze", "/unmute"):
                self._cmd_unsnooze(pc, email)
            elif cmd in ("/ack", "/acknowledge"):
                self._cmd_ack(pc, email)
            elif cmd in ("/history", "/log"):
                self._cmd_history(pc, email)
            elif cmd in ("/failed", "/unsent"):
                self._cmd_failed(pc, email)
            elif cmd == "/digest":
                self._reply(self._digest_text(api.now_ns()))
            elif cmd in ("/ping", "/pulser"):
                # Answered by Lab Assistant (remote_launcher), which is always
                # up: /ping says whether this app is up, /pulser runs Pulser
                # Monitor's night scan. Silent here, so the room does not get
                # two answers (or an "unknown command").
                pass
            elif cmd == "/test":
                self._cmd_test(pc, email)
            elif cmd in ("/channels", "/channel"):
                self._cmd_channels(pc, email)
            elif cmd == "/quiet":
                self._cmd_quiet(pc, email)
            elif cmd == "/pacing":
                self._cmd_pacing(pc, email)
            elif cmd == "/settings":
                self._cmd_settings(pc, email)
            elif cmd in ("/run", "/rundiagnostic"):
                # This command belongs to the standalone listener
                # (remote_launcher.py), which starts the app when it is closed.
                # But the app sits in the same room, and it used to answer
                # "unknown command" to it — so with the listener not running,
                # the only reply /run ever got was an error message, even
                # though the app was up and tracking. Answering here means the
                # app being open is itself the answer. Same wording as the
                # listener uses for the same command.
                if self._monitoring:
                    self._reply("ℹ️ Diagnostic is already running and tracking.")
                else:
                    self._reply(
                        "ℹ️ Diagnostic is already running, but not "
                        "tracking — send `@Diagnostics /start` to arm it "
                        "(or use the Start monitoring button).")
            else:
                self._reply(f"❓ Unknown command {cmd}. Try /help.")
        except bot_commands.CommandError as e:
            # Raised by the parsers with a message written for the chat.
            self._reply(f"⚠ {e} Try /help.")
        except (IndexError, ValueError):
            self._reply(f"⚠ Bad arguments for {cmd}. Try /help.")

    # --- /plot: any number of PVs, any time window ----------------------
    def _cmd_plot(self, pc: "bot_commands.ParsedCommand"):
        if not pc.items:
            self._reply("⚠ Which PV? For example "
                        "`/plot Chiller 1, Chiller 2; 7-18`. "
                        "`/plot all` plots every PV.")
            return
        pvs, errors = self._resolve_pvs(pc.items)
        if errors:
            self._reply("⚠ " + "; ".join(errors))
            return
        if not pvs:
            self._reply("No PVs configured.")
            return
        opts = bot_commands.parse_plot_options(pc.options, api.now_ns(),
                                               api.TZ_PRAGUE)
        if opts.time is not None:
            start_ns, end_ns, label = (opts.time.start_ns, opts.time.end_ns,
                                       opts.time.label)
        else:
            hours = float(self.settings.get("alert_plot_hours", 12)) or 12.0
            end_ns = api.now_ns()
            start_ns = end_ns - int(hours * 3600 * 1e9)
            label = f"last {hours:g} h"
        if not self.hub.is_any_configured():
            self._reply("⚠ No notification channel is configured, so I have "
                        "nowhere to send the plot.")
            return

        names = ", ".join(pv.display_name for pv in pvs)
        short = names if len(names) <= 70 else f"{len(pvs)} PVs"
        # Thresholds only make sense on a single curve — see render_chart_png.
        series = [ChartSeries(pv.name, pv.display_name,
                              self._active_thresholds(pv) if len(pvs) == 1 else None,
                              *self._valid_range(pv))
                  for pv in pvs]
        body = (f"**📈 {names}**\n\n"
                f"- **Window:** {label} (Europe/Prague)\n")
        if opts.yaxis:
            body += f"- **Y range:** {opts.yaxis[0]:g} … {opts.yaxis[1]:g}\n"
        if opts.detail:
            body += "- **Detail:** every single reading\n"
        if opts.dpi:
            body += (f"- **Resolution:** {opts.dpi} dpi "
                     f"({8 * opts.dpi} × {4 * opts.dpi} px)\n")
        for w in opts.warnings:
            body += f"- ⚠ {w}\n"
        body += "\n".join(self._status_line(pv) for pv in pvs)
        body = self._freshness_header() + body
        # Only judge the picture's freshness when the window was asked to run up
        # to now. A window that ends in the past is supposed to stop where it
        # stops, and calling that "not current" would be nonsense.
        live_window = (api.now_ns() - end_ns) < int(120 * 1e9)
        stale_after_s = self._sample_age_limit_s() if live_window else 0.0
        token = _CancelToken(f"{short} — {label}")
        self._chart_jobs.append(token)
        sig = _ChartSignals(self)
        sig.done.connect(sig.deleteLater)   # see _start_poll
        sig.done.connect(self._on_chart_result)
        sig.progress.connect(self._reply)
        self._chart_sig = sig      # handle to the latest; the worker owns it
        QThreadPool.globalInstance().start(_ChartWorker(
            sig, self.hub, series, start_ns, end_ns,
            float(self.settings["http_timeout_s"]),
            f"Plot — {short} ({label})", label, body, opts.yaxis,
            stale_after_s, token, detail=opts.detail,
            max_workers=int(self.settings.get("plot_max_workers", 10)),
            budget=int(self.settings.get("plot_request_budget", 600)),
            n_bins=int(self.settings.get("plot_bins", 900)),
            dpi=opts.dpi or int(self.settings.get("chart_dpi", CHART_DPI)),
            log_fn=self._log))
        hint = "" if opts.time is None or opts.time.hours <= 24 else \
            " Send `/cancel` if you asked for the wrong window."
        if opts.detail and opts.time is not None and opts.time.hours > 48:
            hint += (" `detail` means every reading, so this one may take a "
                     "long while.")
        self._reply(f"📈 Rendering {short} — {label}…{hint}")

    def _cancel_jobs(self) -> list[str]:
        """Take back every plot still being fetched. Returns what was stopped."""
        stopped = []
        for token in self._chart_jobs:
            if not token.cancelled:
                token.cancel()
                stopped.append(token.label)
        return stopped

    def _cmd_cancel(self, email: str = ""):
        stopped = self._cancel_jobs()
        # An unanswered /change listing is also something somebody may want to
        # take back — and leaving it open means the next bare number in the
        # room moves a limit.
        dropped = self._change_pending.pop((email or "").lower(), None)
        if dropped is not None:
            self._log(f"Webex: /change question for {email} dropped.")
        if not stopped:
            self._reply("Dropped my question — nothing changed."
                        if dropped is not None else
                        "Nothing is running — there is nothing to cancel.")
            return
        names = "; ".join(stopped)
        self._log(f"Webex: plot cancelled ({names}).")
        tail = " My open question is dropped too." if dropped else ""
        self._reply(f"🛑 Cancelled: {names}. "
                    f"Requests already sent still have to come back, so it can "
                    f"take a few seconds — but nothing will be sent.{tail}")

    # -- /change ------------------------------------------------------------

    def _is_change_answer(self, text: str, email: str, kinds=None) -> bool:
        """True when `text` reads as a reply to a question this person was
        asked — a /change listing, an /add pick, a /remove confirmation.

        Both halves matter: there has to be a live question from THIS sender,
        and the line has to parse as an answer to it. That is what keeps
        ordinary conversation in the room — and a number typed by somebody who
        never asked — out of the limits.
        """
        sess = self._change_pending.get((email or "").lower())
        if sess is None or sess.stale(api.now_ns()):
            return False
        if kinds is not None and sess.kind not in kinds:
            return False
        if sess.kind == "add":
            return self._add_picks(text, sess) is not None
        if sess.kind == "remove":
            return bot_commands.is_yes(text) is not None
        return bot_commands.looks_like_answer(text, sess.rows)

    def _answer_change(self, text: str, email: str):
        """A reply to a question, however it arrived — bare, or as a command."""
        key = (email or "").lower()
        sess = self._change_pending.get(key)
        now = api.now_ns()
        if sess is None:
            self._reply("⚠ I have not asked you anything. `/change <pv>` "
                        "prints a PV's limits with a number against each.")
            return
        if sess.stale(now):
            del self._change_pending[key]
            again = {"add": "/add", "remove": "/remove"}.get(sess.kind,
                                                             "/change")
            self._reply(f"⚠ That question is more than "
                        f"{CHANGE_SESSION_TTL_S // 60} minutes old, so I have "
                        f"forgotten it — nothing changed. Send `{again} "
                        f"{sess.pv_name}` again.")
            return
        if sess.kind == "add":
            self._answer_add(text, email, sess)
            return
        if sess.kind == "remove":
            self._answer_remove(text, email, sess)
            return
        pv = next((p for p in self.pvs if p.name == sess.pv_name), None)
        if pv is None:
            del self._change_pending[key]
            self._reply(f"⚠ {sess.pv_name} is not configured any more — "
                        f"nothing changed.")
            return
        try:
            pairs = bot_commands.parse_change_answer(text, sess.rows)
        except bot_commands.CommandError as e:
            self._reply(f"⚠ {e}")
            return
        self._apply_limit_changes(pv, pairs, email)

    def _cmd_change(self, pc, email: str):
        """`/change <pv>` prints the listing; `/change 6 15` answers it."""
        key = (email or "").lower()
        raw = pc.args.strip()
        if not raw:
            sess = self._change_pending.get(key)
            if sess is not None and sess.kind == "limits" \
                    and not sess.stale(api.now_ns()):
                pv = next((p for p in self.pvs if p.name == sess.pv_name), None)
                if pv is not None:
                    self._reply(self._change_listing(pv, sess.rows))
                    return
            self._reply(
                "**`/change <pv>`** — move a warning or alarm limit.\n"
                "I print the PV's limits with a number against each one, and "
                "you answer `6 15`. `/list` has the PV names; `/help change` "
                "has the rest.")
            return
        # An answer typed as a command — "/change 6 15" — is how the follow-up
        # is sent in a room, because a bare line there never reaches me.
        if self._is_change_answer(raw, email, kinds=("limits",)):
            self._answer_change(raw, email)
            return
        # "/change DA1; warn high 25" — the house separator, so a PV name with
        # spaces in it can never be mistaken for part of the answer.
        if pc.options:
            pv, err = self._find_pv(pc.first)
            if pv is None:
                self._reply(f"⚠ {err}")
                return
            self._change_in_one_line(pv, ", ".join(pc.options), email)
            return
        # "/change DA1 warn high 25" — no separator. The PV name is the longest
        # leading part that names exactly one PV; whatever is left has to read
        # as an answer, or this was simply a PV name and the listing is what
        # was wanted.
        words = raw.split()
        for cut in range(len(words) - 1, 0, -1):
            hits = self._find_pvs(" ".join(words[:cut]))
            if len(hits) != 1:
                continue
            tail = " ".join(words[cut:])
            if bot_commands.looks_like_answer(tail,
                                              bot_commands.limit_rows(hits[0])):
                self._change_in_one_line(hits[0], tail, email)
                return
        pv, err = self._find_pv(pc.first)
        if pv is None:
            # A fragment fitting several PVs lists them, the way /graph does:
            # there is one list of limits to number, so this really is a
            # one-PV command.
            tail = (" — one PV at a time, so name one of them."
                    if "several" in err else "")
            self._reply(f"⚠ {err}{tail}")
            return
        rows = bot_commands.limit_rows(pv)
        self._change_pending[key] = _ChangeSession(pv.name, rows, api.now_ns())
        self._reply(self._change_listing(pv, rows))

    def _change_in_one_line(self, pv: PVConfig, answer: str, email: str):
        """`/change <pv> <answer>` — the whole thing without the listing."""
        try:
            pairs = bot_commands.parse_change_answer(
                answer, bot_commands.limit_rows(pv))
        except bot_commands.CommandError as e:
            self._reply(f"⚠ {e} `/change {pv.display_name}` prints the list.")
            return
        self._apply_limit_changes(pv, pairs, email)

    def _change_listing(self, pv: PVConfig, rows: list) -> str:
        """The numbered limits of one PV, with the rule in force marked."""
        rt = self.runtime.get(pv.name)
        units = (rt.current_units if rt and rt.current_units else pv.units) or ""
        head = f"**{pv.display_name}** — `{pv.name}`"
        if units:
            head += f", {units}"
        live = self._limits_label(pv, self._match_profile(pv))
        if rt and rt.current_value is not None:
            head += f"\nValue now **{_fmt(rt.current_value)}** — *{live}* in force"
        else:
            head += f"\nNo reading right now — *{live}* in force"
        out = [head, ""]
        scope = None
        for r in rows:
            if r.scope != scope:
                scope = r.scope
                mark = "  ← in force now" if scope == live else ""
                out.append(f"**{scope}**{mark}")
            shown = "not set" if r.value is None else _fmt(r.value)
            out.append(f"`{r.n}` {r.label} **{shown}**")
        who = bot_commands.bot_tag(getattr(self.hub.webex, "bot_name", ""))
        # The worked example is built out of THIS PV's own rows, so it always
        # names a number that exists — a PV with no rules stops at 4 — and
        # pasting it back unchanged moves nothing.
        ex = [r for r in rows if r.scope == live and r.field.endswith("_high")]
        ex = ex or rows
        n1, v1 = ex[0].n, ("15" if ex[0].value is None else _fmt(ex[0].value))
        n2 = ex[-1].n
        out += [
            "",
            f"Answer `{who} {n1} {v1}` — the limit's number, then what it "
            f"should be. In a room the tag is what gets it to me; "
            f"`{who} /change {n1} {v1}` is the same thing. Several at once: "
            f"`{n1} {v1}, {n2} …`. Names work too: `warn high {v1}`.",
            f"`/cancel` drops the question; I forget it after "
            f"{CHANGE_SESSION_TTL_S // 60} min.",
        ]
        return "\n".join(out)

    @staticmethod
    def _limit_get(pv: PVConfig, prof_index, attr):
        if prof_index is None:
            return getattr(pv, attr, None)
        return (pv.profiles[prof_index] or {}).get(attr)

    @staticmethod
    def _limit_set(pv: PVConfig, prof_index, attr, value):
        """Write one bound straight onto the PV.

        Deliberately not via ThresholdsEditor.apply_to, which rebuilds the whole
        profile list out of table cells — here only the one number moves.
        """
        if prof_index is None:
            setattr(pv, attr, value)
        else:
            pv.profiles[prof_index][attr] = value

    def _limit_scope_values(self, pv: PVConfig, prof_index) -> dict:
        return {attr: self._limit_get(pv, prof_index, attr)
                for attr, _ in bot_commands.LIMIT_FIELDS}

    def _apply_limit_changes(self, pv: PVConfig, pairs: list, email: str):
        """Validate, write, save and say what happened."""
        # Try the whole answer on a copy of the affected scopes first: a line
        # that moves two bounds at once has to be judged as a whole, and a
        # refusal must leave nothing written.
        wanted: dict = {}
        for row, value in pairs:
            wanted.setdefault(row.prof_index,
                              self._limit_scope_values(pv, row.prof_index))
            wanted[row.prof_index][row.field] = value
        for prof_index, values in wanted.items():
            problem = bot_commands.check_limit_order(values)
            if problem:
                scope = next(r.scope for r, _ in pairs
                             if r.prof_index == prof_index)
                self._reply(f"⚠ {scope}: {problem} Nothing changed.")
                return
        lines, notes = [], []
        before = self._pv_snapshot(pv, _LIMIT_KEYS)
        rt = self.runtime.get(pv.name)
        now_val = rt.current_value if rt else None
        for row, value in pairs:
            old = self._limit_get(pv, row.prof_index, row.field)
            self._limit_set(pv, row.prof_index, row.field, value)
            shown_old = "not set" if old is None else _fmt(old)
            shown_new = "cleared" if value is None else _fmt(value)
            lines.append(f"**{row.scope}** {row.label}: "
                         f"{shown_old} → **{shown_new}**")
            notes += self._limit_warnings(pv, row, value, now_val)
        self.model.refresh_all()
        self.persist()
        what = "; ".join(lines)
        self._log(f"Webex /change from {email}: {pv.display_name} — {what}")
        self._change_pending.pop((email or "").lower(), None)
        self._push_undo(_UndoStep(
            f"{pv.display_name}: {what}", email, api.now_ns(),
            pv_fields={pv.name: before}))
        self._history_add("change", f"limits — {what}", pv.display_name,
                          email)
        self._reply(self._change_done(pv, lines, notes,
                                      "`/undo` puts it back."))

    def _limit_warnings(self, pv: PVConfig, row, value, now_val) -> list:
        """Things worth saying out loud about a number that was accepted.

        None of these refuse the change — the operator may well mean it — but a
        limit that can never fire, or one the value is already the wrong side
        of, is exactly the shape of a typo.
        """
        out = []
        if value is None:
            out.append(f"**{row.scope}** {row.label} is now unset — that side "
                       f"raises nothing at all.")
            return out
        lo, hi = pv.valid_min, pv.valid_max
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            out.append(f"{_fmt(value)} is outside this PV's valid range "
                       f"({'–' if lo is None else _fmt(lo)} to "
                       f"{'–' if hi is None else _fmt(hi)}), so a reading can "
                       f"never get there.")
        if now_val is not None:
            high_side = row.field.endswith("_high")
            if high_side and now_val > value:
                out.append(f"The value is {_fmt(now_val)} right now, already "
                           f"above the new {row.label}.")
            elif not high_side and now_val < value:
                out.append(f"The value is {_fmt(now_val)} right now, already "
                           f"below the new {row.label}.")
        return out

    def _change_done(self, pv: PVConfig, lines: list, notes: list,
                     tail: str) -> str:
        """The confirmation, including when it bites and where it was saved."""
        try:
            poll_s = int(float(self.settings.get("poll_interval_s", 30)))
        except (TypeError, ValueError):
            poll_s = 30
        try:
            grace_min = float(self.settings.get("rule_change_grace_minutes",
                                                20.0))
        except (TypeError, ValueError):
            grace_min = 20.0
        out = [f"✅ **{pv.display_name}**"]
        out += [f"- {ln}" for ln in lines]
        if notes:
            out += ["", "⚠ " + " ".join(notes)]
        when = f"Takes effect at the next reading (within {poll_s} s)"
        if grace_min > 0:
            when += (f"; alerting for this PV is then held for "
                     f"{grace_min:g} min while the value follows")
        out += ["", when + f". {tail}"]
        if not self.shared_ok:
            out.append("⚠ The shared PV list could not be reached, so this "
                       "change is saved on this PC only.")
        return "\n".join(out)

    # -- /undo: a stack of every change made from the chat -------------------

    @staticmethod
    def _pv_snapshot(pv: PVConfig, keys) -> dict:
        """The named fields of one PV, deep-copied — what /undo restores."""
        return {k: copy.deepcopy(getattr(pv, k)) for k in keys}

    def _push_undo(self, step: "_UndoStep"):
        self._undo_stack.append(step)
        del self._undo_stack[:-UNDO_DEPTH]

    def _pv_named(self, name: str) -> Optional[PVConfig]:
        return next((p for p in self.pvs if p.name == name), None)

    def _after_pv_change(self, structural: bool = False, rules=()):
        """Show a chat change everywhere: the table, the graph, the status.

        `structural` = a PV came, went or was renamed, so the rows and the
        graph's PV list are rebuilt; `rules` = PVs whose dependency PVs or
        rules changed, whose dropdown and verdict are redone at once.
        """
        if structural:
            self._recluster()
            self.model.reset()
            self.graph.refresh_combo()
            self.graph.refresh_data()
            self._update_status()
        for pv in rules:
            self._apply_pv_edit(pv)
        self.model.refresh_all()

    def _cmd_undo(self, email: str):
        """One step back through the changes made from the chat."""
        if not self._undo_stack:
            self._reply("Nothing to undo — nothing has been changed from the "
                        "chat since the program started.")
            return
        step = self._undo_stack.pop()
        gone, structural, rules = [], False, []
        for idx, d in step.removed:
            if self._pv_named(d["name"]) is not None:
                continue            # somebody added it back in the meantime
            pv = PVConfig.from_dict(copy.deepcopy(d))
            self.pvs.insert(min(idx, len(self.pvs)), pv)
            self.runtime[pv.name] = PVRuntime(history=self._new_history())
            self._backfill_one(pv)
            structural = True
        for name in step.added:
            pv = self._pv_named(name)
            if pv is not None:
                self._drop_pv(pv)
                structural = True
        for name, fields in step.pv_fields.items():
            pv = self._pv_named(name)
            if pv is None:
                gone.append(name)
                continue
            for k, v in fields.items():
                setattr(pv, k, copy.deepcopy(v))
            if "display_name" in fields:
                structural = True
            if "gate_pvs" in fields:
                rules.append(pv)
        for k, v in step.settings.items():
            self.settings[k] = copy.deepcopy(v)
        if step.settings:
            self._settings_changed(step.settings)
        self._after_pv_change(structural, rules)
        self.persist()
        self._log(f"Webex /undo from {email}: {step.what}")
        self._history_add("change", f"undo — {step.what}", "", email)
        when = api.ns_to_prague(step.at_ns).strftime("%H:%M")
        who = step.email.split("@")[0] if step.email else "someone"
        out = [f"↩ **Undone:** {step.what}", f"_(by {who} at {when})_"]
        if gone:
            out.append(f"⚠ Not put back for {', '.join(gone)} — that PV is "
                       f"no longer configured.")
        left = len(self._undo_stack)
        out.append(f"{left} more step{'s' if left != 1 else ''} can be "
                   f"undone." if left else "That was the last step I keep.")
        if not self.shared_ok:
            out.append("⚠ The shared PV list could not be reached, so this "
                       "is saved on this PC only.")
        self._reply("\n".join(out))

    # -- PVs: /add, /remove, /rename ---------------------------------------

    def _bot_tag(self) -> str:
        return bot_commands.bot_tag(getattr(self.hub.webex, "bot_name", ""))

    def _drop_pv(self, pv: PVConfig):
        """Take one PV out of the list and everything kept about it."""
        if pv in self.pvs:
            self.pvs.remove(pv)
        self.runtime.pop(pv.name, None)
        self._gate_values.pop(pv.name, None)
        for key in [k for k, s in self._change_pending.items()
                    if s.pv_name == pv.name]:
            del self._change_pending[key]

    def _backfill_one(self, pv: PVConfig):
        """Fetch the graph history of one PV just added from the chat, so its
        curve does not start empty. The same span the others already hold."""
        end = api.now_ns()
        span = min(float(self.settings.get("graph_window_minutes", 60)),
                   float(self.settings["history_minutes"]))
        start = self._backfill_start_ns or end - int(span * 60e9)
        sig = _BackfillSignals(self)
        sig.log.connect(self._log)
        sig.done.connect(sig.deleteLater)
        sig.done.connect(self._on_backfill_one)
        QThreadPool.globalInstance().start(_BackfillWorker(
            sig, [pv.name], start, end, float(self.settings["http_timeout_s"]),
            {pv.name: self._valid_range(pv)}, self._history_cap(), 2))

    def _on_backfill_one(self, results: dict):
        for name, pairs in results.items():
            rt = self.runtime.get(name)
            if rt is None or pairs is None or not len(pairs[0]):
                continue
            rt.history.prepend_samples(*pairs)
            self.graph.redraw()

    @staticmethod
    def _add_picks(text: str, sess) -> Optional[list]:
        """'2' / '2, 5' / '2 5' → the archive names picked, None if the line
        is not a pick from this list."""
        parts = [p for p in re.split(r"[\s,;]+", (text or "").strip()) if p]
        if not parts:
            return None
        names = []
        for p in parts:
            if not p.isdigit():
                return None
            n = int(p)
            if not (1 <= n <= len(sess.choices)):
                return None
            if sess.choices[n - 1] not in names:
                names.append(sess.choices[n - 1])
        return names

    def _cmd_add(self, pc, email: str):
        """`/add <search>` — a PV from the archive, by any part of its name."""
        raw = pc.args.strip()
        if not raw:
            self._reply("**`/add <archive name>`** — start monitoring a PV. "
                        "Any part of the name works; several matches are "
                        "listed to pick from. `/help add` has the rest.")
            return
        if self._is_change_answer(raw, email, kinds=("add",)):
            self._answer_change(raw, email)
            return
        channels = self._all_channels
        if not channels:
            self._prefetch_channels()
            self._reply("⚠ The archive's list of PV names has not loaded yet "
                        "— I have asked for it again; try in a minute.")
            return
        exact = [c for c in channels if c.lower() == raw.lower()]
        if exact:
            self._add_named(exact[:1], email)
            return
        tokens = bot_commands.split_query(raw)
        scored = []
        for i, c in enumerate(channels):
            s = bot_commands.rank_pv_match(c, c, tokens)
            if s is not None:
                scored.append((s, i, c))
        scored.sort()
        hits = [c for _, _, c in scored]
        if not hits:
            self._reply(f"⚠ No archive PV matches `{raw}`. Words are matched "
                        f"anywhere in the name, all of them have to appear.")
            return
        if len(hits) == 1:
            self._add_named(hits, email)
            return
        show = hits[:15]
        key = (email or "").lower()
        self._change_pending[key] = _ChangeSession(
            raw, [], api.now_ns(), kind="add", choices=show)
        configured = {p.name for p in self.pvs}
        out = [f"**{len(hits)} archive PVs match `{raw}`**"
               + (f" — the first {len(show)}:" if len(hits) > len(show)
                  else ":")]
        for n, c in enumerate(show, 1):
            mark = " — *already monitored*" if c in configured else ""
            out.append(f"`{n}` {c}{mark}")
        who = self._bot_tag()
        out += ["", f"Answer `{who} 2` (several: `2, 5`), or "
                    f"`{who} /add 2`. `/cancel` drops it."]
        if len(hits) > len(show):
            out.append("Not in the list? Add another word to narrow it.")
        self._reply("\n".join(out))

    def _answer_add(self, text: str, email: str, sess):
        names = self._add_picks(text, sess)
        if names is None:
            self._reply(f"⚠ Answer with a number from the list, 1 to "
                        f"{len(sess.choices)}.")
            return
        self._change_pending.pop((email or "").lower(), None)
        self._add_named(names, email)

    def _add_named(self, names: list, email: str):
        """Add these archive names as PVs: alerting off, no limits yet."""
        configured = {p.name for p in self.pvs}
        new = [n for n in names if n not in configured]
        if not new:
            shown = ", ".join(self._pv_named(n).display_name for n in names)
            self._reply(f"ℹ️ Already monitored: {shown}.")
            return
        added = []
        for name in new:
            pv = PVConfig(name=name)          # off until it has limits
            self.pvs.append(pv)
            self.runtime[pv.name] = PVRuntime(history=self._new_history())
            self._backfill_one(pv)
            added.append(pv)
        self._after_pv_change(structural=True)
        self.persist()
        what = ", ".join(p.display_name for p in added)
        self._push_undo(_UndoStep(f"added {what}", email, api.now_ns(),
                                  added=[p.name for p in added]))
        self._history_add("change", f"added — {', '.join(new)}", what, email)
        self._log(f"Webex /add from {email}: {', '.join(new)}")
        first = added[0].display_name
        out = ["✅ **Added:** " + "; ".join(
            f"{p.display_name} (`{p.name}`)" for p in added),
            "",
            f"It is read and plotted from now on, but **alerting is off** "
            f"until it has limits: `/change {first}` sets them, then "
            f"`/enable {first}`. It sits in no group — groups are set in the "
            f"window. `/undo` takes it out again."]
        if not self.shared_ok:
            out.append("⚠ The shared PV list could not be reached, so this "
                       "is saved on this PC only.")
        self._reply("\n".join(out))

    def _cmd_remove(self, pc, email: str):
        """`/remove <pv>` — asks first; `ano` answers."""
        raw = pc.args.strip()
        if not raw:
            self._reply("**`/remove <pv>`** — stop monitoring one PV. I ask "
                        "before it goes, and `/undo` brings it back with its "
                        "limits and rules.")
            return
        if self._is_change_answer(raw, email, kinds=("remove",)):
            self._answer_change(raw, email)
            return
        pv, err = self._find_pv(raw)
        if pv is None:
            tail = (" — one PV at a time, so name one of them."
                    if "several" in err else "")
            self._reply(f"⚠ {err}{tail}")
            return
        self._change_pending[(email or "").lower()] = _ChangeSession(
            pv.name, [], api.now_ns(), kind="remove")
        users = [p.display_name for p in self.pvs if pv.name in p.gate_pvs]
        n_rules = len(pv.profiles)
        what = f"**{pv.display_name}** (`{pv.name}`)"
        if n_rules:
            what += f" with its {n_rules} rule{'s' if n_rules != 1 else ''}"
        out = [f"Remove {what}?"]
        if users:
            out.append(f"⚠ It is a dependency PV of {', '.join(users)}: "
                       f"their rules keep reading it, but it leaves the "
                       f"table and the graph.")
        who = self._bot_tag()
        out.append(f"Answer `{who} ano` (or `{who} /remove ano`); `ne` or "
                   f"`/cancel` keeps it. `/undo` would bring it back.")
        self._reply("\n".join(out))

    def _answer_remove(self, text: str, email: str, sess):
        yes = bot_commands.is_yes(text)
        self._change_pending.pop((email or "").lower(), None)
        pv = self._pv_named(sess.pv_name)
        if not yes:
            self._reply("Kept — nothing removed.")
            return
        if pv is None:
            self._reply("⚠ That PV is already gone.")
            return
        idx = self.pvs.index(pv)
        snap = copy.deepcopy(pv.to_dict())
        self._drop_pv(pv)
        self._after_pv_change(structural=True)
        self.persist()
        self._push_undo(_UndoStep(f"removed {pv.display_name}", email,
                                  api.now_ns(), removed=[(idx, snap)]))
        self._history_add("change", f"removed — {pv.name}", pv.display_name,
                          email)
        self._log(f"Webex /remove from {email}: {pv.display_name}")
        out = [f"🗑 **Removed {pv.display_name}.** `/undo` brings it back "
               f"with its limits and rules."]
        if not self.shared_ok:
            out.append("⚠ The shared PV list could not be reached, so this "
                       "is saved on this PC only.")
        self._reply("\n".join(out))

    def _cmd_rename(self, pc, email: str):
        """`/rename <pv>; <new name>` — the name shown everywhere."""
        head, sep, new = pc.args.partition(bot_commands.OPT_SEP)
        new = " ".join(new.split())
        if not sep or not head.strip() or not new:
            self._reply("**`/rename <pv>; <new name>`** — e.g. `/rename "
                        "CHL03-001; DA1 Chiller`. The `;` keeps a name with "
                        "spaces in one piece.")
            return
        pv, err = self._find_pv(head)
        if pv is None:
            self._reply(f"⚠ {err}")
            return
        clash = next((p for p in self.pvs if p is not pv and
                      p.display_name.lower() == new.lower()), None)
        if clash is not None:
            self._reply(f"⚠ `{new}` is already the name of `{clash.name}` — "
                        f"two PVs with one name could not be told apart.")
            return
        old = pv.display_name
        if old == new:
            self._reply(f"ℹ️ It is already called {new}.")
            return
        before = self._pv_snapshot(pv, ("display_name",))
        pv.display_name = new
        self._after_pv_change(structural=True)
        self.persist()
        self._push_undo(_UndoStep(f"renamed {old} → {new}", email,
                                  api.now_ns(), pv_fields={pv.name: before}))
        self._history_add("change", f"renamed from {old}", new, email)
        self._reply(f"✅ **{old}** is now **{new}** (`{pv.name}`). "
                    f"`/undo` puts the old name back.")

    # -- rules --------------------------------------------------------------

    def _rules_listing(self, pv: PVConfig) -> str:
        """Gates and numbered rules of one PV, the rule in force marked."""
        out = [f"**{pv.display_name}** — rules"]
        if not pv.gate_pvs:
            out.append("No dependency PVs, so no rules: the Global limits "
                       "always apply. `/rule <pv>; gate 1 <archive name>` "
                       "adds one.")
            return "\n".join(out)
        for i, g in enumerate(pv.gate_pvs, 1):
            v = self._gate_value(g)
            now = f" — now **{_fmt(v)}**" if v is not None else ""
            out.append(f"Dependency {i}: `{g}`{now}")
        live = self._limits_label(pv, self._match_profile(pv))
        out.append("")
        if not pv.profiles:
            out.append("No rules yet — `/rule <pv>; add <label>; <condition>` "
                       "adds one.")
        for i, prof in enumerate(pv.profiles, 1):
            label = bot_commands.profile_label(prof, i - 1)
            cond = _profile_rule_text(pv, prof) or "any value"
            thr = pv.profile_thresholds(prof)
            lim = " / ".join(
                "–" if v is None else _fmt(v)
                for v in (thr.alarm_low, thr.warn_low, thr.warn_high,
                          thr.alarm_high))
            mark = "  ← in force now" if label == live else ""
            if not thr.is_active():
                lim += " — *no limits yet, so it never applies*"
            out.append(f"`{i}` **{label}**: when {cond} · limits {lim}{mark}")
        g = pv.thresholds()
        out.append("Global: " + " / ".join(
            "–" if v is None else _fmt(v)
            for v in (g.alarm_low, g.warn_low, g.warn_high, g.alarm_high))
            + ("  ← in force now" if live == "Global" else ""))
        out += ["", "_Limits read alarm low / warn low / warn high / alarm "
                    "high. The first rule that matches wins; `/change` "
                    "moves the numbers._"]
        return "\n".join(out)

    def _cmd_rules(self, pc, email: str):
        pv, err = self._find_pv(pc.args.split(bot_commands.OPT_SEP)[0])
        if pv is None:
            self._reply(f"⚠ {err}" if pc.args.strip() else
                        "**`/rules <pv>`** — a PV's dependency PVs and "
                        "rules. `/help rule` shows how to change them.")
            return
        self._reply(self._rules_listing(pv))

    @staticmethod
    def _bot_cond(text: str) -> list:
        """A dependency condition typed in the chat → [lo, hi]. Raises."""
        t = (text or "").strip()
        cond = _parse_cond(t)
        if cond == [None, None] and t.lower().replace(" ", "") not in (
                "", "any", "*", "-", "—"):
            raise bot_commands.CommandError(
                f"`{t}` is not a condition — `1`, `0.2-3`, `>=5`, `<=2` or "
                f"`any`.")
        return cond

    def _rule_index(self, pv: PVConfig, word: str) -> int:
        n = bot_commands.parse_number(word)
        if n is None or not float(n).is_integer() \
                or not (1 <= int(n) <= len(pv.profiles)):
            raise bot_commands.CommandError(
                f"`{word}` is not a rule of {pv.display_name} — "
                + (f"they go 1 to {len(pv.profiles)}." if pv.profiles
                   else "it has none."))
        return int(n) - 1

    def _cmd_rule(self, pc, email: str):
        """`/rule <pv>; <action> …` — edit the conditional rules."""
        segs = [s.strip() for s in pc.args.split(bot_commands.OPT_SEP)]
        if len(segs) < 2 or not segs[0] or not segs[1]:
            self._reply(bot_commands.command_help("rule"))
            return
        pv, err = self._find_pv(segs[0])
        if pv is None:
            self._reply(f"⚠ {err}")
            return
        action, _, rest = segs[1].partition(" ")
        action, rest = action.lower(), rest.strip()
        extra = [s for s in segs[2:]]
        before = self._pv_snapshot(pv, _RULE_KEYS)
        try:
            what = self._rule_edit(pv, action, rest, extra)
        except bot_commands.CommandError as e:
            # Nothing half-done is left behind: the edit works on the PV
            # directly, so a refusal puts the snapshot back.
            for k, v in before.items():
                setattr(pv, k, v)
            self._reply(f"⚠ {e}")
            return
        self._after_pv_change(rules=[pv])
        self.persist()
        self._push_undo(_UndoStep(f"{pv.display_name}: {what}", email,
                                  api.now_ns(), pv_fields={pv.name: before}))
        self._history_add("change", f"rules — {what}", pv.display_name, email)
        self._log(f"Webex /rule from {email}: {pv.display_name} — {what}")
        tail = ("" if self.shared_ok else
                "\n⚠ The shared PV list could not be reached, so this is "
                "saved on this PC only.")
        self._reply(f"✅ {what}. `/undo` puts it back.\n\n"
                    + self._rules_listing(pv) + tail)

    def _rule_edit(self, pv: PVConfig, action: str, rest: str,
                   extra: list) -> str:
        """Apply one /rule action to `pv`; return what was done. Raises."""
        CE = bot_commands.CommandError
        if action in ("add", "new"):
            label = rest or f"rule {len(pv.profiles) + 1}"
            if any((p.get("label") or "").strip().lower() == label.lower()
                   for p in pv.profiles):
                raise CE(f"There is already a rule called `{label}`.")
            if len(extra) > len(pv.gate_pvs):
                raise CE(f"{pv.display_name} has {len(pv.gate_pvs)} "
                         f"dependency PV(s), so a rule takes at most "
                         f"{len(pv.gate_pvs)} condition(s). `gate 1 <name>` "
                         f"adds a dependency PV first.")
            conds = [self._bot_cond(c) for c in extra]
            conds += [[None, None]] * (len(pv.gate_pvs) - len(conds))
            pv.profiles.append({"label": label, "conds": conds,
                                "warn_low": None, "warn_high": None,
                                "alarm_low": None, "alarm_high": None})
            return (f"rule `{len(pv.profiles)}` **{label}** added — it has "
                    f"no limits yet: `/change {pv.display_name}` sets them")
        if action in ("remove", "delete", "del"):
            i = self._rule_index(pv, rest)
            prof = pv.profiles.pop(i)
            return f"rule **{bot_commands.profile_label(prof, i)}** removed"
        if action in ("label", "name", "rename"):
            num, _, label = rest.partition(" ")
            i = self._rule_index(pv, num)
            label = label.strip()
            if not label:
                raise CE("Say the new label: `label 2 Night`.")
            old = bot_commands.profile_label(pv.profiles[i], i)
            pv.profiles[i]["label"] = label
            return f"rule {i + 1} renamed {old} → **{label}**"
        if action in ("cond", "conds", "condition", "when"):
            i = self._rule_index(pv, rest)
            if not extra:
                raise CE("Give the condition after a `;`: "
                         "`cond 2; 1; 0.2`.")
            if len(extra) > len(pv.gate_pvs):
                raise CE(f"{pv.display_name} has only {len(pv.gate_pvs)} "
                         f"dependency PV(s).")
            conds = [self._bot_cond(c) for c in extra]
            conds += [[None, None]] * (len(pv.gate_pvs) - len(conds))
            pv.profiles[i]["conds"] = conds
            label = bot_commands.profile_label(pv.profiles[i], i)
            return (f"rule **{label}** now applies when "
                    f"{_profile_rule_text(pv, pv.profiles[i]) or 'any value'}")
        if action in ("move", "order"):
            words = rest.split()
            if len(words) != 2:
                raise CE("`move <rule> <position>` — e.g. `move 3 1` makes "
                         "rule 3 the first one checked.")
            i = self._rule_index(pv, words[0])
            j = self._rule_index(pv, words[1])
            pv.profiles.insert(j, pv.profiles.pop(i))
            label = bot_commands.profile_label(pv.profiles[j], j)
            return f"rule **{label}** moved to position {j + 1}"
        if action in ("gate", "dep", "dependency"):
            words = rest.split(maxsplit=1)
            if len(words) != 2 or words[0] not in ("1", "2"):
                raise CE("`gate 1 <archive name>` or `gate 2 none`.")
            slot, name = int(words[0]) - 1, words[1].strip()
            if bot_commands.parse_on_off(name) is False or name.lower() in (
                    "none", "clear", "remove"):
                if slot >= len(pv.gate_pvs):
                    raise CE(f"There is no dependency {slot + 1} to clear.")
                gone = pv.gate_pvs.pop(slot)
                for prof in pv.profiles:
                    conds = list(prof.get("conds") or [])
                    if slot < len(conds):
                        conds.pop(slot)
                    prof["conds"] = conds
                return (f"dependency {slot + 1} (`{gone}`) cleared; the "
                        f"rules' conditions on it are gone with it")
            if slot > len(pv.gate_pvs):
                raise CE("Set dependency 1 first.")
            if self._all_channels and name not in self._all_channels:
                hits = [c for c in self._all_channels
                        if c.lower() == name.lower()]
                if not hits:
                    raise CE(f"`{name}` is not an archive PV name — give the "
                             f"full name exactly (`/add` can find it).")
                name = hits[0]
            if name == pv.name:
                raise CE("A PV cannot depend on itself.")
            if slot == len(pv.gate_pvs):
                pv.gate_pvs.append(name)
                for prof in pv.profiles:
                    conds = list(prof.get("conds") or [])
                    conds += [[None, None]] * (len(pv.gate_pvs) - len(conds))
                    prof["conds"] = conds
                return f"dependency {slot + 1} set to `{name}`"
            old = pv.gate_pvs[slot]
            pv.gate_pvs[slot] = name
            return f"dependency {slot + 1} changed `{old}` → `{name}`"
        raise CE(f"`{action}` — the actions are `add`, `remove`, `label`, "
                 f"`cond`, `move` and `gate`. `/help rule` has examples.")

    # -- alerting: /snooze, /unsnooze, /ack ---------------------------------

    def _split_pvs_and_time(self, pc) -> tuple:
        """'/snooze DA1, DA2; 2h' or '/snooze DA1 2h' → (pv items, time text).
        Without a `;` the time is read off the end — at most three words, the
        longest reading first, so `until 18:00` is not cut to `18:00`."""
        if pc.options:
            return pc.items, " ".join(pc.options)
        words = pc.args.split()
        for cut in range(min(3, len(words) - 1), 0, -1):
            tail = " ".join(words[-cut:])
            try:
                bot_commands.parse_until(tail, api.now_ns())
            except bot_commands.CommandError:
                continue
            head = " ".join(words[:-cut])
            return [i.strip() for i in head.split(",") if i.strip()], tail
        return pc.items, ""

    def _cmd_snooze(self, pc, email: str):
        now = api.now_ns()
        if not pc.args.strip():
            snoozed = [p for p in self.pvs
                       if bot_commands.mute_live(p.snoozed_until, now)]
            if not snoozed:
                self._reply("Nothing is snoozed. `/snooze <pv>; 2h` mutes "
                            "one PV's alerts for a while.")
                return
            self._reply("**Snoozed:**\n" + "\n".join(
                f"- **{p.display_name}** "
                f"{bot_commands.until_text(p.snoozed_until, now)}"
                + (f" (by {p.snoozed_by.split('@')[0]})" if p.snoozed_by
                   else "") for p in snoozed))
            return
        items, spec = self._split_pvs_and_time(pc)
        if not spec:
            self._reply("⚠ For how long? `/snooze DA1; 2h`, `; 30m`, "
                        "`; until 8:00`, `; until tomorrow 8:00` or "
                        "`; forever`.")
            return
        end = bot_commands.parse_until(spec, now)
        pvs, errors = self._resolve_pvs(items)
        if errors or not pvs:
            self._reply("⚠ " + "; ".join(errors or ["missing PV name"]))
            return
        before = {p.name: self._pv_snapshot(p, ("snoozed_until",
                                                "snoozed_by"))
                  for p in pvs}
        for p in pvs:
            p.snoozed_until, p.snoozed_by = end, email
        self.model.refresh_all()
        self.persist()
        names = ", ".join(p.display_name for p in pvs)
        until = bot_commands.until_text(end, now)
        self._push_undo(_UndoStep(f"snoozed {names} {until}", email, now,
                                  pv_fields=before))
        self._history_add("change", f"snoozed {until}", names, email)
        self._log(f"Webex /snooze from {email}: {names} {until}")
        off = [p.display_name for p in pvs if not p.enabled]
        note = (f"\n_{', '.join(off)}: alerting is off anyway._"
                if off else "")
        self._reply(f"🔕 **Snoozed {until}:** {names}.\nStill read and "
                    f"plotted; if one is still out of its limits when the "
                    f"snooze ends, one alert goes out then. `/unsnooze` ends "
                    f"it early.{note}")

    def _cmd_unsnooze(self, pc, email: str):
        now = api.now_ns()
        if pc.items and not (len(pc.items) == 1 and
                             pc.items[0].lower() == "all"):
            pvs, errors = self._resolve_pvs(pc.items)
            if errors or not pvs:
                self._reply("⚠ " + "; ".join(errors or ["missing PV name"]))
                return
        else:
            pvs = self.pvs
        pvs = [p for p in pvs if bot_commands.mute_live(p.snoozed_until, now)]
        if not pvs:
            self._reply("Nothing of that is snoozed.")
            return
        before = {p.name: self._pv_snapshot(p, ("snoozed_until",
                                                "snoozed_by"))
                  for p in pvs}
        for p in pvs:
            p.snoozed_until, p.snoozed_by = None, ""
        self.model.refresh_all()
        self.persist()
        names = ", ".join(p.display_name for p in pvs)
        self._push_undo(_UndoStep(f"unsnoozed {names}", email, now,
                                  pv_fields=before))
        self._history_add("change", "snooze ended", names, email)
        self._reply(f"🔔 **Alerts back on:** {names}. One still out of its "
                    f"limits alerts at the next reading.")

    def _cmd_ack(self, pc, email: str):
        """Acknowledge what is in warning/alarm: its reminders stop until the
        level changes."""
        if pc.items and not (len(pc.items) == 1 and
                             pc.items[0].lower() == "all"):
            pool, errors = self._resolve_pvs(pc.items)
            if errors or not pool:
                self._reply("⚠ " + "; ".join(errors or ["missing PV name"]))
                return
        else:
            pool = self.pvs
        now = api.now_ns()
        got = []
        for p in pool:
            rt = self.runtime.get(p.name)
            if rt is None or not p.enabled \
                    or rt.alert.level == AlertLevel.OK:
                continue
            rt.acked_level, rt.acked_by, rt.acked_ns = (
                rt.alert.level, email, now)
            got.append((p, rt.alert.level))
        if not got:
            self._reply("Nothing to acknowledge — no PV of that is in "
                        "warning or alarm right now.")
            return
        self.model.refresh_all()
        names = ", ".join(f"{p.display_name} ({lv.label.lower()})"
                          for p, lv in got)
        self._history_add("change", "acknowledged", names, email)
        self._log(f"Webex /ack from {email}: {names}")
        self._reply(f"👍 **Acknowledged:** {names}.\nNo more reminders "
                    f"while they stay at that level; getting worse, or "
                    f"recovering, is announced as usual.")

    # -- /history, /test ----------------------------------------------------

    _HISTORY_ICON = {"alert": "📣", "held": "🔇", "failed": "⚠",
                     "gave_up": "⛔", "change": "✏️", "test": "🧪"}

    def _cmd_history(self, pc, email: str):
        now = api.now_ns()
        rows = list(self._history)
        if pc.options:
            tr = bot_commands.parse_time_spec(pc.options[0], now)
            rows = [r for r in rows if tr.start_ns <= r["t"] <= tr.end_ns]
            span = f" — {tr.label}"
        else:
            span = ""
        what = ""
        if pc.items:
            tokens = bot_commands.split_query(" ".join(pc.items))
            rows = [r for r in rows if r.get("pv") and all(
                t in r["pv"].lower() for t in tokens)]
            what = f" — {', '.join(pc.items)}"
        if not rows:
            self._reply(f"Nothing in the history{what}{span}.")
            return
        shown = rows[-20:]
        today = api.ns_to_prague(now).date()
        out = [f"**History{what}{span}** — the last {len(shown)} of "
               f"{len(rows)}, newest last:"]
        for r in shown:
            t = api.ns_to_prague(r["t"])
            stamp = t.strftime("%H:%M") if t.date() == today \
                else t.strftime("%d.%m. %H:%M")
            icon = self._HISTORY_ICON.get(r.get("kind"), "•")
            pv = f"**{r['pv']}** " if r.get("pv") else ""
            who = (f" — {r['who'].split('@')[0]}" if r.get("who") else "")
            out.append(f"`{stamp}` {icon} {pv}{r.get('text', '')}{who}")
        out.append("")
        out.append("_📣 sent · 🔇 held back · ⚠ failed, tried again · ⛔ given "
                   "up · ✏️ changed from the chat. `/history <pv>; 24h` narrows "
                   "it; `/failed` lists what did not go out._")
        self._reply("\n".join(out))

    def _cmd_test(self, pc, email: str):
        active = self.hub.active_channels()
        if not active:
            self._reply("⚠ No alert channel is configured on this PC, so "
                        "there is nothing to test.")
            return
        only = active
        if pc.args.strip():
            want = bot_commands.parse_channels(pc.args)
            only = [c for c in want if c in active]
            if not only:
                self._reply(f"⚠ {', '.join(want)} is not set up here — the "
                            f"working channels are {', '.join(active)}.")
                return
        sig = _TestSignals(self)
        sig.done.connect(sig.deleteLater)
        sig.done.connect(lambda res: self._on_test_done(res, email))
        self._test_sig = sig
        QThreadPool.globalInstance().start(_TestWorker(sig, self.hub, only))
        self._reply(f"🧪 Sending a test message to {', '.join(only)}…")

    def _on_test_done(self, result, email: str):
        tried, errors = result
        parts = [f"{c} ✗ ({errors[c]})" if c in errors else f"{c} ✓"
                 for c in tried]
        self._history_add("test", ", ".join(parts), "", email)
        muted = [c for c in tried if bot_commands.channel_hold_reason(
            self.settings, c, bot_commands.LEVEL_ALARM, 0, "transition",
            api.now_ns())]
        tail = (f"\n_A test ignores mutes and quiet hours; real alerts on "
                f"{', '.join(muted)} are held right now — `/channels`._"
                if muted else "")
        self._reply(("✅ " if not errors else "⚠ ") + "Test: "
                    + ", ".join(parts) + "." + tail)

    # -- channels and quiet hours -------------------------------------------

    def _channel_lines(self, now: int) -> list:
        out = []
        active = set(self.hub.active_channels())
        offs = self.settings.get("channel_off_until") or {}
        for ch in bot_commands.CHANNELS:
            if ch not in active:
                out.append(f"- **{ch}** — not set up on this PC")
                continue
            if bot_commands.mute_live(offs.get(ch), now):
                out.append(f"- **{ch}** — 🔇 muted "
                           f"{bot_commands.until_text(offs[ch], now)}")
                continue
            quiet = []
            if self.settings.get("quiet_rules_enabled", True):
                for i, r in enumerate(self.settings.get("quiet_rules") or [],
                                      1):
                    if ch in (r.get("channels") or []) and \
                            bot_commands.quiet_rule_active(r, now):
                        quiet.append(f"quiet rule {i} "
                                     f"({bot_commands.HOLD_TEXT[r['hold']]})")
            out.append(f"- **{ch}** — " + ("🌙 " + "; ".join(quiet)
                                          if quiet else "✅ on"))
        return out

    def _cmd_channels(self, pc, email: str):
        now = api.now_ns()
        words = pc.args.replace(",", " ").split()
        if not words:
            out = ["**Alert channels**"] + self._channel_lines(now)
            n = len(self.settings.get("quiet_rules") or [])
            master = self.settings.get("quiet_rules_enabled", True)
            out += ["", f"{n} quiet rule{'s' if n != 1 else ''}"
                        + ("" if master else " — *all suspended*")
                        + " (`/quiet`). `/channels email off 4h` mutes one, "
                          "`/channels email on` ends it."]
            self._reply("\n".join(out))
            return
        idx = next((i for i, w in enumerate(words)
                    if bot_commands.parse_on_off(w) is not None), None)
        if idx is None or idx == 0:
            self._reply("⚠ `/channels <channel> off [how long]` or "
                        "`/channels <channel> on` — e.g. `/channels email "
                        "off 4h`.")
            return
        chans = bot_commands.parse_channels(" ".join(words[:idx]))
        on = bot_commands.parse_on_off(words[idx])
        spec = " ".join(words[idx + 1:])
        offs = dict(self.settings.get("channel_off_until") or {})
        before = {"channel_off_until": copy.deepcopy(offs)}
        if on:
            for c in chans:
                offs.pop(c, None)
            text = f"{', '.join(chans)} on"
        else:
            end = (bot_commands.parse_until(spec, now) if spec
                   else bot_commands.FOREVER)
            for c in chans:
                offs[c] = end
            text = (f"{', '.join(chans)} muted "
                    f"{bot_commands.until_text(end, now)}")
        self.settings["channel_off_until"] = offs
        self.persist()
        self._push_undo(_UndoStep(text, email, now, settings=before))
        self._history_add("change", text, "", email)
        self._log(f"Webex /channels from {email}: {text}")
        warn = ""
        active = self.hub.active_channels()
        if not on and active and all(
                bot_commands.mute_live(offs.get(c), now) for c in active):
            warn = ("\n⚠ **Every channel is muted now — no alert reaches "
                    "anybody.**")
        self._reply(f"✅ {text}.{warn}\n\n" + "\n".join(
            self._channel_lines(now)))

    def _quiet_listing(self, now: int) -> str:
        rules = self.settings.get("quiet_rules") or []
        master = self.settings.get("quiet_rules_enabled", True)
        out = ["**Quiet rules**" + ("" if master else
                                    " — ⏸ *all suspended* (`/quiet on`)")]
        if not rules:
            out.append("None. Example: `/quiet add email; mon-fri; "
                       "22:00-06:00; warnings`.")
        for i, r in enumerate(rules, 1):
            live = (" — 🌙 *in force now*" if master and
                    bot_commands.quiet_rule_active(r, now) else "")
            out.append(f"`{i}` {bot_commands.quiet_rule_text(r)}{live}")
        out.append("")
        out.append("_`/quiet remove 2`, `/quiet off 2` / `on 2`, `/quiet off` "
                   "suspends them all. `/help quiet` has the rest._")
        return "\n".join(out)

    def _cmd_quiet(self, pc, email: str):
        now = api.now_ns()
        segs = [s.strip() for s in pc.args.split(bot_commands.OPT_SEP)]
        first = segs[0].split()
        if not first:
            self._reply(self._quiet_listing(now))
            return
        action, rest = first[0].lower(), first[1:]
        rules = copy.deepcopy(self.settings.get("quiet_rules") or [])
        before = {"quiet_rules": copy.deepcopy(rules),
                  "quiet_rules_enabled":
                      self.settings.get("quiet_rules_enabled", True)}
        if action in ("add", "new"):
            rule = bot_commands.parse_quiet_rule([" ".join(rest)] + segs[1:])
            rules.append(rule)
            self.settings["quiet_rules"] = rules
            text = f"quiet rule {len(rules)} added: " \
                   f"{bot_commands.quiet_rule_text(rule)}"
        elif action in ("remove", "delete", "del"):
            i = self._quiet_index(rules, rest)
            rule = rules.pop(i)
            self.settings["quiet_rules"] = rules
            text = f"quiet rule {i + 1} removed: " \
                   f"{bot_commands.quiet_rule_text(rule)}"
        elif bot_commands.parse_on_off(action) is not None:
            on = bot_commands.parse_on_off(action)
            if rest:
                i = self._quiet_index(rules, rest)
                rules[i]["on"] = on
                self.settings["quiet_rules"] = rules
                text = f"quiet rule {i + 1} {'on' if on else 'off'}"
            else:
                self.settings["quiet_rules_enabled"] = on
                text = ("quiet rules on" if on else
                        "quiet rules suspended — every alert goes out")
        else:
            raise bot_commands.CommandError(
                "`/quiet add …`, `/quiet remove 2`, `/quiet on|off [n]` — "
                "`/help quiet` has examples.")
        self.persist()
        self._push_undo(_UndoStep(text, email, now, settings=before))
        self._history_add("change", text, "", email)
        self._log(f"Webex /quiet from {email}: {text}")
        self._reply(f"✅ {text}.\n\n" + self._quiet_listing(now))

    @staticmethod
    def _quiet_index(rules: list, rest: list) -> int:
        n = bot_commands.parse_number(rest[0]) if len(rest) == 1 else None
        if n is None or not float(n).is_integer() \
                or not (1 <= int(n) <= len(rules)):
            raise bot_commands.CommandError(
                "Say the rule's number from `/quiet` — "
                + (f"1 to {len(rules)}." if rules else "there are none."))
        return int(n) - 1

    # -- pacing and the overview --------------------------------------------

    def _settings_changed(self, keys):
        """Put settings changed from the chat (or by /undo) into effect."""
        if any(p[1] in keys for p in bot_commands.PACING):
            self.evaluator = AlertEvaluator(self._eval_config())

    def _pacing_lines(self) -> list:
        out = []
        for word, key, label, unit, _lo, _hi in bot_commands.PACING:
            v = self.settings.get(key)
            shown = ("on" if v else "off") if unit == "" else \
                f"{_fmt(float(v))} {unit}"
            out.append(f"- `{word}` {label}: **{shown}**")
        return out

    def _cmd_pacing(self, pc, email: str):
        if not pc.args.strip():
            self._reply("**Alert pacing** (the same as Settings → "
                        "Monitoring)\n" + "\n".join(self._pacing_lines())
                        + "\n\n_`/pacing reminder 60, recovery off` changes "
                          "them; `/help pacing` says what each does._")
            return
        pairs = bot_commands.parse_pacing(pc.args)
        before = {k: self.settings.get(k) for k, _ in pairs}
        for k, v in pairs:
            self.settings[k] = v
        self._settings_changed(before)
        self.persist()
        labels = {p[1]: p for p in bot_commands.PACING}
        text = "; ".join(
            f"{labels[k][2]} "
            + (("on" if v else "off") if labels[k][3] == "" else
               f"{_fmt(float(v))} {labels[k][3]}") for k, v in pairs)
        now = api.now_ns()
        self._push_undo(_UndoStep(f"pacing: {text}", email, now,
                                  settings=before))
        self._history_add("change", f"pacing — {text}", "", email)
        self._log(f"Webex /pacing from {email}: {text}")
        self._reply(f"✅ {text}.\n_Shared with the PV list, so every copy "
                    f"of the program paces the same._")

    def _cmd_settings(self, pc, email: str):
        now = api.now_ns()
        mon = ("▶ MONITORING" if self._monitoring
               else "⏹ stopped (reading only)")
        if not self._monitoring and self._resume_at_ns:
            mon += " — back on at " + api.ns_to_prague(
                self._resume_at_ns).strftime("%H:%M")
        out = [f"**Diagnostic — {mon}**", "", "**Channels**"]
        out += self._channel_lines(now)
        rules = self.settings.get("quiet_rules") or []
        if rules:
            out += ["", "**Quiet rules**"
                    + ("" if self.settings.get("quiet_rules_enabled", True)
                       else " — suspended")]
            out += [f"`{i}` {bot_commands.quiet_rule_text(r)}"
                    for i, r in enumerate(rules, 1)]
        out += ["", "**Pacing**"] + self._pacing_lines()
        snoozed = [f"{p.display_name} "
                   f"{bot_commands.until_text(p.snoozed_until, now)}"
                   for p in self.pvs
                   if bot_commands.mute_live(p.snoozed_until, now)]
        acked = [p.display_name for p in self.pvs
                 if (rt := self.runtime.get(p.name)) is not None
                 and rt.acked_level is not None]
        off = [p.display_name for p in self.pvs if not p.enabled]
        out += ["", "**PVs**",
                f"- {len(self.pvs)} configured, {len(self.pvs) - len(off)} "
                f"with alerting on"]
        if snoozed:
            out.append("- 🔕 snoozed: " + "; ".join(snoozed))
        if acked:
            out.append("- 👍 acknowledged: " + ", ".join(acked))
        if off:
            out.append("- alerting off: " + ", ".join(off))
        wd = "on" if self.settings.get("data_watchdog_enabled", True) \
            else "off"
        out += ["", f"Data watchdog: {wd} · Shared PV list: "
                    + ("reachable" if self.shared_ok else "⚠ NOT reachable")]
        self._reply("\n".join(out))

    def _cmd_enable(self, pc, email: str, enable: bool):
        pvs, errors = self._resolve_pvs(pc.items)
        if errors or not pvs:
            self._reply("⚠ " + "; ".join(errors or ["missing PV name"]))
            return
        before = {p.name: self._pv_snapshot(p, ("enabled",)) for p in pvs}
        for pv in pvs:
            pv.enabled = enable
        self.model.refresh_all()
        self.persist()
        state = "enabled" if enable else "disabled"
        names = ", ".join(pv.display_name for pv in pvs)
        self._push_undo(_UndoStep(f"alerting {state} for {names}", email,
                                  api.now_ns(), pv_fields=before))
        self._history_add("change", f"alerting {state}", names, email)
        self._reply(f"Alerting {state} for {names}.")

    def _on_chart_result(self, result):
        token, errors, had_png, cancelled = result
        if token in self._chart_jobs:
            self._chart_jobs.remove(token)
        if cancelled:
            self._log(f"Chart dropped (cancelled): {token.label}.")
            return
        for ch, err in errors.items():
            self._log(f"  {ch} send failed: {err}")
        if not errors:
            self._log("Chart sent." if had_png
                      else "Chart sent (no data in that window — text only).")

    def _cmd_help_topic(self, topic: str) -> str:
        """The long help for one command — the answer to `/help plot`.

        The cheat sheet has to stay skimmable on a phone, so the syntax, the
        worked examples and above all the traps of one command live here
        instead. The canteen is the exception: its own long help already exists
        in okbase_menu, and is handed over rather than written twice.
        """
        asked = topic.strip().lstrip("/").split(";")[0].strip()
        food = okbase_menu.food_in_listen_room(self.settings)
        if bot_commands.help_topic(asked) == "" \
                and asked.split()[0].lower() in ("food", "menu", "lunch"):
            return okbase_menu.FOOD_HELP if food else okbase_menu.FOOD_OFF_HERE
        # Tagging is not a command, so its page cannot be a constant: it has to
        # carry the bot's real name to be worth anything.
        if bot_commands.is_mention_topic(asked):
            return bot_commands.mention_help_full(
                getattr(self.hub.webex, "bot_name", ""))
        body = bot_commands.command_help(asked)
        if body:
            return body
        topics = ", ".join(f"`{t}`" for t in bot_commands.help_topics())
        topics += ", `food`" if food else ""
        return (f"I have no separate page for '{asked}'. Try `/help <command>` "
                f"with one of: {topics}, `mention`.\n\nOr `/help` on "
                f"its own for the whole list of commands.")

    def _cmd_help(self) -> str:
        """The cheat sheet: one line per command, and nothing else.

        This used to run to several screens — the whole catalogue of time
        windows, six lines on /plot alone, and forty on ordering lunch — which
        is no use to somebody standing at the machine with a phone. So each
        command gets ONE line: what it takes, and the single condition that
        would otherwise trip them up. Everything else moved to the `/help
        <command>` pages, which is what those pages are for; the lunch-ordering
        section lives on `/help food`, under okbase_menu.FOOD_HELP.
        """
        # A room with the canteen switched off (Settings → Webex rooms, "/food")
        # hears nothing about it, not even that it exists.
        food = okbase_menu.food_in_listen_room(self.settings)
        food_line = (
            "- `/food [today|tomorrow|week|friday|27.8.]` — the canteen menu, "
            "answered even when the app is closed; ordering lunch is "
            "`/help food`\n") if food else ""
        # The mention rule goes first, and with the bot's real name in it when the
        # listener has already asked Webex for it.
        return (
            bot_commands.mention_help(
                getattr(self.hub.webex, "bot_name", "")) + "\n"
            "\n"
            + bot_commands.SYNTAX_HELP + "\n"
            "\n"
            "**Reading**\n"
            "- `/status [pv]` — value and state; "
            f"`{NOT_REFRESHED_LABEL}` means I stopped reading\n"
            "- `/alarms [pv]` — only what is in warning or alarm now\n"
            "- `/list [pv]` — the configured PVs\n"
            "- `/plot <pv, …>[; window]` — one picture, a curve per PV\n"
            "- `/history [pv][; window]` — alerts sent or held, and changes\n"
            "- `/failed` — alerts that did not go out, and when I try again\n"
            "- `/digest` — the morning summary, now\n"
            "- `/cancel` — drop a running plot or my open question\n"
            "\n"
            "**PVs and limits**\n"
            "- `/change <pv>` — move a warning or alarm limit\n"
            "- `/add <name>`, `/remove <pv>`, `/rename <pv>; <name>` — the "
            "PV list\n"
            "- `/rules <pv>`, `/rule <pv>; …` — dependency PVs and rules\n"
            "- `/undo` — the last change made here, step by step\n"
            "\n"
            "**Alerting**\n"
            "- `/start`, `/stop [hours]` — all alerting on and off\n"
            "- `/enable <pv>`, `/disable <pv>` — one PV or a group\n"
            "- `/snooze <pv>; 2h`, `/unsnooze` — mute PVs for a while\n"
            "- `/ack [pv]` — no more reminders until the level changes\n"
            "- `/channels` — mute one channel; `/quiet` — regular quiet "
            "hours\n"
            "- `/pacing` — reminder interval and the other waits\n"
            "- `/test`, `/settings`, `/datawatchdog on|off`\n"
            "\n"
            "**Window and app**\n"
            "- `/graph <pv|all>`, `/window <min>`, `/yaxis <lo-hi>|auto` — "
            "the app's live graph\n"
            "- `/run` — start the app when it is closed\n"
            "- `/ping` — is Lab Assistant alive, and is the app up\n"
            "- `/pulser` — Pulser Monitor's night scan: last result, "
            "`/pulser on|off`, `/pulser notify on|off`, `/pulser now`\n"
            + food_line +
            "\n"
            "**`/help <command>`** is the long version — the examples and what "
            "to watch out for. Pages: "
            + ", ".join(f"`{t}`" for t in bot_commands.help_topics())
            + (", `food`" if food else "") + ", `mention`.")

    def _status_line(self, p: PVConfig) -> str:
        rt = self.runtime.get(p.name)
        bad = bool(rt and rt.bad_data and rt.current_value is None and p.enabled)
        if rt and rt.current_value is not None:
            val = _fmt(rt.current_value)
        elif bad and rt.raw_value is not None:
            val = _fmt(rt.raw_value)
        else:
            val = "–"
        units = (rt.current_units if rt and rt.current_units else p.units) or ""
        # Freshness comes first: if the number is out of date, saying "ok" about
        # it is worse than saying nothing, because "ok" reads as "checked just
        # now and fine".
        stale = self._pv_stale_note(p, rt)
        if stale:
            state = f"⚠ {NOT_REFRESHED_LABEL} — {stale}"
        elif rt and rt.frozen:
            state = f"⚠ {FROZEN_LABEL} — {rt.frozen_reason}"
        elif not p.enabled:
            state = "off"
        elif bad:
            state = "bad data"
        elif rt and rt.display_level(self._monitoring) is not None:
            state = rt.display_level(self._monitoring).label.lower()
            if not self._monitoring:
                state += ", not monitored"
            elif rt.in_grace():
                # The limits under it changed a moment ago, so this reading is
                # judged against a band the value cannot have reached yet.
                state += (", limits just changed — held until "
                          + api.ns_to_prague(rt.grace_until_ns)
                          .strftime("%H:%M"))
        else:
            state = "no data"
        now = api.now_ns()
        if p.enabled and bot_commands.mute_live(p.snoozed_until, now):
            state += ", snoozed " + bot_commands.until_text(p.snoozed_until,
                                                           now)
        elif rt and rt.acked_level is not None \
                and rt.acked_level == rt.alert.level:
            state += ", acknowledged"
        return f"- **{p.display_name}**: {val} {units} [{state}]"

    def _cmd_list(self, items: Optional[list[str]] = None) -> str:
        """The configured PVs, or just those matching what was typed after
        `/list` — `/list plfe` answers with the PLFE ones."""
        if not self.pvs:
            return "No PVs configured."
        if not items or (len(items) == 1 and items[0].strip().lower() == "all"):
            return "**PVs:**\n" + "\n".join(
                f"- {p.display_name}" for p in self.pvs)
        pvs, errors = self._resolve_pvs(items)
        if not pvs:
            return (f"⚠ {'; '.join(errors)}. Send `/list` for the whole list.")
        what = ", ".join(i.strip() for i in items)
        head = f"**PVs matching '{what}' ({len(pvs)} of {len(self.pvs)}):**"
        out = head + "\n" + "\n".join(f"- {p.display_name}" for p in pvs)
        if errors:
            out += "\n\n_⚠ " + "; ".join(errors) + "._"
        return out

    def _cmd_status(self, items: Optional[list[str]] = None) -> str:
        if not self.pvs:
            return "No PVs configured."
        pvs, errors = self.pvs, []
        if items:
            pvs, errors = self._resolve_pvs(items)
            if not pvs:
                return "⚠ " + "; ".join(errors or ["missing PV name"])
        mon = "MONITORING" if self._monitoring else "stopped (reading only)"
        what = ""
        if items and len(pvs) != len(self.pvs):
            # Say what was matched: a fragment can bring in a whole group, and
            # a list of four lines with no caption looks like the whole list.
            what = (f" — {', '.join(i.strip() for i in items)}: "
                    f"{len(pvs)} of {len(self.pvs)} PVs")
        out = (f"**Status ({mon}){what}:**\n"
               + "\n".join(self._status_line(p) for p in pvs))
        if errors:
            out += "\n\n_⚠ " + "; ".join(errors) + "._"
        # The warning goes ABOVE the values, not below them: read on a phone,
        # the first line is the only one that is certain to be read, and if the
        # numbers are out of date that is the thing to know before reading them.
        out = self._freshness_header() + out
        # Only on the whole-list status, and only as a footer: asked from a
        # phone, this is the one way to see how the PC that runs the monitor is
        # doing after days of uptime.
        if not items:
            out += f"\n\n_{self._freshness_footer()}_"
            snap = memstats.read()
            if snap is not None:
                up = fmt_duration((api.now_ns() - self._mem_start_ns) / 1e9)
                out += (f"\n_Up {up} · {memstats.short_line(snap)}_")
            note = self._menu_signin_note()
            if note:
                out += f"\n_{note}_"
        return out

    def _menu_signin_note(self) -> str:
        """One quiet line for /status when the canteen sign-in needs renewing.

        The only place the app brings the canteen up by itself. Nothing is
        posted when it breaks: /food is a convenience, and an unasked-for
        warning about it is noise. Here it rides along with a status somebody
        asked for, and only when the portal actually REFUSED the sign-in — a
        portal that merely did not answer says nothing.
        """
        if not self.settings.get("okbase_enabled"):
            return ""
        if not okbase_menu.food_in_listen_room(self.settings):
            return ""
        if not okbase_menu.is_expired(getattr(self, "_menu_error", "")):
            return ""
        return ("🍽 Canteen sign-in expired — `/food` still shows the menu read "
                "earlier; renew it in Settings → Canteen menu")

    def _refresh_note_short(self) -> str:
        """One short line saying the values are out of date, or '' when they are
        current.

        The window says the same thing at length; a chat reply is read on a
        phone, where the long version pushes the values themselves off the
        screen. So this is the whole warning: the label, when the last reading
        was taken, and how long ago that is.
        """
        if not self._refresh_fault():
            return ""
        if not self._last_poll_ok_ns:
            return (f"**⚠ {NOT_REFRESHED_LABEL.upper()} — no reading has "
                    f"completed yet.**")
        when = api.ns_to_prague(self._last_poll_ok_ns).strftime("%H:%M:%S")
        age = fmt_duration(self._refresh_age_s())
        return (f"**⚠ {NOT_REFRESHED_LABEL.upper()} — last read {when}, "
                f"{age} ago.**")

    def _freshness_header(self) -> str:
        """The banner that goes above any list of values, or '' when they are
        current."""
        note = self._refresh_note_short()
        return f"{note}\n\n" if note else ""

    def _freshness_footer(self) -> str:
        """One line saying when the values below were actually read."""
        if not self._last_poll_ok_ns:
            return "No reading has completed yet."
        when = api.ns_to_prague(self._last_poll_ok_ns).strftime("%H:%M:%S")
        age = fmt_duration(self._refresh_age_s())
        late = f" — {NOT_REFRESHED_LABEL} ⚠" if self._refresh_fault() else ""
        return f"Values read at {when} ({age} ago){late}"

    def _cmd_alarms(self, items: Optional[list[str]] = None) -> str:
        pool, errors = self.pvs, []
        if items and not (len(items) == 1
                          and items[0].strip().lower() == "all"):
            pool, errors = self._resolve_pvs(items)
            if not pool:
                return "⚠ " + "; ".join(errors or ["missing PV name"])
        scope = ""
        if len(pool) != len(self.pvs):
            scope = f" (of {', '.join(i.strip() for i in items)})"
        lines, frozen = [], []
        for p in pool:
            if not p.enabled:
                continue
            rt = self.runtime.get(p.name)
            val = _fmt(rt.current_value) if rt else "–"
            units = (rt.current_units if rt and rt.current_units else p.units) or ""
            # Out of date as of right now — checked here rather than trusting
            # the verdict stored at the last poll, which is itself out of date
            # when the poll is what stopped. Skipped while the whole program is
            # stalled: the header already says that, and repeating it once per
            # PV would bury the alarms.
            stale = "" if self._refresh_bad else self._pv_stale_note(p, rt)
            if stale:
                frozen.append(f"- **{p.display_name}**: {val} {units} "
                              f"[{NOT_REFRESHED_LABEL} — {stale}]")
                continue
            # A frozen PV is listed as the data fault it is, not as whatever its
            # dead reading happens to score against the limits.
            if rt is not None and rt.frozen:
                frozen.append(f"- **{p.display_name}**: {val} {units} "
                              f"[{rt.frozen_reason}]")
                continue
            level = rt.display_level(self._monitoring) if rt else None
            if level not in (AlertLevel.WARNING, AlertLevel.ALARM):
                continue
            held = (" — limits just changed, held until "
                    + api.ns_to_prague(rt.grace_until_ns).strftime("%H:%M")
                    if self._monitoring and rt.in_grace() else "")
            if bot_commands.mute_live(p.snoozed_until, api.now_ns()):
                held += " — snoozed " + bot_commands.until_text(
                    p.snoozed_until, api.now_ns())
            elif rt.acked_level is not None \
                    and rt.acked_level == rt.alert.level:
                held += " — acknowledged"
            lines.append(f"- **{p.display_name}**: {val} {units} "
                         f"[{level.label.lower()}{held}]")
        out = []
        if lines:
            out.append(f"**Current alarms{scope}:**\n" + "\n".join(lines))
        if frozen:
            out.append(f"**⚠ Reading is not live{scope}:**\n"
                       + "\n".join(frozen))
        note = self._refresh_note_short()
        if not out:
            # "No alarms" is a claim about the present. While the values are
            # out of date it is not one this program is entitled to make.
            if note:
                return (f"{note}\n"
                        f"_I cannot tell whether anything is in alarm right "
                        f"now; nothing was in alarm at the last reading._")
            if not any(p.enabled for p in pool):
                # Otherwise "no alarms" would be a verdict on PVs that are not
                # being judged at all.
                return (f"ℹ️ Alerting is off for every PV{scope}, so there is "
                        f"nothing to report. `/status` shows their values.")
            return (f"✅ No PVs{scope} currently in warning/alarm.\n\n"
                    f"_{self._freshness_footer()}_")
        tail = ("\n\n_⚠ " + "; ".join(errors) + "._") if errors else ""
        return self._freshness_header() + "\n\n".join(out) + tail

    # --- simulate ------------------------------------------------------
    def simulate_alert(self):
        pv = self._selected_pv()
        if not pv:
            QMessageBox.information(self, "Simulate", "Select a PV first.")
            return
        if not self._active_thresholds(pv).is_active():
            QMessageBox.information(
                self, "Simulate",
                "This PV has no thresholds set. Edit/learn limits first.")
            return
        thr = self._active_thresholds(pv)
        # Build a synthetic OK -> ALARM -> OK sequence from the thresholds.
        hi = thr.alarm_high if thr.alarm_high is not None else None
        lo = thr.alarm_low if thr.alarm_low is not None else None
        mid = thr.warn_low if thr.warn_low is not None else (
            thr.warn_high if thr.warn_high is not None else 0.0)
        if thr.warn_low is not None and thr.warn_high is not None:
            mid = (thr.warn_low + thr.warn_high) / 2
        excursion = (hi + 1) if hi is not None else (lo - 1 if lo is not None else mid + 1)
        seq = [mid, excursion, excursion, excursion, mid, mid]
        self._log(f"Simulating alert on {pv.display_name} (bypassing CPVA)…")
        self._sim_state = AlertState()
        # The simulation runs in seconds, so skip the settle wait — it would
        # hold every simulated alert for minutes and nothing would be sent.
        sim_cfg = self._eval_config()
        sim_cfg.settle_minutes = 0.0
        sim_cfg.stable_seconds = 0.0   # same reason — the sim runs in seconds
        self._sim_eval = AlertEvaluator(sim_cfg)
        self._sim_pv = pv
        self._sim_seq = list(seq)
        if self._sim_timer is None:
            self._sim_timer = QTimer(self)
            self._sim_timer.timeout.connect(self._sim_step)
        self._sim_timer.start(900)
        self._sim_step()

    def _sim_step(self):
        if not self._sim_seq:
            self._sim_timer.stop()
            self._log("Simulation finished.")
            return
        v = self._sim_seq.pop(0)
        pv = self._sim_pv
        rt = self.runtime[pv.name]
        rt.current_value = v
        rt.last_update_ns = api.now_ns()
        rt.history.append((rt.last_update_ns, v))
        note = self._sim_eval.evaluate(self._sim_state, v, self._active_thresholds(pv),
                                       rt.last_update_ns)
        # Reflect simulated level in the table without touching the real alert state.
        rt.alert.level = self._sim_state.level
        rt.alert.first_notified_ns = self._sim_state.first_notified_ns
        if note is not None:
            self._dispatch_alert(pv, rt, note)
        self.model.refresh_all()
        self.graph.refresh_data()
