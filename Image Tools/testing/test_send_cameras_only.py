"""Every send between Image Slider, Image Finder and Shot Finder offers "Cameras only".

The user rule (11.11.2026): from anywhere to anywhere, the first choice is the
CAMERA SELECTION alone; the results (a moment, found images) are the second choice.
On arrival:
  * Image Finder / Shot Finder: the cameras land in the selection; no time window
    picked there -> the Time window opens; one already picked -> it loads at once
    (the Shot Finder's Load images also asks for its PV conditions when missing);
  * Image Slider: a NEW layout tab with those cameras, the sender's time window
    ignored - the tab opens its own Time window and loads the cameras after OK.

The choice window is answered by a stand-in (no dialog is ever opened), the
receivers' dialogs are recorded instead of shown.

    python testing/test_send_cameras_only.py
"""
import sys
import time
import tempfile
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_send_to_finder import (load_finder, build_archive, _FakeMsg, _StubTabs,
                                 day_result, CAMS, DAY)

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


class Ask:
    asked: "list[dict]" = []
    answer = "cameras"

    @staticmethod
    def ask(parent, target, cams, results_label, results_note="", results_reason=""):
        Ask.asked.append({"target": target, "cams": list(cams),
                          "label": results_label, "reason": results_reason})
        return Ask.answer


class StubReceiver:
    """Image Finder / Shot Finder / Slider stand-in recording what arrived."""
    def __init__(self):
        self.cams = []
        self.cams_segs = []
        self.opened = []

    def receive_cameras(self, names, segments=None):
        self.cams.append(list(names))
        self.cams_segs.append(segments)
        return True

    def open_cameras(self, names):
        self.opened.append(list(names))
        return True

    def open_moments(self, moments, cams=None):
        return True


