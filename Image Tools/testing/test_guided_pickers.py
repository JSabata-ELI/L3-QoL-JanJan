"""The guided start, and pickers in place of "nothing selected" messages.

Image Finder: the first showing opens Time window → PV Search → Cameras, each only
while unanswered. A camera picker asked for while the day scan is still reading
waits for it (the "No cameras yet" box was the bug) and opens when the list is in.
Cancel ends the chain. With no camera picked, a search opens the picker and runs
again after it.

Shot Finder: Time window → Configure PVs (only with no PV listed) → Cameras; Load
images with no camera opens the picker first; no day opens the Time window.

Every dialog is replaced by a stand-in that answers at once — nothing modal is
shown, no share, no archiver:

    python testing/test_guided_pickers.py
"""
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

if str(B.HERE) not in sys.path:
    sys.path.insert(0, str(B.HERE))

from PySide6.QtWidgets import QApplication, QDialog   # noqa: E402

FAILURES: "list[str]" = []
ACC = QDialog.DialogCode.Accepted
REJ = QDialog.DialogCode.Rejected
CAM = "C02-101-SHG-NF"


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def pump(seconds: float = 0.3):
    end = time.time() + seconds
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


app = QApplication.instance() or QApplication([])
m = load_finder()
OPENED: "list[str]" = []
ANSWER = {"time": ACC, "pv": ACC, "cams": ACC}


# ── Image Finder stand-ins ────────────────────────────────────────────────────
class FakeTime:
    def __init__(self, *a, **k):
        self._wd_checks = []

    def exec(self):
        OPENED.append("time")
        return ANSWER["time"]

    def all_segments(self):
        return [m.daypicker.PickSeg(date(2026, 9, 2), 7, 0, 21, 0)]


class FakePV:
    def __init__(self, *a, **k):
        pass

    def exec(self):
        OPENED.append("pv")
        return ANSWER["pv"]

    def snapshot(self):
        return {}

    def get_config(self):
        return {"days": [date(2026, 9, 2)], "start_hour": 7, "max_hour": 20}


class FakeCams:
    def __init__(self, cams, parent=None):
        self._cams = cams

    def exec(self):
        OPENED.append("cams")
        return ANSWER["cams"]

    def selected_names(self):
        return [c["name"] for c in self._cams][:1]


m.daypicker.DayTimePicker = FakeTime
m.PVRegionSearchDialog = FakePV
m._CameraPickDialog = FakeCams

TMP = Path(tempfile.mkdtemp(prefix="guided_"))
CAM_DIR = TMP / CAM
CAM_DIR.mkdir()


def finder(guided: bool):
    m.GUIDED_START = guided
    w = m.ImageFinderWidget()
    w.load_folders = lambda: None          # no share scan
    w._log = lambda *_a: None
    searches: list = []
    w._run_multiday_search = lambda cfg: searches.append(cfg)
    w.resize(900, 700)
    return w, searches


def scan_done(w):
    w._on_load_done([CAM_DIR], {}, w._load_gen)


print("Image Finder — guided start")
OPENED.clear()
w, searches = finder(True)
w.show()
pump()
check("start opens Time window, then PV Search", OPENED[:2] == ["time", "pv"],
      str(OPENED))
check("camera picker waits for the scan (no box)", "cams" not in OPENED
      and w._cam_picker_wanted, str(OPENED))
scan_done(w)
pump()
check("picker opens when the camera list is in", OPENED == ["time", "pv", "cams"],
      str(OPENED))
check("held PV Search runs after the pick", len(searches) == 1, str(searches))
check("chain over", not w._guide_chain)
OPENED.clear()
w._open_time_window()
pump()
check("Time window after the chain opens nothing else", OPENED == ["time"],
      str(OPENED))
w.close()

print("Image Finder — Cancel ends the chain")
OPENED.clear()
ANSWER["time"] = REJ
w, _s = finder(True)
w.show()
pump()
check("Cancel on Time window: nothing follows", OPENED == ["time"], str(OPENED))
ANSWER["time"] = ACC
OPENED.clear()
w._open_time_window()
pump()
check("…and a later OK does not restart it", OPENED == ["time"], str(OPENED))
w.close()

print("Image Finder — not guided (tests, renders): nothing opens by itself")
OPENED.clear()
w, _s = finder(False)
w.show()
pump()
check("no picker on show", OPENED == [], str(OPENED))
w.close()

print("Image Finder — missing cameras open the picker, then the action runs")
OPENED.clear()
w, _s = finder(False)
scan_done(w)
ran: list = []
real = type(w)._run_multiday_search


def recorder(cfg, _w=w):
    if not ran:
        ran.append("first")
        return real(_w, cfg)
    ran.append(cfg)


w._run_multiday_search = recorder
w._run_multiday_search({"cameras": [], "days": [date(2026, 9, 2)],
                        "start_hour": 7, "max_hour": 20})
pump()
check("no-camera search opens the picker", OPENED == ["cams"], str(OPENED))
check("search runs again with the picked camera",
      len(ran) == 2 and ran[1]["cameras"] and ran[1]["cameras"][0][0] == CAM,
      str(ran))
w.close()

# ── Shot Finder ───────────────────────────────────────────────────────────────
import sf_t                                            # noqa: E402

