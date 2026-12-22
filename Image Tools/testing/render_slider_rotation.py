"""Render check of the Image Slider's Rot row and a tile turned by 45°.

One window, shown once without taking the keyboard focus, grabbed and closed:

  - the Display section as in the program's left column (Bri / Con / Gam / Rot
    rows), with Rot at 45°;
  - an ImageView showing a test frame at 45° — the frame stays, the corners of
    the picture are cut off.

  python testing/render_slider_rotation.py [out.png]
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"     # offscreen has no fonts — it lies
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else \
    Path(tempfile.gettempdir()) / "slider_rotation_render.png"


def main():
    import importlib.util
    import numpy as np
    m = B.load_slider()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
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

    body = v.rotation_slider.parentWidget()
    body.setParent(host)
    body.setFixedWidth(275)
    body.setVisible(True)            # the section may come up folded
    v.rotation_slider.blockSignals(True)
    v.rotation_slider.setValue(45)
    v.rotation_slider.blockSignals(False)
    v.rotation_sb.blockSignals(True)
    v.rotation_sb.setValue(45)
    v.rotation_sb.blockSignals(False)
    row.addWidget(body, 0, Qt.AlignmentFlag.AlignTop)

    # A test frame: gradient + a bright cross, 400 x 300.
    h, w = 300, 400
    yy, xx = np.mgrid[0:h, 0:w]
    arr = ((xx / w) * 200).astype(np.uint8)
    arr[h // 2 - 4:h // 2 + 4, :] = 255
    arr[:, w // 2 - 4:w // 2 + 4] = 255
    rgb = np.dstack([arr, arr // 2, 255 - arr]).copy()
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    iv = m.ImageView()
    iv.setFixedSize(420, 320)
    iv.set_pixmap(QPixmap.fromImage(img))
    iv.set_rotation(45)
    row.addWidget(iv, 0, Qt.AlignmentFlag.AlignTop)

    host.adjustSize()
    host.move(40, 40)
    host.show()
    for _ in range(15):
        app.processEvents()
    host.grab().save(str(OUT))
    print(f"saved {OUT}  ({host.width()}x{host.height()})")
    host.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    sys.exit(main())
