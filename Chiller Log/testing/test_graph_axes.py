r"""Graph tab: time axis, Y axis Auto/Min/Max, zoom, 1W, Points, Flow + Temp.

The app runs on a synthetic archive (one year, readings at 09:00, 13:30 and
18:00 Prague time) in a temporary folder; the real archive and config are
never read or written. The Tk root is withdrawn and its "zoomed" state call is
stubbed, so no window is shown and nothing takes the keyboard focus. Mouse
actions are plain objects handed to the handlers, never real input.

Run: python -m pytest testing/test_graph_axes.py  (from the Chiller Log folder)
"""
import csv
import sys
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import matplotlib.dates as mdates
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cpt

START = datetime(2025, 1, 1)
DAYS = 366


def _write_archive(path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cpt.ARCHIVE_COLUMNS)
        w.writeheader()
        for d in range(DAYS):
            day = START + timedelta(days=d)
            for h, m in cpt.ARCHIVE_DAY_TIMES:
                row = {"datetime": day.replace(hour=h, minute=m)
                       .strftime("%Y-%m-%d %H:%M:%S"), "source": "test"}
                for ch in range(1, 7):
                    row[f"ch{ch}_flow"] = f"{10 + ch + (d % 10) * 0.1:.2f}"
                    row[f"ch{ch}_temp"] = f"{15 + ch * 0.5 + (d % 7) * 0.1:.2f}"
                w.writerow(row)


@pytest.fixture(scope="module")
def app(tmp_path_factory, tk_root):
    folder = tmp_path_factory.mktemp("chiller")
    archive = folder / "chiller_archive.csv"
    _write_archive(archive)
    mp = pytest.MonkeyPatch()
    mp.setattr(cpt, "ARCHIVE_FILE", archive)
    mp.setattr(cpt, "CONFIG_FILE", folder / "no_config.json")
    mp.setattr(cpt, "save_config", lambda _cfg: None)
    mp.setattr(cpt, "load_config", lambda: dict(cpt.DEFAULT_CONFIG))
    # The shared root of conftest.py; "zoomed" would show the window.
    tk_root.state = lambda *a, **k: "withdrawn"
    a = cpt.CPVAExplorerApp(tk_root)
    yield a
    a._clear_graph()
    for w in tk_root.winfo_children():
        w.destroy()
    mp.undo()


def _draw(app):
    app._mpl_canvas.draw()
    return [t.get_text() for t in app._graph_axes[0].get_xticklabels()
            if t.get_text()]


def _event(app, **kw):
    ax = app._graph_axes[-1]
    base = dict(inaxes=ax, xdata=None, button=1, dblclick=False)
    base.update(kw)
    return SimpleNamespace(**base)


# -- reading the archive ------------------------------------------------------

def test_excel_saved_dates_are_read():
    assert cpt.parse_archive_datetime("11/1/2018 0:00") == datetime(2018, 11, 1)
    assert cpt.parse_archive_datetime("9/24/2026 13:30") == datetime(2026, 9, 24, 13, 30)
    assert cpt.parse_archive_datetime("2026-09-24 13:30:00") == datetime(2026, 9, 24, 13, 30)
    assert cpt.parse_archive_datetime("garbage") is None


def test_excel_rows_shown_once_and_in_order(app, tmp_path, monkeypatch):
    """The share's archive: old rows in the Excel form, some moments saved
    again later in ISO form. Every moment is shown once, in time order."""
    f = tmp_path / "mixed.csv"
    head = ",".join(cpt.ARCHIVE_COLUMNS)
    vals = ",".join(["1"] * 12)
    f.write_text("\n".join([
        head,
        f"11/1/2018 0:00,historical_xlsx,{vals}",
        f"9/24/2026 9:00,cpva_update,{vals}",
        f"2026-09-24 09:00:00,cpva_update,{','.join(['2'] * 12)}",
        f"2026-09-23 18:00:00,cpva_update,{vals}",
    ]) + "\n", encoding="utf-8")
    monkeypatch.setattr(cpt, "ARCHIVE_FILE", f)
    rows = app._load_archive_rows()
    assert [r["datetime"].replace(tzinfo=None) for r in rows] == [
        datetime(2018, 11, 1), datetime(2026, 9, 23, 18), datetime(2026, 9, 24, 9)]
    assert rows[-1]["ch1_flow"] == "2"          # the row written last
    app._set_display_range_preset("all")
    assert app._dt_from == datetime(2018, 11, 1)
    ts = [t for t, _ in app._table_rows]
    assert ts == sorted(ts) and len(ts) == 3