sl = sf_t._get_slider_module()
saved = {k: getattr(sl, k) for k in ("DatePickerDialog", "CameraPickerDialog",
                                     "PvConfigDialog", "pv_registry_save")}
DAY_NS = int(datetime(2026, 9, 2, 5, tzinfo=timezone.utc).timestamp() * 1e9)


class SfTime:
    def __init__(self, *a, **k):
        pass

    def exec(self):
        OPENED.append("time")
        return ANSWER["time"]

    def selected_times(self):
        return (7, 0, 21, 0)

    def selected_date_obj(self):
        return date(2026, 9, 2)

    def selected_segments(self):
        return []

    def selected_windows(self):
        return [(DAY_NS, DAY_NS + 14 * 3600 * 10**9)]


class SfCams:
    def __init__(self, *a, **k):
        pass

    def exec(self):
        OPENED.append("cams")
        return ANSWER["cams"]

    def selected_camera_names(self):
        return [CAM]


class SfPv:
    def __init__(self, *a, **k):
        pass

    def exec(self):
        OPENED.append("pv")
        return ANSWER["pv"]

    def custom_channels(self):
        return dict(sl.PV_CUSTOM_CHANNELS)

    def derived_defs(self):
        return list(sl.PV_DERIVED)

    def labels(self):
        return dict(sl.PV_LABELS)

    def custom_units(self):
        return dict(sl.PV_CUSTOM_UNITS)

    def limits(self):
        return dict(sl.PV_LIMITS)

    def selected_names(self):
        return ["SBW4"]

    def hidden_names(self):
        return []


sl.DatePickerDialog = SfTime
sl.CameraPickerDialog = SfCams
sl.PvConfigDialog = SfPv
sl.pv_registry_save = lambda: None


def shot_finder(guided: bool, no_pvs: bool = False):
    sf_t.GUIDED_START = guided
    # Since 08.12.2026 the Shot Finder remembers its cameras and time window in
    # shotfinder_ui_state.json; every widget here is a fresh start, so it gets a
    # state file of its own (no choices remembered from the previous scenario).
    import tempfile as _tf
    sf_t.ShotFinderWidget._UI_STATE_PATH = (
        Path(_tf.mkdtemp(prefix="guided_sfstate_")) / "shotfinder_ui_state.json")
    w = sf_t.ShotFinderWidget()
    w._log = lambda *_a: None
    w._save_pv_state = lambda: None        # never write the user's PV list

    def fake_scan():
        w._cam_loading = True
    w._load_cameras = fake_scan            # no share scan
    if no_pvs:
        w._pv_cfg = []
    w.resize(900, 700)
    return w


try:
    print("Shot Finder — guided start")
    OPENED.clear()
    w = shot_finder(True, no_pvs=True)
    w.show()
    pump()
    check("start opens Time window, then Configure PVs", OPENED[:2] == ["time", "pv"],
          str(OPENED))
    check("camera picker waits for the scan", "cams" not in OPENED
          and w._cam_picker_wanted, str(OPENED))
    w._on_cameras_loaded([CAM])
    pump()
    check("picker opens when the camera list is in", OPENED == ["time", "pv", "cams"],
          str(OPENED))
    check("chain over", not w._guide_chain)
    w.close()

    print("Shot Finder — PVs remembered: Configure PVs is skipped")
    OPENED.clear()
    w = shot_finder(True)
    w._pv_cfg = [{"col": "sbw4", "target": 10.0, "tol": 0.0, "filter": True}]
    w.show()
    pump()
    w._on_cameras_loaded([CAM])
    pump()
    check("Time window → Cameras", OPENED == ["time", "cams"], str(OPENED))
    w.close()

    print("Shot Finder — Cancel ends the chain")
    OPENED.clear()
    ANSWER["time"] = REJ
    w = shot_finder(True)
    w.show()
    pump()
    check("Cancel on Time window: nothing follows", OPENED == ["time"], str(OPENED))
    ANSWER["time"] = ACC
    w.close()

    print("Shot Finder — no day / no camera open their pickers")
    OPENED.clear()
    w = shot_finder(False)
    w._tw_windows = []
    starts: list = []
    real_start = type(w)._start_search

    def start_rec(want_images=True, _w=w):
        starts.append(want_images)
        if len(starts) == 1:
            return real_start(_w, want_images)
    w._start_search = start_rec
    w._start_search(False)
    pump()
    check("no day: Time window opens, then the same search", OPENED == ["time"]
          and starts == [False, False], f"{OPENED} {starts}")
    w.close()

    OPENED.clear()
    w = shot_finder(False)
    w._tw_windows = [(DAY_NS, DAY_NS + 3600 * 10**9)]
    w._pv_cfg = [{"col": "sbw4", "target": 10.0, "tol": 0.0, "filter": True}]
    w._all_cameras = [("101", CAM)]
    starts = []
    real_start = type(w)._start_search

    def start_rec2(want_images=True, _w=w):
        starts.append(want_images)
        if len(starts) == 1:
            return real_start(_w, want_images)
    w._start_search = start_rec2
    w._start_search(True)
    pump()
    check("Load images with no camera: picker, then Load images",
          OPENED == ["cams"] and starts == [True, True], f"{OPENED} {starts}")
    w.close()
finally:
    for k, v in saved.items():
        setattr(sl, k, v)

print()
if FAILURES:
    print(f"{len(FAILURES)} FAILED:")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("ALL PASS")
