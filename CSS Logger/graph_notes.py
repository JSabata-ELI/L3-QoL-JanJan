"""
graph_notes.py  —  Notes on the time axis of the CSS Logger graph.

A note is a short text pinned to one moment (a dashed violet line) or to a
stretch of time (a light violet band), e.g. "lamp changed" or "alignment".
Notes are shared: every station sees them on every graph whose window shows
that time, whichever signals it draws. Each note is one small file on the
scratch share (shared_store.py), so two people writing at once never overwrite
each other:

    <scratch>\\Software\\CSS Logger\\shared\\notes\\<id>.json
    {"id", "t0_ns", "t1_ns" (null for a moment), "text", "author", "written",
     "edited_by", "edited", "deleted"}

Deleting a note marks the file "deleted": true — nothing is removed from the
share, so a note deleted by mistake can be brought back by hand.

What lives here: NotesStore (the cache and the files, all share access in
daemon threads), draw_notes (the artists on the graph), NoteDialog (write /
edit one note) and NotesWindow (the list of every note).
"""

from __future__ import annotations

import getpass
import os
import secrets
import threading
import time
from datetime import datetime

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDateTimeEdit, QDialog, QDialogButtonBox,
    QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.transforms import blended_transform_factory

import shared_store
from cpva_core import TZ_PRAGUE

NOTES_SUBDIR = "notes"
REFRESH_EVERY_S = 30.0          # how often the share is read again for others' notes
LABEL_CHARS = 38                # the text on the graph is cut here (full text on hover)
LABEL_ROWS = 4                  # labels close together stack in up to this many rows
NOTE_INK = "#4A148C"            # dark violet: none of the automatic trace colours
NOTE_LINE = "#7B1FA2"
NOTE_FILL = "#CE93D8"
NOTE_BOX = "#F3E5F5"

_NS_PER_DAY = 86_400_000_000_000.0

shared_store.start()


def _user() -> str:
    try:
        return getpass.getuser() or os.environ.get("USERNAME", "") or "?"
    except Exception:
        return os.environ.get("USERNAME", "") or "?"


def ns_to_local(ns) -> datetime:
    return datetime.fromtimestamp(float(ns) / 1e9, TZ_PRAGUE)


def local_to_ns(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_PRAGUE)
    return int(round(dt.timestamp() * 1e9))


def fmt_when(note) -> str:
    t0 = ns_to_local(note["t0_ns"])
    if not note.get("t1_ns"):
        return t0.strftime("%Y-%m-%d %H:%M:%S")
    t1 = ns_to_local(note["t1_ns"])
    end = t1.strftime("%H:%M:%S" if t1.date() == t0.date() else "%Y-%m-%d %H:%M:%S")
    return f"{t0.strftime('%Y-%m-%d %H:%M:%S')} → {end}"


def fmt_length(note) -> str:
    if not note.get("t1_ns"):
        return "moment"
    s = max(0.0, (note["t1_ns"] - note["t0_ns"]) / 1e9)
    if s < 60:
        return f"{s:.0f} s"
    if s < 3600:
        return f"{int(s // 60)} min {int(s % 60)} s"
    if s < 86400:
        return f"{int(s // 3600)} h {int(s % 3600 // 60)} min"
    return f"{int(s // 86400)} d {int(s % 86400 // 3600)} h"


def tooltip_html(note) -> str:
    import html
    text = html.escape(note.get("text", "")).replace("\n", "<br>")
    by = html.escape(note.get("author", "?"))
    wr = note.get("written", "")
    extra = ""
    if note.get("edited"):
        extra = (f"<br>edited by {html.escape(note.get('edited_by', '?'))}, "
                 f"{note['edited']}")
    return (f"<b>{html.escape(fmt_when(note))}</b><br>{text}"
            f"<br><span style='color:#555'>{by}, {wr}{extra}</span>")


# ── the store ────────────────────────────────────────────────────────────────

