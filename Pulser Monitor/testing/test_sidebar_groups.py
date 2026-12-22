"""The sidebar: collapsible sections, the time-window buttons' colours, the Cameras table
with its View row, and the DA names.

  - sections exist in order, Advanced starts folded, a click is remembered in the
    sections file and read back by a new window;
  - Time window / Detailed time window: red, then green + yellow, then green + green;
  - the Cameras table: Scan ticks drive the ROI rows, View ticks (one at a time) pick the
    camera the tabs show and follow it;
  - every array is DA1..DA4 on screen; the Heatmap choice and the two map exports sit in
    the sidebar, not on the Pulser Map tab.

No window is shown (offscreen); the sections file is a temporary one.
    python testing/test_sidebar_groups.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
TMP = Path(tempfile.mkdtemp(prefix="pm_sections_"))
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(TMP / "sections.json")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, got, want):
    ok = got == want
    text = f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}"
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")
    if not ok:
        failures.append(label)


def _inside(widget, ancestor) -> bool:
    w = widget
    while w is not None:
        if w is ancestor:
            return True
        w = w.parentWidget()
    return False


def main():
    w = pm.PulserMonitorWidget()

    print("Sections")
    check("sections in order", list(w._sections),
          ["time", "cameras", "rois", "detection", "analysed", "stops", "advanced", "map",
           "export", "night", "log"])
    check("Advanced folded at first", w._sections["advanced"].is_expanded(), False)
    check("Stops open at first", w._sections["stops"].is_expanded(), True)
    check("Short stop box in Stops", _inside(w._off_sb, w._sections["stops"]), True)
    check("Gap factor box in Advanced", _inside(w._gap_sb, w._sections["advanced"]), True)
    w._sections["detection"]._header.click()
    saved = json.loads((TMP / "sections.json").read_text(encoding="utf-8"))
    check("a click is saved", saved.get("detection"), False)
    w2 = pm.PulserMonitorWidget()
    check("...and read back", w2._sections["detection"].is_expanded(), False)
    w2._set_all_sections(True)
    check("Expand all", all(s.is_expanded() for s in w2._sections.values()), True)

    print("\nTime-window buttons")
    check("names", (w._btn_tw.text(), w._btn_pvw.text()),
          ("Time window", "Detailed time window"))
    check("nothing picked: both red", (w._btn_tw.styleSheet(), w._btn_pvw.styleSheet()),
          (pm._PICK_TODO_QSS, pm._PICK_TODO_QSS))
    w._tw_picked = True
    w._sync_time_buttons()
    check("time window picked: green + yellow",
          (w._btn_tw.styleSheet(), w._btn_pvw.styleSheet()),
          (pm._PICK_DONE_QSS, pm._PICK_PART_QSS))
    a, b = w._window_ns()
    w._picked_spans = [(a, a + 3600 * pm._NS_PER_S)]
    w._sync_time_buttons()
    check("both picked: green + green", (w._btn_tw.styleSheet(), w._btn_pvw.styleSheet()),
          (pm._PICK_DONE_QSS, pm._PICK_DONE_QSS))

    print("\nCameras table")
    check("Scan ticks per array", list(w._cam_checks), list(pm.CAMERAS))
    w._cam_checks["PD2M1"].setChecked(False)
    check("unticked: its ROI cell greyed, still in place",
          (w._roi_rows["PD2M1"].isEnabled(), w._roi_rows["PD2M1"].isHidden()), (False, False))
    w._cam_checks["PD2M1"].setChecked(True)
    check("ticked again: enabled", w._roi_rows["PD2M1"].isEnabled(), True)
    check("View ticks off before a scan",
          [v.isEnabled() for v in w._view_checks.values()], [False] * 5)
    w._results_by_camera = {"PD1M1": [], "PD3M1": []}
    w._result_cam_combo.blockSignals(True)
    for k in w._results_by_camera:
        w._result_cam_combo.addItem(k)
    w._result_cam_combo.addItem(pm.ALL_KEY)      # two arrays scanned: "All" offered
    w._result_cam_combo.blockSignals(False)
    w._sync_view_checks()
    check("View enabled for the scanned arrays, and All",
          {k: v.isEnabled() for k, v in w._view_checks.items()},
          {"PD1M1": True, "PD2M1": False, "PD3M1": True, "PD4M1": False,
           pm.ALL_KEY: True})
    check("...the shown one ticked", w._view_checks["PD1M1"].isChecked(), True)
    w._view_checks["PD3M1"].setChecked(True)
    check("ticking View shows that array", w._result_cam_combo.currentText(), "PD3M1")
    check("...one at a time",
          [k for k, v in w._view_checks.items() if v.isChecked()], ["PD3M1"])

    print("\nNames and placement")
    roi_btns = [b.text() for b in w._sections["rois"].findChildren(pm.QPushButton)
                if b.text().startswith("DA")]
    check("ROI buttons", sorted(roi_btns), ["DA1", "DA2", "DA3", "DA4"])
    grid_pos = {}
    for k, cell in w._roi_rows.items():
        lay = cell.parentWidget().layout()
        # the cell grid is nested in the section layout; find it by walking items
        for i in range(lay.count()):
            sub = lay.itemAt(i).layout()
            if isinstance(sub, pm.QGridLayout) and sub.indexOf(cell) >= 0:
                r, c, _rs, _cs = sub.getItemPosition(sub.indexOf(cell))
                grid_pos[pm._cam_label(k)] = (r, c)
    check("ROI buttons in a 2x2 grid", grid_pos,
          {"DA1": (0, 0), "DA2": (0, 1), "DA3": (1, 0), "DA4": (1, 1)})
    shown = [lbl.text() for lbl in w._sections["cameras"].findChildren(pm.QLabel)]
    check("Cameras table header", [t for t in shown if t.startswith("DA")],
          ["DA1", "DA2", "DA3", "DA4"])
    check("no PD name in the sidebar labels",
          [t for t in shown if "PD" in t], [])
    check("Heatmap choice in the Map section",
          _inside(w._tab_map._metric_combo, w._sections["map"]), True)
    check("map exports in the Map section",
          (_inside(w._tab_map.btn_export_map, w._sections["map"]),
           _inside(w._tab_map.btn_export_events, w._sections["map"])), (True, True))
    check("Viewing-camera combo not on screen", w._result_cam_combo.isHidden(), True)
    check("DA label", pm._cam_label("PD4M1"), "DA4")

    print("\nCulprit and Bypass (18 Nov 2026)")
    check("both in Stops", (_inside(w._cul_min_sb, w._sections["stops"]),
                            _inside(w._cul_bypass_sb, w._sections["stops"])), (True, True))
    check("defaults 3 and 7 frames", (w._cul_min_sb.value(), w._cul_bypass_sb.value()),
          (3, 7))
    p = w._analysis_params()
    check("...reach the analysis", (p.culprit_min_frames, p.culprit_bypass_frames), (3, 7))
    w._cul_min_sb.setValue(9)
    check("Bypass never below the minimum", w._cul_bypass_sb.value(), 9)
    w._cul_min_sb.setValue(3)
    w._cul_bypass_sb.setValue(7)

    print("\nStop outside a scan")
    from PySide6.QtWidgets import QPushButton
    status_stop = QPushButton("Stop Scan")
    w.attach_status_stop(status_stop)
    check("status-bar Stop off while idle", status_stop.isEnabled(), False)
    w._btn_stop.setEnabled(True)
    check("...follows the panel's Stop", status_stop.isEnabled(), True)
    w._btn_stop.setEnabled(False)
    w._results = ["kept"]
    w.cancel_scan()
    check("Stop with nothing running keeps the shown results", w._results, ["kept"])

    print("\n" + ("ALL PASS" if not failures else f"FAILURES: {failures}"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
