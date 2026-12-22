"""Assert "Send to Image Finder" carries the moment, the camera and the day.

The Image Slider and the Shot Finder both hand the Image Finder a MOMENT — never
a file. That is the whole trick: the Finder looks the frames up itself, so a
moment scrubbed to between two frames, or a day whose picture was never loaded,
is still a valid thing to send. What has to hold:

  * the Finder's public handoff (`open_moments`) picks the days of the moments in
    the Time window, with a window that CONTAINS them (a pushed moment used to be
    unreachable if the tab was left on another day),
  * it re-reads the camera list for those days and only THEN ticks the sent
    cameras — the folders of a day the tab has never looked at are not known
    before that scan comes back,
  * a camera that is not on those days leaves the tab's own pick alone instead of
    emptying it,
  * the Slider sends the moment on screen with the cameras loaded there,
  * the Shot Finder follows its Act-on selector: one moment per day row for
    "Whole day(s)", the picked shots for "Selected shot".

Runs offscreen against a synthetic local archive tree — no share, no archiver:

    python testing/test_send_to_finder.py
"""
import importlib.util
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported

FAILURES: "list[str]" = []

DAY = date(2026, 8, 17)
HOUR = 10                     # Prague wall clock
CAMS = ["C03-040-PTM11WNF-_-IMG", "C03-041-PAM1FF-_-IMG"]
FRAME_STEP_S = 5
FRAMES = 24


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def load_finder():
    """Load if_t.py as `image_finder`, the way main.py does — slider FIRST, so the
    Finder borrows that instance instead of exec'ing is_t.py a second time."""
    B.load_slider()
    if "image_finder" in sys.modules:
        return sys.modules["image_finder"]
    argv, sys.argv = sys.argv, ["if_t.py"]
    try:
        spec = importlib.util.spec_from_file_location(
            "image_finder", str(B.HERE / "if_t.py"))
        m = importlib.util.module_from_spec(spec)
        sys.modules["image_finder"] = m
        spec.loader.exec_module(m)
        return m
    finally:
        sys.argv = argv


def prague_ns(day: date, hour: int, minute: int = 0) -> int:
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Prague")
    return int(datetime(day.year, day.month, day.day, hour, minute, 0,
                        tzinfo=tz).timestamp() * 1e9)


def build_archive(root: Path, sf) -> "list[int]":
    """<root>/<year>/<month>/<day>/<UTC hour>/<camera>/<unix ns>.png

    The hour folder is named after the UTC hour while the moment is Prague wall
    time; the conversion is the resolver's own, so no DST rule is assumed here.
    """
    import numpy as np
    from PIL import Image as PilImage

    hour_utc = sf._folder_hour_from_prague(HOUR, DAY)
    base = prague_ns(DAY, HOUR)
    stamps = [base + i * FRAME_STEP_S * 1_000_000_000 for i in range(FRAMES)]
    arr = np.zeros((40, 60), dtype=np.uint16)
    arr[10:30, 15:45] = 2048
    img = PilImage.fromarray(arr)
    for cam in CAMS:
        d = root / str(DAY.year) / str(DAY.month) / str(DAY.day) / str(hour_utc) / cam
        d.mkdir(parents=True, exist_ok=True)
        for ts in stamps:
            img.save(str(d / f"{cam}_-_{ts}.png"))
    return stamps


class _FakeMsg:
    """Every popup, recorded instead of shown.

    A real QMessageBox waits for a click, and offscreen there is nobody to click
    it — the test would simply hang. "It told the user" is also worth asserting,
    so the calls are kept.
    """
    said: "list[str]" = []

    @staticmethod
    def _rec(parent, title, text, *a, **k):
        _FakeMsg.said.append(f"{title}: {text}")
        return _FakeMsg.StandardButton.Yes

    information = _rec
    warning = _rec
    critical = _rec
    question = _rec

    class StandardButton:
        Yes = 1
        No = 0
        Ok = 1


class _FakeAsk:
    """send_choice.ask_send answered without a dialog: always "the results", unless
    the results choice is greyed out (then cancelled, as a user could only cancel).
    What it was asked is kept so the greyed-out reason can be asserted."""
    asked: "list[dict]" = []
    answer = "results"

    @staticmethod
    def ask(parent, target, cams, results_label, results_note="",
            results_reason=""):
        _FakeAsk.asked.append({"target": target, "cams": list(cams),
                               "label": results_label, "reason": results_reason})
        if _FakeAsk.answer == "results" and results_reason:
            return None
        return _FakeAsk.answer


class _StubTabs:
    """Just enough QTabWidget for a handoff: which tab it was told to show."""
    def __init__(self):
        self.shown = None

    def setCurrentIndex(self, i):
        self.shown = i


