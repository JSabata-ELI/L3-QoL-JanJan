"""
The Name weeks window, the History window, and the start-up that no longer
fills in missing days by itself.

Everything is written into a temporary folder that stands in for both this
PC's folder and the share. The archiver is never contacted.

Run:  python testing/test_weeks_history.py
(QT_QPA_PLATFORM=offscreen to keep every window off the screen.)
"""
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="spfe_weeks_")
os.environ["APPDATA"] = _TMP

import spfe_store as store                                  # noqa: E402
from spfe_store import (                                    # noqa: E402
    SLOT_EVENING, SLOT_MORNING, SLOT_NOW, Record, TZ_PRAGUE,
)

_FAKE_SHARE = Path(_TMP) / "share"
_FAKE_SHARE.mkdir(parents=True, exist_ok=True)
store.SHARE_CANDIDATES = (str(_FAKE_SHARE),)

FAILED = []


def check(name, ok, detail=""):
    if ok:
        print(f"  ok    {name}")
    else:
        print(f"  FAIL  {name}   {detail}")
        FAILED.append(name)


def seed(fields):
    """Three moments on each of the last ten days, DAZZ2 rising by one a day."""
    today = datetime.now(TZ_PRAGUE).date()
    recs = []
    for i in range(10):
        d = today - timedelta(days=10 - i)
        for hh, slot, extra in ((9, SLOT_MORNING, 0), (14, SLOT_NOW, 0.5),
                                (18, SLOT_EVENING, 0.25)):
            recs.append(Record(
                when=datetime(d.year, d.month, d.day, hh, 0, tzinfo=TZ_PRAGUE),
                slot=slot, values={"dazz2": 30.0 + i + extra}))
    # One very old morning, outside a 30-day period.
    old = today - timedelta(days=200)
    recs.append(Record(
        when=datetime(old.year, old.month, old.day, 9, 0, tzinfo=TZ_PRAGUE),
        slot=SLOT_MORNING, values={"dazz2": 10.0}))
    store.append_csv(store.local_dir() / store.CSV_NAME, recs, fields.columns)


