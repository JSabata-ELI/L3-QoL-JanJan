"""Render the proposed sidebar next to the current one, for a decision.

The proposal is a stand-alone mock built from the program's own styles and the
drawn sidebar icons (main._side_icon); the current sidebar is the real one.
Shown with the Windows backend (real fonts) WITHOUT taking the keyboard focus,
off the visible desktop. Saves testing/_out/sidebar_proposal.png.

    python testing/render_sidebar_proposal.py
"""
import os
import pathlib
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "windows"
_TMP = pathlib.Path(tempfile.mkdtemp(prefix="css_sidebar_render_"))
os.environ["CSS_LOGGER_LOOK_FILE"] = str(_TMP / "look.json")
os.environ["CSS_LOGGER_TABS_FILE"] = str(_TMP / "logger_tabs.json")
_HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_HERE))

import cpva_core                                                    # noqa: E402
cpva_core.LOOKS_FILE = _TMP / "cpva_looks.json"
import main as css                                                  # noqa: E402
from PySide6.QtCore import QSize, Qt                                # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap                 # noqa: E402
from PySide6.QtWidgets import (                                     # noqa: E402
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QSizePolicy,
    QSpinBox, QVBoxLayout, QWidget, QAbstractSpinBox)

OUT = _HERE / "testing" / "_out"
INK, WHITE = "#263238", "#ffffff"
RED = ("QPushButton{background:#B71C1C;color:white;border-radius:3px;"
       "padding:3px 8px;font-weight:600;}")


def _quiet(w):
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    w.move(-4000, -4000)


def btn(text, icon, ink=INK, style=None):
    b = QPushButton(text)
    b.setIcon(css._side_icon(icon, ink))
    b.setIconSize(QSize(16, 16))
    if style:
        b.setStyleSheet(style)
    return b