class NotesStore:
    """Every note known to this program, shared by all setting tabs.

    Reads and writes go to the share in daemon threads; ``version`` grows by
    one whenever the set of notes changes, so a graph can tell whether it has
    to redraw its notes."""

    def __init__(self):
        self._lock = threading.Lock()
        self._notes: dict = {}
        self.version = 0
        self._reading = False
        self._last_read = 0.0
        self.last_error = ""
        # note file name -> ((mtime_ns, size), parsed JSON) from the last read
        self._file_cache: dict = {}

    # where
    def _folder(self, wait: bool = False):
        root = shared_store.folder(timeout_s=(4.0 if wait else 0))
        return (root / NOTES_SUBDIR) if root is not None else None

    def available(self) -> bool:
        return self._folder() is not None

    # reading
    def refresh_async(self, force: bool = False):
        """Read the share again (in a thread) unless that was done recently."""
        with self._lock:
            if self._reading:
                return
            if not force and time.monotonic() - self._last_read < REFRESH_EVERY_S:
                return
            self._reading = True
        threading.Thread(target=self._read_all, daemon=True,
                         name="css-logger-notes-read").start()

    def refresh_now(self):
        """Read the share in this thread (tests, the notes window's Refresh)."""
        with self._lock:
            self._reading = True
        self._read_all(wait=True)

    def _read_all(self, wait: bool = False):
        try:
            folder = self._folder(wait=wait)
            if folder is None:
                return
            found = {}
            # One directory listing (on Windows it carries each file's time and
            # size for free); only a note file that is new or changed since the
            # last read is opened. Every station does this every 30 s, so
            # re-reading every note file each time grew with notes × stations.
            try:
                with os.scandir(folder) as it:
                    entries = [(e.name, e.stat()) for e in it
                               if e.name.endswith(".json")]
            except FileNotFoundError:
                entries = []
            except OSError as exc:
                self.last_error = f"Notes could not be read: {exc}"
                return
            cache = {}
            for name, st in entries:
                key = (st.st_mtime_ns, st.st_size)
                old = self._file_cache.get(name)
                if old is not None and old[0] == key:
                    d = old[1]
                else:
                    d = shared_store.read_json(folder / name)
                    if d is None:
                        continue        # mid-write or unreadable: try next time
                cache[name] = (key, d)
                if isinstance(d, dict) and d.get("id") and d.get("t0_ns"):
                    found[str(d["id"])] = dict(d)   # a copy: the cache stays as read
            self._file_cache = cache
            retry = []
            with self._lock:
                # A note written here a moment ago may not be on the share yet.
                for k, v in self._notes.items():
                    if v.get("_pending") and k not in found:
                        found[k] = v
                    # Its write failed (share was away): the share answers
                    # again, so write it now. A newer copy already on the
                    # share (edited elsewhere) is left alone.
                    if v.get("_unsaved"):
                        v.pop("_unsaved", None)
                        if k in found and found[k] is v:
                            retry.append(dict(v))
                if found != self._notes:
                    self._notes = found
                    self.version += 1
            for note in retry:
                threading.Thread(target=self._write, args=(note,), daemon=True,
                                 name="css-logger-notes-write").start()
        finally:
            with self._lock:
                self._reading = False
                self._last_read = time.monotonic()

    def notes(self, include_deleted: bool = False) -> list:
        """Every note, oldest moment first."""
        with self._lock:
            out = [dict(n) for n in self._notes.values()
                   if include_deleted or not n.get("deleted")]
        out.sort(key=lambda n: (n.get("t0_ns", 0), n.get("id", "")))
        return out

    def get(self, note_id):
        with self._lock:
            n = self._notes.get(note_id)
            return dict(n) if n else None

    # writing
    def add(self, t0_ns, t1_ns, text) -> dict:
        t0_ns, t1_ns = int(t0_ns), (int(t1_ns) if t1_ns else None)
        if t1_ns is not None and t1_ns < t0_ns:
            t0_ns, t1_ns = t1_ns, t0_ns
        if t1_ns is not None and t1_ns == t0_ns:
            t1_ns = None
        note = {
            "id": f"{int(time.time() * 1000)}-{secrets.token_hex(3)}",
            "t0_ns": t0_ns, "t1_ns": t1_ns, "text": str(text).strip(),
            "author": _user(),
            "written": datetime.now(TZ_PRAGUE).strftime("%Y-%m-%d %H:%M"),
            "deleted": False,
        }
        self._put(note)
        return note

    def update(self, note_id, t0_ns=None, t1_ns="keep", text=None) -> "dict | None":
        old = self.get(note_id)
        if old is None:
            return None
        if t0_ns is not None:
            old["t0_ns"] = int(t0_ns)
        if t1_ns != "keep":
            old["t1_ns"] = int(t1_ns) if t1_ns else None
        if old.get("t1_ns") is not None and old["t1_ns"] < old["t0_ns"]:
            old["t0_ns"], old["t1_ns"] = old["t1_ns"], old["t0_ns"]
        if old.get("t1_ns") == old["t0_ns"]:
            old["t1_ns"] = None
        if text is not None:
            old["text"] = str(text).strip()
        old["edited_by"] = _user()
        old["edited"] = datetime.now(TZ_PRAGUE).strftime("%Y-%m-%d %H:%M")
        self._put(old)
        return old

    def delete(self, note_id):
        old = self.get(note_id)
        if old is None:
            return
        old["deleted"] = True
        old["edited_by"] = _user()
        old["edited"] = datetime.now(TZ_PRAGUE).strftime("%Y-%m-%d %H:%M")
        self._put(old)

    def _put(self, note):
        note = dict(note)
        note.pop("_unsaved", None)      # this write tries again anyway
        note["_pending"] = True
        with self._lock:
            self._notes[note["id"]] = note
            self.version += 1
        threading.Thread(target=self._write, args=(note,), daemon=True,
                         name="css-logger-notes-write").start()

    def _write(self, note):
        folder = self._folder(wait=True)
        if folder is None:
            self._mark_unsaved(note["id"])
            self.last_error = ("The scratch share is not reachable: the note is "
                               "saved when it answers again, or lost if this "
                               "program is closed first.")
            return
        clean = {k: v for k, v in note.items() if not k.startswith("_")}
        try:
            shared_store.write_json(folder / f"{note['id']}.json", clean)
        except OSError as exc:
            self._mark_unsaved(note["id"])
            self.last_error = f"The note could not be saved (tried again later): {exc}"
            return
        with self._lock:
            cur = self._notes.get(note["id"])
            if cur is not None and cur.get("_pending"):
                cur.pop("_pending", None)

    def _mark_unsaved(self, note_id):
        with self._lock:
            cur = self._notes.get(note_id)
            if cur is not None and cur.get("_pending"):
                cur["_unsaved"] = True


