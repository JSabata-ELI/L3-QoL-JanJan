"""The one question every hand-over between the Image Tools tabs asks.

Image Slider, Image Finder and Shot Finder can each send to the other two. Most of the
time what the user wants to carry over is the CAMERA SELECTION — "these cameras, now
search them over there" — and only sometimes the results (a moment, the images found).
So every send button asks first, with the camera choice on top:

    Cameras only (3)      - the cameras go into the other tab's selection, nothing else
    <results>             - what the button used to send straight away

A results choice that has nothing behind it (no frame shown, nothing found yet) is
greyed out and says why. Asked through one function, `ask_send`, so tests can answer
it without a dialog ever being opened.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QDialog, QLabel, QPushButton, QVBoxLayout,
                               QHBoxLayout, QWidget)

CAMERAS = "cameras"
RESULTS = "results"

_DLG_QSS = (
    "QDialog { background: #f4f4f4; }"
    "QLabel { color: #111111; background: transparent; }"
    "QLabel#sc_note { color: #555555; }"
)

# Dark ink on a light button, a clear hover, and a disabled state that is still
# readable — the house rule for every button in these panels.
_CHOICE_QSS = (
    "QPushButton { text-align: left; padding: 7px 10px; background: #ffffff; "
    "color: #111111; border: 1px solid #9a9a9a; border-radius: 4px; font-weight: bold; }"
    "QPushButton:hover:!disabled { background: #d8e8ff; border: 1px solid #2d7dff; }"
    "QPushButton:pressed:!disabled { background: #c3dbff; }"
    "QPushButton:disabled { background: #ededed; color: #8d8d8d; "
    "border: 1px solid #d4d4d4; }"
)
_CANCEL_QSS = (
    "QPushButton { padding: 4px 14px; background: #eaeaea; color: #111111; "
    "border: 1px solid #b4b4b4; border-radius: 3px; }"
    "QPushButton:hover { background: #d8e8ff; border: 1px solid #2d7dff; }"
)


class SendChoiceDialog(QDialog):
    def __init__(self, parent: "QWidget | None", target: str, cams: list,
                 results_label: str, results_note: str = "",
                 results_reason: str = ""):
        super().__init__(parent)
        self.setWindowTitle(f"Send to {target}")
        self.setStyleSheet(_DLG_QSS)
        self.choice: "str | None" = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)

        b_cam = QPushButton(f"Cameras only ({len(cams)})")
        b_cam.setStyleSheet(_CHOICE_QSS)
        b_cam.setEnabled(bool(cams))
        b_cam.clicked.connect(lambda: self._pick(CAMERAS))
        lay.addWidget(b_cam)
        if not cams:
            cam_note = "No cameras picked here."
        elif target == "Image Slider":
            cam_note = (_cam_list_text(cams) + " open in a new Image Slider tab; "
                        "pick its time window there.")
        else:
            cam_note = (_cam_list_text(cams) + f" go into the {target} selection; "
                        "the time window there is used, or asked for.")
        lay.addWidget(self._note(cam_note))

        b_res = QPushButton(results_label)
        b_res.setStyleSheet(_CHOICE_QSS)
        b_res.setEnabled(not results_reason)
        b_res.clicked.connect(lambda: self._pick(RESULTS))
        lay.addSpacing(4)
        lay.addWidget(b_res)
        note = results_reason or results_note
        if note:
            lay.addWidget(self._note(note))

        row = QHBoxLayout()
        row.addStretch(1)
        b_cancel = QPushButton("Cancel")
        b_cancel.setStyleSheet(_CANCEL_QSS)
        b_cancel.clicked.connect(self.reject)
        row.addWidget(b_cancel)
        # Spare height goes BELOW the choices, never between a button and its note.
        lay.addStretch(1)
        lay.addSpacing(4)
        lay.addLayout(row)
        (b_cam if cams else b_res).setDefault(True)
        # A fixed width lets the wrapped notes report their real height, so the
        # window is exactly as tall as its content.
        self.setFixedWidth(420)
        h = lay.totalHeightForWidth(420)
        if h > 0:
            self.resize(420, h)

    @staticmethod
    def _note(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("sc_note")
        lbl.setWordWrap(True)
        lbl.setContentsMargins(4, 0, 0, 0)
        return lbl

    def _pick(self, what: str):
        self.choice = what
        self.accept()


def _cam_list_text(cams: list) -> str:
    # Non-breaking hyphens: a camera name is never cut across two lines.
    names = [str(c).replace("-", "‑") for c in cams]
    if len(names) <= 3:
        return ", ".join(names)
    return ", ".join(names[:3]) + f" and {len(names) - 3} more"


def ask_send(parent, target: str, cams: list, results_label: str,
             results_note: str = "", results_reason: str = "") -> "str | None":
    """CAMERAS, RESULTS or None (cancelled). `results_reason` non-empty greys the
    results choice out and is shown under it."""
    dlg = SendChoiceDialog(parent, target, list(cams or []), results_label,
                           results_note, results_reason)
    try:
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return dlg.choice
    finally:
        dlg.deleteLater()
