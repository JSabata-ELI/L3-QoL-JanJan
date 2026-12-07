"""PV Search opens where it was left (02.11.2026).

The window is built afresh every time it opens and used to open empty: a search
set to "compressed SBW4 >= 15 J", cancelled half way, came back with no condition
while the tab's PV Search button still shone green. Now the window hands back a
snapshot on close (Search or Cancel) and the next opening restores it.

Offscreen, no share and no archiver.

    python testing/test_pv_search_remembers.py
"""
import sys
from datetime import timedelta

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder
from test_condition_window_and_day_list import DAY1, CAM, make_dialog

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def reopen(m, state, days):
    from PySide6.QtCore import QDate
    return m.PVRegionSearchDialog([CAM], [QDate(d.year, d.month, d.day) for d in days],
                                  last_state=state)


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    app = QApplication.instance() or QApplication(sys.argv)

    print("\n=== condition, PVs, primary and picks come back ===")
    dlg = make_dialog(m)
    lst = dlg._pv_list
    # Tick a second PV, set its row to >= 15 and switch the condition on.
    second = next(lst.item(i) for i in range(lst.count())
                  if lst.item(i).checkState() != Qt.CheckState.Checked
                  and not m._is_derived_key(lst.item(i).data(Qt.ItemDataRole.UserRole)))
    second.setCheckState(Qt.CheckState.Checked)
    dlg._refresh_primary_combo()
    ch2 = second.data(Qt.ItemDataRole.UserRole)
    row = dlg._cond_rows[ch2]
    row["box"].setChecked(True)
    row["v1"].setValue(15.0)
    t0 = m.cpva.day_bounds_ns(DAY1.strftime("%Y-%m-%d"))[0]
    dlg._on_span(dlg._ns_to_x(t0 + 8 * 3600 * 10**9, DAY1),
                 dlg._ns_to_x(t0 + 9 * 3600 * 10**9, DAY1))
    dlg._moments.append(t0 + 10 * 3600 * 10**9)
    dlg._moment_no[dlg._moments[-1]] = dlg._next_pick_no()
    before = dlg.get_config()
    state = dlg.snapshot()
    dlg.deleteLater()

    dlg2 = reopen(m, state, [DAY1])
    after = dlg2.get_config()
    check("the condition is on again", after["condition"] is not None)
    rows = (after["condition"] or {}).get("rows") or []
    check("the same condition row, >= 15",
          [(r["channel"], r["op"], r["value"]) for r in rows]
          == [(r["channel"], r["op"], r["value"]) for r in before["condition"]["rows"]],
          repr(rows))
    checked = [c for _l, c in dlg2._checked_channels()]
    check("the ticked PVs come back", ch2 in checked, repr(checked))
    check("the region comes back", len(dlg2._regions) == 1)
    check("the moment comes back with its number",
          dlg2._moments == state["moments"]
          and dlg2._moment_no == state["moment_no"])
    check("the primary PV comes back",
          dlg2._primary_cb.currentData() == state["primary"])

    print("\n=== a removed PV stays removed ===")
    victim = next(lst2 for lst2 in (dlg2._pv_list.item(i)
                                    for i in range(dlg2._pv_list.count()))
                  if lst2.checkState() != Qt.CheckState.Checked
                  and not m._is_derived_key(lst2.data(Qt.ItemDataRole.UserRole)))
    vch = victim.data(Qt.ItemDataRole.UserRole)
    dlg2._pv_list.takeItem(dlg2._pv_list.row(victim))
    state2 = dlg2.snapshot()
    dlg2.deleteLater()
    dlg3 = reopen(m, state2, [DAY1])
    chans = [dlg3._pv_list.item(i).data(Qt.ItemDataRole.UserRole)
             for i in range(dlg3._pv_list.count())]
    check("the removed PV is not seeded back", vch not in chans)
    dlg3.deleteLater()

    print("\n=== other days in the Time window: picks off those days are left out ===")
    other = DAY1 + timedelta(days=5)
    dlg4 = reopen(m, state, [other])
    check("the Time window's days win", dlg4._days == [other], repr(dlg4._days))
    check("no region or moment from 01.09. on a 06.09. window",
          not dlg4._regions and not dlg4._moments)
    check("the condition still comes back", dlg4.get_config()["condition"] is not None)
    check("the status line says picks were left out", "left out" in dlg4._status_note)
    dlg4.deleteLater()
    app.processEvents()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S):")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
