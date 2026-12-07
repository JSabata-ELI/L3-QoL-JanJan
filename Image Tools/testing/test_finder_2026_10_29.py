"""Image Finder, the user's list of 29.10.2026.

  1. PV Search: ticking a PV's condition row turns the condition search on — the
     rows are never greyed out (a dead PTM1 box read as a frozen program).
  2. PV values: a PV picked AFTER the search is read for every frame on the wall
     (it used to print n/a everywhere); a frame between bursts gets the last shot
     before it, said so ("older shot"); the white PV strip sits under every picture
     on the wall.
  3. PV Values group: no ◀ k / N ▶ stepper, no "Browse energy rows", no text box.
  4. Actions: "Save" (one button, Save view is gone) and "Load camera folder".
  5. Image / Display: "Same action on every frame"; picking frames switches it
     off; switching it on puts the picked frames aside and off brings them back;
     a Deselect button; a Quality choice.
  6. Marks: Delete removes the picked mark, Ctrl+Z brings it back.
  7. No Comparison group.

Offscreen, synthetic frames, no share and no archiver.

    python testing/test_finder_2026_10_29.py
"""
import sys
import time
import types
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []
DAY0 = date(2026, 9, 1)


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns_at(day: date, hour: int, minute: int = 0) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime(day.year, day.month, day.day, hour, minute,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


def check_condition_rows(m):
    print("\n=== 1. a ticked condition row turns the condition search on ===")
    import test_condition_rows_and_tick_load as C
    C.install_stubs(m)
    C.fill_archive()
    dlg = C.make_dialog(m, (C.SBW4_CH, C.PTM1_CH))
    check("the search starts with conditions off", not dlg._cond_on.isChecked())
    check("the rows are live anyway (never greyed out)",
          dlg._cond_box.isEnabled()
          and dlg._cond_rows[C.PTM1_CH]["box"].isEnabled())
    dlg._cond_rows[C.PTM1_CH]["box"].setChecked(True)
    check("ticking PTM1 ticks 'Each day, the first moment…'", dlg._cond_on.isChecked())
    check("and the search is by condition now", dlg._cond_is_on())
    dlg._cond_rows[C.SBW4_CH]["box"].setChecked(True)
    dlg._cond_rows[C.PTM1_CH]["box"].setChecked(False)
    check("still on while one row is ticked", dlg._cond_on.isChecked())
    dlg._cond_rows[C.SBW4_CH]["box"].setChecked(False)
    check("unticking the last row turns it off", not dlg._cond_on.isChecked())
    dlg.close()


def check_panel(m, w):
    print("\n=== 3, 4, 5, 7: the panel ===")
    check("no Comparison group", "compare" not in w._sections, str(list(w._sections)))
    check("Save, one button", w._btn_save.text() == "Save"
          and not hasattr(w, "_btn_save_wall"), w._btn_save.text())
    check("'Load camera folder'", w._btn_open_folder.text() == "Load camera folder",
          w._btn_open_folder.text())
    for gone in ("_btn_energy_prev", "_btn_energy_next", "_cb_nav_images",
                 "_energy_info", "_energy_nav_lbl"):
        check(f"PV Values: no {gone}", not hasattr(w, gone))
    check("'Same action on every frame'",
          w._cb_link_marks.text() == "Same action on every frame",
          w._cb_link_marks.text())
    check("a Deselect button", w._btn_deselect.text() == "Deselect")
    check("Quality: Fast / Normal / Full",
          [w._quality_cb.itemText(i) for i in range(w._quality_cb.count())]
          == ["Fast", "Normal", "Full"])


def check_same_action(m, w, cells):
    print("\n=== 5. Same action on every frame and the picked frames ===")
    wall = w._wall
    sh = w._wall_shared
    w._cb_link_marks.setChecked(True)
    w._deselect_all()
    check("on to begin with", w._cb_link_marks.isChecked() and sh.link_marks)
    p0, p1 = cells[0]["path"], cells[5]["path"]
    wall.set_selected(p0, True)
    check("picking a frame switches it off", not w._cb_link_marks.isChecked()
          and not sh.link_marks)
    wall.set_selected(p1, True)
    check("both frames picked", sh.sel == {p0, p1})
    w._cb_link_marks.setChecked(True)
    check("switching it on puts the picked frames aside", not sh.sel
          and sh.link_marks)
    w._cb_link_marks.setChecked(False)
    check("switching it off brings them back", sh.sel == {p0, p1}, str(sh.sel))
    w._deselect_all()
    check("Deselect lets everything go", not sh.sel)
    check("and leaves the switch alone", not w._cb_link_marks.isChecked())
    w._cb_link_marks.setChecked(True)
    check("on again with nothing picked: nothing to restore later", not sh.sel)
    w._cb_link_marks.setChecked(False)
    check("off again: still nothing picked", not sh.sel)
    # Picking a camera in the panel's list is a pick too.
    w._cb_link_marks.setChecked(True)
    wall.mark_camera("CAM2")
    check("a camera picked from the list switches it off too",
          not w._cb_link_marks.isChecked()
          and {c["path"] for c in cells if c["cam"] == "CAM2"} <= sh.sel)
    w._deselect_all()
    w._cb_link_marks.setChecked(True)


def check_marks_keys(m, w, app):
    print("\n=== 6. Delete and Ctrl+Z ===")
    from PySide6.QtCore import Qt, QEvent, QPointF
    from PySide6.QtGui import QKeyEvent
    wall = w._wall
    wall.grab()
    wall.set_draw_mode("cross")
    ir = wall._img_rect_at(0)
    pt = QPointF(ir.center().x(), ir.center().y())
    wall._begin_overlay(0, pt)
    wall._drag_idx = -1
    path0 = wall.cells()[0]["path"]
    check("a cross is drawn and picked",
          len(m._marks_of(w._wall_shared.ov.get(path0), "cross")) == 1
          and w._wall_shared.sel_mark is not None)
    w.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete,
                              Qt.KeyboardModifier.NoModifier))
    check("Delete removes it",
          not m._marks_of(w._wall_shared.ov.get(path0), "cross"))
    w._undo_shortcut.activated.emit()
    check("Ctrl+Z brings it back",
          len(m._marks_of(w._wall_shared.ov.get(path0), "cross")) == 1)
    check("Ctrl+Z is scoped to this tab",
          w._undo_shortcut.context() == Qt.ShortcutContext.WidgetWithChildrenShortcut)
    wall.set_draw_mode("")
    w._clear_wall_overlays()


