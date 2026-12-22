"""Laser settings — the DM settings line on the Overview, held to the power.

    python testing/test_dm_overview.py

The rule (`ls_core.dm_judge`, 12.11.2026): the shutters say High or Low power
(`ls_core.beam_state`); the set-up ticked for it is a green tick while
shooting and an orange one while idle or waiting, and anything else is a red
cross in every state. Built on the real window offscreen, with the engine's
readings and its last DM view put in by hand — the clock is never started, so
nothing leaves this PC.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import ls_core as C                                             # noqa: E402
import ls_dm as D                                               # noqa: E402

FAILED = []
SBW4 = C.FIRING_CHANNELS[0]


def check(what, got, want):
    if got != want:
        FAILED.append(f"{what}: got {got!r}, wanted {want!r}")
        print(f"  FAIL  {what}: got {got!r}, wanted {want!r}")
    else:
        print(f"  ok    {what}")


class Energy:
    """An SBW4 reading as the engine hands it over. `before` is the samples
    ahead of the newest one, as (stamp, J)."""

    def __init__(self, value, stamp, before=()):
        self.value = value
        self.error = None
        self.newest_ns = stamp
        self.recent_ns = tuple(t for t, _v in before) + (stamp,)
        self.recent_v = tuple(v for _t, v in before) + (value,)


def stream(value, last_s, n, gap_s=0.8):
    """An SBW4 reading ending in `n` samples of `value` J, `gap_s` apart,
    the newest at `last_s` (seconds; stamps in ns)."""
    stamps = [int((last_s - gap_s * (n - 1 - i)) * 1e9) for i in range(n)]
    return Energy(value, stamps[-1], [(t, value) for t in stamps[:-1]])


def test_the_rule():
    print("the words and the SAST1 command")
    low, high = D.TAG_LOW, D.TAG_HIGH
    check("ls_core and ls_dm use the same words",
          (C.DM_TAG_HIGH, C.DM_TAG_LOW), (high, low))
    reading = Energy(1.0, 1)
    check("1 is open", C.shutter_open({C.SAST1_CHANNEL: reading},
                                      {C.SAST1_CHANNEL: 100.0}, 101.0),
          True)
    reading.value = 0.0
    check("0 is closed", C.shutter_open({C.SAST1_CHANNEL: reading},
                                        {C.SAST1_CHANNEL: 100.0}, 101.0),
          False)
    check("not read for a minute: not known",
          C.shutter_open({C.SAST1_CHANNEL: reading},
                         {C.SAST1_CHANNEL: 100.0}, 200.0), None)
    check("never read: not known", C.shutter_open({}, {}, 101.0), None)


def test_the_overview():
    from PySide6.QtWidgets import QApplication

    import ls_engine
    tmp = tempfile.TemporaryDirectory()
    C.config_path = lambda: Path(tmp.name) / "laser_settings.json"
    ls_engine.PollEngine.start = lambda self: None
    # No search of the valves' archive for the last experimental hall
    # (12.11.2026): offline, and its answer would land in `last_shot`.
    ls_engine.PollEngine.ask_exp_hall = lambda self, channels: None
    app =QApplication.instance() or QApplication(sys.argv)
    import ls_ui as U
    U.install_app_look(app)
    from test_dm_grid import read, screen
    import main as program

    win = program.LaserSettingsWindow()
    ov = win._overview
    engine = win._engine

    print("DM settings is on the list, unticked: not on the Overview")
    dm_row = next(r for r in win.rows() if C.is_dm_row(r))
    check("unticked", C.is_shown(dm_row), False)
    check("no row on the Overview", len(ov._row_widgets), 0)

    print("ticked: one row, reading the mirror")
    dm_row["show"] = True
    win.rows_changed()
    check("one row", len(ov._row_widgets), 1)
    check("the shutters and MSS ready are read",
          all(pv in win.channels() for pv in C.BEAM_CHANNELS), True)

    now = [1000.0]
    clock = [100.0]
    C_time = ov.__class__.refresh.__globals__["time"]

    class Clock:
        @staticmethod
        def time():
            return now[0]

        @staticmethod
        def monotonic():
            return clock[0]

    ov.__class__.refresh.__globals__["time"] = Clock
    readings = {}
    last_ok = {}
    engine.readings = lambda: readings
    engine.last_ok = lambda: last_ok
    high = read(screen("dm_0727.png")).colours
    low = read(screen("dm_0731.png")).colours
    gates = {h: C.default_gate(h)["open"] for h in C.HALLS}

    def mirror(colours):
        engine._dm = D.DmView({"at": now[0] - 2, "host": "OPR1",
                               "status": D.STATUS_OK,
                               "colours": [list(c) for c in colours]},
                              D.with_references({}), None, None, None, now[0])

    def put(pv, value):
        readings[pv] = Energy(value, 1)
        last_ok[pv] = now[0]

    def machine(sgv501=0, alpha_closed=0, spfe_closed=0, dump=1, l3bt=0,
                sast1=0):
        put(gates["Int"], sgv501)
        for h in C.HALLS[1:]:
            put(gates[h], 0)
        put(C.ALPHA_CLOSED_CHANNEL, alpha_closed)
        put(C.SPFE_CLOSED_CHANNEL, spfe_closed)
        put(C.MSS_READY_DUMP_CHANNEL, dump)
        put(C.MSS_READY_L3BT_CHANNEL, l3bt)
        put(C.SAST1_CHANNEL, sast1)

    def shot(value, stamp):
        readings[C.FIRING_CHANNELS[0]] = Energy(value, stamp)
        last_ok[C.FIRING_CHANNELS[0]] = now[0]

    def row():
        w = ov._row_widgets[0]
        return w.texts()[1].replace(" ", " "), w.state()

    def l3():
        sq = ov._squares["Int"]
        return sq.state(), sq.word()

    def blinking():
        return sorted(h for h, s in ov._squares.items() if s.state() == "fault")

    try:
        print("HP, L3, SBW4 not updated since the start: idle, orange")
        mirror(high)
        machine()
        shot(0.3, 1)                    # there at start-up: not a shot
        ov.refresh()
        check("orange tick", row(), ("High power", C.MARK_IDLE_OK))
        check("L3 idle", l3(), ("idle", "idle"))
        check("nothing blinks", blinking(), [])

        print("SBW4 updates — even with no measurable energy: HP SHOOTING")
        clock[0] += 5
        shot(0.0, 2)
        ov.refresh()
        check("green tick", row(), ("High power", C.STATE_OK))
        check("L3 says HP SHOOTING", l3(), ("shooting", "HP SHOOTING"))

        print("the mirror on Low power while HP is shot: red, L3 blinks")
        mirror(low)
        ov.refresh()
        check("red cross", row(), ("Low power", C.STATE_BAD))
        check("Int blinks", blinking(), ["Int"])

        print("16 s without SBW4: idle — still red, nothing blinks")
        clock[0] += 16
        ov.refresh()
        check("red cross", row(), ("Low power", C.STATE_BAD))
        check("nothing blinks", blinking(), [])

        print("alpha closed, SPFE open, SAST1 open: LP SHOOTING, green")
        machine(alpha_closed=1, sast1=1)
        ov.refresh()
        check("green tick", row(), ("Low power", C.STATE_OK))
        check("L3 says LP SHOOTING", l3(), ("shooting", "LP SHOOTING"))

        print("SAST1 closed: LP idle, orange")
        machine(alpha_closed=1, sast1=0)
        ov.refresh()
        check("orange tick", row(), ("Low power", C.MARK_IDLE_OK))

        print("SGV501 open, no hall valve open: waiting for hall")
        machine(sgv501=1, alpha_closed=1, dump=0, l3bt=1, sast1=1)
        ov.refresh()
        check("L3 is waiting", l3(), ("waiting", "waiting for hall"))
        check("orange tick", row(), ("Low power", C.MARK_IDLE_OK))

        print("MSS not ready: idle")
        machine(alpha_closed=1, dump=0, sast1=1)
        ov.refresh()
        check("orange tick", row(), ("Low power", C.MARK_IDLE_OK))
        check("L3 idle", l3()[0], "idle")

        print("Alarm unticked: a white dash, nothing blinks")
        dm_row["alarm"] = False
        machine(alpha_closed=1, sast1=1)
        mirror(high)
        ov.refresh()
        check("white dash", row(), ("High power", C.MARK_NONE))
        check("nothing blinks", blinking(), [])
        dm_row["alarm"] = True

        print("the mirror not read: Unknown, grey")
        engine._dm = D.DmView({"at": now[0] - 2, "host": "OPR1",
                               "status": D.STATUS_MINIMISED,
                               "colours": None},
                              D.with_references({}), None, None, None, now[0])
        ov.refresh()
        check("Unknown", row(), ("Unknown", C.STATE_UNKNOWN))
        check("nothing blinks", blinking(), [])

        print("the last shot is remembered in the settings")
        check("LP into L3", C.last_shot_of(win._cfg),
              {"hall": "Int", "mode": C.MODE_LOW})

        print("the Limits tab shows the set-up in Reading now")
        now[0] = C_time.time()          # that tab reads the real clock
        mirror(high)
        win._settings.refresh()
        st = win._settings
        t = next(i for i, r in enumerate(st._table_rows)
                 if r is not None and C.is_dm_row(r))
        import st_t
        check("High power", st._table.item(t, st_t._C_NOW).text(),
              "High power")
        check("Min not editable",
              bool(st._table.item(t, st_t._C_MIN).flags()
                   & st_t.Qt.ItemFlag.ItemIsEditable), False)
    finally:
        ov.__class__.refresh.__globals__["time"] = C_time
        win.deleteLater()
        app.processEvents()
        tmp.cleanup()


def main():
    test_the_rule()
    test_the_overview()
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED")
        for line in FAILED:
            print("  " + line)
        return 1
    print("all good")
    return 0


if __name__ == "__main__":
    sys.exit(main())
