"""Collapsible sidebar sections, the same as Image Slider's (Image Tools,
is_t.py ``CollapsibleSection``): a coloured header strip with a bold uppercase
title and a ▾/▸ arrow over a body tinted with the same colour.

Copied from ``CSS Logger/collapsible.py`` (each program is self-contained, see
INFRASTRUCTURE.md §7); only the state file differs.

Which sections are open is remembered per user in
``%APPDATA%\\PulserMonitor\\sections.json`` (next to rois.json) (``PULSER_MONITOR_SECTIONS_FILE``
overrides it, for tests).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QLabel, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)


def _shade(hex_color: str, factor: float) -> str:
    """``hex_color`` scaled toward black (factor < 1) or white (factor > 1)."""
    try:
        h = hex_color.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        if factor <= 1.0:
            r, g, b = (int(c * factor) for c in (r, g, b))
        else:
            r, g, b = (int(c + (255 - c) * (factor - 1.0)) for c in (r, g, b))
        r, g, b = (max(0, min(255, c)) for c in (r, g, b))
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return hex_color


def header_qss(accent: str, widget: str = "QToolButton") -> str:
    return (
        f"{widget} {{"
        "  text-align: left; border: none; border-radius: 4px;"
        "  padding: 7px 9px; margin-top: 6px;"
        "  font-weight: 700; font-size: 11px; letter-spacing: 1px;"
        f"  color: #ffffff; background: {accent};"
        "}"
        f"{widget}:hover {{ background: {_shade(accent, 0.85)}; }}"
    )


def static_header(title: str, accent: str) -> QLabel:
    """A header strip in the same look that does not collapse."""
    lbl = QLabel(title.upper())
    lbl.setStyleSheet(header_qss(accent, "QLabel").split("QLabel:hover")[0])
    return lbl


class CollapsibleSection(QWidget):
    """Clickable header over a body that hides and shows on a click.

    ``sec.body_layout`` takes the section's widgets; ``toggled(key, open)``
    fires on a click."""
    toggled = Signal(str, bool)

    ACCENT = "#4a78c0"

    def __init__(self, title: str, key: str, expanded: bool = True,
                 parent=None, accent: str | None = None):
        super().__init__(parent)
        self._key = key
        self._title = title
        self._expanded = bool(expanded)
        accent = accent or self.ACCENT

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self._header = QToolButton()
        self._header.setCheckable(True)
        self._header.setChecked(self._expanded)
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setSizePolicy(QSizePolicy.Policy.Expanding,
                                   QSizePolicy.Policy.Fixed)
        self._header.setStyleSheet(header_qss(accent))
        self._header.clicked.connect(self._on_header_clicked)
        lay.addWidget(self._header)

        self.body = QWidget()
        self.body.setObjectName("secBody")
        # A near-white wash of the header colour ties the body to it; anything
        # stronger and the black control text stops being comfortably legible.
        self.body.setStyleSheet(
            f"#secBody {{ border-left: 3px solid {_shade(accent, 1.35)};"
            f" background: {_shade(accent, 1.93)};"
            " border-bottom-right-radius: 4px; }")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(8, 3, 6, 7)
        self.body_layout.setSpacing(4)
        lay.addWidget(self.body)

        self.body.setVisible(self._expanded)
        self._update_header()

    @property
    def key(self) -> str:
        return self._key

    def is_expanded(self) -> bool:
        return self._expanded

    def _update_header(self):
        arrow = "▾" if self._expanded else "▸"
        # '&' doubled, or QToolButton reads it as a keyboard accelerator.
        text = f"{arrow}  {self._title.upper().replace('&', '&&')}"
        if getattr(self, "_badge", ""):
            text += f"   {self._badge.replace('&', '&&')}"
        self._header.setText(text)

    def set_badge(self, text: str):
        """A short note after the title ("⚠ 2"), so a folded section can
        still say that something inside it needs a look. "" removes it."""
        self._badge = str(text or "")
        self._update_header()

    def _on_header_clicked(self):
        self.set_expanded(self._header.isChecked())
        self.toggled.emit(self._key, self._expanded)

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        self._header.setChecked(self._expanded)
        self.body.setVisible(self._expanded)
        self._update_header()


def sections_file() -> Path:
    env = os.environ.get("PULSER_MONITOR_SECTIONS_FILE")
    if env:
        return Path(env)
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "PulserMonitor" / "sections.json"


def load_section_state() -> dict:
    try:
        data = json.loads(sections_file().read_text(encoding="utf-8"))
        return {str(k): bool(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_section_state(state: dict) -> None:
    path = sections_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=1), encoding="utf-8")
    except OSError:
        pass
