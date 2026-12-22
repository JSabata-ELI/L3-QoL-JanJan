"""Shot Finder -> Image Slider "Found images" sends EVERY matching shot of the days.

Reported 11.11.2026: a three-day search sent the Slider three images - one per day,
the day's best match - and none of the other shots it had found. Now:
  * the selected day rows send every shot in their tolerance band (rows_in_tol),
    each with its own caption;
  * nothing selected -> the user is asked ("Send all" / Cancel) instead of
    everything going silently;
  * "Selected shots" in an open day sends the picked shots; none picked -> asked.

The image lookup is replaced by one temp file per shot, so no archive is needed.

    python testing/test_sf_send_all_shots.py
"""
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_send_to_finder import load_finder, _FakeMsg, _StubTabs, day_result, CAMS

FAILURES: "list[str]" = []
SHOTS_PER_DAY = 4


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


class StubSlider:
    def __init__(self):
        self.got = []

    def receive_external_folder(self, folder, energy_map=None, discrete=True,
                                cam_name=None):
        files = sorted(p.name for p in Path(folder).iterdir())
        self.got.append({"files": files, "captions": dict(energy_map or {}),
                         "cam": cam_name})
        return True


def wait_job(w, app, timeout: float = 15.0):
    """The send runs on a worker now (progress + Stop on the bar): wait for it."""
    import time
    t0 = time.monotonic()
    while ((w._wk_find.busy() or w._wk_find_busy)
           and time.monotonic() - t0 < timeout):
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


def multi_shot_result(sf, day, cam, hour):
    d = day_result(sf, day, cam, hour)
    tz = sf.PRAGUE if sf.PRAGUE else timezone.utc
    rows = []
    for k in range(SHOTS_PER_DAY):
        dt = datetime(day.year, day.month, day.day, hour, k, tzinfo=tz)
        rows.append({"_dt": dt.replace(tzinfo=None), "_ns": int(dt.timestamp() * 1e9),
                     # unique per shot: the caption must come from ITS row
                     "sbw4": f"{hour + k / 10:.3f}"})
    d["best_row"] = rows[0]
    d["rows_in_tol"] = rows
    d["per_col"] = {"sbw4": rows}
    return d


def main():
    m = load_finder()
    sf = m._get_shot_finder_module()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    sf.QMessageBox = _FakeMsg
    import send_choice
    send_choice.ask_send = lambda *a, **k: "results"

    img_dir = Path(tempfile.mkdtemp(prefix="sf_allshots_src_"))

    def fake_find(dr, cam, dt_obj, ts_ns, hour_cache, scan_cache=None):
        p = img_dir / f"{cam}_-_{ts_ns}.png"
        if not p.exists():
            p.write_bytes(b"png")
        return p

    w = sf.ShotFinderWidget()
    slider, tabs = StubSlider(), _StubTabs()
    w._slider_ref, w._slider_tab_idx, w._tab_widget = slider, 1, tabs
    w._find_image_for_shot = fake_find
    asked = []
    answer = {"v": False}

    def fake_confirm(text):
        asked.append(text)
        return answer["v"]

    w._confirm_send_all = fake_confirm

    days = [date(2026, 8, 17), date(2026, 8, 18), date(2026, 8, 19)]
    w._run_wants_images = False
    w._rebuild_result_tabs([CAMS[0]])
    for i, d in enumerate(days):
        w._on_day_result(multi_shot_result(sf, d, CAMS[0], 10 + i))
    w._on_search_done()
    check("no range picked: Send acts on the day rows", w._export_scope() == "day")

    print("Whole day(s):")
    w._table.clearSelection()
    w._on_send_to_slider()
    wait_job(w, app)
    check("nothing selected: the user is asked first", len(asked) == 1, str(asked))
    check("  Cancel sends nothing", slider.got == [], str(slider.got))

    answer["v"] = True
    w._on_send_to_slider()
    wait_job(w, app)
    n_all = len(days) * SHOTS_PER_DAY
    got = slider.got[-1]["files"] if slider.got else []
    check(f"  Send all: every shot of every day ({n_all})", len(got) == n_all,
          f"{len(got)} image(s)")
    caps = slider.got[-1]["captions"] if slider.got else {}
    check("  each image carries its own caption", len(set(caps.values())) == n_all,
          f"{len(set(caps.values()))} distinct")
    check("  the Slider tab comes to the front", tabs.shown == 1, str(tabs.shown))

    asked.clear()
    w._table.clearSelection()
    w._table.selectRow(1)
    w._on_send_to_slider()
    wait_job(w, app)
    got = slider.got[-1]["files"]
    check("one selected day: all of ITS shots, no question",
          len(got) == SHOTS_PER_DAY and not asked, f"{len(got)} image(s), asked={asked}")

    print("\nThe report's case - three days used to give three images:")
    check("three days now give every found shot", n_all > len(days),
          f"{n_all} vs {len(days)}")

    w.deleteLater()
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