def settle(app, w, seconds: float = 180.0):
    """Wait for every background job. The start-up sync writes the whole seeded
    log into the workbook, and a save waits for it to let go of the files."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if not w._working and not w._side_running and not w._saving:
            break
        time.sleep(0.02)
    app.processEvents()


def test_history_points():
    import spfe_history as hist
    f = store.load_fields()
    rows = store.read_csv(store.local_dir() / store.CSV_NAME)
    qs = hist.quantities(f, {})
    dazz2 = next(q for q in qs if q.column == "dazz2")
    check("DAZZ2 is offered as a quantity", dazz2.name.endswith("DAZZ2")
          or "DAZZ2" in dazz2.name.upper(), dazz2.name)
    check("so are the Spider / GDD lines",
          any(q.setup_kind == "gdd" and q.setup_label == "L3 baseline"
              for q in qs))
    check("and the free-text notes are not",
          not any(q.column == "notes" for q in qs))

    all_kinds = {hist.KIND_MORNING, hist.KIND_EVENING, hist.KIND_OTHER}
    since = datetime.now(TZ_PRAGUE).date() - timedelta(days=30)
    pts = hist.points(rows, dazz2, fields=f, setups={}, kinds=all_kinds,
                      since=since)
    check("every recent moment is a dot", len(pts) == 30, str(len(pts)))
    morn = hist.points(rows, dazz2, fields=f, setups={},
                       kinds={hist.KIND_MORNING}, since=since)
    check("only the mornings when only Morning is ticked",
          len(morn) == 10 and all(t.hour == 9 for t, _, _ in morn),
          str([t.hour for t, _, _ in morn]))
    eve = hist.points(rows, dazz2, fields=f, setups={},
                      kinds={hist.KIND_EVENING}, since=since)
    check("only the ends of day when only At the end is ticked",
          len(eve) == 10 and all(t.hour == 18 for t, _, _ in eve))
    other = hist.points(rows, dazz2, fields=f, setups={},
                        kinds={hist.KIND_OTHER}, since=since)
    check("Record now moments are the other times",
          len(other) == 10 and all(t.hour == 14 for t, _, _ in other))
    check("the dots are in time order",
          [t for t, _, _ in pts] == sorted(t for t, _, _ in pts))
    every = hist.points(rows, dazz2, fields=f, setups={}, kinds=all_kinds,
                        since=None)
    check("All reaches the old day too", len(every) == 31, str(len(every)))

    gdd = next(q for q in qs if q.setup_kind == "gdd"
               and q.setup_label == "L3 baseline")
    g = hist.points(rows, gdd, fields=f, setups={}, kinds=all_kinds,
                    since=since)
    check("a GDD line is plotted from the week settings",
          len(g) == 30 and all(v == 22710 for _, v, _ in g), str(g[:2]))


def test_time_axis_labels():
    import matplotlib.dates as mdates
    import spfe_history as hist
    a = datetime(2026, 12, 14, 0, 0, tzinfo=TZ_PRAGUE)
    ticks = [mdates.date2num(a + timedelta(hours=h)) for h in (6, 12, 18, 30)]
    labels = hist._time_labels(ticks)
    check("the date stands under the first tick of each day",
          labels == ["06:00\n14.12.", "12:00", "18:00", "06:00\n15.12."],
          str(labels))
    n = len(hist._time_ticks(mdates.date2num(a),
                             mdates.date2num(a + timedelta(days=30)), 900))
    check("a month on a 900 px axis gets a readable number of ticks",
          2 <= n <= 40, str(n))


def main():
    print("weeks and history")
    check("the program no longer fills in missing days at start-up",
          store.DEFAULT_CONFIG.get("catch_up_on_start") is False
          and store.load_config().get("catch_up_on_start") is False,
          str(store.load_config().get("catch_up_on_start")))

    seed(store.load_fields())
    test_history_points()
    test_time_axis_labels()

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("  SKIP  window checks - PySide6 is not installed")
        return 0
    import spfe_t
    from spfe_t import SPFEValuesWidget

    calls = []
    real = SPFEValuesWidget._catch_up
    SPFEValuesWidget._catch_up = lambda self: calls.append(1)
    try:
        app = QApplication.instance() or QApplication([])
        w = SPFEValuesWidget()
        for _ in range(100):              # until the start-up job has begun
            app.processEvents()
            if w._working:
                break
            time.sleep(0.01)
        settle(app, w)                    # and to its end
        check("opening the program did not start Fill missing days",
              calls == [], str(calls))
    finally:
        SPFEValuesWidget._catch_up = real

    # ── Name weeks ───────────────────────────────────────────────────────
    w._open_weeks()
    dp = spfe_t.daypicker
    mondays = dp.compute_click([date(2026, 12, 7)], date(2026, 12, 21),
                               date(2026, 12, 7), ctrl=True, shift=True,
                               weekday_gate={0})
    check("Ctrl+Shift picks every week in between",
          sorted(mondays) == [date(2026, 12, 7), date(2026, 12, 14),
                              date(2026, 12, 21)], str(mondays))
    w._wk_pick(mondays)
    check("the label names the weeks and their dates",
          w.lbl_wk_picked.text().startswith("Weeks 50, 51, 52")
          and "07.12.2026 - 27.12.2026" in w.lbl_wk_picked.text(),
          w.lbl_wk_picked.text())
    sel = w._wk_cal.day_delegate._selected_keys
    check("every day of the three weeks is highlighted",
          len(sel) == 21 and (2026, 12, 27) in sel, str(len(sel)))

    w.ed_wk_campaign.setText("E2 ELI12345 Somebody")
    t = w._wk_tables["gdd"]
    t.setRowCount(0)
    w._wk_add_line(t, "E2: best", "21500")
    w._wk_add_line(t, "E4: best", "23100")
    s = w._wk_tables["spider"]
    s.setRowCount(0)
    w._wk_add_line(s, "for E2", "-450")
    check("a table is as tall as its lines",
          t.height() < 140, str(t.height()))
    w._wk_save()
    settle(app, w)
    check("saving reports the weeks as saved",
          "saved" in w.lbl_status.text(), w.lbl_status.text()
          + " | " + w.txt_log.toPlainText()[-600:])

    camp = w.store.campaigns_cached()
    check("each picked week got the name on its Monday",
          all(camp.get(m.isoformat(), {}).get("name") == "E2 ELI12345 Somebody"
              for m in mondays), str(camp))
    day = date(2026, 12, 16)
    check("a day of those weeks has the new GDD lines",
          w.store.setup_for_day(day)["gdd"]
          == [("E2: best", "21500"), ("E4: best", "23100")],
          str(w.store.setup_for_day(day)))
    check("and the new Spider line",
          w.store.setup_for_day(day)["spider"] == [("for E2", "-450")])
    check("the workbook-side text carries the week number",
          store.campaign_text(camp, day) == "Week 51 - E2 ELI12345 Somebody",
          store.campaign_text(camp, day))
    shared = _FAKE_SHARE / "SPFE Values" / store.SETUPS_NAME
    check("the settings reached the share", shared.exists(), str(shared))
    try:
        from openpyxl import load_workbook
        wb = load_workbook(_FAKE_SHARE / "SPFE Values" / store.WORKBOOK_NAME)
        ws = wb[store.SHEET_VALUES]
        head = store._find_block(ws, day)
        texts = [str(ws.cell(r, c).value or "") for r in range(head, head + 40)
                 for c in (1, 2, 3)] if head else []
        check("the workbook's day block has the new GDD lines",
              any("E2: best" in t for t in texts)
              and not any("L3 baseline" in t for t in texts),
              str([t for t in texts if t][20:40]) + " | "
              + w.txt_log.toPlainText()[-800:])
        check("and the week number beside the date",
              ws.cell(head, 2).value == "Week 51 - E2 ELI12345 Somebody",
              str(ws.cell(head, 2).value))
    except ImportError:
        print("  SKIP  workbook check - openpyxl is not installed")

    w._wk_pick([date(2026, 12, 28)])
    check("a later week shows the lines carried on to it",
          w._wk_tables["gdd"].rowCount() == 2
          and "carried on from week 52" in w.lbl_wk_from.text(),
          w.lbl_wk_from.text())
    check("and the campaign carried on to it",
          w.ed_wk_campaign.text() == "E2 ELI12345 Somebody",
          w.ed_wk_campaign.text())

    # A value with no line name is refused, and nothing is written.
    t2 = w._wk_tables["gdd"]
    t2.setRowCount(0)
    w._wk_add_line(t2, "", "123")
    lines, problem = w._wk_lines("gdd")
    check("a value without a line name is refused", bool(problem), problem)
    w._weeks_window.hide()

    w._day = day
    w._refresh_all()
    labels = [r.label for r in w._table_fields().rows if r.setup == "gdd"]
    check("the day table shows the week's GDD lines",
          labels == ["E2: best", "E4: best"], str(labels))
    check("the day band shows the week number",
          w.lbl_week.text() == "Week 51", w.lbl_week.text())

    # ── History ──────────────────────────────────────────────────────────
    w._open_history()
    h = w._history_window
    check("the History window starts on DAZZ2",
          "DAZZ2" in h.cmb_quantity.currentText().upper(),
          h.cmb_quantity.currentText())
    check("it shows the recent dots", "30 values" in h.lbl_count.text(),
          h.lbl_count.text())
    h.chk["evening"].setChecked(False)
    h.chk["other"].setChecked(False)
    check("unticking two kinds leaves the mornings",
          h.lbl_count.text().startswith("10 values"), h.lbl_count.text())
    h.chk["morning"].setChecked(False)
    check("unticking all three shows no values", h.lbl_count.text() == "",
          h.lbl_count.text())
    gi = h.cmb_quantity.findText("The best GDD - E2: best")
    check("a GDD line set in the Weeks window is offered", gi >= 0)
    h.hide()
    w.shutdown()

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed: {', '.join(FAILED)}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