def pump(app, s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


# ── senders ──────────────────────────────────────────────────────────────────
def check_slider_sends(sl, daypicker):
    v = sl.Viewer()
    fi, sf, tabs = StubReceiver(), StubReceiver(), _StubTabs()
    v._finder_ref, v._finder_tab_idx = fi, 0
    v._shotfinder_ref, v._shotfinder_tab_idx = sf, 2
    v._tab_widget = tabs
    v._cam_names = list(CAMS)
    v.play_time_ns = None

    Ask.answer = "cameras"
    v._send_to_image_finder()
    check("Slider -> Image Finder: cameras only", fi.cams == [CAMS], str(fi.cams))
    check("  and the Finder tab comes to the front", tabs.shown == 0, str(tabs.shown))

    v._send_to_shot_finder()
    check("Slider -> Shot Finder: cameras only, no time window",
          sf.cams == [CAMS] and sf.cams_segs == [None], f"{sf.cams} {sf.cams_segs}")
    check("  and the Shot Finder tab comes to the front", tabs.shown == 2)
    check("  the time-window choice is greyed out while none is picked",
          Ask.asked[-1]["reason"] != "", str(Ask.asked[-1]))

    seg = daypicker.PickSeg(DAY, 9, 30, 12, 0)
    v._last_pick_segments = [seg]
    v.last_pick_axis_override = (1, 2)
    Ask.answer = "results"
    v._send_to_shot_finder()
    check("Slider -> Shot Finder: cameras + its time window",
          sf.cams_segs[-1] == [seg], str(sf.cams_segs[-1]))
    v.deleteLater()


def check_finder_sends(m, daypicker):
    w = m.ImageFinderWidget()
    sl, sf, tabs = StubReceiver(), StubReceiver(), _StubTabs()
    w._slider_ref, w._slider_tab_idx = sl, 1
    w._shotfinder_ref, w._shotfinder_tab_idx = sf, 2
    w._tab_widget = tabs
    w._cams = [{"name": c, "path": Path("x") / c, "checked": True, "label": c,
                "num": "", "hz33": "", "qty": 1} for c in CAMS]

    Ask.answer = "cameras"
    w.open_in_slider()
    check("Image Finder -> Slider: cameras only", sl.opened == [CAMS], str(sl.opened))
    check("  and the Slider tab comes to the front", tabs.shown == 1, str(tabs.shown))
    check("  the wall choice is greyed out with an empty wall",
          Ask.asked[-1]["reason"] != "", str(Ask.asked[-1]))

    w.send_to_shot_finder()
    check("Image Finder -> Shot Finder: cameras only",
          sf.cams == [CAMS] and sf.cams_segs == [None], f"{sf.cams} {sf.cams_segs}")
    check("  and the Shot Finder tab comes to the front", tabs.shown == 2)

    w._segments = [daypicker.PickSeg(DAY, 8, 0, 10, 0)]
    w._time_picked = True
    Ask.answer = "results"
    w.send_to_shot_finder()
    check("Image Finder -> Shot Finder: cameras + its time window",
          sf.cams_segs[-1] == w._segments, str(sf.cams_segs[-1]))
    w.deleteLater()


def check_shot_finder_sends(sfm):
    w = sfm.ShotFinderWidget()
    sl, fi, tabs = StubReceiver(), StubReceiver(), _StubTabs()
    w._slider_ref, w._slider_tab_idx = sl, 1
    w._finder_ref, w._finder_tab_idx = fi, 0
    w._tab_widget = tabs
    w._sync_send_targets()
    check("Shot Finder: send buttons dead with no camera and no result",
          not w._btn_open_slider.isEnabled() and not w._btn_open_finder.isEnabled())
    w._set_selected_cameras(list(CAMS))
    check("  live as soon as cameras are picked (before any search)",
          w._btn_open_slider.isEnabled() and w._btn_open_finder.isEnabled())

    Ask.answer = "cameras"
    w._on_send_to_slider()
    check("Shot Finder -> Slider: cameras only", sl.opened == [CAMS], str(sl.opened))
    check("  and the Slider tab comes to the front", tabs.shown == 1)
    w._on_send_to_finder()
    check("Shot Finder -> Image Finder: cameras only", fi.cams == [CAMS], str(fi.cams))
    check("  and the Finder tab comes to the front", tabs.shown == 0)
    w.deleteLater()


# ── receivers ────────────────────────────────────────────────────────────────
def check_finder_receives(app, m, daypicker):
    w = m.ImageFinderWidget()
    opened, loaded = [], []

    def fake_tw(then=None):
        opened.append("tw")
        w._segments = [daypicker.PickSeg(DAY, 9, 0, 12, 0)]
        w._selected_days = [daypicker.date_to_qdate(DAY)]
        w._user_has_selected_day = True
        w._time_picked = True
        w._schedule_autoload(0)

    w._open_time_window = fake_tw
    w.view_primary_files = lambda: loaded.append([c[0] for c in w._checked_cameras()])

    w.receive_cameras([CAMS[1]])
    B.wait_for(lambda: bool(loaded), timeout_s=20.0)
    check("Image Finder, no time window: the Time window opens", opened == ["tw"])
    check("  then the sent camera is ticked and loaded", loaded == [[CAMS[1]]],
          str(loaded))

    opened.clear(); loaded.clear()
    w.receive_cameras([CAMS[0]])
    B.wait_for(lambda: bool(loaded), timeout_s=20.0)
    check("Image Finder, window already picked: no Time window",
          opened == [], str(opened))
    check("  loads the new camera straight away", loaded == [[CAMS[0]]], str(loaded))

    w2 = m.ImageFinderWidget()
    w2._open_time_window = lambda then=None: opened.append("tw2")    # cancelled
    w2.receive_cameras([CAMS[0]])
    pump(app, 0.3)
    check("Image Finder, Time window cancelled: nothing stays pending",
          "tw2" in opened and not getattr(w2, "_pushed_cams", None))
    w.deleteLater(); w2.deleteLater()


def check_shot_finder_receives(app, sfm, daypicker):
    w = sfm.ShotFinderWidget()
    w._load_cameras = lambda: None
    w._tw_picked = True               # a window picked earlier in the session
    searched = []
    w._start_search = lambda want_images=True: searched.append(want_images)
    w.receive_cameras(list(CAMS))
    pump(app, 0.2)
    check("Shot Finder: the cameras are the selection",
          [n for _num, n in w._selected_cameras] == CAMS, str(w._selected_cameras))
    check("  and Load images runs", searched == [True], str(searched))

    segs = [daypicker.PickSeg(DAY, 8, 0, 9, 0),
            daypicker.PickSeg(DAY.replace(day=DAY.day + 1), 10, 0, 11, 30)]
    w.receive_cameras([CAMS[0]], segs)
    pump(app, 0.2)
    check("Shot Finder: a sent time window is taken over",
          w._tw_picked and w._tw_windows == [daypicker.seg_bounds_ns(s) for s in segs],
          str(w._tw_windows))

    # Only the default today on the tab (never picked): the Time window first.
    # The Shot Finder remembers a picked time window (shotfinder_ui_state.json,
    # 08.12.2026) and `w` above just took one over, so this FRESH tab gets a state
    # file of its own — otherwise it would start on w's window.
    import tempfile as _tf
    sfm.ShotFinderWidget._UI_STATE_PATH = (
        Path(_tf.mkdtemp(prefix="send_cams_sfstate_")) / "shotfinder_ui_state.json")
    w2 = sfm.ShotFinderWidget()
    w2._load_cameras = lambda: None
    asked = []
    w2._open_time_window = lambda then=None: asked.append("tw")
    check("  (a fresh tab has a default window but no pick)",
          bool(w2._tw_windows) and not w2._tw_picked)
    w2.receive_cameras([CAMS[0]])
    pump(app, 0.2)
    check("Shot Finder, no time window: the Time window opens", asked == ["tw"],
          str(asked))
    w.deleteLater(); w2.deleteLater()


def check_slider_tabs_open_cameras(app, sl):
    import importlib.util
    spec = importlib.util.spec_from_file_location("slider_tabs",
                                                  str(B.HERE / "slider_tabs.py"))
    st_mod = importlib.util.module_from_spec(spec)
    sys.modules["slider_tabs"] = st_mod
    spec.loader.exec_module(st_mod)
    st_mod.TABS_PATH = Path(tempfile.mkdtemp(prefix="sc_tabs_")) / "slider_tabs.json"
    dated = []

    class TestViewer(sl.Viewer):
        def auto_start_online(self):
            pass

        def open_by_date(self):           # the real one is a modal dialog
            dated.append(list(self.last_pick_cam_names))

        def open_folder(self):            # the camera picker must not open
            dated.append("PICKER")

    slider = st_mod.SliderTabs(TestViewer)
    pump(app, 0.2)
    n0 = len(slider._pages())
    ok = slider.open_cameras(list(CAMS))
    pump(app, 0.2)
    check("Slider: cameras only opens a NEW tab", ok and len(slider._pages()) == n0 + 1,
          f"{n0} -> {len(slider._pages())}")
    check("  with the cameras set and its own Time window asked for",
          dated == [CAMS], str(dated))
    slider.deleteLater()


def main():
    m = load_finder()
    sl = sys.modules["image_slider"]
    sfm = m._get_shot_finder_module()
    daypicker = sys.modules["daypicker"]

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)

    tmp = Path(tempfile.mkdtemp(prefix="send_cams_"))
    root = tmp / "cpva-image-2026"
    build_archive(root, sfm)
    orig_base = m.IMAGES_ROOT_BASE
    m.IMAGES_ROOT_BASE = str(tmp)
    for mod in (m, sl, sfm):
        mod.QMessageBox = _FakeMsg
    import send_choice
    send_choice.ask_send = Ask.ask
    try:
        print("senders:")
        check_slider_sends(sl, daypicker)
        check_finder_sends(m, daypicker)
        check_shot_finder_sends(sfm)
        print("receivers:")
        check_finder_receives(app, m, daypicker)
        check_shot_finder_receives(app, sfm, daypicker)
        check_slider_tabs_open_cameras(app, sl)
    finally:
        m.IMAGES_ROOT_BASE = orig_base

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
