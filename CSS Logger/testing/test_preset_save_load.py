"""Preset Save / Save as new / Load against a shared preset file.

The case that lost two PVs: the file held two presets named "Operation"; Save
wrote into the second, the next start opened the first. Also covered: a second
station still running with an old list must not undo a save on its next write,
and Save must keep master PV / multiple / conditions.

Headless; the preset "file" is a list in memory, nothing is written to disk:

    python testing/test_preset_save_load.py
"""
import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMessageBox  # noqa: E402

import main as css                               # noqa: E402

_app = QApplication.instance() or QApplication([])
FAILURES: "list[str]" = []

OLD_OP = ["L3-A:Energy", "L3-B:Energy"]
NEW_OP = OLD_OP + ["L3-SBDP-SPIDER:FWHM", "HAPLS-ENER_IN_PAM11_LT7_DIAG2:Energy"]

FILE: list = [
    {"name": "LT7", "pvs": ["L3-X:Energy"]},
    {"name": "Operation", "pvs": list(OLD_OP)},
    {"name": "Tuning", "pvs": ["L3-Y:Energy"], "conditions": [{"pv": "c", "min": 1}],
     "master_pv": "L3-M:RawPos", "master_multiple": "1000"},
    {"name": "Operation", "pvs": list(NEW_OP)},     # duplicate, newer content
]


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def by_name(name):
    return [p for p in FILE if p.get("name") == name]


def new_widget():
    w = css.CSSLoggerWidget()
    w._request_reload = lambda *a, **k: None
    return w


def set_pvs(w, pvs):
    w._pv_list.clear()
    for pv in pvs:
        w._pv_list.addItem(w._make_pv_item(pv))