class _StubFinder:
    """Records what a sender handed over, and says it took it."""
    def __init__(self, answer=True):
        self.calls = []
        self.answer = answer

    def open_moments(self, moments_ns, cam_names=None):
        self.calls.append((list(moments_ns), list(cam_names or [])))
        return self.answer


# ── the Finder's own end of the handoff ───────────────────────────────────────
def check_finder_receives(m, stamps):
    from PySide6.QtCore import QDate

    w = m.ImageFinderWidget()
    ts = stamps[4]                              # 10:00:20 Prague
    ok = w.open_moments([ts], [CAMS[0]])
    check("the handoff is taken", ok is True)

    days = [d.toString("yyyy-MM-dd") for d in w._selected_days]
    check("the day of the moment is the day picked",
          days == [QDate(DAY.year, DAY.month, DAY.day).toString("yyyy-MM-dd")],
          str(days))
    seg = w._segments[0]
    lo = seg.h_from * 60 + seg.m_from
    hi = seg.h_to * 60 + seg.m_to
    check("the time window contains the moment",
          lo <= HOUR * 60 <= hi, f"{seg.h_from:02d}:{seg.m_from:02d}"
                                 f"–{seg.h_to:02d}:{seg.m_to:02d}")
    check("and it is the pushed-moment pad, not a whole day",
          (hi - lo) <= 2 * w.PUSHED_MOMENT_PAD_MIN + 1, f"{hi - lo} min")

    B.wait_for(lambda: bool(w._cams), timeout_s=20.0)
    check("the camera list of that day was read", len(w._cams) == len(CAMS),
          f"{len(w._cams)} camera(s)")
    picked = [c[0] for c in w._checked_cameras()]
    check("only the sent camera is ticked", picked == [CAMS[0]], str(picked))
    check("the moment is the one on the wall", w._moment_ns == ts,
          f"{w._moment_ns} vs {ts}")
    B.wait_for(lambda: bool(w._moment_items), timeout_s=30.0)
    check("a frame was found for it", len(w._moment_items) == 1,
          f"{len(w._moment_items)} tile(s)")

    # A camera that was not archiving on that day must not empty the pick.
    w.open_moments([stamps[6]], ["C09-999-NOTTHERE-_-IMG"])
    B.wait_for(lambda: w._pushed_moments is None, timeout_s=20.0)
    still = [c[0] for c in w._checked_cameras()]
    check("an unknown camera leaves the tab's own pick alone",
          still == [CAMS[0]], str(still))
    check("and the new moment is still shown", w._moment_ns == stamps[6],
          f"{w._moment_ns} vs {stamps[6]}")

    check("no moment, no handoff", w.open_moments([]) is False)
    check_time_window_after_moment(m, w)
    w.deleteLater()


def _strip_on(w) -> bool:
    return not w._push_strip.isHidden()


def check_send_never_silent(m, stamps):
    """A send ends in images or in a sentence saying why — never in nothing
    (user, 16.11.2026: a send from the Shot Finder loaded nothing and said nothing).
    The widget is never shown here, so each message must wait for the tab to come
    on screen (`_push_pending_msg`) instead of being dropped."""
    w = m.ImageFinderWidget()
    # The camera picker is a modal dialog: nobody can answer it offscreen.
    w._open_camera_picker = lambda *a, **k: None

    # 1. The strip says it is working while the camera list is read, and is gone
    #    once the wall is built.
    w.open_moments([stamps[4]], [CAMS[0]])
    check("the strip is on while the camera list is read",
          _strip_on(w) and "reading the camera list" in w._push_strip_lbl.text(),
          w._push_strip_lbl.text())
    B.wait_for(lambda: w._push_phase is None, timeout_s=30.0)
    check("the strip is gone once the wall is built", not _strip_on(w))
    check("a send that found its image leaves no message",
          w._push_pending_msg is None, str(w._push_pending_msg))

    # 2. A day with no archive folder at all.
    far = prague_ns(date(2026, 9, 20), 10)
    w.open_moments([far], [CAMS[0]])
    B.wait_for(lambda: w._push_phase is None, timeout_s=30.0)
    msg = w._push_pending_msg or ("", "")
    check("a day with nothing archived is said, not dropped",
          msg[0] == "Nothing archived" and "20.09.2026" in msg[1], str(msg))
    check("and the strip is gone", not _strip_on(w))
    check("nothing is left waiting", w._pushed_moments is None)
    w._push_pending_msg = None

    # 3. A camera that was not archiving on that day.
    w.open_moments([stamps[6]], ["C09-999-NOTTHERE-_-IMG"])
    B.wait_for(lambda: w._push_phase is None and w._pushed_moments is None,
               timeout_s=30.0)
    msg = w._push_pending_msg or ("", "")
    check("a missing sent camera is said, naming it",
          msg[0] == "Sent camera not found" and "NOTTHERE" in msg[1], str(msg))
    w._push_pending_msg = None

    # 4. No frame near any sent moment: the empty tiles stay, and it is said.
    real = m._resolve_moment_one
    m._resolve_moment_one = lambda ts, cam, scan=None: {
        "cam": cam, "path": None, "ts_ns": None, "asked_ns": ts, "note": ""}
    w._res_cache.clear()
    try:
        w.open_moments([stamps[8]], [CAMS[1]])
        B.wait_for(lambda: w._push_phase is None and w._pushed_moments is None,
                   timeout_s=30.0)
    finally:
        m._resolve_moment_one = real
    msg = w._push_pending_msg or ("", "")
    check("no image near the sent moments is said, naming the camera",
          msg[0] == "No image found" and "1 sent moment" in msg[1]
          and "PAM1FF" in msg[1], str(msg))
    w._push_pending_msg = None

    # 5. A share that does not answer: the strip says so and offers Cancel.
    w._push_desc, w._push_phase = "Sent here: 1 moment", "scan"
    w._pushed_moments = ([stamps[2]], [])
    w._on_push_slow()
    check("a slow share is said on the strip",
          _strip_on(w) and "slow to answer" in w._push_strip_lbl.text(),
          w._push_strip_lbl.text())
    check("with a Cancel button", not w._push_strip_cancel.isHidden())
    w._on_push_cancel()
    check("Cancel drops the request and the strip",
          w._pushed_moments is None and w._push_phase is None
          and not _strip_on(w))

    # 6. The kept message is shown when the tab comes on screen.
    w._push_pending_msg = ("Nothing archived", "test")
    _FakeMsg.said.clear()
    w._show_push_pending_msg()
    check("a kept message is shown once the tab is on screen",
          _FakeMsg.said == ["Nothing archived: test"], str(_FakeMsg.said))
    w.deleteLater()


