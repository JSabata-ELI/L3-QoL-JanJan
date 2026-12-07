"""Every control the operator can reach says what it does (18.11.2026).

"Will the user know what a button does?" — every button, tick box, drop-down, number
box, text box and slider in the Workshop's panel and tool strip and in the Image
Slider's side panel must carry a tooltip. This builds both (offscreen, a scratch
settings folder), opens every Workshop task page and every Slider group, and lists
every control on show with an empty tooltip.

Not counted: the parts a control is made of (a spin box's text field, a drop-down's
list, scroll bars, a tab bar's scroll arrows) and anything inside a table, whose
cells carry their own tips.

    python testing/test_tooltips_everywhere.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="eli_tooltips_")

import numpy as np                                              # noqa: E402
from PySide6.QtWidgets import (QApplication, QAbstractButton, QComboBox,  # noqa: E402
                               QAbstractSpinBox, QSlider, QLineEdit,
                               QAbstractItemView, QScrollBar, QTabBar, QWidget)

import is_t                                                     # noqa: E402
sys.modules.setdefault("image_slider", is_t)
import wk_t                                                     # noqa: E402

KINDS = (QAbstractButton, QComboBox, QAbstractSpinBox, QSlider, QLineEdit)


def _inside_part(w: QWidget) -> bool:
    """True for a widget that is a piece of another control or sits in a table."""
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, (QAbstractSpinBox, QComboBox, QAbstractItemView, QScrollBar,
                          QTabBar)):
            return True
        p = p.parentWidget()
    return False


def _name(w: QWidget) -> str:
    t = ""
    for attr in ("text", "currentText", "accessibleName"):
        try:
            t = getattr(w, attr)() or t
        except Exception:
            pass
        if t:
            break
    return f"{type(w).__name__} '{t}' ({w.objectName() or '-'})"


def untipped(top: QWidget) -> list:
    out = []
    for w in top.findChildren(QWidget):
        if not isinstance(w, KINDS) or not w.isVisibleTo(top) or _inside_part(w):
            continue
        if not (w.toolTip() or "").strip():
            out.append(w)
    return out


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    missing: dict = {}

    print("Workshop")
    w = wk_t.WorkshopWidget()
    w.resize(1500, 1000)
    w.show()
    a = np.full((60, 80), 500, np.uint16)
    w.receive_image((a // 16).astype(np.uint8), "x", raw=a, full_scale=4095.0,
                    read_counts=False)
    app.processEvents()
    for key in w._task_pages:
        w._show_task(key, remember=False)
        app.processEvents()
        for x in untipped(w):
            missing.setdefault(id(x), ("Workshop", key, x))

    print("Image Slider")
    v = is_t.Viewer()
    v.resize(1500, 950)
    v.show()
    app.processEvents()
    v._set_all_sections(True)
    app.processEvents()
    for x in untipped(v):
        missing.setdefault(id(x), ("Image Slider", "", x))

    for where, page, x in missing.values():
        print(f"  no tooltip: {where}{' / ' + page if page else ''}: {_name(x)}")
    print()
    print("ALL OK" if not missing else f"{len(missing)} control(s) without a tooltip")
    w.close()
    v.close()
    _ = app
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
