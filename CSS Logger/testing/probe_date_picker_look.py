"""
Renders the "Select day(s)" dialog (DatePickerDialog) with real fonts and
nothing on screen, into date_picker.png — to check the house calendar style
(Monday first, red weekends, grey header band, white day cells).

Run:  python testing/probe_date_picker_look.py [output folder]
"""
import os
import pathlib
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"

_HERE = pathlib.Path(__file__).resolve().parent.parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import main as app_main                                     # noqa: E402
from PySide6.QtCore import QDate                            # noqa: E402
from PySide6.QtWidgets import QApplication                   # noqa: E402

_app = QApplication.instance() or QApplication([])
app_main.install_app_look(_app)          # the program's own look, or the picture lies
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir())

dlg = app_main.DatePickerDialog(None, QDate.currentDate())
dlg.show()
_app.processEvents()
dlg.grab().save(str(out / "date_picker.png"))
print("written to", out / "date_picker.png")