def main() -> int:
    print("test_preset_save_load")
    css.load_presets = lambda: copy.deepcopy(FILE)

    def _save(presets):
        FILE[:] = copy.deepcopy(presets)
    css.save_presets = _save
    for fn in ("save_config", "save_condition_presets", "save_custom_pvs"):
        setattr(css, fn, lambda *a, **k: None)
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
    QDialog.exec = lambda self, *a, **k: QDialog.DialogCode.Rejected
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    # Never a real name prompt: offscreen, nobody could answer it.
    QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))

    # 1. A file with two "Operation" entries opens on the newer content.
    #    (The program starts on Blank since 9.11.2026; Operation is picked.)
    a = new_widget()
    names = [a._preset_combo.itemText(i) for i in range(a._preset_combo.count())]
    check("duplicate names collapse to one", names.count("Operation") == 1, str(names))
    check("startup opens Blank", a._preset_combo.currentText() == "Blank",
          a._preset_combo.currentText())
    a._preset_combo.setCurrentIndex(a._preset_combo.findText("Operation"))
    check("Operation shows the newer PV list", a._real_pv_names() == NEW_OP,
          str(a._real_pv_names()))

    # 2. Station B starts now; station A then adds a PV and saves.
    b = new_widget()
    set_pvs(a, NEW_OP + ["L3-EXTRA:Energy"])
    a._save_preset()
    check("Save writes one Operation", len(by_name("Operation")) == 1,
          str(len(by_name("Operation"))))
    check("Save writes the PVs on screen",
          by_name("Operation")[0]["pvs"] == NEW_OP + ["L3-EXTRA:Energy"])

    # 3. B (old list in memory) saves a different preset: A's save survives.
    b._preset_combo.setCurrentIndex(b._preset_combo.findText("LT7"))
    set_pvs(b, ["L3-X:Energy", "L3-Z:Energy"])
    b._save_preset()
    check("another station's save keeps this one",
          by_name("Operation")[0]["pvs"] == NEW_OP + ["L3-EXTRA:Energy"],
          str(by_name("Operation")[0]["pvs"]))
    check("and writes its own", by_name("LT7")[0]["pvs"] == ["L3-X:Energy", "L3-Z:Energy"])

    # 4. Load on A brings B's change in.
    a._preset_combo.setCurrentIndex(a._preset_combo.findText("LT7"))
    check("Load reads the file again", a._real_pv_names() == ["L3-X:Energy", "L3-Z:Energy"],
          str(a._real_pv_names()))

    # 5. Save keeps keys this tab does not edit, and the master PV.
    a._preset_combo.setCurrentIndex(a._preset_combo.findText("Tuning"))
    check("Load applies the master PV", a._master_pv_edit is None
          or a._master_pv_edit.text() == "L3-M:RawPos")
    check("Load applies the preset's conditions",
          [(c.get("pv"), c.get("min")) for c in a._conditions_view()] == [("c", 1)],
          str(a._conditions_view()))
    a._save_preset()
    t = by_name("Tuning")[0]
    check("Save keeps conditions",
          [(c.get("pv"), c.get("min")) for c in t.get("conditions") or []] == [("c", 1)],
          str(t.get("conditions")))
    check("Save keeps master PV / multiple", a._master_pv_edit is None
          or (t.get("master_pv") == "L3-M:RawPos" and t.get("master_step") == "1000"),
          str(t))

    # 6. Save as new under an existing name overwrites, after a Yes.
    QInputDialog.getText = staticmethod(lambda *a, **k: ("Operation", True))
    set_pvs(a, ["L3-ONLY:Energy"])
    a._save_preset_as()
    check("Save as new on an existing name makes no duplicate",
          len(by_name("Operation")) == 1)
    check("and overwrites it after Yes", by_name("Operation")[0]["pvs"] == ["L3-ONLY:Energy"])
    check("the combo stays on it", a._preset_combo.currentText() == "Operation")
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
    set_pvs(a, ["L3-NOPE:Energy"])
    a._save_preset_as()
    check("No leaves it alone", by_name("Operation")[0]["pvs"] == ["L3-ONLY:Energy"])
    # Plain Save asks too (17.12.2026); No leaves the preset as it was.
    asked = []
    QMessageBox.question = staticmethod(
        lambda *a, **k: asked.append(a) or QMessageBox.StandardButton.No)
    a._save_preset()
    check("Save asks before overwriting", len(asked) == 1)
    check("Save + No leaves it alone",
          by_name("Operation")[0]["pvs"] == ["L3-ONLY:Energy"])

    # 7. Save as new with a fresh name adds it; Delete removes only it.
    QInputDialog.getText = staticmethod(lambda *a, **k: ("Fresh", True))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    a._save_preset_as()
    check("Save as new adds a preset", len(by_name("Fresh")) == 1)
    check("and selects it", a._preset_combo.currentText() == "Fresh")
    a._delete_preset()
    check("Delete removes it", not by_name("Fresh"))
    check("Delete keeps the rest", [p["name"] for p in FILE] ==
          ["LT7", "Operation", "Tuning"], str([p["name"] for p in FILE]))
    check("Blank never reaches the file", not by_name("Blank"))

    # 8. A preset carries everything (10.12.2026): conditions + tick, graph
    #    options, PV look, Detail, PV Time conditions, axis order, XY channels.
    QInputDialog.getText = staticmethod(lambda *a, **k: ("Full", True))
    pv1, pv2 = "L3-F1:Energy", "L3-F2:Energy"
    set_pvs(a, [pv1, pv2])
    a._conditions_on = True
    a._set_conditions([{"pv": pv1, "min": 2.0, "max": 5.0, "enabled": True}])
    a._apply_graph_opts({"y_axes": "lines", "font_size": 13})
    a._pv_settings.setdefault(pv1, a._get_pv_default_settings(pv1, 0))
    a._pv_settings[pv1]["color"] = "#123456"
    a._avg_target_spin.setValue(777)
    a._plot_order = [pv2, pv1]
    ed = a._pv_time_cond_editor
    ed.clear()
    ed.add_row({"pv": pv2, "min": 1.0, "enabled": True}, announce=False)
    a._pv_time_cond_apply = True
    a._xy_choice_map = {"one": pv1, "two": pv2}
    for combo, txt in ((a._xy_x_combo, "two"), (a._xy_y_combo, "one")):
        combo.blockSignals(True); combo.clear(); combo.addItems(["one", "two"])
        combo.setCurrentText(txt); combo.blockSignals(False)
    a._save_preset_as()
    f = by_name("Full")[0]
    for key in ("conditions", "conditions_on", "look", "detail", "plot_order",
                "pv_time_conditions", "pv_time_conditions_on", "xy", "live"):
        check(f"Save as new writes '{key}'", key in f, str(sorted(f)))
    check("the look holds the graph options",
          (f.get("look") or {}).get("graph_opts", {}).get("y_axes") == "lines")
    check("no window geometry in a preset", "window" not in (f.get("look") or {}))
    check("time saved with seconds", len(f.get("time_from", "")) == 19, f.get("time_from"))

    # Everything changed, then the preset loaded again.
    a._preset_combo.setCurrentIndex(a._preset_combo.findText("LT7"))
    check("an old preset without conditions unticks them",
          a._conditions_on is False and a._conditions == [])
    a._apply_graph_opts({"y_axes": "full", "font_size": 9})
    a._pv_settings[pv1]["color"] = "#ff0000"
    a._avg_target_spin.setValue(100)
    a._plot_order = []
    a._preset_combo.setCurrentIndex(a._preset_combo.findText("Full"))
    check("conditions back", [(c["pv"], c["min"], c["max"]) for c in a._conditions]
          == [(pv1, 2.0, 5.0)], str(a._conditions))
    check("conditions tick back", a._conditions_on is True)
    check("graph options back", a._graph_opts.get("y_axes") == "lines"
          and a._graph_opts.get("font_size") == 13, str(a._graph_opts.get("y_axes")))
    check("PV colour back", a._pv_settings.get(pv1, {}).get("color") == "#123456",
          str(a._pv_settings.get(pv1, {}).get("color")))
    check("Detail back", a._avg_target_points() == 777, str(a._avg_target_points()))
    check("axis order back", a._plot_order[:2] == [pv2, pv1], str(a._plot_order))
    check("PV Time conditions back",
          [c["pv"] for c in a._pv_time_cond_editor.conditions()] == [pv2])
    check("XY channels waiting for the load", a._xy_pending == [pv2, pv1],
          str(getattr(a, "_xy_pending", None)))
    a._preset_combo.setCurrentIndex(a._preset_combo.findText("Blank"))
    check("Blank: rows kept, nothing applied",
          a._conditions == [] and a._conditions_on is False
          and len(a._conditions_view()) == 1)

    a.close(); b.close()
    if FAILURES:
        print("\nFAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("\nall passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
