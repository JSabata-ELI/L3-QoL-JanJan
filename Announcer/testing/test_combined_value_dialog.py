"""One value row watching several channels: the editor and the table.

Run:  python testing/test_combined_value_dialog.py

Nothing is clicked and nothing is shown: the dialog is built offscreen, its
boxes are filled through their own API, and Save is driven by calling `_save`.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtCore import Qt                                  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox        # noqa: E402

_app = QApplication.instance() or QApplication([])

import ann_core as C                                           # noqa: E402

# The operator's own settings must never be in reach of a test.
_tmp = Path(tempfile.mkdtemp(prefix="announcer_combined_"))
C.config_path = lambda: _tmp / "presets.json"

import vl_t                                                    # noqa: E402
from main import AnnouncerWindow                               # noqa: E402

_win = AnnouncerWindow()
_win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
_win.show()
_app.processEvents()

_warned = []


def _quiet_boxes(fn):
    """Run `fn` with every message box answered without showing it."""
    real_w, real_q = QMessageBox.warning, QMessageBox.question
    QMessageBox.warning = staticmethod(
        lambda *a, **k: _warned.append(a[1] if len(a) > 1 else ""))
    QMessageBox.question = staticmethod(
        lambda *a, **k: QMessageBox.StandardButton.Yes)
    try:
        return fn()
    finally:
        QMessageBox.warning, QMessageBox.question = real_w, real_q


def _values_tab():
    for i in range(_win._tabs.count()):
        if isinstance(_win._tabs.widget(i), vl_t.ValuesTab):
            return _win._tabs.widget(i)
    raise AssertionError("no Values tab")


def _dialog(draft=None):
    draft = draft or C.new_value_item(50, "", C.DEFAULT_PV)
    dlg = vl_t.ValueDialog(None, draft, _win.config())
    dlg.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    return dlg


def _fill(dlg, lines):
    """Type channel lines into the editor: [(pv, {box: text}), ...]."""
    ed = dlg._parts
    while ed.line_count() < len(lines):
        ed._add_line()
    for line, (pv, boxes) in zip(ed._lines, lines):
        line["pv"].setText(pv)
        for key, text in boxes.items():
            line[key].setText(text)


def test_the_tick_swaps_one_channel_for_several():
    dlg = _dialog()
    dlg.show()
    _app.processEvents()
    assert not dlg._parts.isVisible() and dlg._pv.isVisible()
    dlg._multi_on.setChecked(True)
    _app.processEvents()
    assert dlg._parts.isVisible()
    assert not dlg._pv.isVisible(), "the one-channel box counts for nothing now"
    assert not dlg._limits["hi_hi"].isVisible()
    assert not dlg._diff_on.isVisible()
    assert dlg._parts.line_count() == 2, "two empty lines to start with"
    dlg.close()


def test_saving_three_channels_makes_one_combined_row():
    dlg = _dialog()
    dlg._name.setText("dark field during alignment")
    dlg._msg.setText("Dark field is on!")
    dlg._multi_on.setChecked(True)
    _fill(dlg, [("DF:On", {"eq": "1"}), ("SH:Open", {"eq": "1"}),
                ("ALIGN:Mode", {"ne": "0"})])
    _quiet_boxes(dlg._save)
    assert dlg.result() == dlg.DialogCode.Accepted
    d = dlg.draft
    assert [p["pv"] for p in d["parts"]] == ["DF:On", "SH:Open", "ALIGN:Mode"]
    assert d["parts"][0]["eq"] == 1.0 and d["parts"][2]["ne"] == 0.0
    assert d["pv"] == "DF:On" and d["join"] == "all"


def test_one_channel_is_refused():
    _warned.clear()
    dlg = _dialog()
    dlg._name.setText("x")
    dlg._multi_on.setChecked(True)
    _fill(dlg, [("DF:On", {"eq": "1"}), ("", {})])
    _quiet_boxes(dlg._save)
    assert dlg.result() != dlg.DialogCode.Accepted
    assert _warned and "one channel" in _warned[-1].lower()


def test_a_channel_with_no_condition_is_refused():
    _warned.clear()
    dlg = _dialog()
    dlg._name.setText("x")
    dlg._multi_on.setChecked(True)
    _fill(dlg, [("DF:On", {"eq": "1"}), ("SH:Open", {})])
    _quiet_boxes(dlg._save)
    assert dlg.result() != dlg.DialogCode.Accepted
    assert _warned and "condition" in _warned[-1].lower()


def test_dropping_a_line_and_the_last_line_stays():
    dlg = _dialog()
    dlg._multi_on.setChecked(True)
    ed = dlg._parts
    _fill(ed._dialog, [("A", {"eq": "1"}), ("B", {"eq": "1"}),
                       ("C", {"eq": "1"})])
    ed._drop_line(ed._lines[1])
    assert [pv for pv, _l in ed.raw_lines()] == ["A", "C"]
    ed._drop_line(ed._lines[0])
    assert not ed._lines[0]["drop"].isEnabled(), "the last line cannot go"


def test_editing_a_combined_row_opens_with_its_lines():
    item = C.new_value_item(7, "x", join="any",
                            parts=[C.new_part("A", eq=1),
                                   C.new_part("B", hi_hi=3)])
    dlg = _dialog(item)
    assert dlg._multi_on.isChecked()
    assert [pv for pv, _l in dlg._parts.raw_lines()] == ["A", "B"]
    assert dlg._parts.join() == "any"
    assert dlg._pv.text() == "", "the first channel is not a one-channel row"


def test_untick_makes_it_a_plain_row_again():
    item = C.new_value_item(7, "x", parts=[C.new_part("A", eq=1),
                                           C.new_part("B", eq=1)])
    dlg = _dialog(item)
    dlg._multi_on.setChecked(False)
    dlg._pv.setText("PV:PLAIN")
    dlg._limits["hi_hi"].setText("4")
    _quiet_boxes(dlg._save)
    assert dlg.draft["parts"] == [] and dlg.draft["pv"] == "PV:PLAIN"
    assert dlg.draft["hi_hi"] == 4.0


def test_the_table_shows_the_row_with_no_typable_limits():
    tab = _values_tab()
    items = _win.items()
    items[:] = [C.new_value_item(1, "plain", "PV:1", hi_hi=2),
                C.new_value_item(2, "combo", join="all",
                                 parts=[C.new_part("DF:On", eq=1),
                                        C.new_part("SH:Open", eq=1)])]
    _win.refresh_tabs()
    _app.processEvents()
    t = tab._table
    row = [it["name"] for it in tab._values()].index("combo")
    assert t.item(row, vl_t._C_PV).text() == "2 channels: DF:On, SH:Open"
    for col in vl_t._LIMIT_COLS:
        cell = t.item(row, col)
        assert cell.text() == ""
        assert not (cell.flags() & Qt.ItemFlag.ItemIsEditable)
    assert "all of 2" in t.item(row, vl_t._C_READ).text()
    plain = 1 - row
    assert t.item(plain, vl_t._C_HIHI).flags() & Qt.ItemFlag.ItemIsEditable


def test_a_saved_combined_row_survives_a_reload():
    items = _win.items()
    items[:] = [C.new_value_item(2, "combo", join="any",
                                 parts=[C.new_part("DF:On", eq=1),
                                        C.new_part("SH:Open", ne=0)])]
    cfg = _win.config()
    cfg["items"] = items
    C.save_config(cfg)
    loaded, problem = C.load_config()
    assert problem is None, problem
    back, _notes = C.migrate(loaded)
    combo = [it for it in back if it["name"] == "combo"][0]
    assert [p["pv"] for p in combo["parts"]] == ["DF:On", "SH:Open"]
    assert combo["parts"][1]["ne"] == 0.0 and combo["join"] == "any"


def _run_all():
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    bad = 0
    for name, fn in fns:
        try:
            fn()
            print(f"  ok    {name}")
        except AssertionError as exc:
            bad += 1
            print(f"  FAIL  {name}: {exc}")
        except Exception as exc:
            bad += 1
            print(f"  ERROR {name}: {exc.__class__.__name__}: {exc}")
    print(f"\n{len(fns) - bad} of {len(fns)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(_run_all())