# -- the time axis ------------------------------------------------------------

def test_tick_labels_are_prague_time():
    t = cpt.datetime(2026, 7, 15, 9, 0, tzinfo=cpt.TZ_PRAGUE)
    lab = cpt._time_labels([mdates.date2num(t + timedelta(hours=h))
                            for h in (0, 3, 6)])
    assert lab[0] == "09:00\n15.07."      # UTC would print 07:00
    assert lab[1] == "12:00"              # inside one day: dated only at the ends
    assert lab[2] == "15:00\n15.07."


def test_one_year_has_dense_dated_ticks():
    """A full-screen axis (~1700 px): the 1st and the 16th of each month."""
    lo = mdates.date2num(cpt.datetime(2025, 1, 1, tzinfo=cpt.TZ_PRAGUE))
    hi = mdates.date2num(cpt.datetime(2026, 1, 1, tzinfo=cpt.TZ_PRAGUE))
    ticks = cpt._time_ticks(lo, hi, 1700.0, 49.0)
    assert 20 <= len(ticks) <= 40          # 2.5-5 % of the axis
    labels = cpt._time_labels(ticks)
    assert all(l[:6].count(".") == 2 for l in labels), labels   # dd.mm.
    assert labels[0].endswith("2025")


def test_full_year_view_in_app(app):
    app._set_display_range_preset("1y")
    labels = _draw(app)          # the test canvas is only 960 px wide
    assert len(labels) >= 6
    assert all(l[:6].count(".") == 2 for l in labels), labels


def test_one_week_preset(app):
    app._set_display_range_preset("1w")
    assert app._dt_to - app._dt_from == timedelta(days=7)
    labels = _draw(app)
    assert any("\n" in l for l in labels)          # dates under day starts
    assert sum(":" in l for l in labels) >= 7       # hours, not only days


# -- Y axis ------------------------------------------------------------------

def test_manual_y_limits_and_per_variable_memory(app):
    app._graph_mode.set("Flow_GPM")
    app._on_graph_mode_changed()
    g = app._y_group
    g["min"].set("5")
    g["max"].set("25")
    app._on_y_entry(g)
    assert app._graph_axes[0].get_ylim() == (5.0, 25.0)
    assert g["auto"].get() is False

    app._graph_mode.set("Temp")
    app._on_graph_mode_changed()
    assert app._y_cfg["Temp"]["auto"] is True
    assert g["auto"].get() is True
    assert app._graph_axes[0].get_ylim() != (5.0, 25.0)

    app._graph_mode.set("Flow_GPM")
    app._on_graph_mode_changed()
    assert (g["min"].get(), g["max"].get()) == ("5", "25")
    assert app._graph_axes[0].get_ylim() == (5.0, 25.0)

    g["auto"].set(True)
    app._on_y_auto(g)
    assert app._graph_axes[0].get_ylim() != (5.0, 25.0)


def test_empty_max_keeps_that_end_automatic(app):
    g = app._y_group
    g["min"].set("0")
    g["max"].set("")
    app._on_y_entry(g)
    lo, hi = app._graph_axes[0].get_ylim()
    assert lo == 0.0 and hi > 10
    g["auto"].set(True)
    app._on_y_auto(g)


# -- zoom ---------------------------------------------------------------------