def proposal() -> QWidget:
    w = QWidget()
    w.setFixedWidth(300)
    bar = QVBoxLayout(w)
    bar.setContentsMargins(6, 6, 6, 6)
    bar.setSpacing(4)

    def section(title, line=True):
        if line:
            sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
            bar.addWidget(sep)
        h = QLabel(title)
        h.setStyleSheet("font-weight:700;color:#1565C0;")
        bar.addWidget(h)

    def grid(*buttons, cols=2):
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(4); g.setVerticalSpacing(4)
        for i, b in enumerate(buttons):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            g.addWidget(b, i // cols, i % cols)
        bar.addLayout(g)

    def row(*widgets, stretch_last=False):
        r = QHBoxLayout(); r.setSpacing(4)
        for x in widgets:
            r.addWidget(x)
        if stretch_last:
            r.addStretch()
        bar.addLayout(r)

    section("TIME WINDOW", line=False)
    b_tw = btn("Time window", "calendar")
    b_live = btn("Live mode", "live", WHITE, css._LIVE_BTN_OFF_STYLE)
    for b in (b_tw, b_live):
        b.setFixedHeight(css._TW_ROW_BTN_H)
    grid(b_tw, b_live)
    for t in ("From: 2026-10-30 07:00:00", "To:   2026-10-30 08:00:00", "Live: OFF"):
        lbl = QLabel(t); lbl.setStyleSheet("color:#333;font-size:11px;")
        bar.addWidget(lbl)

    section("PRESETS")
    c = QComboBox(); c.addItem("Operation")
    c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    row(c, btn("Delete", "bin", WHITE, RED))
    row(btn("Load", "folder", WHITE, css._BTN_PRIMARY), btn("Save", "save"),
        btn("Save as new", "save_new"))

    section("PV LIST")
    lst = QListWidget()
    lst.setStyleSheet("QListWidget{background:#ffffff;color:#222222;"
                      "border:1px solid #b0b0b0;border-radius:3px;}")
    lst.addItems(["SBW4 Energy", "PTM1 Energy", "PCM4 Energy", "Waveplate"])
    lst.setFixedHeight(90)
    bar.addWidget(lst)
    grid(btn("Add PV", "plus", WHITE, css._BTN_SUCCESS), btn("Custom PV", "formula"),
         btn("Remove", "cross"), btn("Remove all", "bin"))

    section("RAMP / WAVEPLATE")
    wp = QLineEdit(css.MASTER_RAMP_PV); wp.setCursorPosition(0)
    row(QLabel("Waveplate PV:"), wp)
    st = QLineEdit("1000"); st.setFixedWidth(70)
    row(QLabel("Keep steps every:"), st, stretch_last=True)

    section("DATA FILTER")
    grid(btn("Conditions", "funnel"), btn("Limit crossings", "crossing"))
    ch = QCheckBox("Apply conditions"); ch.setStyleSheet(css._CHK_STYLE); ch.setChecked(True)
    bar.addWidget(ch)

    section("GRAPH")
    grid(btn("Reference lines", "reflines"), btn("Graph settings", "gear"),
         btn("Axis limits", "axis"), btn("Hide all grids", "cross"),
         btn("Clean graph", "eraser"))
    num = QGridLayout(); num.setHorizontalSpacing(4)
    fs = QSpinBox(); fs.setValue(11); fs.setFixedWidth(100)
    dt = QSpinBox(); dt.setRange(0, 20000); dt.setValue(2000); dt.setFixedWidth(100)
    num.addWidget(QLabel("Font:"), 0, 0); num.addWidget(fs, 0, 1); num.addWidget(QLabel("pt"), 0, 2)
    num.addWidget(QLabel("Detail:"), 1, 0); num.addWidget(dt, 1, 1)
    num.addWidget(QLabel("points per PV"), 1, 2); num.setColumnStretch(3, 1)
    bar.addLayout(num)

    section("LOOK")
    lc = QComboBox(); lc.addItem("Night shift")
    lc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    row(lc, btn("Delete", "bin", WHITE, RED))
    row(btn("Save", "save"), btn("Save as new", "save_new"), btn("More", "more"))

    section("STATISTICS")
    grid(btn("Clear selection", "clear_sel"))
    p_chk = QCheckBox("Count from last pause >"); p_chk.setStyleSheet(css._CHK_STYLE)
    p_spin = QSpinBox(); p_spin.setRange(1, 3600); p_spin.setValue(15); p_spin.setSuffix(" s")
    row(p_chk, p_spin, stretch_last=True)
    d_chk = QCheckBox("Leave dead shots out of statistics")
    d_chk.setStyleSheet(css._CHK_STYLE); d_chk.setChecked(True)
    bar.addWidget(d_chk)
    de = QHBoxLayout(); de.setContentsMargins(18, 0, 0, 0)
    e = QLineEdit("HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy"); e.setCursorPosition(0)
    thr = QDoubleSpinBox(); thr.setDecimals(3); thr.setValue(0.05); thr.setFixedWidth(58)
    thr.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    de.addWidget(QLabel("Energy:")); de.addWidget(e, 1); de.addWidget(QLabel("below"))
    de.addWidget(thr)
    bar.addLayout(de)
    bar.addStretch()
    return w


def main() -> int:
    OUT.mkdir(exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv)
    css.install_app_look(app)
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None

    cur = css.CSSLoggerWidget()
    cur._request_reload = lambda *a, **k: None
    cur._save_runtime_state = lambda *a, **k: None
    _quiet(cur)
    cur.resize(1400, 1600)
    cur.show()
    new = proposal()
    _quiet(new)
    new.show()
    for _ in range(10):
        app.processEvents()
    from PySide6.QtCore import QRect
    cur_side = cur._sidebar_widget
    a = cur_side.grab(QRect(0, 0, cur_side.width(),
                            cur_side.layout().sizeHint().height()))
    b = new.grab(QRect(0, 0, new.width(), new.layout().sizeHint().height()))

    pad, head = 16, 34
    sheet = QPixmap(a.width() + b.width() + 3 * pad,
                    max(a.height(), b.height()) + head + pad)
    sheet.fill(QColor("#ffffff"))
    p = QPainter(sheet)
    f = p.font(); f.setPointSize(12); f.setBold(True); p.setFont(f)
    p.setPen(QColor("#111111"))
    p.drawText(pad, 24, "Now")
    p.drawText(2 * pad + a.width(), 24, "Proposal")
    p.drawPixmap(pad, head, a)
    p.drawPixmap(2 * pad + a.width(), head, b)
    p.end()
    path = OUT / "sidebar_proposal.png"
    sheet.save(str(path))
    print(path)
    cur.hide(); new.hide()
    return 0


if __name__ == "__main__":
    sys.exit(main())
