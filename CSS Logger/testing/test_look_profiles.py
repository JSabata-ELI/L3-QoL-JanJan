"""Look profiles (sidebar LOOK section).

  * "Save as new" writes the whole look into cpva_looks.json (created when it
    is missing) and remembers it as the last picked look (look.json);
  * Default puts back the automatic colours, line settings, which PVs are
    shown, graph settings, the statistics strip and the loupe;
  * picking the profile again brings all of it back, including the height of
    the PV table and the window size;
  * a PV that is loaded only after the profile was applied still gets its look;
  * the last picked profile comes back at the next start;
  * an old look with only some keys changes only those;
  * Default cannot be deleted; Save on Default asks for a name.

Headless (offscreen), synthetic data, never the shared files.

Run:  python testing/test_look_profiles.py   (prints PASS/FAIL, exits non-zero)
"""
import os
import pathlib
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = pathlib.Path(tempfile.mkdtemp(prefix="css_look_profiles_"))
os.environ["CSS_LOGGER_LOOK_FILE"] = str(_TMP / "look.json")
_HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "testing"))

import cpva_core                                           # noqa: E402
cpva_core.LOOKS_FILE = _TMP / "cpva_looks.json"

import test_smoke as smoke                                 # noqa: E402
import main as app_main                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow    # noqa: E402

A, B = "L3-TEST-A:Energy", "L3-TEST-B:Energy"
FAILS = []


def check(what, ok):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        FAILS.append(what)


def pump(n=8):
    for _ in range(n):
        QApplication.processEvents()


def main() -> int:
    check("no looks file before the first save", not cpva_core.LOOKS_FILE.exists())
    w = smoke._loaded_widget((A, B))
    host = QMainWindow()
    host.setCentralWidget(w)
    host.resize(1300, 850)
    host.show()
    pump()

    # ── the look to keep ───────────────────────────────────────────────────
    a, b = w._pv_settings[A], w._pv_settings[B]
    a.update({"color": "#ABCDEF", "color_auto": False, "width": 3.0,
              "ymin": 10.0, "ymax": 90.0, "style": "dash-dot"})
    b["show"] = False
    w._apply_graph_opts({"font_size": 15})
    w._set_stats_mode("row")
    w._set_loupe_mag(20)
    total = sum(w._graph_v_splitter.sizes())
    w._graph_v_splitter.setSizes([total - 200, 200])
    w._axis_pane_user_sized = True
    table_h = w._graph_v_splitter.sizes()[1]
    host.resize(1100, 700)
    pump()
    size_saved = host.size()

    w._save_style_preset()                       # name from the smoke mock
    name = "SmokePreset"
    check("looks file created by the first save", cpva_core.LOOKS_FILE.exists())
    check("profile in the file", name in app_main.load_looks())
    check("remembered as last picked", app_main._read_last_look() == name)
    check("box shows it", w._look_combo.currentText() == name)
    saved = app_main.load_looks()[name]
    for key in ("pv_settings", "ref_lines", "columns", "graph_opts",
                "stats_mode", "loupe_mag", "pv_table_height", "window"):
        check(f"profile holds {key}", key in saved)

    # ── Default ────────────────────────────────────────────────────────────
    w._on_look_picked(0)
    pump()
    check("Default: automatic colour", w._pv_settings[A]["color_auto"] is True
          and w._pv_settings[A]["color"] != "#ABCDEF")
    check("Default: width and Y limits cleared", w._pv_settings[A]["width"] is None
          and w._pv_settings[A]["ymin"] is None)
    check("Default: every PV shown", w._pv_settings[B]["show"] is True)
    check("Default: graph settings back",
          w._graph_opts["font_size"] == app_main._GRAPH_OPTS_DEFAULTS["font_size"])
    check("Default: statistics strip All", w._stats_mode == "all")
    check("Default: loupe 10x", w._loupe_mag == 10)
    check("Default remembered as last", app_main._read_last_look() == "")
    check("Delete greyed out on Default", not w._btn_look_delete.isEnabled())

    # ── pick the profile again ─────────────────────────────────────────────
    host.resize(1400, 900)
    pump()
    w._on_look_picked(w._look_combo.findText(name))
    pump()
    check("colour back", w._pv_settings[A]["color"] == "#ABCDEF")
    check("width and Y limits back", w._pv_settings[A]["width"] == 3.0
          and w._pv_settings[A]["ymin"] == 10.0 and w._pv_settings[A]["ymax"] == 90.0)
    check("hidden PV hidden again", w._pv_settings[B]["show"] is False)
    check("font back", w._graph_opts["font_size"] == 15)
    check("statistics strip back", w._stats_mode == "row")
    check("loupe back", w._loupe_mag == 20)
    check(f"PV table height back ({w._graph_v_splitter.sizes()[1]} vs {table_h})",
          abs(w._graph_v_splitter.sizes()[1] - table_h) <= 2)
    check(f"window size back ({host.size().toTuple()} vs {size_saved.toTuple()})",
          host.size() == size_saved)

    # ── Save on Default asks for a name; Save on a profile overwrites ─────
    w._pv_settings[A]["width"] = 4.0
    w._save_look()
    check("Save overwrites the picked profile",
          app_main.load_looks()[name]["pv_settings"][A]["width"] == 4.0)

    # ── a PV loaded after the profile, and the next start ──────────────────
    host.hide()
    w2 = smoke._new_widget()
    pump()
    check("next start brings the last profile", w2._style_current == name)
    smoke._set_pvs(w2, [A, B])
    smoke._load_and_wait(w2)
    check("PV loaded later gets its colour", w2._pv_settings[A]["color"] == "#ABCDEF")
    check("PV loaded later stays hidden", w2._pv_settings[B]["show"] is False)

    # ── an old look with only some keys ───────────────────────────────────
    w2._apply_graph_opts({"font_size": 13})
    w2._apply_style_payload({"pv_settings": {A: {"color": "#00FF00"}}})
    check("old look sets what it has", w2._pv_settings[A]["color"] == "#00FF00")
    check("old look leaves the rest", w2._graph_opts["font_size"] == 13)

    # ── Default is not a name to save under ───────────────────────────────
    real = smoke.QInputDialog.getText
    smoke.QInputDialog.getText = staticmethod(
        lambda *a, **k: (app_main._LOOK_DEFAULT, True))
    try:
        w2._save_style_preset()
    finally:
        smoke.QInputDialog.getText = real
    check("Default never saved as a profile",
          app_main._LOOK_DEFAULT not in app_main.load_looks())

    w2.close()
    host.close()
    print("FAILED:" if FAILS else "ALL PASS", *FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
