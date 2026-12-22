"""Changes of 30.10.2026 (the user's list):

  * A fresh start opens on the built-in Blank preset: no PV in the list, no
    custom (ƒ) rows, nothing on the orange INFO board. Once a preset brings
    real PVs, the custom PVs are back and their Show follows the look.
  * "Condition not applied (no data in this period)" is said on the INFO
    board, not in the yellow note at the top of the graph.
  * The SELECTION section is gone; the sidebar sections are collapsible
    strips like Image Slider's, and whether they are open is remembered.

Headless, no network, no share:

    python testing/test_blank_start_and_info_board.py
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ["CPVA_CACHE_DIR"] = ""
_TMP = tempfile.mkdtemp(prefix="cssl_blank_")
os.environ["CSS_LOGGER_SECTIONS_FILE"] = os.path.join(_TMP, "sections.json")
os.environ["CSS_LOGGER_LOOK_FILE"] = os.path.join(_TMP, "look.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt                                       # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox    # noqa: E402

import collapsible                               # noqa: E402
import main as css                               # noqa: E402

_app = QApplication.instance() or QApplication([])
FAILURES: "list[str]" = []
PV_A = "L3-TEST-A:Energy"
PV_C = "L3-TEST-COND:Energy"
CPV = {"name": "Ratio X", "expr": "A*2", "bindings": {"A": "L3-ELSEWHERE:One"}}


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def _widget():
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
    for fn in ("save_config", "save_presets", "save_condition_presets",
               "save_custom_pvs"):
        setattr(css, fn, lambda *a, **k: None)
    css.load_custom_pvs = lambda *a, **k: [dict(CPV)]
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    QDialog.exec = lambda self, *a, **k: QDialog.DialogCode.Rejected
    return css.CSSLoggerWidget()


def _custom_rows(w):
    return [w._pv_list.item(i).text() for i in range(w._pv_list.count())
            if w._pv_list.item(i).data(Qt.ItemDataRole.UserRole)]


def test_blank_start(w):
    print("── fresh start ──")
    check("the preset is Blank", w._preset_combo.currentText() == css._BLANK_PRESET,
          w._preset_combo.currentText())
    check("no real PV", w._real_pv_names() == [], str(w._real_pv_names()))
    check("no ƒ row", _custom_rows(w) == [], str(_custom_rows(w)))
    w._pv_settings.setdefault("Ratio X", {})["show"] = True
    w._cpv_plan()
    w._emit_custom_pv_diag()
    check("INFO board empty even for a shown custom PV",
          w._lbl_cpv_info.text() == "", repr(w._lbl_cpv_info.text()))
    print("── a PV arrives ──")
    w._pv_list.addItem(w._make_pv_item(PV_A))
    w._sync_pv_list_customs()
    check("the ƒ row is back", _custom_rows(w) == ["ƒ  Ratio X"], str(_custom_rows(w)))
    w._pv_order = [PV_A]
    w._cpv_plan()
    w._emit_custom_pv_diag()
    check("a shown custom PV that cannot be computed is on the board",
          "Ratio X" in w._lbl_cpv_info.text(), repr(w._lbl_cpv_info.text()))
    w._pv_settings["Ratio X"]["show"] = False
    w._cpv_plan()
    w._emit_custom_pv_diag()
    check("hidden by the look: off the board", w._lbl_cpv_info.text() == "",
          repr(w._lbl_cpv_info.text()))
    print("── the last PV goes ──")
    w._pv_list.setCurrentRow(0)
    w._pv_list.item(0).setSelected(True)
    w._remove_selected_pvs()
    check("the ƒ rows go dormant again", _custom_rows(w) == [], str(_custom_rows(w)))


def test_condition_note_on_board(w):
    print("── skipped condition → INFO board ──")
    w._pv_list.addItem(w._make_pv_item(PV_A))
    w._cpv_short = []
    w._conditions = [{"pv": PV_C, "min": 5.0, "max": 150.0}]
    w._cond_skipped = [PV_C]
    w._refresh_info_board()
    txt = w._lbl_cpv_info.text()
    check("the board says the condition was not applied",
          "not applied" in txt and css.shorten_pv_name(PV_C) in txt, repr(txt))
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    ax = Figure().add_subplot(111)
    w._last_good_note = lambda *_a, **_k: ""
    w._draw_graph_note(ax, True, 0, 10, 600)
    check("no yellow note on the graph", w._graph_note_artist is None)
    w._conditions = []
    w._cond_skipped = []
    w._refresh_info_board()
    check("cleared conditions: the board is empty", w._lbl_cpv_info.text() == "",
          repr(w._lbl_cpv_info.text()))


_COND = {"pv": PV_C, "enabled": True, "kind": "between", "a": 5.0, "b": 150.0,
         "min": 5.0, "max": 150.0, "outside": False}


def test_blank_has_no_conditions():
    """19.11.2026: Blank applies no conditions in either place (sidebar and
    PV Time Plot): both "Apply conditions" boxes start unticked, at start and
    when Blank is picked. The condition rows are KEPT, and a box ticked by
    hand stays ticked."""
    print("── Blank: conditions kept, not applied ──")
    real_load = css.load_config

    def _cfg():
        c = real_load()
        c["conditions"] = [dict(_COND)]
        c["pv_time_conditions"] = [dict(_COND)]
        return c

    css.load_config = _cfg
    real_presets = css.load_presets
    css.load_presets = lambda *a, **k: [{"name": "Tuning", "pvs": [PV_A]}]
    try:
        w = _widget()
    finally:
        css.load_config = real_load
    try:
        check("start: the Conditions row is kept", len(w._conditions_view()) == 1,
              str(w._conditions_view()))
        check("start: nothing filters", w._conditions == [], str(w._conditions))
        check("start: both 'Apply conditions' unticked",
              not w._chk_cond_on.isChecked()
              and not w._chk_pv_time_cond.isChecked())
        check("start: the PV Time Plot row is kept",
              len(w._pv_time_cond_editor.conditions()) == 1,
              str(w._pv_time_cond_editor.conditions()))
        w.config["conditions_enabled"] = True
        w._save_runtime_state()
        check("an untouched Blank keeps the config's rows and its on/off",
              len(w.config.get("conditions") or []) == 1
              and len(w.config.get("pv_time_conditions") or []) == 1
              and w.config.get("conditions_enabled") is True,
              str(w.config.get("conditions")))
        w._request_reload = lambda *a, **k: None
        w._chk_cond_on.setChecked(True)
        check("ticked by hand on Blank: the row filters",
              len(w._conditions) == 1, str(w._conditions))
        w._refresh_time_labels()
        w._save_runtime_state()
        check("ticked by hand on Blank: stays ticked",
              w._chk_cond_on.isChecked() and w._conditions_on)
        w._preset_combo.setCurrentIndex(w._preset_combo.findText("Tuning"))
        w._load_preset()
        # "Tuning" has no "conditions" key (a preset saved before 10.12.2026):
        # since then such a preset keeps the rows but unticks "Apply
        # conditions", so the previous preset's conditions never filter it.
        check("an older preset keeps the rows but unticks 'Apply conditions'",
              len(w._conditions_view()) == 1 and not w._chk_cond_on.isChecked()
              and w._conditions == [],
              str(w._conditions_view()))
        w._chk_pv_time_cond.setChecked(True)
        w._preset_combo.setCurrentIndex(w._preset_combo.findText(css._BLANK_PRESET))
        w._load_preset()
        check("picking Blank keeps the Conditions row", len(w._conditions_view()) == 1,
              str(w._conditions_view()))
        check("picking Blank keeps the PV Time Plot row",
              len(w._pv_time_cond_editor.conditions()) == 1,
              str(w._pv_time_cond_editor.conditions()))
        check("picking Blank unticks both boxes, nothing filters",
              not w._chk_cond_on.isChecked() and not w._chk_pv_time_cond.isChecked()
              and w._conditions == [])
    finally:
        css.load_presets = real_presets
        w.close()
        w.deleteLater()
        _app.processEvents()


def test_sections(w):
    print("── sidebar sections ──")
    keys = set(w._sections)
    check("no SELECTION section", "selection" not in keys, str(sorted(keys)))
    check("no Clear selection button", not hasattr(w, "_btn_clear_sel"))
    check("the expected sections",
          {"time window", "presets", "pv list", "ramp / waveplate",
           "data filter", "graph", "profiles", "log"} <= keys, str(sorted(keys)))
    # The Log strip folds like the others, and a folded one still counts
    # the problems on its board.
    sec = w._sections["log"]
    sec.set_expanded(False)
    w._cpv_short = ["Ratio X: the formula is not valid"]
    w._refresh_info_board()
    check("folded Log header counts the problem",
          "⚠ 1" in sec._header.text(), sec._header.text())
    check("the progress bar is not inside the Log body",
          not sec.body.isAncestorOf(w._progress_bar))
    w._cpv_short = []
    w._refresh_info_board()
    check("…and the count goes when the board is empty",
          "⚠" not in sec._header.text(), sec._header.text())
    sec.set_expanded(True)
    sec = w._sections["graph"]
    sec._header.click()
    check("a click collapses it", not sec.is_expanded())
    check("…and it is remembered",
          collapsible.load_section_state().get("graph") is False,
          str(collapsible.load_section_state()))
    w._set_all_sections(True)
    check("Expand all opens every one",
          all(s.is_expanded() for s in w._sections.values()))


def main() -> int:
    print("test_blank_start_and_info_board")
    w = _widget()
    test_blank_start(w)
    test_condition_note_on_board(w)
    test_sections(w)
    w.close()
    w.deleteLater()
    _app.processEvents()
    test_blank_has_no_conditions()
    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) FAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