def check_time_window_after_moment(m, w):
    """The moment ± 15 min is not the user's window: the next Time window opens
    on the same days with 07:00–21:00 (user, 16.11.2026). And today's auto
    window is widened on the dialog's own clock, not a fresh now()."""
    from datetime import datetime as _dt
    from PySide6.QtWidgets import QDialog
    dp = m.daypicker
    check("a sent moment marks the window as not chosen",
          getattr(w, "_window_from_moment", False) is True)

    seen = {}
    real_exec = dp.DayTimePicker.exec

    def _fake_exec(dlg, *_a, **_k):
        seen["per_day"] = dict(dlg._per_day)
        return QDialog.DialogCode.Accepted
    dp.DayTimePicker.exec = _fake_exec
    w._schedule_autoload = lambda *_a, **_k: None
    try:
        w._open_time_window()
    finally:
        dp.DayTimePicker.exec = real_exec
    wins = set(seen.get("per_day", {}).values())
    check("the Time window reopens on 07:00–21:00",
          wins == {(7, 0, 21, 0)}, str(wins))
    check("and after OK the tab searches 07:00–21:00",
          all((s.h_from, s.m_from, s.h_to, s.m_to) == (7, 0, 21, 0)
              for s in w._segments), str(w._segments))
    check("the mark is cleared after OK", w._window_from_moment is False)

    # Today, the dialog opened at 10:58 and OK pressed after 11:00: the window it
    # filled in (07–11) is still the default, so it is widened to 07–21.
    today = _dt.now(dp.TZ_PRAGUE).date()
    opened_at = _dt(today.year, today.month, today.day, 10, 58, tzinfo=dp.TZ_PRAGUE)

    class _FakePicker:
        def __init__(self, *a, **k):
            self._now = opened_at
            self._wd_checks = []

        def exec(self):
            return QDialog.DialogCode.Accepted

        def all_segments(self):
            return [dp.PickSeg(today, *dp.default_window_for(today, opened_at))]
    real_cls = dp.DayTimePicker
    dp.DayTimePicker = _FakePicker
    try:
        w._open_time_window()
    finally:
        dp.DayTimePicker = real_cls
    s = w._segments[0]
    check("today's untouched window is widened on the dialog's clock",
          (s.h_from, s.m_from, s.h_to, s.m_to) == (7, 0, 21, 0), str(s))


