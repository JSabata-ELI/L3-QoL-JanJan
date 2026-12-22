"""Reopening Time window on a fixed past period shows that period (Absolute
tabs, same days and times); in Live mode it still opens on Relative."""
import os
import sys
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import main as css  # noqa: E402

f = datetime(2026, 7, 31, 14, 55, 0)
t = datetime(2026, 7, 31, 18, 55, 0)

d = css.TimeWindowDialog(None, f, t, follows_now=False)
for which, dt in (("from", f), ("to", t)):
    sd = d._sides[which]
    assert sd["tabs"].currentIndex() == 0, which
    cal = sd["cal"]
    assert cal.selectedDate().toPython() == dt.date(), (which, cal.selectedDate())
    assert (cal.yearShown(), cal.monthShown()) == (dt.year, dt.month), which
    assert d._compute(which) == dt, (which, d._compute(which))
assert d._lbl_start_status.text() == "2026-07-31 14:55:00"
assert d._lbl_end_status.text() == "2026-07-31 18:55:00"
assert not d.ends_at_now()
d._on_ok()
assert (d._result_from, d._result_to) == (f, t)

d2 = css.TimeWindowDialog(None, f, t, follows_now=True)
assert d2._sides["from"]["tabs"].currentIndex() == 1
assert d2.ends_at_now()

print("OK")