_STORE = None


def store() -> NotesStore:
    global _STORE
    if _STORE is None:
        _STORE = NotesStore()
        _STORE.refresh_async(force=True)
    return _STORE


def reset_store_for_tests():
    global _STORE
    _STORE = None


# ── on the graph ─────────────────────────────────────────────────────────────

def _cut(text: str, n: int = LABEL_CHARS) -> str:
    first = (text or "").strip().split("\n", 1)[0]
    more = len(first) > n or "\n" in (text or "").strip()
    return (first[:n].rstrip() + "…") if more else first


def draw_notes(ax, notes, epoch_num, fsize=9, dpi=96):
    """Put ``notes`` on ``ax`` (whose x axis is matplotlib date numbers, the
    epoch ``epoch_num`` = date number of 1970-01-01). Returns
    ``[(artist, note), …]`` — the labels, lines and bands, for hit tests.

    Every artist is added with add_artist, which never touches the data
    limits: an axvspan on a date axis can ask the locator for ticks over
    decades (the Shot Finder freeze of 30.10.2026)."""
    out = []
    if not notes:
        return out
    try:
        x_lo, x_hi = ax.get_xlim()
        w_px = max(1.0, float(ax.bbox.width))
        h_px = max(1.0, float(ax.bbox.height))
    except Exception:
        return out
    tr = ax.get_xaxis_transform()
    lab_tr = blended_transform_factory(ax.transData, ax.transAxes)
    lab_fs = max(6.0, float(fsize) - 2.0)
    char_px = 0.6 * lab_fs * dpi / 72.0
    row_frac = (lab_fs * 1.9 * dpi / 72.0) / h_px
    row_end = [-1e18] * LABEL_ROWS
    px_per_x = w_px / max(1e-12, (x_hi - x_lo))
    for note in notes:
        x0 = epoch_num + note["t0_ns"] / _NS_PER_DAY
        x1 = (epoch_num + note["t1_ns"] / _NS_PER_DAY) if note.get("t1_ns") else None
        right = x1 if x1 is not None else x0
        if right < x_lo or x0 > x_hi:
            continue
        if x1 is not None:
            band = Rectangle((x0, 0.0), x1 - x0, 1.0, transform=tr,
                             facecolor=NOTE_FILL, alpha=0.20, edgecolor=NOTE_LINE,
                             linewidth=0.6, zorder=1.5)
            band.set_clip_on(True)
            ax.add_artist(band)
            out.append((band, note))
        line = Line2D([x0, x0], [0.0, 1.0], transform=tr, color=NOTE_LINE,
                      linewidth=1.2, linestyle=(0, (4, 3)), zorder=8)
        ax.add_artist(line)
        out.append((line, note))
        # Label: first free row at this place, the text cut short.
        txt = "✎ " + _cut(note.get("text", ""))
        lx = max(x0, x_lo)
        px = (lx - x_lo) * px_per_x
        need = len(txt) * char_px + 12
        row = next((r for r in range(LABEL_ROWS) if row_end[r] < px), None)
        if row is None:
            row = min(range(LABEL_ROWS), key=lambda r: row_end[r])
        row_end[row] = px + need
        y = 0.985 - row * row_frac
        lab = ax.text(lx, y, txt, transform=lab_tr, ha="left", va="top",
                      fontsize=lab_fs, color=NOTE_INK, zorder=12, clip_on=True,
                      bbox=dict(boxstyle="round,pad=0.25", facecolor=NOTE_BOX,
                                edgecolor=NOTE_LINE, linewidth=0.8, alpha=0.95))
        out.append((lab, note))
    return out