# ── the Slider's end ─────────────────────────────────────────────────────────
def check_slider_sends(stamps):
    sl = sys.modules["image_slider"]
    v = sl.Viewer()
    fi, tabs = _StubFinder(), _StubTabs()
    v._finder_ref, v._tab_widget, v._finder_tab_idx = fi, tabs, 0

    # Nothing loaded: the moment choice is greyed out and says why.
    _FakeAsk.asked.clear()
    v._send_to_image_finder()
    check("with nothing loaded nothing is sent", fi.calls == [], str(fi.calls))
    check("and it says why instead of sending an empty moment",
          any("No image loaded" in a["reason"] for a in _FakeAsk.asked),
          str(_FakeAsk.asked))

    v._cam_names = list(CAMS)
    v.play_time_ns = stamps[4] + 2_000_000_000     # scrubbed between two frames
    v._send_to_image_finder()
    check("the moment on screen is what crosses over",
          fi.calls and fi.calls[0][0] == [stamps[4] + 2_000_000_000],
          str(fi.calls))
    check("the cameras loaded here go with it",
          fi.calls and fi.calls[0][1] == CAMS, str(fi.calls))
    check("and the Image Finder tab is brought to the front", tabs.shown == 0,
          str(tabs.shown))
    v.deleteLater()


# ── the Shot Finder's end ────────────────────────────────────────────────────
def day_result(sf, day, cam, hour):
    """One "ok" day row, the shape _on_day_result is fed by the search worker."""
    tz = sf.PRAGUE if sf.PRAGUE else timezone.utc
    dt = datetime(day.year, day.month, day.day, hour, 0, tzinfo=tz)
    row = {"_dt": dt.replace(tzinfo=None), "_ns": int(dt.timestamp() * 1e9),
           "sbw4": "10.000"}
    return {
        "day": day, "cam": cam, "status": "ok", "reason": "",
        "best_row": row, "rows_in_tol": [row], "col": "sbw4",
        "actual": 10.0, "diff": 0.0, "target_csv": 10.0,
        "hour_folder": None, "folder_path": None, "img_path": None,
        "per_col": {"sbw4": [row]},
        "col_meta": {"sbw4": {"source": "api", "status": "ok"}},
        "search_cols": ["sbw4"], "extra_cols": [],
        "criteria_csv": [{"col": "sbw4", "target_csv": 10.0, "target_ui": 10.0,
                          "tol_ui": 1.0, "tol_csv": 1.0}],
        "display_vals": {"sbw4": ("10.000", "ok")},
    }


def check_shot_finder_sends(sf):
    w = sf.ShotFinderWidget()
    fi, tabs = _StubFinder(), _StubTabs()
    w._finder_ref, w._tab_widget, w._finder_tab_idx = fi, tabs, 0

    days = [date(2026, 8, 17), date(2026, 8, 18), date(2026, 8, 19)]
    w._run_wants_images = False
    w._rebuild_result_tabs([CAMS[0]])
    for i, d in enumerate(days):
        w._on_day_result(day_result(sf, d, CAMS[0], 10 + i))
    w._on_search_done()

    check("the button is live once the days are in",
          w._btn_open_finder.isEnabled())
    check("no range picked: the buttons act on the day rows",
          w._export_scope() == "day")
    w._on_send_to_finder()
    want = [prague_ns(d, 10 + i) for i, d in enumerate(days)]
    check("every day row sends one moment",
          fi.calls and fi.calls[0][0] == want, str(fi.calls[:1]))
    check("with the camera whose tab is in front",
          fi.calls and fi.calls[0][1] == [CAMS[0]], str(fi.calls[:1]))
    check("and the Image Finder tab is brought to the front", tabs.shown == 0,
          str(tabs.shown))

    # A selection narrows it to those rows, the way Send / Save already work.
    fi.calls.clear()
    w._table.selectRow(1)
    w._on_send_to_finder()
    check("a selected row sends only that day's moment",
          fi.calls and fi.calls[0][0] == [want[1]], str(fi.calls[:1]))
    w.deleteLater()


def main():
    m = load_finder()
    sl = sys.modules["image_slider"]
    sf = m._get_shot_finder_module()

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)

    tmp = Path(tempfile.mkdtemp(prefix="send_to_finder_"))
    root = tmp / "cpva-image-2026"
    stamps = build_archive(root, sf)

    # The two seams this test needs: where the day scan looks for camera folders,
    # and where the frame resolver looks for a year's archive.
    orig_base, orig_root = m.IMAGES_ROOT_BASE, sl.container_root_for_year
    m.IMAGES_ROOT_BASE = str(tmp)
    sl.container_root_for_year = lambda year: root
    # No popup may wait for a click in here — see _FakeMsg and _FakeAsk.
    for mod in (m, sl, sf):
        mod.QMessageBox = _FakeMsg
    import send_choice
    send_choice.ask_send = _FakeAsk.ask
    try:
        print("Image Finder receives:")
        check_finder_receives(m, stamps)
        print("A send never ends in silence:")
        check_send_never_silent(m, stamps)
        print("Image Slider sends:")
        check_slider_sends(stamps)
        print("Shot Finder sends:")
        check_shot_finder_sends(sf)
    finally:
        m.IMAGES_ROOT_BASE = orig_base
        sl.container_root_for_year = orig_root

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
