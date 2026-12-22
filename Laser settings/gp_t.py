"""Laser settings — the window that edits a GROUP row (10.12.2026).

A group row watches several channels at once and shows ONE square on the
Overview ("stejně jak v announceru", `Announcer/vl_t.py` `PartsEditor`). The
channels live inside the row, each with its own Min / Max for every hall; the
rules are `ls_core.group_verdict` and friends.

    Name          what the first tab calls the row
    Green when    every channel is in its limits / at least one is
    one line per channel:
        channel name, Find (the usual channel search), the reading now,
        Min / Max for L3, E2, E3, E4, E5, and a cross to take it off

Opened with `open()`, never `exec()`: a nested event loop freezes the other
windows. OK hands the edited row to `on_done`; Cancel changes nothing.
"""

from __future__ import annotations

import copy
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QVBoxLayout)

import ls_core as C
import ls_ui as U

# One character of air beside the widest text a box holds.
_FIT_PAD_CH = 1
# A number box is at least as wide as this ("-200", "19.5").
_NUMBER_FLOOR = "-00.0"
# A channel box is at least as wide as this, so an empty one can be hit.
_PV_FLOOR = "L3-XXX-XXXX:Xxxxxxxx"

_BAD_BOX_QSS = ("QLineEdit { background: #ffd9d6; color: #7f0f08;"
                " border: 1px solid #7f0f08; border-radius: 3px;"
                " padding: 2px 4px; }")


class _FitEdit(QLineEdit):
    """A box exactly as wide as what is typed in it, never narrower than its
    floor — it grows while a longer value is typed."""

    def __init__(self, text="", floor=_NUMBER_FLOOR, parent=None):
        super().__init__(text, parent)
        self._floor = floor
        self.textChanged.connect(self._fit)
        self._fit()

    def _fit(self):
        fm = QFontMetrics(self.font())
        wanted = max(fm.horizontalAdvance(self.text()),
                     fm.horizontalAdvance(self._floor))
        self.setFixedWidth(wanted + fm.horizontalAdvance("0") * _FIT_PAD_CH
                           + 12)