def note_at(artists, event, tol_px=4):
    """The note under the mouse (``event`` from matplotlib), or None: its
    label, or within a few pixels of its line. A band is not a target — it
    covers the whole height, and the cursor values must stay readable there."""
    if event is None or event.x is None:
        return None
    best = None
    for art, note in artists:
        try:
            if hasattr(art, "get_text"):
                if art.contains(event)[0]:
                    return note
            elif isinstance(art, Line2D) and best is None:
                ax = art.axes
                xd = art.get_xdata()[0]
                px = ax.transData.transform((xd, 0))[0]
                y0, y1 = ax.bbox.y0, ax.bbox.y1
                if abs(px - event.x) <= tol_px and y0 <= event.y <= y1:
                    best = note
        except Exception:
            continue
    return best


# ── one note: write / edit ───────────────────────────────────────────────────

_DIALOG_QSS = (
    "QDialog,QWidget#notesWin{background:#f3f3f3;}"
    "QLabel{color:#111;background:transparent;}"
    "QCheckBox{color:#111;}"
    "QPlainTextEdit{background:#ffffff;color:#111;border:1px solid #9aa3ad;}"
    "QDateTimeEdit{background:#ffffff;color:#111;border:1px solid #9aa3ad;"
    "padding:1px 3px;}"
    "QDateTimeEdit:disabled{background:#ececec;color:#9a9a9a;}"
    "QPushButton{background:#ffffff;color:#111;border:1px solid #9aa3ad;"
    "border-radius:3px;padding:3px 12px;}"
    "QPushButton:hover{background:#e8f0fb;}"
    "QPushButton:disabled{color:#9a9a9a;}"
)


def _qdt(ns) -> QDateTime:
    dt = ns_to_local(ns).replace(tzinfo=None)
    return QDateTime(dt)


def _ns_from_edit(ed: QDateTimeEdit) -> int:
    return local_to_ns(ed.dateTime().toPython())


