"""Render check of the Image Slider's new controls, with the program's own look.

One window, shown once without taking the keyboard focus, grabbed to
testing/slider_new_controls.png and closed:

  - the INFO panel's scan box during a save: the red "Incomplete — share error"
    mark, the progress bar and the "■ Stop saving" button (the real widgets of a
    Viewer, lifted out of it);
  - the Save range progress box with its Stop button, live and after a click
    ("Stopping…", disabled);
  - the "Loading PV values" box with its Cancel button.

  python testing/render_slider_new_controls.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"     # offscreen has no fonts — it lies
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B

OUT = Path(__file__).resolve().parent / "slider_new_controls.png"


def main():
    import importlib.util
    m = B.load_slider()
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget, QLabel
    app = QApplication.instance() or QApplication([])
    spec = importlib.util.spec_from_file_location("it_main", str(B.HERE / "main.py"))
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    mm.install_app_look(app)

    # Never write the user's remembered settings from a render.
    m.Viewer._UI_STATE_PATH = Path(tempfile.gettempdir()) / "render_slider_ui_state.json"
    m.Viewer._UI_STATE_SHARED = {}
    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass

    host = QWidget()
    host.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    host.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus
                        | Qt.WindowType.FramelessWindowHint)
    host.setStyleSheet("background: #f3f3f3;")
    row = QHBoxLayout(host)
    row.setContentsMargins(12, 12, 12, 12)
    row.setSpacing(16)

    # INFO panel scan box, 275 px wide as in the program's left column.
    col = QWidget(); col.setFixedWidth(275)
    cl = QVBoxLayout(col); cl.setContentsMargins(0, 0, 0, 0)
    cl.addWidget(QLabel("INFO panel during a save:"))
    box = v._info_scan_box
    box.setParent(col)
    cl.addWidget(box)
    cl.addStretch(1)
    v._show_copy_progress(8, "Saving range…")
    v.prog.setValue(3)
    v._show_scan_error_mark(
        (1, r"\\share\BENCHCAM1\2026-12-08\14: OSError: network name no longer available"))
    row.addWidget(col)

    dlg = v._build_save_progress_dialog(8)
    dlg._pb.setValue(3); dlg._lbl.setText("Saving… 3 / 8")
    dlg.setWindowFlags(Qt.WindowType.Widget)
    row.addWidget(dlg)

    dlg2 = v._build_save_progress_dialog(8)
    dlg2._pb.setValue(5)
    dlg2._lbl.setText("Stopping — finishing the image being written…")
    dlg2._btn_stop.setEnabled(False); dlg2._btn_stop.setText("Stopping…")
    dlg2.setWindowFlags(Qt.WindowType.Widget)
    row.addWidget(dlg2)

    pvd = v._make_pv_wait_dialog()
    pvd.setWindowFlags(Qt.WindowType.Widget)
    pvd.setMinimumWidth(260)
    row.addWidget(pvd)

    host.adjustSize()
    host.move(40, 40)
    host.show()
    for _ in range(10):
        app.processEvents()
    host.grab().save(str(OUT))
    print(f"saved {OUT}  ({host.width()}x{host.height()})")
    host.close()
    pvd.cancel()
    app.processEvents()
    return 0


if __name__ == "__main__":
    sys.exit(main())
