"""Row tick boxes must mean the same on a selected row as on any other row.

Before the fix a selected row repainted its box: off came out as a filled
dark-navy box and on as a plain white one -- the opposite of the unselected
rows. Now: an empty white box = off, a filled box with a white tick = on.

Renders a 4-row table (on/off x selected/not) with the program's own look and
checks the pixels inside each box, then saves the picture for a visual check.

    set QT_QPA_PLATFORM=windows
    python testing/test_row_tick_box_selection.py [out.png]

The window is shown without taking the keyboard focus.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PySide6.QtCore import Qt, QTimer, QItemSelectionModel  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QStyle, QStyleOptionViewItem, QTableWidget, QTableWidgetItem,
)

import main as app_main  # noqa: E402

ROWS = [("off, not selected", False, False),
        ("on, not selected", True, False),
        ("off, selected", False, True),
        ("on, selected", True, True)]


def _is_white(c: QColor) -> bool:
    return c.red() > 235 and c.green() > 235 and c.blue() > 235


def _is_blueish(c: QColor) -> bool:
    return c.blue() > c.red() + 40 and c.red() < 90


def main(argv: list[str]) -> int:
    out = argv[1] if len(argv) > 1 else os.path.join(HERE, "row_tick_boxes.png")
    app = QApplication(sys.argv)
    app.setStyle(app_main.ToolTipDelayStyle("Fusion"))
    app.setPalette(app_main._light_palette())
    app.setStyleSheet(app_main.app_stylesheet())

    t = QTableWidget(len(ROWS), 2)
    t.setAttribute(Qt.WA_ShowWithoutActivating)
    t.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.MultiSelection)
    t.setColumnWidth(0, 32)
    t.setColumnWidth(1, 200)
    for r, (name, on, _sel) in enumerate(ROWS):
        it = QTableWidgetItem()
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if on else Qt.Unchecked)
        t.setItem(r, 0, it)
        t.setItem(r, 1, QTableWidgetItem(name))
    for r, (_n, _on, sel) in enumerate(ROWS):
        if sel:
            t.selectionModel().select(
                t.model().index(r, 0),
                QItemSelectionModel.Select | QItemSelectionModel.Rows)
    t.resize(280, 180)
    t.show()
    result = {"code": 1}

    def shoot():
        pic = t.viewport().grab()
        pic.save(out)
        img = pic.toImage()
        dpr = pic.devicePixelRatio()
        fails = []
        for r, (name, on, _sel) in enumerate(ROWS):
            opt = QStyleOptionViewItem()
            opt.rect = t.visualRect(t.model().index(r, 0))
            opt.features |= QStyleOptionViewItem.HasCheckIndicator
            box = t.style().subElementRect(
                QStyle.SE_ItemViewItemCheckIndicator, opt, t)
            cx, cy = box.center().x(), box.center().y()
            # Inside of the box, away from the rim and the tick's stroke.
            samples = [img.pixelColor(int((cx + dx) * dpr), int((cy + dy) * dpr))
                       for dx, dy in ((-4, -4), (4, 4), (-4, 4))]
            whites = sum(_is_white(c) for c in samples)
            blues = sum(_is_blueish(c) for c in samples)
            if on and blues == 0:
                fails.append(f"{name}: expected a filled box, got "
                             f"{[c.name() for c in samples]}")
            if not on and whites < len(samples):
                fails.append(f"{name}: expected an empty white box, got "
                             f"{[c.name() for c in samples]}")
            # A ticked box must contain white tick pixels.
            if on:
                ticked = any(_is_white(img.pixelColor(
                    int((box.left() + x) * dpr), int((box.top() + y) * dpr)))
                    for x in range(3, box.width() - 3)
                    for y in range(3, box.height() - 3))
                if not ticked:
                    fails.append(f"{name}: no white tick inside the box")
        print(f"saved {out}")
        for f in fails:
            print("FAIL", f)
        if not fails:
            print("OK: off = empty white box, on = filled box with a tick, "
                  "selected or not")
        result["code"] = 1 if fails else 0
        app.quit()

    QTimer.singleShot(600, shoot)
    app.exec()
    return result["code"]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