class GroupDialog(QDialog):
    """Edit one group row. `row` is copied; the original is only touched by
    the caller, in `on_done(edited_row)`, after OK.

    `picker` is the channel search window's class (`st_t.ChannelPicker`),
    handed in so this module does not import the Limits tab back.
    `readings` is a callable giving the engine's last readings, for the
    "Now" column; it may be None."""

    def __init__(self, parent, row, picker, on_done, readings=None,
                 last_ok=None):
        super().__init__(parent)
        self.setWindowTitle("Group of channels")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        U.paint_dialog(self)
        self._row = copy.deepcopy(row)
        self._picker = picker
        self._on_done = on_done
        self._readings = readings
        self._last_ok = last_ok
        self._lines = []                # [{"pv", "find", "now", "boxes", "drop"}]

        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(QLabel("Name"))
        self._name = _FitEdit(self._row.get("name") or "", floor="new group")
        self._name.setToolTip("What the first tab calls this row.")
        top.addWidget(self._name)
        top.addSpacing(16)
        top.addWidget(QLabel("Green when"))
        self._join = QComboBox()
        for key in C.GROUP_JOINS:
            self._join.addItem(C.GROUP_JOIN_WORDS[key], key)
        self._join.setCurrentIndex(C.GROUP_JOINS.index(C.group_join(self._row)))
        self._join.setToolTip(
            "Every channel: the square is green only while all of them are in "
            "their limits, and red as soon as one is out.\n"
            "At least one: green while any one of them is in its limits, red "
            "only when every channel is out.\n\n"
            "Red makes the hall blink while shooting; orange means in limits "
            "while nothing is shot; grey means a channel cannot be read.")
        top.addWidget(self._join)
        top.addStretch(1)
        lay.addLayout(top)

        box = QGroupBox("Channels — each with its own limits in every hall")
        self._grid = QGridLayout(box)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(4)
        self._grid.addWidget(self._head("Channel"), 0, 0, 2, 1)
        self._grid.addWidget(self._head("Now"), 0, 2, 2, 1)
        for h, hall in enumerate(C.HALLS):
            col = 3 + 2 * h
            name = self._head(C.hall_shown(hall))
            name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            self._grid.addWidget(name, 0, col, 1, 2)
            for k, word in enumerate(("Min", "Max")):
                cap = QLabel(word)
                cap.setAlignment(Qt.AlignmentFlag.AlignHCenter)
                cap.setStyleSheet(f"color: {U.QUIET};")
                self._grid.addWidget(cap, 1, col + k)
        # Everything packed left; the spare width goes past the last column.
        self._grid.setColumnStretch(self._drop_col() + 1, 1)
        lay.addWidget(box)

        adds = QHBoxLayout()
        self._btn_add = U.button("Add channel", icon_name="plus",
                                 tip="Another line for one more channel.")
        self._btn_add.clicked.connect(lambda: self._add_line())
        adds.addWidget(self._btn_add)
        adds.addStretch(1)
        lay.addLayout(adds)

        self._note = QLabel("")
        self._note.setWordWrap(True)
        ground, ink = U.STATE_COLORS["warn"]
        self._note.setStyleSheet(
            f"QLabel {{ background: {ground}; color: {ink};"
            f" border: 1px solid {ink}; border-radius: 4px; padding: 4px 8px; }}")
        self._note.hide()
        lay.addWidget(self._note)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                | QDialogButtonBox.StandardButton.Cancel)
        ok = btns.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Save the group")
        ok.setStyleSheet(U.PRIMARY_QSS)
        btns.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
            U.BTN_QSS)
        btns.accepted.connect(self._save)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        for part in C.group_parts(self._row):
            self._add_line(part)
        while len(self._lines) < 2:
            self._add_line()

        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._show_now)
        self._tick.start()
        self._show_now()

    # ── building ───────────────────────────────────────────────────────────
    @staticmethod
    def _head(text):
        label = QLabel(text)
        label.setStyleSheet("font-weight: 600;")
        label.setAlignment(Qt.AlignmentFlag.AlignLeft
                           | Qt.AlignmentFlag.AlignBottom)
        return label

    @staticmethod
    def _drop_col():
        return 3 + 2 * len(C.HALLS)

    def _add_line(self, part=None):
        part = part or C.new_part()
        r = 2 + len(self._lines)
        pv = _FitEdit(part.get("pv") or "", floor=_PV_FLOOR)
        pv.setFont(U.mono_font(9))
        pv._fit()
        pv.setPlaceholderText("channel name")
        find = U.button("Find", icon_name="eye",
                        tip="Search the archiver's channel list.")
        now = QLabel("—")
        now.setMinimumWidth(QFontMetrics(now.font()).horizontalAdvance(
            "-000000.00"))
        boxes = {}
        for h, hall in enumerate(C.HALLS):
            entry = C.limits_for(part, hall)
            for k, key in enumerate(("min", "max")):
                edit = _FitEdit(C.level_text(entry.get(key)))
                edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
                edit.setToolTip(
                    f"{'Lower' if key == 'min' else 'Upper'} limit in "
                    f"{C.hall_shown(hall)}. Empty = no limit on this side; "
                    f"a hall with neither uses L3's.")
                edit.textChanged.connect(lambda _t, e=edit: self._check_box(e))
                self._grid.addWidget(edit, r, 3 + 2 * h + k)
                boxes[(hall, key)] = edit
        drop = U.button("", icon_name="cross",
                        tip="Take this channel out of the group.")
        line = {"pv": pv, "find": find, "now": now, "boxes": boxes,
                "drop": drop}
        find.clicked.connect(lambda: self._find(line))
        drop.clicked.connect(lambda: self._drop_line(line))
        pv.textChanged.connect(lambda _t: self._show_now())
        self._grid.addWidget(pv, r, 0)
        self._grid.addWidget(find, r, 1)
        self._grid.addWidget(now, r, 2)
        self._grid.addWidget(drop, r, self._drop_col())
        self._lines.append(line)
        self._sync_drop()
        return line

    def _drop_line(self, line):
        if len(self._lines) <= 1:
            return
        # Take every line out of the grid and put the rest back, so no empty
        # grid row is left in the middle.
        kept = [ln for ln in self._lines if ln is not line]
        parts = [self._part_of(ln, strict=False) for ln in kept]
        for ln in self._lines:
            for w in self._widgets(ln):
                self._grid.removeWidget(w)
                w.deleteLater()
        self._lines = []
        for part in parts:
            self._add_line(part)
        self.adjustSize()

    @staticmethod
    def _widgets(line):
        return [line["pv"], line["find"], line["now"], line["drop"],
                *line["boxes"].values()]

    def _sync_drop(self):
        for ln in self._lines:
            ln["drop"].setEnabled(len(self._lines) > 1)

    def _find(self, line):
        dlg = self._picker(self, line["pv"].text().strip())

        def done(result):
            if result == QDialog.DialogCode.Accepted and dlg.chosen:
                line["pv"].setText(dlg.chosen)
            dlg.deleteLater()

        dlg.finished.connect(done)
        dlg.open()

    # ── the numbers ────────────────────────────────────────────────────────
    def _check_box(self, edit):
        text = edit.text().strip()
        good = not text or C.parse_level(text) is not None
        edit.setStyleSheet("" if good else _BAD_BOX_QSS)

    def _show_now(self):
        readings = self._readings() if self._readings is not None else {}
        last_ok = self._last_ok() if self._last_ok is not None else {}
        now_s = time.time()
        for ln in self._lines:
            pv = ln["pv"].text().strip()
            got = C._read_value({"pv": pv}, readings, last_ok, now_s)
            if got.value is not None:
                text, tip = C.value_text(got.value), ""
            else:
                text = "—"
                tip = (got.problem or "") + (
                    "\nA new channel is read once the group is saved."
                    if got.problem == "not read yet" else "")
            if ln["now"].text() != text:
                ln["now"].setText(text)
            ln["now"].setToolTip(tip.strip())

    def _part_of(self, line, strict=True):
        """The part a line describes; None for a bad number when `strict`."""
        part = C.new_part(line["pv"].text())
        for (hall, key), edit in line["boxes"].items():
            text = edit.text().strip()
            value = C.parse_level(text)
            if strict and text and value is None:
                return None
            part["limits"][hall][key] = value
        return part

    def _save(self):
        problems = []
        parts = []
        for n, ln in enumerate(self._lines, 1):
            part = self._part_of(ln)
            if part is None:
                problems.append(f"Line {n}: a limit box holds something that "
                                f"is not a number.")
                continue
            if not part["pv"]:
                if any(v is not None for e in part["limits"].values()
                       for v in e.values()):
                    problems.append(f"Line {n} has limits but no channel.")
                continue                # an empty line is simply left out
            parts.append(part)
        if not parts:
            problems.append("Put at least one channel in the group.")
        if problems:
            self._note.setText("\n".join(problems))
            self._note.show()
            return
        self._row["name"] = self._name.text().strip() or "group"
        self._row["join"] = self._join.currentData()
        self._row["parts"] = parts
        self._tick.stop()
        self.accept()
        self._on_done(self._row)

    def part_lines(self):
        """The lines as they stand (for the tests)."""
        return [self._part_of(ln, strict=False) for ln in self._lines]

    def line_widgets(self):
        """The widgets of every line (for the tests)."""
        return list(self._lines)

