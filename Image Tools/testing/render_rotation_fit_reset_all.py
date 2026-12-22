"""Render check: the Image display section with the "Whole image" box and the Reset all
button, and a wide test frame turned 90° / 45° with Whole image off and on.

One window, shown once without taking the keyboard focus, grabbed and closed.

  python testing/render_rotation_fit_reset_all.py [out.png]
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"     # offscreen has no fonts — it lies
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bench_common as B

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else \
    Path(tempfile.gettempdir()) / "slider_rotation_fit_render.png"


def main():
    import importlib.util
    import numpy as np
    m = B.load_slider()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QLabel, QWidget
    app = QApplication.instance() or QApplication([])
    spec = importlib.util.spec_from_file_location("it_main", str(B.HERE / "main.py"))
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    mm.install_app_look(app)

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
    body.setVisible(True)
    v.cb_rot_fit.blockSignals(True)
    v.cb_rot_fit.setChecked(True)
    v.cb_rot_fit.blockSignals(False)
    row.addWidget(body, 0, Qt.AlignmentFlag.AlignTop)

    h, w = 300, 480
    yy, xx = np.mgrid[0:h, 0:w]
    arr = ((xx / w) * 200).astype(np.uint8)
    arr[h // 2 - 4:h // 2 + 4, :] = 255
    arr[:, w // 2 - 4:w // 2 + 4] = 255
    arr[:6, :] = arr[-6:, :] = 255
    arr[:, :6] = arr[:, -6:] = 255
    rgb = np.dstack([arr, arr // 2, 255 - arr]).copy()
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()

    grid_w = QWidget()
    grid = QGridLayout(grid_w)
    for c, (deg, fit) in enumerate(((90, False), (90, True), (45, False), (45, True))):
        lab = QLabel(f"{deg}°  Whole image {'on' if fit else 'off'}")
        lab.setStyleSheet("color: #111;")
        grid.addWidget(lab, (c // 2) * 2, c % 2)
        iv = m.ImageView()
        iv.setFixedSize(340, 230)
        iv.set_pixmap(QPixmap.fromImage(img))
        iv.set_rotation(deg, fit)
        grid.addWidget(iv, (c // 2) * 2 + 1, c % 2)
    row.addWidget(grid_w, 0, Qt.AlignmentFlag.AlignTop)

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
