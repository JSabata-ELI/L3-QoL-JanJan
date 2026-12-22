"""Image Slider: frame keys, Ctrl+Z for marks, remembered settings, main window place.

  1. Keys on the Viewer — Space play/pause, Home/End first/last frame, PgUp/PgDn
     ±10 frames, A / B set From / To. None of them may act while a text or number
     box has the keyboard. Home/End/PgUp/PgDn pressed on the timeline slider step
     frames too (not the slider's own page steps).
  2. Undo on a picture — add, move and delete each undo as one step (a whole drag
     is one step), Ctrl+Z on the picture, at most 50 steps kept.
  3. Play speed, camera label size and the last camera set survive a restart
     (slider_ui_state.json, written atomically).
  4. main.py remembers the main window's place/size and maximized state; first run
     (no file) and a broken file give maximized.

Offscreen; nothing is shown on the real screen. Key and mouse events are synthetic
events sent to the widgets (offscreen test only).

  python testing/test_slider_keys_undo_settings.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B

FAILS = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILS.append(what)


def key(widget, k, mods=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(widget, k, mods or Qt.KeyboardModifier.NoModifier)


def test_keys(m, v, root: Path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLineEdit
    print("Frame keys")
    names, lists = B.make_synthetic_set(root / "keys", cams=1, frames=30, w=16, h=12)
    v._start_scan(lists[0], None, "keys")
    B.wait_for(lambda: v._scan_task is None and len(v.items) == 30, 20.0)
    check(len(v.items) == 30, f"30 frames loaded ({len(v.items)})")
    n = len(v.items)

    key(v, Qt.Key.Key_End)
    check(v.current_idx == n - 1, f"End → last frame ({v.current_idx})")
    key(v, Qt.Key.Key_Home)
    check(v.current_idx == 0, f"Home → first frame ({v.current_idx})")
    key(v, Qt.Key.Key_PageDown)
    check(v.current_idx == 10, f"PgDn → +10 ({v.current_idx})")
    key(v, Qt.Key.Key_PageDown)
    key(v, Qt.Key.Key_PageUp)
    check(v.current_idx == 10, f"PgDn, PgUp → 10 ({v.current_idx})")
    key(v, Qt.Key.Key_A)
    check(v.mark_a_ns == v.items[10].ts_ns, "A → From at the frame on screen")
    key(v, Qt.Key.Key_PageDown)
    key(v, Qt.Key.Key_B)
    check(v.mark_b_ns == v.items[20].ts_ns, "B → To at the frame on screen")
    check(v.btn_save_range.isEnabled(), "Save range enabled with From and To")
    # Ctrl+A / Alt+B are not A / B.
    key(v, Qt.Key.Key_Home)
    key(v, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    check(v.mark_a_ns == v.items[10].ts_ns, "Ctrl+A does not set From")

    key(v, Qt.Key.Key_Space)
    check(v._is_playing, "Space → playing")
    key(v, Qt.Key.Key_Space)
    check(not v._is_playing, "Space again → stopped")

    # Keys pressed on the timeline slider: frames, not slider pages.
    key(v.slider, Qt.Key.Key_End)
    check(v.current_idx == n - 1, f"End on the slider → last frame ({v.current_idx})")
    key(v.slider, Qt.Key.Key_PageUp)
    check(v.current_idx == n - 11, f"PgUp on the slider → -10 frames ({v.current_idx})")

    # A text box with the keyboard: the keys are left alone.
    assert QApplication.platformName() == "offscreen"
    le = QLineEdit(v)
    v.show()                 # offscreen platform — no real window, no focus taken
    le.setFocus()
    B.wait_for(lambda: QApplication.focusWidget() is le, 2.0)
    check(QApplication.focusWidget() is le, "line edit has the keyboard")
    before = (v.current_idx, v.mark_a_ns, v._is_playing)
    for k in (Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_PageDown, Qt.Key.Key_A,
              Qt.Key.Key_Space):
        key(v, k)             # straight to the Viewer, as an unaccepted key would come
    check((v.current_idx, v.mark_a_ns, v._is_playing) == before,
          "keys ignored while typing in a text box")
    key(le, Qt.Key.Key_A)
    key(le, Qt.Key.Key_Space)
    check(le.text() == "a ", f"the text box got its letters ({le.text()!r})")
    le.clearFocus()
    v.hide()
    le.deleteLater()


def _press(iv, x, y, ctrl=False):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    mods = (Qt.KeyboardModifier.ControlModifier if ctrl
            else Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(iv, QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(x, y),
                                           QPointF(x, y), Qt.MouseButton.LeftButton,
                                           Qt.MouseButton.LeftButton, mods))


def _move(iv, x, y):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(iv, QMouseEvent(QEvent.Type.MouseMove, QPointF(x, y),
                                           QPointF(x, y), Qt.MouseButton.NoButton,
                                           Qt.MouseButton.LeftButton,
                                           Qt.KeyboardModifier.NoModifier))


def _release(iv, x, y):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(iv, QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(x, y),
                                           QPointF(x, y), Qt.MouseButton.LeftButton,
                                           Qt.MouseButton.NoButton,
                                           Qt.KeyboardModifier.NoModifier))


def test_undo(m):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap, QColor
    print("Undo for marks")
    iv = m.ImageView()
    iv.resize(400, 300)
    pm = QPixmap(400, 300); pm.fill(QColor("#404040"))
    iv._pix = pm
    iv.show_cross = True
    iv.set_draw_mode("cross")
    edits = []
    iv.overlay_edited.connect(edits.append)

    # Add: one click = one cross = one step.
    _press(iv, 100, 100); _release(iv, 100, 100)
    check(len(iv.marks["cross"]) == 1 and len(iv._mark_undo) == 1
          and iv._mark_undo[-1][0] == "add", "add → one undo step")
    first = iv.marks["cross"][0]
    # Move: press on it, drag in several steps, release → ONE step.
    _press(iv, 100, 100)
    for x in (120, 140, 160, 180):
        _move(iv, x, 150)
    _release(iv, 180, 150)
    moved = iv.marks["cross"][0]
    check(moved != first and len(iv._mark_undo) == 2
          and iv._mark_undo[-1][0] == "move", "drag → one 'move' step")
    # Delete (the moved cross is selected; the view needs the keyboard for Delete
    # in the real program, the key event is sent to it straight).
    iv._sel = ("cross", 0)
    key(iv, Qt.Key.Key_Delete)
    check(not iv.marks["cross"] and iv._mark_undo[-1][0] == "delete",
          "Delete → 'delete' step")
    # Undo, undo, undo — via Ctrl+Z on the picture.
    edits.clear()
    key(iv, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    check(iv.marks["cross"] == [moved], "Ctrl+Z → the deleted cross is back")
    check(edits == ["cross"], "the other cameras are told (overlay_edited)")
    key(iv, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    check(iv.marks["cross"] == [first], "Ctrl+Z → back where it was before the drag")
    key(iv, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    check(iv.marks["cross"] == [], "Ctrl+Z → the added cross is gone")
    check(iv.undo_mark_edit() is None, "nothing left to undo")
    # A click that changes nothing leaves no step: a press on an existing cross
    # without moving only picks it up.
    _press(iv, 100, 100); _release(iv, 100, 100)
    n_steps = len(iv._mark_undo)
    _press(iv, 100, 100); _release(iv, 100, 100)
    check(len(iv._mark_undo) == n_steps and len(iv.marks["cross"]) == 1,
          "pick-up click without a change → no step")
    # Bound: 60 edits keep the last 50.
    for i in range(60):
        x = 20 + (i % 30) * 12
        y = 30 + (i // 30) * 100
        _press(iv, x, y, ctrl=True); _release(iv, x, y)   # Ctrl = always a new one
    check(len(iv._mark_undo) == m.MARK_UNDO_MAX == 50, f"bounded to 50 ({len(iv._mark_undo)})")
    n_cross = len(iv.marks["cross"])
    for _ in range(50):
        iv.undo_mark_edit()
    check(len(iv.marks["cross"]) == n_cross - 50, "50 undos take back the last 50 adds")
    iv.deleteLater()


def test_settings(m, root: Path):
    print("Remembered settings")
    state = root / "slider_ui_state.json"
    if state.exists():
        state.unlink()          # this test's own file from an earlier run
    m.Viewer._UI_STATE_PATH = state
    m.Viewer._UI_STATE_SHARED = None
    v1 = m.Viewer()
    try:
        v1._diag_timer.stop()
    except Exception:
        pass
    check(v1.speed_cb.currentData() == 1.0 and v1._cam_label_size_sb.value() == 20,
          "first start: defaults (1 %/s, 20 px)")
    check(v1._picker_preselect() == [], "first start: no cameras preselected")
    v1.speed_cb.setCurrentIndex(v1.speed_cb.findData(0.25))
    v1._cam_label_size_sb.setValue(14)
    v1._remember_last_cameras(["CAM_A", "CAM_B"])
    import json
    disk = json.loads(state.read_text(encoding="utf-8"))
    check(disk.get("play_speed") == 0.25 and disk.get("cam_label_px") == 14
          and disk.get("last_cameras") == ["CAM_A", "CAM_B"],
          f"written to the state file ({ {k: disk.get(k) for k in ('play_speed', 'cam_label_px', 'last_cameras')} })")
    check(not state.with_suffix(".json.tmp").exists(), "no temp file left behind")
    v1.deleteLater()
    # "Restart": forget the in-memory copy, build a new Viewer.
    m.Viewer._UI_STATE_SHARED = None
    v2 = m.Viewer()
    try:
        v2._diag_timer.stop()
    except Exception:
        pass
    check(v2.speed_cb.currentData() == 0.25, f"play speed back ({v2.speed_cb.currentData()})")
    check(v2._cam_label_size_sb.value() == 14, "label size back")
    check(v2.img_view.cam_label_font_px == 14, "label size applied to the picture")
    check(v2._picker_preselect() == ["CAM_A", "CAM_B"], "last camera set preselected")
    v2.last_pick_cam_names = ["CAM_C"]
    check(v2._picker_preselect() == ["CAM_C"], "a tab's own set wins")
    # A broken value falls back to the default.
    m.Viewer._UI_STATE_SHARED = {"play_speed": "fast", "cam_label_px": "huge"}
    v3 = m.Viewer()
    try:
        v3._diag_timer.stop()
    except Exception:
        pass
    check(v3.speed_cb.currentData() == 1.0 and v3._cam_label_size_sb.value() == 20,
          "broken values → defaults")
    v2.deleteLater(); v3.deleteLater()


def test_window_state(root: Path):
    import importlib.util
    from PySide6.QtWidgets import QMainWindow
    print("Main window place and size")
    spec = importlib.util.spec_from_file_location("it_main", str(B.HERE / "main.py"))
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    p = root / "main_window.json"
    if p.exists():
        p.unlink()              # this test's own file from an earlier run
    w = QMainWindow()
    check(mm.show_main_window(w, p, show=False) == "maximized", "no file → maximized")
    # Small enough for the offscreen platform's 800x600 screen (restoreGeometry
    # clamps a window to the screen it lands on).
    w.setGeometry(50, 60, 600, 400)
    check(mm.save_window_state(w, p), "state written")
    w2 = QMainWindow()
    mode = mm.show_main_window(w2, p, show=False)
    check(mode == "normal", f"not maximized at exit → normal ({mode})")
    check((w2.width(), w2.height()) == (600, 400),
          f"size back ({w2.width()}x{w2.height()})")
    import json
    d = json.loads(p.read_text(encoding="utf-8"))
    d["maximized"] = True
    p.write_text(json.dumps(d), encoding="utf-8")
    check(mm.show_main_window(QMainWindow(), p, show=False) == "maximized",
          "maximized at exit → maximized")
    p.write_text("{broken", encoding="utf-8")
    check(mm.show_main_window(QMainWindow(), p, show=False) == "maximized",
          "broken file → maximized")
    check(mm.WINDOW_STATE_PATH.name == "main_window.json", "default file name")


def main():
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    root = Path(tempfile.gettempdir()) / "image_tools_test_slider_keys"
    root.mkdir(parents=True, exist_ok=True)

    test_settings(m, root)        # sets the state path to the temp folder first
    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v._ts_windows = None
    v._clear_pending_landing()
    test_keys(m, v, root)
    test_undo(m)
    test_window_state(root)

    B.wait_for(lambda: False, 0.3)
    print("\nPASS" if not FAILS else f"\nFAILED: {len(FAILS)}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
