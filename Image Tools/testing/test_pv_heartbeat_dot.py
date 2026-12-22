"""PV heartbeat dots on the picture's PV panel (agreed with the user 17.12.2026).

Every row of the panel always has a dot, LEFT of the PV name:
  * blinking green - the PV can be read (also while a new value is on its way);
  * red            - it cannot be read (error, or no answer for PV_LOAD_FAIL_S);
  * grey / orange  - unchanged: nothing archived near this frame / earlier shot.

Checks, offscreen, no window takes focus:
  * the dot comes before the name on every row, also on the shot counter row;
  * the green dot alternates between two greens, never disappears;
  * the blink does not change the panel's size;
  * Viewer._pv_dot_state maps the value states, and a load turns red after
    PV_LOAD_FAIL_S.

    python testing/test_pv_heartbeat_dot.py
"""
import sys
import time

import bench_common as B

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def main() -> int:
    m = B.load_slider()
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])

    print("\n[1] panel: dot first, always there, blinking green")
    host = QWidget()
    host.resize(600, 400)
    ov = m._PvOverlayPanel(host)
    rows = [("PTM1", "-1.688 J"), ("GDD", "25000 fs2"), ("SBW4", ""), ("Shot counter", "0")]
    host.show()
    app.processEvents()
    ov.update_values(rows, states={"GDD": m.PV_STATE_HELD, "SBW4": m.PV_STATE_FAIL})
    app.processEvents()
    lines = ov._content.text().split("<br>")
    check("one line per row", len(lines) == len(rows), str(len(lines)))
    check("every line starts with the dot image",
          all(ln.startswith("<img ") for ln in lines))
    check("the name follows the dot", all(n in ln.split("&nbsp;", 1)[1]
                                          for (n, _), ln in zip(rows, lines)))
    cols = list(ov._row_dot_cols)
    check("readable rows are green", cols[0] == m.PV_DOT_COLORS[m.PV_STATE_OK]
          and cols[3] == m.PV_DOT_COLORS[m.PV_STATE_OK], str(cols))
    check("held row is orange", cols[1] == m.PV_DOT_COLORS[m.PV_STATE_HELD])
    check("unreadable row is red", cols[2] == m.PV_DOT_COLORS[m.PV_STATE_FAIL])
    check("the heartbeat timer runs", ov._beat_timer.isActive())
    size0 = (ov.width(), ov.height())
    ov._on_beat()
    app.processEvents()
    cols2 = list(ov._row_dot_cols)
    check("green swaps to the dim green", cols2[0] == m.PV_DOT_OK_DIM, str(cols2))
    check("other colours stay", cols2[1:3] == cols[1:3])
    check("blink keeps the panel size", (ov.width(), ov.height()) == size0,
          f"{ov.width()}x{ov.height()} vs {size0}")
    ov._on_beat()
    check("and back to bright green",
          ov._row_dot_cols[0] == m.PV_DOT_COLORS[m.PV_STATE_OK])
    ov.update_values(rows[:3], states={n: m.PV_STATE_FAIL for n, _ in rows})
    app.processEvents()
    check("no green row -> the timer stops", not ov._beat_timer.isActive())
    ov.setVisible(False)
    check("hidden -> the timer stops", not ov._beat_timer.isActive())
    host.hide()

    print("\n[2] Viewer._pv_dot_state")
    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    states = {"": m.PV_STATE_OK, m.PV_STATE_HELD: m.PV_STATE_HELD}
    fake = {"st": ""}
    v._pv_state = lambda name, pending=None: fake["st"]
    v._pv_live_feed_on = lambda: False
    for st, want in states.items():
        fake["st"] = st
        got = v._pv_dot_state("PTM1")
        check(f"{st or 'own'} -> {want}", got == want, repr(got))
    fake["st"] = m.PV_STATE_LOADING
    check("loading -> green at first", v._pv_dot_state("PTM1") == m.PV_STATE_OK)
    v._pv_loading_since["PTM1"] = time.monotonic() - m.PV_LOAD_FAIL_S - 1
    check("loading too long -> red", v._pv_dot_state("PTM1") == m.PV_STATE_FAIL)
    fake["st"] = ""
    v._pv_dot_state("PTM1")
    fake["st"] = m.PV_STATE_LOADING
    check("a new wait starts afresh (green)",
          v._pv_dot_state("PTM1") == m.PV_STATE_OK)
    fake["st"] = m.PV_STATE_NONE
    v._pv_values["PTM1"] = m.cpva.PV_TEXT_ERROR
    check("archiver error -> red", v._pv_dot_state("PTM1") == m.PV_STATE_FAIL)
    v._pv_values["PTM1"] = "—"
    check("nothing near this frame -> grey",
          v._pv_dot_state("PTM1") == m.PV_STATE_NONE)
    v._pv_live_feed_on = lambda: True
    check("live feed silent -> red", v._pv_dot_state("PTM1") == m.PV_STATE_FAIL)

    print("\nALL PASS" if not FAILURES else f"\n{len(FAILURES)} FAILURE(S)")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
