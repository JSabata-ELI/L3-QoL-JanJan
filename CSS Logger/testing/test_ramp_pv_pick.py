"""RAMP / WAVEPLATE: the Waveplate and Energy PVs are picked from the archiver
list, not typed.

* The one-PV dialog opens on the current PV (typed into the search, selected),
  allows one pick and returns it.
* A picked Waveplate PV not in the PV list goes in and the period is read
  again; the field shows the new PV and the ramp settings carry it.
* A picked Energy PV feeds the dead-shot rule and goes into the PV list too.
* An empty Waveplate field shows the default PV.

Headless, no network, no dialog shown:

    python testing/test_ramp_pv_pick.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QDialog, QAbstractItemView   # noqa: E402

import main as css                               # noqa: E402

_app = QApplication.instance() or QApplication([])
FAILURES: "list[str]" = []
CHANNELS = ["L3-A:RawPos", "L3-PFWP6-MTR03-1:RawPos", "L3-NEW-WP:RawPos",
            "HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy", "L3-NEW:Energy"]


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def main() -> int:
    print("test_ramp_pv_pick")
    css.cpva_fetch_channels = lambda *a, **k: list(CHANNELS)
    css._pv_channel_cache = list(CHANNELS)
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
    for fn in ("save_config", "save_presets", "save_condition_presets",
               "save_custom_pvs"):
        setattr(css, fn, lambda *a, **k: None)

    # ── the dialog in its one-PV mode ───────────────────────────────────────
    dlg = css.PVBrowserDialog(None, single=True,
                              current="L3-PFWP6-MTR03-1:RawPos")
    check("title says Pick PV", dlg.windowTitle() == "Pick PV")
    check("one PV at a time", dlg._lst.selectionMode()
          == QAbstractItemView.SelectionMode.SingleSelection)
    sel = [it.text() for it in dlg._lst.selectedItems()]
    check("opens on the current PV", sel == ["L3-PFWP6-MTR03-1:RawPos"], str(sel))
    dlg._on_add()
    check("returns that PV", dlg.selected_pvs == ["L3-PFWP6-MTR03-1:RawPos"])
    dlg.deleteLater()

    multi = css.PVBrowserDialog(None)
    check("Add PV keeps several picks", multi._lst.selectionMode()
          == QAbstractItemView.SelectionMode.MultiSelection)

    # Picks made under one search survive the next search (user, 16.11.2026):
    # pick under "WP", search "Energy", pick, Add → both.
    def _search_and_pick(text, name):
        multi._edit.setText(text)
        multi._filter(text)
        for i in range(multi._lst.count()):
            if multi._lst.item(i).text() == name:
                multi._lst.item(i).setSelected(True)
                return True
        return False
    check("first pick found", _search_and_pick("NEW-WP", "L3-NEW-WP:RawPos"))
    check("second pick found", _search_and_pick("Energy", "L3-NEW:Energy"))
    check("first pick hidden by the second search",
          all(multi._lst.item(i).text() != "L3-NEW-WP:RawPos"
              for i in range(multi._lst.count())))
    multi._filter("RawPos")
    sel = [it.text() for it in multi._lst.selectedItems()]
    check("first pick re-selected when it shows again",
          sel == ["L3-NEW-WP:RawPos"], str(sel))
    check("button counts both picks", "(2)" in multi._btn_add.text(),
          multi._btn_add.text())
    multi._on_add()
    check("Add adds both, in click order",
          multi.selected_pvs == ["L3-NEW-WP:RawPos", "L3-NEW:Energy"],
          str(multi.selected_pvs))
    multi.deleteLater()

    unpick = css.PVBrowserDialog(None)
    unpick._filter("RawPos")
    for i in range(unpick._lst.count()):
        unpick._lst.item(i).setSelected(True)
    unpick._lst.item(0).setSelected(False)
    unpick._on_add()
    check("a visible row clicked off is unpicked",
          unpick._lst.item(0).text() not in unpick.selected_pvs
          and len(unpick.selected_pvs) == unpick._lst.count() - 1,
          str(unpick.selected_pvs))
    unpick.deleteLater()

    # ── the sidebar fields ───────────────────────────────────────────────────
    w = css.CSSLoggerWidget()
    reloads = []
    w._request_reload = lambda *a, **k: reloads.append(k.get("reason"))
    w._pv_list.clear()
    w._update_pv_count()

    picks = []

    def _fake_exec(self, *a, **k):
        self.selected_pvs = [picks.pop(0)]
        return QDialog.DialogCode.Accepted
    QDialog.exec = _fake_exec
    css.PVBrowserDialog.exec = _fake_exec

    f = w._master_pv_edit
    check("Waveplate is a pick field", isinstance(f, css._PvPickField))
    f.setText("")
    check("empty shows the default PV",
          css.QPushButton.text(f) == css.MASTER_RAMP_PV
          and w._get_master_pv() == css.MASTER_RAMP_PV)

    picks.append("L3-NEW-WP:RawPos")
    f.click()
    check("picked waveplate is shown", f.text() == "L3-NEW-WP:RawPos"
          and css.QPushButton.text(f) == "L3-NEW-WP:RawPos")
    check("and used", w._get_master_pv() == "L3-NEW-WP:RawPos")
    check("and added to the PV list", "L3-NEW-WP:RawPos" in w._real_pv_names())
    check("and the period is read again",
          "waveplate PV changed" in reloads, str(reloads))
    check("ramp settings carry it",
          w._ramp_settings()["master_pv"] == "L3-NEW-WP:RawPos")

    reloads.clear()
    picks.append("L3-NEW-WP:RawPos")
    f.click()
    check("picking the same PV again does nothing", not reloads, str(reloads))

    e = w._dead_energy_edit
    w._chk_dead_shot.setChecked(True)
    picks.append("L3-NEW:Energy")
    e.click()
    check("picked energy feeds the dead-shot rule",
          w._dead_energy_pv == "L3-NEW:Energy")
    check("and goes into the PV list", "L3-NEW:Energy" in w._real_pv_names())
    check("with a reload", "channel added" in reloads, str(reloads))
    n = len(w._real_pv_names())
    w._add_pv_if_missing("L3-NEW:Energy")
    check("never twice in the list", len(w._real_pv_names()) == n)

    w._apply_ramp_settings({"master_pv": "L3-A:RawPos",
                            "dead_shot_energy_pv": "HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy"})
    check("a preset fills both fields",
          f.text() == "L3-A:RawPos"
          and e.text() == "HAPLS-ENER_IN_SBW4_LT5_DIAG2:Energy")

    w._chk_dead_shot.setChecked(False)
    check("Energy greys out with the rule off", not e.isEnabled())

    print("FAILED: " + "; ".join(FAILURES) if FAILURES else "ALL PASS")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
