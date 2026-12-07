"""Saved timestamps on the time axis + range marks in the Save section (30 Oct 2026).

    QT_QPA_PLATFORM=windows python testing/test_ts_pins_and_marks_in_save.py

1. Save Timestamp draws a dark-orange pin on the time axis; Clear removes it.
2. Set From / Set To / Clear sit in the Save section, no longer in Timeline.
Writes ts_pins_axis.png beside this file (the axis with two pins and the marks).
The window is placed off the desktop and shown without activating.
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="eli_is_tspins_")

import bench_common as B                                             # noqa: E402
import is_t                                                          # noqa: E402
from PySide6.QtCore import Qt                                        # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

OUT = Path(__file__).resolve().parent
FAILS: "list[str]" = []
H = 3600 * 1_000_000_000


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def pump(app, s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def orange_columns(img) -> "list[int]":
    """x positions whose top rows carry the pin colour."""
    want = is_t.TickBar._PIN_COLOR
    xs = []
    for x in range(img.width()):
        for y in range(0, 6):
            c = img.pixelColor(x, y)
            if (abs(c.red() - want.red()) < 12 and abs(c.green() - want.green()) < 12
                    and abs(c.blue() - want.blue()) < 12):
                xs.append(x)
                break
    return xs


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    tmp = Path(tempfile.mkdtemp(prefix="is_tspins_"))
    try:
        v = is_t.Viewer()
        try:
            v._diag_timer.stop()
        except Exception:
            pass
        v.resize(1400, 900)
        v.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        v.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        v.move(-4000, -4000)
        v.show()
        pump(app, 0.3)

        print("2. range marks live in the Save section")
        save_sec = v._sections["save"]
        tl_sec = v._sections["timeline"]
        for btn in (v.btn_set_a, v.btn_set_b, v.btn_clear_marks):
            check(f"'{btn.text()}' is in Save", save_sec.isAncestorOf(btn))
            check(f"'{btn.text()}' is not in Timeline", not tl_sec.isAncestorOf(btn))
        check("marks row sits above Save Image",
              v.btn_set_a.mapTo(save_sec, v.btn_set_a.rect().topLeft()).y()
              < v.btn_save.mapTo(save_sec, v.btn_save.rect().topLeft()).y())

        print("1. saved timestamps on the axis")
        names, lists = B.make_synthetic_set(tmp / "one", 1, 40, hz=0.2)
        folder = lists[0][0]
        ts = sorted(t for p in folder.glob("*.png") if (t := is_t.parse_unix_ns_from_name(p)))
        v._ts_windows = None
        v._start_scan([folder], axis_override=(ts[0], ts[-1]), folder_label=str(folder))
        B.wait_for(lambda: bool(v.ts_list), 60.0)
        pump(app, 0.5)
        tb = v.tickbar
        check("no pins before saving", tb.pins_ns == [])

        v._display_exact_index(5, v.items[5].ts_ns, update_slider=True)
        pump(app, 0.2)
        v._save_current_timestamp()
        v._display_exact_index(30, v.items[30].ts_ns, update_slider=True)
        pump(app, 0.2)
        v._save_current_timestamp()
        check("two pins after two saves", len(tb.pins_ns) == 2, str(tb.pins_ns))

        # Clock axis (the discrete axis of a small set is checked by the same helper)
        tb.discrete_ticks = None
        tb.set_axis(ts[0] - H // 20, ts[-1] + H // 20)
        tb.set_cursor(None)
        pump(app, 0.2)
        img = tb.grab().toImage()
        cols = orange_columns(img)
        check("pins drawn in dark orange on the axis", len(cols) >= 2, f"{len(cols)} columns")
        img.save(str(OUT / "ts_pins_axis.png"))
        print("  wrote ts_pins_axis.png")

        v._clear_timestamps()
        pump(app, 0.2)
        check("Clear removes the pins", tb.pins_ns == [] and not orange_columns(tb.grab().toImage()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nALL PASS" if not FAILS else f"\n{len(FAILS)} FAILURE(S)")
    app.quit()
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