class NoteDialog(QDialog):
    """Write a new note or change one: the text, the moment, and optionally
    the end of a stretch."""

    def __init__(self, parent=None, t0_ns=None, t1_ns=None, text="", title="Note"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet(_DIALOG_QSS)
        now_ns = time.time_ns()
        t0_ns = int(t0_ns if t0_ns is not None else now_ns)
        lay = QVBoxLayout(self)
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.addWidget(QLabel("From:"), 0, 0)
        self.ed_from = QDateTimeEdit(_qdt(t0_ns))
        self.ed_from.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        g.addWidget(self.ed_from, 0, 1)
        self.chk_to = QCheckBox("To:")
        self.chk_to.setToolTip("Tick for a stretch of time; unticked the note "
                               "belongs to one moment")
        self.chk_to.setChecked(bool(t1_ns))
        g.addWidget(self.chk_to, 1, 0)
        self.ed_to = QDateTimeEdit(_qdt(t1_ns or t0_ns))
        self.ed_to.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.ed_to.setEnabled(bool(t1_ns))
        self.chk_to.toggled.connect(self.ed_to.setEnabled)
        g.addWidget(self.ed_to, 1, 1)
        # Typed, like the selection's Start / End boxes: the style's pale
        # spin arrows read as dots on the white box.
        from PySide6.QtWidgets import QAbstractSpinBox
        for ed in (self.ed_from, self.ed_to):
            ed.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            ed.setToolTip("Type the date and time; ↑ / ↓ step the part under "
                          "the cursor")
        g.setColumnStretch(2, 1)
        lay.addLayout(g)
        lay.addWidget(QLabel("Note (everyone sees it on the graph):"))
        self.ed_text = QPlainTextEdit(text or "")
        self.ed_text.setMinimumSize(360, 90)
        lay.addWidget(self.ed_text)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.ed_text.setFocus()

    def _ok(self):
        if not self.ed_text.toPlainText().strip():
            QMessageBox.information(self, self.windowTitle(), "Write the note first.")
            return
        self.accept()

    def values(self):
        """(t0_ns, t1_ns or None, text)."""
        t0 = _ns_from_edit(self.ed_from)
        t1 = _ns_from_edit(self.ed_to) if self.chk_to.isChecked() else None
        return t0, t1, self.ed_text.toPlainText().strip()


# ── every note: the list ─────────────────────────────────────────────────────

class NotesWindow(QWidget):
    """Every note: when, how long, the text, who wrote it. Double-click shows
    the note's time in the graph. ``host`` is the CSSLoggerWidget that opened
    it (zoom, the Show tick, redraws)."""

    _HEAD = ("When", "Length", "Note", "Written by")

    def __init__(self, host, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self._host = host
        self._version = -1
        self.setObjectName("notesWin")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("Graph notes")
        self.setStyleSheet(_DIALOG_QSS)
        self.resize(820, 400)
        lay = QVBoxLayout(self)
        self._lbl_top = QLabel("")
        self._lbl_top.setStyleSheet("font-weight:700;")
        lay.addWidget(self._lbl_top)
        tv = self._tv = QTableWidget(0, len(self._HEAD))
        tv.setHorizontalHeaderLabels(list(self._HEAD))
        tv.verticalHeader().setVisible(False)
        tv.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tv.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tv.setAlternatingRowColors(True)
        tv.setWordWrap(False)
        tv.setStyleSheet(
            "QTableWidget{background:#ffffff;alternate-background-color:#f4f6f8;"
            "color:#111;gridline-color:#d6d6d6;"
            "selection-background-color:#cfe3fb;selection-color:#111;}"
            "QHeaderView::section{background:#e3e6ea;color:#111;font-weight:600;"
            "border:1px solid #c8ccd2;padding:3px 6px;}")
        tv.horizontalHeader().setStretchLastSection(True)
        tv.cellDoubleClicked.connect(self._on_double)
        tv.itemSelectionChanged.connect(self._sync_buttons)
        lay.addWidget(tv, stretch=1)

        row = QHBoxLayout()
        self.chk_show = QCheckBox("Show notes in the graph")
        self.chk_show.setChecked(bool(host._notes_shown()))
        self.chk_show.toggled.connect(host._set_notes_shown)
        row.addWidget(self.chk_show)
        row.addStretch()
        self.b_add = QPushButton("Add note")
        self.b_add.setToolTip("A note at a time you type in (right-click in the "
                              "graph puts one where you click)")
        self.b_add.clicked.connect(lambda: host._add_note_dialog(None, None))
        self.b_edit = QPushButton("Edit")
        self.b_edit.clicked.connect(self._edit)
        self.b_del = QPushButton("Delete")
        self.b_del.clicked.connect(self._delete)
        self.b_ref = QPushButton("Refresh")
        self.b_ref.setToolTip("Read the notes on the share again")
        self.b_ref.clicked.connect(lambda: store().refresh_async(force=True))
        for b in (self.b_add, self.b_edit, self.b_del, self.b_ref):
            row.addWidget(b)
        b_close = QPushButton("Close")
        b_close.clicked.connect(self.close)
        row.addWidget(b_close)
        lay.addLayout(row)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def refresh(self):
        st = store()
        st.refresh_async()
        if st.version == self._version:
            return
        self._version = st.version
        notes = st.notes()
        keep = self._selected_id()
        self._rows = notes
        tv = self._tv
        tv.setRowCount(len(notes))
        for i, n in enumerate(notes):
            cells = (fmt_when(n), fmt_length(n),
                     " ".join((n.get("text") or "").split()), n.get("author", "?"))
            for c, txt in enumerate(cells):
                it = QTableWidgetItem(txt)
                if c == 2:
                    it.setToolTip(n.get("text", ""))
                tv.setItem(i, c, it)
            if n.get("id") == keep:
                tv.selectRow(i)
        tv.resizeColumnsToContents()
        share = "" if st.available() else "   ⚠ scratch share not reachable"
        self._lbl_top.setText(
            f"{len(notes)} note{'' if len(notes) == 1 else 's'}{share}")
        self._sync_buttons()

    def _selected_id(self):
        rows = getattr(self, "_rows", None) or []
        r = self._tv.currentRow()
        if 0 <= r < len(rows) and self._tv.selectionModel().hasSelection():
            return rows[r].get("id")
        return None

    def _sync_buttons(self):
        has = self._selected_id() is not None
        self.b_edit.setEnabled(has)
        self.b_del.setEnabled(has)

    def _on_double(self, row, _col):
        rows = getattr(self, "_rows", None) or []
        if 0 <= row < len(rows):
            n = rows[row]
            self._host._zoom_to_note(n)

    def _edit(self):
        nid = self._selected_id()
        if nid:
            self._host._edit_note(nid)

    def _delete(self):
        nid = self._selected_id()
        if nid:
            self._host._delete_note(nid)
