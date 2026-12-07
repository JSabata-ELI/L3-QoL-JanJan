"""PV Search keeps its zoom, regions give N images, GIF strip labels fit.

Offscreen, no share and no archiver (16.11.2026 requests):

* zoomed in on the PV Search graph, picking a moment or marking a region keeps
  the zoom (it used to jump back to the whole day); a change of day still
  resets it;
* every region row of the picks table has an "Images" box; setting it to N
  is what the line above the table, the Search button and the config handed
  to the tab say;
* N = 1 keeps the frame at the primary PV's peak; N > 1 cuts the region into N
  equal parts and takes the sample nearest the middle of each;
* the GIF strip labels say only what tells the frames apart (the time, when
  every frame is on one day) — never the day ten times over.
"""
import sys
import types
from datetime import date, datetime

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder
import test_pv_stats_and_formula as P

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    line = f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else "")
    enc = sys.stdout.encoding or "utf-8"
    print(line.encode(enc, "replace").decode(enc, "replace"))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def near(a, b, tol=1e-6):
    return abs(float(a) - float(b)) <= tol


def check_zoom(m):
    print("\n=== the zoom survives a pick ===")
    P.ARCHIVE.clear()
    P.STEPS.clear()
    P.ARCHIVE[P.ENERGY_CH] = [(P.ns_at(8) + i * 10_000_000_000, 10.0 + (i % 11) / 10.0)
                              for i in range(1440)]
    dlg = P.make_dialog(m, checked=(P.ENERGY_CH,))
    whole = tuple(dlg._ax.get_xlim())
    lo, hi = whole
    z = (lo + (hi - lo) * 0.40, lo + (hi - lo) * 0.45)
    dlg._on_zoom_span(*z)                  # the right-drag zoom
    check("zoomed in", near(dlg._ax.get_xlim()[0], z[0]), str(dlg._ax.get_xlim()))
    dlg._set_moment_from_x((z[0] + z[1]) / 2)
    check("a picked moment keeps the zoom",
          near(dlg._ax.get_xlim()[0], z[0]) and near(dlg._ax.get_xlim()[1], z[1]),
          str(dlg._ax.get_xlim()))
    check("and the moment is picked", len(dlg._moments) == 1)
    span = z[1] - z[0]
    dlg._on_span(z[0] + span * 0.2, z[0] + span * 0.6)
    check("a marked region keeps the zoom",
          near(dlg._ax.get_xlim()[0], z[0]) and near(dlg._ax.get_xlim()[1], z[1]),
          str(dlg._ax.get_xlim()))
    check("and the region is marked", len(dlg._regions) == 1)
    check("right-click still zooms back out", bool(dlg._xlim_stack))
    dlg._undo_pick()
    check("Undo keeps the zoom",
          near(dlg._ax.get_xlim()[0], z[0]), str(dlg._ax.get_xlim()))
    dlg._zoom_out()
    check("zoom out goes back to the whole day",
          near(dlg._ax.get_xlim()[0], whole[0]) and near(dlg._ax.get_xlim()[1], whole[1]),
          str(dlg._ax.get_xlim()))
    dlg._on_zoom_span(*z)
    dlg._reset_view()
    check("Whole day still resets the zoom",
          near(dlg._ax.get_xlim()[0], whole[0]), str(dlg._ax.get_xlim()))
    dlg.deleteLater()


def check_images_box(m):
    print("\n=== Images per region ===")
    from PySide6.QtWidgets import QSpinBox
    P.ARCHIVE.clear()
    P.ARCHIVE[P.ENERGY_CH] = [(P.ns_at(8) + i * 10_000_000_000, 10.0 + (i % 11) / 10.0)
                              for i in range(1440)]
    dlg = P.make_dialog(m, checked=(P.ENERGY_CH,))
    P.add_region(dlg, 9, 10)
    host = dlg._pick_table.cellWidget(0, dlg._C_IMG)
    sp = host.findChild(QSpinBox) if host is not None else None
    check("a region row has an Images box", sp is not None)
    check("it starts at 1", sp is not None and sp.value() == 1)
    check("the box is narrow", sp is not None and sp.width() <= 60,
          str(sp.width() if sp else None))
    sp.setValue(5)
    check("the region holds the number", dlg._regions[0].get("n_img") == 5)
    check("the line above the table counts the images",
          "5 images per camera" in dlg._lbl_picks.text(), dlg._lbl_picks.text())
    check("so does the Search button", "5 images" in dlg._btn_search.text(),
          dlg._btn_search.text())
    cfg = dlg.get_config()
    regs = [r for lst in cfg["regions"].values() for r in lst]
    check("and the config handed to the tab", regs and regs[0].get("n_img") == 5,
          str(regs[0].get("n_img") if regs else None))
    dlg._refresh_pick_table()
    host = dlg._pick_table.cellWidget(0, dlg._C_IMG)
    sp = host.findChild(QSpinBox) if host is not None else None
    check("a rebuilt table shows it again", sp is not None and sp.value() == 5)
    snap = dlg.snapshot()
    check("the window's snapshot keeps it", snap["regions"][0].get("n_img") == 5)
    dlg._set_moment_from_x(dlg._ax.get_xlim()[0] + 0.01)
    mi = dlg._pick_table.item(0, dlg._C_IMG)
    check("a moment's row says 1", any(
        (dlg._pick_table.item(r, dlg._C_IMG) or types.SimpleNamespace(text=lambda: ""))
        .text() == "1" for r in range(dlg._pick_table.rowCount())))
    dlg.deleteLater()


