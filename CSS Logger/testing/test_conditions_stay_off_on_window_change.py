"""Conditions switched off stay off when the time window changes.

Reported: after a change of the window in the Start/End dialog (Relative,
20 min → 30 min) a condition row switched off in the Conditions window and
the sidebar's "Apply conditions" were on again.

  * one row on, one row off, "Apply conditions" off;
  * the window changed through the Start/End dialog's result path — Relative
    20 min, then 30 min, ending now — standing still and in Live;
  * the reload runs (archiver mocked);
  * the Conditions window is opened again (built, not shown);
  * the tab's state is saved and a tab is built from it (a restart).

After every step: the off row is still off, "Apply conditions" is unticked
and nothing filters.

Headless, network mocked:

    python testing/test_conditions_stay_off_on_window_change.py
"""
import gc
import os
import sys
import threading
import time
from datetime import datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox    # noqa: E402

import cpva_core                                 # noqa: E402
import main as css                               # noqa: E402

_app = QApplication.instance() or QApplication([])
FAILURES: "list[str]" = []
PVS = ["L3-TEST-A:Energy", "L3-TEST-B:Energy"]


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def _pump(seconds=0.0, cond=None):
    deadline = time.time() + seconds
    while True:
        _app.processEvents()
        if cond is not None and cond():
            return True
        if time.time() >= deadline:
            return cond() if cond is not None else True
        time.sleep(0.01)


def _fake(channel, start_ns, end_ns, *a, **k):
    span = max(int(end_ns) - int(start_ns), 1)
    return [{"time": int(start_ns) + span * i // 40, "value": 100.0 + i,
             "metaData": {"units": "J"}} for i in range(40)]


class _FakeTimeDialog:
    """Stands in for TimeWindowDialog: "OK" on a Relative span ending now."""
    minutes = 20

    def __init__(self, parent, dt_from, dt_to, follows_now=True):
        now = datetime.now()
        self._result_from = now - timedelta(minutes=self.minutes)
        self._result_to = now

    def exec(self):
        return QDialog.DialogCode.Accepted

    def ends_at_now(self):
        return True

    def wants_live(self):
        return False


ROWS = [{"pv": PVS[0], "enabled": True, "kind": "between", "a": 110.0, "b": 1e9},
        {"pv": PVS[1], "enabled": False, "kind": "between", "a": 120.0, "b": 1e9}]


def _state_ok(w, where: str):
    view = w._conditions_view()
    by_pv = {c["pv"]: c["enabled"] for c in view}
    check(f"{where}: both rows kept", len(view) == 2, str(view))
    check(f"{where}: the switched-off row stays off",
          by_pv.get(PVS[1]) is False, str(by_pv))
    check(f"{where}: the switched-on row stays on", by_pv.get(PVS[0]) is True, str(by_pv))
    check(f"{where}: 'Apply conditions' stays unticked",
          not w._chk_cond_on.isChecked() and not w._conditions_on)
    check(f"{where}: nothing filters", w._conditions == [], str(w._conditions))
    dlg = css._ConditionsDialog(w._conditions_view(), [(p, p) for p in PVS], w,
                                on_change=w._set_conditions,
                                count_fn=w._condition_count)
    ticks = {r["pv"].currentData(): r["enabled"].isChecked() for r in dlg.editor._rows}
    _pump(0.5)                          # let a stray "changed" fire, if any
    check(f"{where}: the Conditions window shows the off row off",
          ticks.get(PVS[1]) is False, str(ticks))
    dlg.deleteLater()
    check(f"{where}: opening the Conditions window changed nothing",
          not w._chk_cond_on.isChecked() and w._conditions == []
          and {c['pv']: c['enabled'] for c in w._conditions_view()} == by_pv)


def main() -> int:
    print("test_conditions_stay_off_on_window_change")
    for mod in (cpva_core, css):
        for fn in ("cpva_fetch_samples", "cpva_fetch_samples_chunked"):
            if hasattr(mod, fn):
                setattr(mod, fn, _fake)
    css.CSSLoggerWidget._maybe_autostart_live = lambda self: None
    for fn in ("save_config", "save_presets", "save_condition_presets",
               "save_custom_pvs"):
        setattr(css, fn, lambda *a, **k: None)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    css.TimeWindowDialog = _FakeTimeDialog

    w = css.CSSLoggerWidget()
    w.resize(1400, 900)
    w._pv_list.clear()
    for pv in PVS:
        w._pv_list.addItem(pv)
    w._update_pv_count()
    w._master_multiple_edit.setText("")
    w._custom_pvs = []
    w._chk_cond_on.setChecked(True)
    w._set_conditions(ROWS)
    w._chk_cond_on.setChecked(False)
    w._on_load_clicked()
    _pump(15.0, lambda: not w._load_in_flight)
    _state_ok(w, "loaded")

    for minutes in (20, 30):
        _FakeTimeDialog.minutes = minutes
        w._open_time_window_dialog()
        _pump(15.0, lambda: not w._load_in_flight)
        _pump(0.5)
        _state_ok(w, f"standing still, {minutes} min")

    w._toggle_live_mode()
    _pump(3.0)
    for minutes in (20, 30):
        _FakeTimeDialog.minutes = minutes
        w._open_time_window_dialog()
        _pump(4.0)
        _state_ok(w, f"live, {minutes} min")
    w._stop_live("test")
    _pump(0.5)

    st = w.export_tab_state()
    w2 = css.CSSLoggerWidget(tab_state=st)
    _pump(0.5)
    _state_ok(w2, "restored tab")

    for x in (w, w2):
        x._stop_live("test")
        x.close()
        x.deleteLater()
    _app.processEvents()
    deadline = time.time() + 5
    while threading.active_count() > 1 and time.time() < deadline:
        _app.processEvents()
        time.sleep(0.02)
    gc.collect()

    if FAILURES:
        print("\nFAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("\nall passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