def test_wheel_zooms_around_the_pointer_and_back_returns(app):
    app._plot_graph()
    ax0 = app._graph_axes[0]
    lo, hi = ax0.get_xlim()
    x = lo + (hi - lo) * 0.25
    app._wheel_last_t = 0.0
    app._on_graph_scroll(_event(app, xdata=x, button="up"))
    lo2, hi2 = ax0.get_xlim()
    assert hi2 - lo2 == pytest.approx((hi - lo) * 0.8)
    assert (x - lo2) / (hi2 - lo2) == pytest.approx(0.25)
    app._zoom_back()
    assert ax0.get_xlim() == pytest.approx((lo, hi))


def test_wheel_out_stops_at_the_whole_graph(app):
    app._plot_graph()
    ax0 = app._graph_axes[0]
    home = ax0.get_xlim()
    mid = sum(home) / 2
    app._on_graph_scroll(_event(app, xdata=mid, button="down"))
    assert ax0.get_xlim() == pytest.approx(home)


def test_double_click_resets_right_drag_zoom(app):
    app._plot_graph()
    ax0 = app._graph_axes[0]
    home = ax0.get_xlim()
    app._on_zoom_select(home[0] + 10, home[0] + 20)
    assert ax0.get_xlim() == pytest.approx((home[0] + 10, home[0] + 20))
    assert app._zoom_history
    app._on_graph_press(_event(app, dblclick=True))
    assert ax0.get_xlim() == pytest.approx(home)
    assert app._zoom_history == []
    assert str(app.btn_zoom_back["state"]) == "disabled"


def test_auto_y_counts_the_sample_before_the_view(app):
    """A step reaching into the view from the left is on screen: it counts."""
    app._plot_graph()
    t, v = app._graph_raw_np[0]
    # A view between two readings: no sample inside, the held one is shown.
    app._graph_axes[0].set_xlim(t[5] + 0.01, t[6] - 0.01)
    fit = app._fit_y(0)
    assert fit is not None
    assert fit[0] < v[5] < fit[1]


# -- Points, Flow + Temp ------------------------------------------------------

def test_points_toggle(app):
    app._show_points.set(True)
    app._on_points_toggled()
    assert all(l[0].get_marker() == "." for l in app._graph_lines)
    app._show_points.set(False)
    app._on_points_toggled()
    assert all(l[0].get_marker() in (None, "None", "") for l in app._graph_lines)


def test_both_puts_temp_on_a_right_axis(app):
    app._graph_mode.set(cpt.GRAPH_BOTH)
    app._on_graph_mode_changed()
    try:
        assert len(app._graph_axes) == 2
        assert app._graph_axis_modes == ["Flow_GPM", "Temp"]
        assert len(app._graph_pvs) == 12
        assert app._graph_axes[0].get_ylabel() == "Flow [GPM]"
        assert app._graph_axes[1].get_ylabel() == "Temperature [°C]"
        g = app._y_group
        assert g["pick_combo"].winfo_manager() == "pack"
        g["pick"].set("Temp")
        app._sync_y_group()
        assert g["mode"] == "Temp"
        flow_ylim = app._graph_axes[0].get_ylim()
        g["min"].set("10")
        g["max"].set("30")
        app._on_y_entry(g)
        assert app._graph_axes[1].get_ylim() == (10.0, 30.0)
        assert app._graph_axes[0].get_ylim() == flow_ylim   # Flow untouched
        assert app._y_cfg["Temp"]["auto"] is False
        assert app._y_cfg["Flow_GPM"]["auto"] is True
    finally:
        app._y_cfg["Temp"].update(auto=True, min="", max="")
        app._y_group["pick"].set("Flow")
        app._graph_mode.set("Flow_GPM")
        app._on_graph_mode_changed()
    assert len(app._graph_axes) == 1
    assert app._y_group["pick_combo"].winfo_manager() == ""
    assert app._y_group["mode"] == "Flow_GPM"
