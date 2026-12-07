"""Spectra tab — "Load day and time" reopened after Live.

Live keeps its window as "From … 23:59" (open end). The picker must never be
handed that: it reopens on the end of the current hour (today) or 21:00 (an
earlier day). A 23:59 the user typed is kept.

No window, no archiver, no network.

Run:  python testing/test_spectra_picker_reopen_window.py
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta

import sp_t

NOW = datetime(2026, 11, 26, 13, 45, tzinfo=sp_t.TZ_PRAGUE_DP)
TODAY = NOW.date()
YESTERDAY = TODAY - timedelta(days=1)


def hm(seg):
    return (seg.h_from, seg.m_from, seg.h_to, seg.m_to)


def main():
    live_today = [sp_t.PickSeg(TODAY, 13, 0, 23, 59)]
    got = sp_t._picker_segments(live_today, True, NOW)
    assert hm(got[0]) == (13, 0, 14, 0), got

    live_yday = [sp_t.PickSeg(YESTERDAY, 13, 0, 23, 59)]
    got = sp_t._picker_segments(live_yday, True, NOW)
    assert hm(got[0]) == (13, 0, 21, 0), got

    late_yday = [sp_t.PickSeg(YESTERDAY, 22, 0, 23, 59)]
    got = sp_t._picker_segments(late_yday, True, NOW)
    assert hm(got[0]) == (22, 0, 23, 59), got

    typed = [sp_t.PickSeg(TODAY, 13, 0, 23, 59)]
    got = sp_t._picker_segments(typed, False, NOW)
    assert hm(got[0]) == (13, 0, 23, 59), got

    print("OK — picker reopens on the current hour / 21:00, typed 23:59 kept")


if __name__ == "__main__":
    main()