def check_pv(m, w, cells, app):
    print("\n=== 2. PV values on every picture ===")
    sl = m._get_slider_module()
    sl.pv_registry_load()
    w._energy_selected_cols = ["SBW4"]
    w._energy_hidden_pvs = set()
    w._cb_pv_preview.setChecked(True)
    w._on_pv_preview_toggle()
    wall = w._wall
    check("the wall reserves a strip under each picture", wall._PV_H > 0,
          str(wall._PV_H))
    check("taller than the caption band alone",
          wall._CAPTION_H == wall._CAP_ONLY_H + wall._PV_H)

    # A PV picked after the search: every frame on the wall is read again.
    asked: list = []
    real = w._run_energy_lookup_async
    w._run_energy_lookup_async = lambda paths, on_done=None: asked.append(list(paths))
    try:
        w._relookup_pv_values()
    finally:
        w._run_energy_lookup_async = real
    check("a newly picked PV is read for EVERY frame on the wall",
          asked and sorted(map(str, asked[0])) == sorted(str(c["path"]) for c in cells),
          f"{len(asked[0]) if asked else 0} of {len(cells)}")
    check("meanwhile the strips say '…', not n/a",
          "…" in w._pv_strip_text(cells[0]["path"]),
          w._pv_strip_text(cells[0]["path"]))

    # Values arrive: frame 0 has a shot 5 s away, frame 1 is 10 minutes after the
    # last shot (between bursts).
    E = m._EnergyRow

    def row_at(ns, v):
        dt = datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).astimezone(
            m.PRAGUE).replace(tzinfo=None)
        return E(dt, {"SBW4": str(v)})

    t0 = cells[0]["ts_ns"]
    shot = t0 + 5_000_000_000
    per_col = {"SBW4": [row_at(shot, 12.5)], "_ns:SBW4": [shot], "_src:SBW4": "api"}
    real_vab, real_step = m.cpva.value_at_or_before, m.cpva.is_step_channel
    m.cpva.value_at_or_before = lambda ch, ts, **kw: types.SimpleNamespace(
        value=11.25, ts_ns=ts - 600_000_000_000, status="ok")
    m.cpva.is_step_channel = lambda ch, *a, **kw: False
    try:
        w._energy_results = [(c["path"], None, None, None, [], None, per_col)
                             for c in cells]
        w._refresh_energy_info()
        near = w._pv_strip_text(cells[0]["path"])
        far = w._pv_strip_text(cells[1]["path"])
        check("a frame next to a shot: its value", "SBW4:" in near and "12.5" in near,
              near)
        check("a frame between bursts: the last shot before it, marked",
              "11.25" in far and "older shot" in far, far)
        check("never n/a", "n/a" not in near + far)
        img = wall.grab().toImage()
        ir = wall._img_rect_at(0)
        # The strip hangs under the caption band, which hangs under the picture.
        y = ir.bottom() + 1 + wall._CAP_ONLY_H + wall._PV_H // 2
        px = img.pixelColor(wall._rects[0].left() + 4, y)
        check("the strip is drawn white on the wall",
              px.red() > 240 and px.green() > 240 and px.blue() > 240, px.name())
    finally:
        m.cpva.value_at_or_before, m.cpva.is_step_channel = real_vab, real_step
    w._cb_pv_preview.setChecked(False)
    w._on_pv_preview_toggle()
    check("'PVs on pictures' off: no strip", wall._PV_H == 0)


