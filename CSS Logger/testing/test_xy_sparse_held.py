"""The XY plot holds a rarely-changing channel (a motor, a setting) between
its writes instead of dropping every shot it did not write in.

Reported 27.11.2026: XY plot of PCC1 X position (a motor, archived only when it
moves) vs PCC1 Eff drew 4 points of 66 shots, with no Conditions on — the 4
shots in which the motor happened to move.

Two energies stay strict: a shot one of them missed gives no point.

No network, no archiver — the samples are made up here.

    python testing/test_xy_sparse_held.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "minimal:enable_fonts")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication      # noqa: E402

import main as css                              # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


PV_E1 = "TEST:ENERGY1"     # writes every shot
PV_E2 = "TEST:ENERGY2"     # writes every shot except shot 10
PV_MOT = "TEST:MOTOR"      # writes only when it moves
T0 = 1_700_000_000_000_000_000
STEP = 300_000_000         # 3.3 Hz
N = 66
MOVES = (20, 45)           # the motor moves between shots before these


def _samples():
    e1 = [(T0 + i * STEP, 1.0 + i, "") for i in range(N)]
    e2 = [(T0 + i * STEP + 3_000_000, 2.0 + i, "") for i in range(N) if i != 10]
    mot = [(T0 + k * STEP - STEP // 2, 100.0 + 10 * j, "")
           for j, k in enumerate(MOVES, start=1)]
    return {PV_E1: e1, PV_E2: e2, PV_MOT: mot}


def _motor_at(i):
    """Position the motor held during shot i (100 before the window)."""
    pos = 100.0
    for j, k in enumerate(MOVES, start=1):
        if i >= k:
            pos = 100.0 + 10 * j
    return pos


def _widget(sbp, pre):
    w = css.CSSLoggerWidget()
    w._samples_by_pv = sbp
    w._base_pv_order = list(sbp)
    w._pv_order = list(sbp)
    w._pre_window_vals = pre
    w._table_rows_unfiltered = css.CSSLoggerWidget._build_table_rows(
        w, sbp, list(sbp))
    w._table_rows = w._apply_conditions_to_rows(w._table_rows_unfiltered)
    labels = {"PCC1 X position": PV_MOT, "Energy 1": PV_E1, "Energy 2": PV_E2}
    w._xy_choice_map = labels
    for combo, label in ((w._xy_x_combo, "PCC1 X position"),
                         (w._xy_y_combo, "Energy 1")):
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(list(labels))
        combo.setCurrentText(label)
        combo.blockSignals(False)
    return w


def main():
    app = QApplication.instance() or QApplication([])   # noqa: F841
    sbp = _samples()
    pre = {PV_MOT: (T0 - 3_600_000_000_000, 100.0)}
    w = _widget(sbp, pre)

    xs, ys, n_shots = w._xy_pairs(PV_MOT, PV_E1)
    check("every shot gives a point with a motor on X",
          len(xs) == N and n_shots == N, f"{len(xs)} points of {n_shots} shots")
    want = [(_motor_at(i), 1.0 + i) for i in range(N)]
    check("the motor value is the one it held in that shot",
          list(zip(xs, ys)) == want,
          f"first wrong: {next((p for p in zip(zip(xs, ys), want) if p[0] != p[1]), None)}")
    check("the motor is named as held", w._xy_held == [PV_MOT], f"{w._xy_held}")

    # Without the value from before the window, shots before the first move
    # have no motor position — those (and only those) are dropped.
    w._pre_window_vals = {}
    xs, ys, _ = w._xy_pairs(PV_MOT, PV_E1)
    check("no position before its first write → those shots dropped",
          len(xs) == N - MOVES[0], f"{len(xs)}")
    w._pre_window_vals = pre

    # Two energies stay strict.
    xs, ys, _ = w._xy_pairs(PV_E1, PV_E2)
    check("two per-shot channels: the missed shot gives no point",
          len(xs) == N - 1 and 11.0 not in xs, f"{len(xs)}")
    check("and nothing is held", w._xy_held == [], f"{w._xy_held}")

    # The caption says the motor is held.
    w._load_thinned = False
    w._live_mode = False
    w._plot_xy()
    info = w._lbl_xy_info.text()
    check("caption counts every shot", f"{N} points plotted" in info, repr(info))
    check("caption names the held channel",
          "PCC1 X position changes rarely" in info, repr(info))
    check("caption in normal grey ink", "#777" in w._lbl_xy_info.styleSheet())

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