def check_targets(m):
    print("\n=== where the images of a region come from ===")
    a, b = P.ns_at(9), P.ns_at(10)
    t = m._region_spread_targets(a, b, 4)
    mids = [P.ns_at(9, 7, 30), P.ns_at(9, 22, 30), P.ns_at(9, 37, 30), P.ns_at(9, 52, 30)]
    check("4 parts, the middle of each", [x["target_ns"] for x in t] == mids,
          str([x["target_ns"] for x in t]))
    samples = [(P.ns_at(9) + i * 60_000_000_000 + 13_000_000_000, float(i))
               for i in range(60)]                     # a shot every minute at :13
    t = m._region_spread_targets(a, b, 4, samples)
    check("snapped onto a real shot",
          all(any(x["target_ns"] == s for s, _v in samples) for x in t),
          str([x["target_ns"] for x in t]))
    check("each inside its own part",
          all(a + k * (b - a) / 4 <= x["target_ns"] <= a + (k + 1) * (b - a) / 4
              for k, x in enumerate(t)))
    one = [(P.ns_at(9, 30), 1.0)]
    t = m._region_spread_targets(a, b, 4, one)
    check("two parts never give the same moment twice",
          len({x["target_ns"] for x in t}) == len(t), str(len(t)))

    # Through the tab's own reader: N = 1 is the peak, N = 3 is three moments.
    calls = []

    def fake_fetch(ch, s, e, timeout=3.0):
        calls.append((s, e))
        return [{"time": P.ns_at(9, 10) + i * 60_000_000_000,
                 "value": (99.0 if i == 20 else 1.0)} for i in range(40)]
    orig = m._cpva_fetch_samples
    m._cpva_fetch_samples = fake_fetch
    try:
        reg = {"t_start_ns": a, "t_end_ns": b, "index": 1, "n_img": 1}
        tg = m.ImageFinderWidget._region_targets(None, date(2026, 9, 1), [reg], "X")
        check("1 image: the peak", len(tg) == 1 and tg[0]["target_ns"] == P.ns_at(9, 30),
              str([x["target_ns"] for x in tg]))
        reg3 = dict(reg, n_img=3)
        tg = m.ImageFinderWidget._region_targets(None, date(2026, 9, 1), [reg3], "X")
        check("3 images: three moments spread over it", len(tg) == 3
              and tg[0]["target_ns"] < tg[1]["target_ns"] < tg[2]["target_ns"],
              str([x["target_ns"] for x in tg]))
        check("each carries which part it is", [x.get("sub") for x in tg] == [0, 1, 2])
    finally:
        m._cpva_fetch_samples = orig


def check_gif_labels(m):
    print("\n=== GIF strip labels ===")
    from datetime import timedelta
    d = date(2026, 11, 13)

    def ns(day, h, mi, s=0):
        from zoneinfo import ZoneInfo
        return int(datetime(day.year, day.month, day.day, h, mi, s,
                            tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)
    ten = [{"day": d, "ts_ns": ns(d, 14, 2 * i), "cam": "PTM11WNF"} for i in range(10)]
    labs = m._gif_strip_labels(ten)
    check("one day: the time only", labs[0] == "14:00" and all("13.11" not in x for x in labs),
          repr(labs[:3]))
    same_min = [{"day": d, "ts_ns": ns(d, 14, 0, s), "cam": "X"} for s in (5, 35)]
    labs = m._gif_strip_labels(same_min)
    check("two frames in one minute: seconds too", labs == ["14:00:05", "14:00:35"],
          repr(labs))
    per_day = [{"day": d + timedelta(days=i), "ts_ns": ns(d + timedelta(days=i), 9, 0),
                "cam": "X"} for i in range(3)]
    labs = m._gif_strip_labels(per_day)
    check("one frame per day: the day only", labs == ["13.11.", "14.11.", "15.11."],
          repr(labs))
    mixed = [{"day": d, "ts_ns": ns(d, 9, 0), "cam": "X"},
             {"day": d, "ts_ns": ns(d, 10, 0), "cam": "X"},
             {"day": d + timedelta(days=1), "ts_ns": ns(d + timedelta(days=1), 9, 0),
              "cam": "X"}]
    labs = m._gif_strip_labels(mixed)
    check("several days, several frames: day over time", labs[0] == "13.11.\n09:00",
          repr(labs))


def main():
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    orig = P.install_stubs(m)
    try:
        check_zoom(m)
        check_images_box(m)
    finally:
        P.restore_stubs(m, orig)
    check_targets(m)
    check_gif_labels(m)
    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)}")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