def check_quality(m, w):
    print("\n=== 8. Quality ===")
    from PySide6.QtCore import QRect
    r = QRect(0, 0, 200, 160)
    w._quality_cb.setCurrentIndex(w._quality_cb.findData("normal"))
    normal = w._wall._thin_step((1024, 1280), r, 0)
    w._quality_cb.setCurrentIndex(w._quality_cb.findData("fast"))
    fast = w._wall._thin_step((1024, 1280), r, 0)
    w._quality_cb.setCurrentIndex(w._quality_cb.findData("full"))
    full = w._wall._thin_step((1024, 1280), r, 0)
    check("Fast renders from fewer pixels than Normal", fast > normal,
          f"{fast} vs {normal}")
    check("Full renders every pixel", full == 1, str(full))
    w._quality_cb.setCurrentIndex(w._quality_cb.findData("normal"))
    check("the choice reaches the walls", w._wall_shared.quality == "normal")


def check_round2(m, w, cells, app):
    """The second report of 29.10.2026: Log group, PV values read progressively
    with a bar, Shot Finder's PV box, the Detailed view holding every camera, and
    Send to Workshop straight from memory."""
    import numpy as np
    print("\n=== R2.1 Log is a group, four times taller ===")
    check("a Log group exists", "log" in w._sections)
    check("the log box is 340 px tall", w._log_box.maximumHeight() == 340,
          str(w._log_box.maximumHeight()))

    print("\n=== R2.2 PV values arrive day by day, with a bar ===")
    parts: list = []
    seen_bar: list = []
    real_lookup, real_cols = w._lookup_energy_for_files, w._pv_fetch_cols
    real_show = w._show_pv_progress

    def slow_lookup(files):
        time.sleep(0.2)
        return [(p, None, None, None, [], None, {}) for p in files]

    def spy_show(done_n, total_n):
        seen_bar.append((done_n, total_n))
        real_show(done_n, total_n)

    w._lookup_energy_for_files = slow_lookup
    w._pv_fetch_cols = lambda: ["SBW4"]
    w._show_pv_progress = spy_show
    finished: list = []
    try:
        paths = [c["path"] for c in cells]
        w._run_energy_lookup_async(paths, on_done=lambda r: finished.append(r))
        check("the bar shows at once", w._pv_prog.isVisibleTo(w) and
              seen_bar and seen_bar[0] == (0, len(paths)), str(seen_bar[:1]))
        t_end = time.monotonic() + 10
        while not finished and time.monotonic() < t_end:
            app.processEvents()
            time.sleep(0.01)
        parts = [s for s in seen_bar if s[0] not in (0, None)]
        check("one step per day (two days)", len(parts) == 2, str(seen_bar))
        check("the last step counts every image", parts and parts[-1][0] == len(paths),
              str(parts))
        check("all results, in the order given",
              finished and [r[0] for r in finished[0]] == paths)
        check("the bar is gone when done", not w._pv_prog.isVisibleTo(w))
    finally:
        w._lookup_energy_for_files, w._pv_fetch_cols = real_lookup, real_cols
        w._show_pv_progress = real_show

    print("\n=== R2.3 the PV box is Shot Finder's ===")
    short_f, short_t, short_h = m._pv_box_layout("SBW4: 12.500 J", 400)
    check("short text: one line, at least 38 px", "\n" not in short_t and short_h >= 38,
          f"{short_h}")
    check("short text gets the big font", short_f.pixelSize() == 22,
          str(short_f.pixelSize()))
    long = "PTM1: 100.882 J   |   Compressed SBW4: -0.07908   |   Waveplate: 350000"
    long_f, long_t, long_h = m._pv_box_layout(long, 300)
    check("long text breaks onto two lines", long_t.count("\n") == 1, repr(long_t))
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(long_f)
    check("both lines fit, and the box holds them",
          max(fm.horizontalAdvance(s) for s in long_t.split("\n")) <= 280
          and long_h >= 2 * fm.height(), f"{long_h} px")
    _sf, _st, big_h = m._pv_box_layout(long, 1400, 3.5)
    check("a 1400 px saved tile gets a box to match", big_h >= 38 * 3.5, str(big_h))

    print("\n=== R2.4 the Detailed view holds every camera ===")
    wall = w._wall
    other: list = []
    for c in range(2):
        ts = ns_at(DAY0, 11, c)
        p = Path(f"PCW3-_-IMG_-_{ts}.png")
        w._wall_shared.raw[p] = (np.full((120, 160), 1000, dtype=np.float32), 4095.0)
        other.append({"day": DAY0, "cam": "PCW3", "cam_folder": "PCW3", "path": p,
                      "ts_ns": ts, "status": "found", "meta": {}})
    wall2 = m._DayWall(shared=w._wall_shared)
    wall2.set_cells(other)
    old_pages = dict(w._wall_pages)
    w._wall_pages = {0: wall, 1: wall2}
    w._wall = wall2                  # the PCW3 tab was the one looked at last
    w._preview_paths = []
    try:
        w._sync_detail_tab(entering=True)
        every = [c["path"] for c in cells] + [c["path"] for c in other]
        check("every camera's images are in it", sorted(map(str, w._preview_paths))
              == sorted(map(str, every)), f"{len(w._preview_paths)} of {len(every)}")
        check("it opens on the camera of the tab just left",
              w._preview_paths[w._preview_idx] == other[0]["path"],
              str(w._preview_paths[w._preview_idx]))
        check("the arrows stay in that camera",
              len(w._cam_indices()) == len(other), str(len(w._cam_indices())))
        from PySide6.QtWidgets import QMenu
        menu = QMenu()
        w._fill_cam_menu(menu)
        names = [a.text() for a in menu.actions()]
        check("the camera button lists every camera", len(names) == 5, repr(names))
    finally:
        w._wall_pages = old_pages
        w._wall = wall

    print("\n=== R2.5 Send to Workshop from memory ===")
    got: list = []
    reads: list = []

    class FakeWk:
        def receive_image(self, arr, label="", **kw):
            got.append((arr, label, kw))

    real_read = m._DayWall._read_raw
    m._DayWall._read_raw = staticmethod(lambda p: reads.append(p))
    w._workshop_ref = FakeWk()
    try:
        tab = [c["path"] for c in cells]
        for p in tab:
            m._RAW_META[str(p)] = ("I;16", 12)
        w._wall_shared.sel.clear()
        check("nothing marked: every image of the tab on screen",
              w._workshop_paths() == tab, str(len(w._workshop_paths())))
        w._send_to_workshop()
        check("nothing read off the share", not reads, str(reads[:2]))
        check("every image sent at once", len(got) == len(tab), str(len(got)))
        check("each with the camera's counts",
              all(kw.get("raw") is not None and kw["raw"].dtype == np.uint16
                  for _a, _l, kw in got))
        check("the counts are the stretch undone (12-bit: 2000 stored → 125)",
              got and int(got[0][2]["raw"][0, 0]) == 125,
              str(got[0][2]["raw"][0, 0]) if got else "")
        check("the Workshop redraws once, on the last image",
              [kw.get("activate") for _a, _l, kw in got]
              == [False] * (len(tab) - 1) + [True])
    finally:
        m._DayWall._read_raw = real_read
        w._workshop_ref = None


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    check_condition_rows(m)

    import numpy as np
    w = m.ImageFinderWidget()
    w.resize(1300, 900)
    cells = []
    for d in range(2):
        day = DAY0 + timedelta(days=d)
        for c in range(4):
            # The frame's own time is in its file name, as in the archive — that
            # is where the PV look-up reads it from.
            ts = ns_at(day, 10, c)
            p = Path(f"CAM{c}-_-IMG_-_{ts}.png")
            w._wall_shared.raw[p] = (np.full((120, 160), 2000, dtype=np.float32),
                                     4095.0)
            cells.append({"day": day, "cam": f"CAM{c}", "cam_folder": f"CAM{c}",
                          "path": p, "ts_ns": ts, "status": "found",
                          "meta": {}})
    wall = w._wall
    wall.resize(1000, 700)
    wall.set_canvas(1000, 700)
    wall.set_cells(cells)
    w._wall_pages = {0: wall}
    t_end = time.monotonic() + 5
    while time.monotonic() < t_end and len(wall._rects) != len(cells):
        app.processEvents()

    check_panel(m, w)
    check_same_action(m, w, cells)
    check_marks_keys(m, w, app)
    check_pv(m, w, cells, app)
    check_quality(m, w)
    check_round2(m, w, cells, app)

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
