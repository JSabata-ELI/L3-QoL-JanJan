"""Long work off the GUI thread, with a progress bar and a Stop button.

A median filter over a big frame, or reading three hundred frames off the share, used
to run in the click handler: the whole window stopped answering, with nothing to say
whether the program was working or had died. Everything slow now goes through here.

    runner = JobRunner(owner_widget, bar)          # once, for the owner's life
    runner.run(fn, on_done, "Median filter")       # per job

`fn(progress, cancelled)` runs on a worker thread. It may call
`progress(done, total, text)` as often as it likes and should look at `cancelled()`
between steps; it returns the result. `on_done(result, error)` then runs on the GUI
thread — result None and error "" after Stop.

Threading rules learned the hard way in these programs:
  * plain `threading.Thread`, never a QRunnable carrying its own signals object — that
    crashed PySide6 silently after a couple of thousand jobs;
  * ONE signals object for the runner's whole life, parented to its owner;
  * `fn` must hold plain data only (arrays, paths, numbers). A widget referenced from
    the worker can be freed there, which is an access violation.
"""

import threading
import time
import warnings

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget


class _JobSignals(QObject):
    progress = Signal(int, int, int, str)       # job id, done, total, text
    done = Signal(int, object, str)             # job id, result, error ("" = fine)


class BusyBar(QWidget):
    """One line: what is going on, how far it is, and Stop. Hidden while idle.

    Every colour is stated — the bar sits on the light side panels, and a progress bar
    left to the style comes out as a pale chunk on a pale groove."""

    stop_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # A ground of its own: the Workshop's bottom edge is dark, and the caption
        # came out dark on dark there.
        self.setObjectName("busyBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("#busyBar { background: #eef1f5; border: 1px solid #d5dae1;"
                           " border-radius: 3px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 4, 2)
        lay.setSpacing(6)
        self._lbl = QLabel()
        self._lbl.setStyleSheet("QLabel { color: #10243c; background: transparent;"
                                " font-size: 11px; }")
        self._lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._bar = QProgressBar()
        self._bar.setTextVisible(True)
        self._bar.setFixedHeight(16)
        self._bar.setStyleSheet(
            "QProgressBar { background: #ffffff; color: #10243c; border: 1px solid #9aa6b4;"
            " border-radius: 3px; font-size: 10px; text-align: center; }"
            "QProgressBar::chunk { background: #7fb0e8; border-radius: 2px; }")
        self._stop = QPushButton("Stop")
        self._stop.setToolTip("Stop this job — what is already done is kept where that "
                              "makes sense, nothing half-made is applied")
        self._stop.setStyleSheet(
            "QPushButton { background: #fdecea; color: #8d1c12; border: 1px solid #d9a39d;"
            " border-radius: 3px; padding: 1px 8px; font-size: 11px; }"
            "QPushButton:hover { background: #f9d9d5; }"
            "QPushButton:disabled { background: #f6f0f0; color: #bb9a97; }")
        self._stop.clicked.connect(self.stop_clicked.emit)
        lay.addWidget(self._lbl)
        lay.addWidget(self._bar, 1)
        lay.addWidget(self._stop)
        self.hide()

    def begin(self, caption: str, total: int = 0):
        self._caption = caption
        self._lbl.setText(caption)
        self._stop.setEnabled(True)
        self.set_progress(0, total, "")
        self.show()

    def set_progress(self, done: int, total: int, text: str = ""):
        if total and total > 0:
            self._bar.setRange(0, int(total))
            self._bar.setValue(max(0, min(int(done), int(total))))
            self._bar.setFormat(text or "%p %")
        else:
            # Unknown length: the moving busy bar.
            self._bar.setRange(0, 0)
            self._bar.setFormat(text)

    def stopping(self):
        self._stop.setEnabled(False)
        self._lbl.setText(f"{getattr(self, '_caption', '')} — stopping")

    def end(self):
        self.hide()


class JobRunner(QObject):
    """Runs one job at a time for its owner and drives one or more BusyBars."""

    def __init__(self, owner: QObject, *bars: BusyBar):
        super().__init__(owner)
        self._sig = _JobSignals(self)
        self._sig.progress.connect(self._on_progress)
        self._sig.done.connect(self._on_done)
        self._bars = list(bars)
        for b in self._bars:
            b.stop_clicked.connect(self.stop)
        self._job = 0
        self._busy = False
        self._cancel = threading.Event()
        self._on_finish = None
        self._extra_bar = None

    def busy(self) -> bool:
        return self._busy

    def add_bar(self, bar: BusyBar):
        if bar not in self._bars:
            self._bars.append(bar)
            bar.stop_clicked.connect(self.stop)

    def _all_bars(self):
        bars = list(self._bars)
        if self._extra_bar is not None and self._extra_bar not in bars:
            bars.append(self._extra_bar)
        return bars

    def run(self, fn, on_done, caption: str, total: int = 0,
            extra_bar: "BusyBar | None" = None) -> bool:
        """Start `fn` on a worker. False (and nothing started) while a job runs.
        `extra_bar` also shows this one job — the sending tab's own bar."""
        if self._busy:
            return False
        self._busy = True
        self._job += 1
        job = self._job
        self._cancel = threading.Event()
        cancel = self._cancel
        self._on_finish = on_done
        self._extra_bar = extra_bar
        if extra_bar is not None:
            # PySide6 only warns (no exception) when the slot was not connected.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                try:
                    extra_bar.stop_clicked.disconnect(self.stop)
                except (RuntimeError, TypeError):
                    pass
            extra_bar.stop_clicked.connect(self.stop)
        for b in self._all_bars():
            b.begin(caption, total)
        sig = self._sig
        state = {"last": 0.0}

        def progress(done, total=0, text=""):
            # A few updates a second are plenty; more would only flood the GUI queue.
            now = time.monotonic()
            if now - state["last"] < 0.08 and done < total:
                return
            state["last"] = now
            try:
                sig.progress.emit(job, int(done), int(total or 0), str(text or ""))
            except RuntimeError:
                pass

        def worker():
            result, error = None, ""
            try:
                result = fn(progress, cancel.is_set)
            except Exception as e:                     # noqa: BLE001 — reported
                error = f"{e}" or type(e).__name__
            if cancel.is_set():
                result, error = None, ""
            try:
                sig.done.emit(job, result, error)
            except RuntimeError:
                pass

        threading.Thread(target=worker, daemon=True, name=f"job-{caption}").start()
        return True

    def stop(self):
        if not self._busy:
            return
        self._cancel.set()
        for b in self._all_bars():
            b.stopping()

    def _on_progress(self, job, done, total, text):
        if job != self._job:
            return
        for b in self._all_bars():
            b.set_progress(done, total, text)

    def _on_done(self, job, result, error):
        if job != self._job:
            return
        cb = self._on_finish
        cancelled = self._cancel.is_set()
        self._busy = False
        self._on_finish = None
        for b in self._all_bars():
            b.end()
        self._extra_bar = None
        if cb is not None:
            cb(None if cancelled else result, "" if cancelled else error)
