"""Scan windows picked on the PV graph (30 Oct 2026).

  - the PV search follows the house rule: words in any order, all of them, ranked
    exact → field → prefix → inside → anywhere, cameras last;
  - a week of a 3 Hz channel is thinned to min/max per bin without losing a dip;
  - the dialog reads the ticked channels (archiver replaced by a script here) and draws
    them; left-drag adds a window, a second drag adds another (picks accumulate),
    right-drag zooms without picking, right-click zooms back out, Undo / Clear work;
  - the picks become the scan's active time: alone with no gate, inside the gate with one.

No window is shown and nothing is read from the network.
    python testing/test_pv_windows.py
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import main as pm  # noqa: E402
from matplotlib.backend_bases import MouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
S = pm._NS_PER_S
T0 = 1_792_656_000 * S          # 2026-10-21 00:00 Prague-ish, a whole hour boundary
failures = []


def _say(text: str) -> None:
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")


def check(label, got, want):
    ok = got == want
    _say(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def fake_chunk(channel, a, b, depth=0, base=None, dark=None):
    """Dump bus: full power 02:00-04:00 and 06:00-07:00, warm-up before each, off else.
    One sample a second."""
    out = []
    for t in range(int(a), int(b), S):
        h = (t - T0) / 3600e9
        if 2 <= h < 4 or 6 <= h < 7:
            v = 95.0
        elif 1.8 <= h < 2 or 5.8 <= h < 6:
            v = 80.0
        else:
            v = 0.5
        out.append((t, v))
    return out


def fake_names(timeout=8.0):
    return (["L3-PC1-PC1:VoltageInternalDumpBus", "HAPLS-ENER_IN_PD1M1_LT7_DIAG2:Energy",
             "L3-SBW4-PM311:Energy", "C03-015-PD1M1DF-_-IMG:Exposure",
             "L3BT-HALL-E1:Temperature"],
            {"L3BT-HALL-E1:Temperature": pm._PROXY_ARCHIVES["L3BT"]}, "5 channels")


def wait_for(cond, timeout=20.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def mouse(canvas, kind, ax, num, button):
    x, y = ax.transData.transform((num, sum(ax.get_ylim()) / 2))
    ev = MouseEvent(kind, canvas, x, y, button=button)
    canvas.callbacks.process(kind, ev)


def drag(dlg, a_ns, b_ns, button):
    ax = dlg._axes[0]
    a, b = pm._ns_to_num([a_ns, b_ns])
    mouse(dlg._canvas, "button_press_event", ax, a, button)
    mouse(dlg._canvas, "motion_notify_event", ax, (a + b) / 2, button)
    mouse(dlg._canvas, "button_release_event", ax, b, button)


def main():
    _say("PV search")
    names = fake_names()[0]
    check("words in any order", pm._search_channels(names, "dump pc1"),
          pm._search_channels(names, "pc1 dump"))
    check("...find the dump bus", pm._search_channels(names, "pc1 dump")[:1],
          ["L3-PC1-PC1:VoltageInternalDumpBus"])
    check("every word must be there", pm._search_channels(names, "pc1 energy"), [])
    hits = pm._search_channels(names, "pd1m1")
    check("the camera channel comes last", hits[-1], "C03-015-PD1M1DF-_-IMG:Exposure")
    check("exact field first", pm._search_channels(names, "energy")[0].endswith(":Energy"),
          True)

    _say("\nThinning a dense channel")
    t = np.arange(0, 3600 * 3, dtype=np.int64) * (S // 3)        # 3 Hz for an hour
    v = np.ones(t.size)
    v[5000] = 0.2
    tt, vv = pm._minmax_bins(t, v, int(5 * S))
    check("far fewer points", tt.size < t.size // 5, True)
    check("the dip survives", float(vv.min()), 0.2)

    _say("\nThe dialog")
    pm._cpva_chunk = fake_chunk
    pm._fetch_channel_names = fake_names
    dlg = pm._PvWindowDialog()
    for cam in pm.CAMERAS:
        dlg._volt_chk[cam].setChecked(cam == "PD1M1")
    dlg.set_window(T0, T0 + 8 * 3600 * S, [])
    check("the voltage was read", wait_for(lambda: dlg._series.get("V:PD1M1", {}).get(
        "prog", 1) is None), True)
    check("...min/max per 5 s kept", dlg._series["V:PD1M1"]["t"].size > 1000, True)
    check("the channel list arrived", wait_for(lambda: bool(dlg._names)), True)
    dlg._canvas.draw()
    check("one row: the voltages", len(dlg._axes), 1)

    drag(dlg, T0 + 2 * 3600 * S, T0 + 4 * 3600 * S, 1)
    check("left-drag adds window 1", len(dlg.picks()), 1)
    a, b = dlg.picks()[0]
    check("...where it was dragged (to the second)",
          (round((a - T0) / S / 60), round((b - T0) / S / 60)), (120, 240))
    drag(dlg, T0 + 6 * 3600 * S, T0 + 7 * 3600 * S, 1)
    check("a second drag adds window 2, the first stays", len(dlg.picks()), 2)
    x_before = dlg._axes[0].get_xlim()
    drag(dlg, T0 + 1 * 3600 * S, T0 + 3 * 3600 * S, 3)
    check("right-drag zooms, picks nothing", len(dlg.picks()), 2)
    check("...the axis is narrower", dlg._axes[0].get_xlim()[1] - dlg._axes[0].get_xlim()[0]
          < x_before[1] - x_before[0], True)
    ax = dlg._axes[0]
    mid = sum(ax.get_xlim()) / 2
    mouse(dlg._canvas, "button_press_event", ax, mid, 3)
    mouse(dlg._canvas, "button_release_event", ax, mid, 3)
    check("right-click steps back out", dlg._axes[0].get_xlim(), x_before)
    check("the table lists both", dlg._pick_tbl.rowCount(), 2)
    dlg._undo_pick()
    check("Undo takes the last one back", len(dlg.picks()), 1)
    dlg._clear_picks()
    check("Clear empties", dlg.picks(), [])
    dlg._undo_pick()
    check("...and Undo brings it back", len(dlg.picks()), 1)

    dlg.add_pv("L3BT-HALL-E1:Temperature")
    check("an added PV gets its own row", wait_for(
        lambda: dlg._series.get("P:L3BT-HALL-E1:Temperature", {}).get("prog", 1) is None),
        True)
    dlg._canvas.draw()
    check("...two rows now", len(dlg._axes), 2)
    dlg._volt_chk["PD1M1"].setChecked(False)
    dlg._remove_pv("L3BT-HALL-E1:Temperature")
    dlg._canvas.draw()
    check("nothing ticked: one empty row, still pickable", len(dlg._axes), 1)

    _say("\nPicks become the scan's active time")

    class Owner:
        _picked_spans = [(T0 + 2 * 3600 * S, T0 + 4 * 3600 * S),
                         (T0 + 6 * 3600 * S, T0 + 7 * 3600 * S)]
    lim = pm.PulserMonitorWidget._limit_to_picks
    act, exc = lim(Owner(), None, T0, T0 + 8 * 3600 * S)
    check("no gate: the picks alone", act.spans, Owner._picked_spans)
    check("...the rest left out", exc.total_ns, 5 * 3600 * S)
    gate = pm._SpanSet([(T0 + 3 * 3600 * S, T0 + 24 * 3600 * S)])   # e.g. the hour rule
    act, _exc = lim(Owner(), gate, T0, T0 + 8 * 3600 * S)
    check("with a gate: only where both allow", act.spans,
          [(T0 + 3 * 3600 * S, T0 + 4 * 3600 * S), (T0 + 6 * 3600 * S, T0 + 7 * 3600 * S)])
    dlg.deleteLater()

    _say("")
    _say("ALL PASS" if not failures else f"{len(failures)} FAILED: {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
